"""Authenticated safe local upload intake under run uploads/ (supports single files & .zip packages)."""
from __future__ import annotations

import hashlib
import io
import re
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import UploadFile

from app_v2.db import DPRDatabase
from dpr_database_v2.backend.app.db.common import path_in, safe_relative

SUPPORTED_UPLOAD_EXTENSIONS = frozenset({".pdf", ".xlsx", ".pptx", ".kmz", ".kml", ".tif", ".tiff", ".zip"})
SUPPORTED_ARCHIVE_INNER_EXTENSIONS = frozenset({".pdf", ".xlsx", ".pptx", ".kmz", ".kml", ".tif", ".tiff"})
MAX_UPLOAD_BYTES = 512 * 1024 * 1024  # 512 MiB per non-archive file (fits 356 MB Plan & Profile PDF)
MAX_ZIP_UPLOAD_BYTES = 1024 * 1024 * 1024  # 1 GiB per .zip DPR package (fits 626 MB Plan & Profile ZIP)
MAX_ZIP_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB safe zip expansion budget
MAX_ZIP_NESTED_DEPTH = 3
_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9._-]+")


class UploadTooLargeError(ValueError):
    """Raised when an uploaded file exceeds max_bytes."""


def _validate_original_filename(raw_name: str | None) -> tuple[str, str, str]:
    """Validate original filename without trusting directory segments; return (name, stem, ext)."""
    if not raw_name or not raw_name.strip():
        raise ValueError("Filename is required")
    if "\x00" in raw_name or "/" in raw_name or "\\" in raw_name or ":" in raw_name:
        raise ValueError("Invalid filename; directory traversal or path separators not allowed")
    if raw_name in (".", "..") or ".." in PurePosixPath(raw_name).parts:
        raise ValueError("Invalid filename")

    ext = Path(raw_name).suffix.lower()
    if ext not in SUPPORTED_UPLOAD_EXTENSIONS:
        raise ValueError("Unsupported file format")

    raw_stem = Path(raw_name).stem
    safe_stem = _SAFE_STEM_RE.sub("_", raw_stem).strip("._-")[:48] or "document"
    return raw_name.strip(), safe_stem, ext


def _write_exclusive_upload(
    db: DPRDatabase,
    run_id: str,
    original_name: str,
    safe_stem: str,
    ext: str,
    data: bytes,
) -> dict[str, Any]:
    digest = hashlib.sha256(data).hexdigest()
    generated_name = f"{uuid.uuid4().hex[:16]}_{safe_stem}{ext}"
    relative_path = f"uploads/{generated_name}"
    run_root = db.op.run_root(run_id)
    target = path_in(run_root, relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    with target.open("xb") as stream:
        stream.write(data)

    try:
        file_id = db.register_uploaded_files(
            run_id,
            [
                {
                    "original_name": original_name,
                    "relative_path": relative_path,
                    "extension": ext.lstrip("."),
                    "size_bytes": len(data),
                    "sha256": digest,
                    "ingestion_status": "queued",
                }
            ],
        )[0]
    except Exception:
        target.unlink(missing_ok=True)
        raise

    return {
        "run_id": run_id,
        "file_id": file_id,
        "original_name": original_name,
        "relative_path": relative_path,
        "extension": ext.lstrip("."),
        "size_bytes": len(data),
        "sha256": digest,
        "ingestion_status": "queued",
    }


def _extract_safe_zip_entries(
    db: DPRDatabase,
    run_id: str,
    archive_bytes: bytes,
    *,
    depth: int = 0,
    budget: dict[str, int] | None = None,
    skipped_exts: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    registered: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    state = budget if budget is not None else {"expanded": 0, "entries": 0}
    skipped = skipped_exts if skipped_exts is not None else {}
    try:
        zf = zipfile.ZipFile(io.BytesIO(archive_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid ZIP archive") from exc

    with zf:
        infos = zf.infolist()
        state["entries"] += len(infos)
        if state["entries"] > 2000:
            raise ValueError("ZIP entry count exceeds limit")
        for info in infos:
            if info.is_dir():
                continue
            rel_entry = safe_relative(info.filename)
            if rel_entry in seen_names or (info.flag_bits & 1):
                raise ValueError("Duplicate or encrypted ZIP archive entry")
            seen_names.add(rel_entry)
            inner_ext = Path(rel_entry).suffix.lower()
            if inner_ext == ".zip":
                if depth >= MAX_ZIP_NESTED_DEPTH:
                    skipped[".zip"] = skipped.get(".zip", 0) + 1
                    continue
                state["expanded"] += max(0, info.file_size)
                if state["expanded"] > MAX_ZIP_EXPANDED_BYTES:
                    raise UploadTooLargeError("ZIP expanded size exceeds safety budget")
                nested_bytes = zf.read(info)
                if nested_bytes:
                    registered.extend(
                        _extract_safe_zip_entries(
                            db,
                            run_id,
                            nested_bytes,
                            depth=depth + 1,
                            budget=state,
                            skipped_exts=skipped,
                        )
                    )
                continue
            if inner_ext not in SUPPORTED_ARCHIVE_INNER_EXTENSIONS:
                label = inner_ext or "(no extension)"
                skipped[label] = skipped.get(label, 0) + 1
                continue
            state["expanded"] += max(0, info.file_size)
            if state["expanded"] > MAX_ZIP_EXPANDED_BYTES:
                raise UploadTooLargeError("ZIP expanded size exceeds safety budget")
            member_bytes = zf.read(info)
            if not member_bytes:
                continue
            raw_stem = Path(rel_entry).stem
            safe_stem = _SAFE_STEM_RE.sub("_", raw_stem).strip("._-")[:48] or "document"
            registered.append(
                _write_exclusive_upload(
                    db,
                    run_id,
                    Path(rel_entry).name,
                    safe_stem,
                    inner_ext,
                    member_bytes,
                )
            )
    if depth == 0 and not registered:
        if skipped:
            found = ", ".join(
                f"{ext} ({count})"
                for ext, count in sorted(skipped.items(), key=lambda item: -item[1])[:8]
            )
            raise ValueError(
                "ZIP archive contained no supported DPR files (.pdf, .xlsx, .pptx, .kmz, .kml, .tif, .tiff). "
                f"Found: {found}"
            )
        raise ValueError("ZIP archive contained no supported DPR files")
    return registered


async def store_uploaded_file(
    db: DPRDatabase,
    run_id: str,
    upload: UploadFile,
    *,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> dict[str, Any]:
    """Read bounded upload bytes, hash server-side, write exclusively under uploads/, and register."""
    db.get_run(run_id)
    original_name, safe_stem, ext = _validate_original_filename(upload.filename)
    effective_max = (
        max(max_bytes, MAX_ZIP_UPLOAD_BYTES)
        if ext == ".zip" and max_bytes >= MAX_UPLOAD_BYTES
        else max_bytes
    )

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > effective_max:
            raise UploadTooLargeError("Uploaded file exceeds maximum allowed size")
        chunks.append(chunk)

    if total == 0:
        raise ValueError("Empty upload is not permitted")

    data = b"".join(chunks)
    if ext == ".zip":
        entries = _extract_safe_zip_entries(db, run_id, data)
        first = dict(entries[0])
        first["is_archive"] = True
        first["archive_name"] = original_name
        first["extracted_files"] = entries
        return first

    return _write_exclusive_upload(db, run_id, original_name, safe_stem, ext, data)
