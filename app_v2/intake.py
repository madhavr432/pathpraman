"""Authenticated safe local upload intake under run uploads/."""
from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import UploadFile

from app_v2.db import DPRDatabase
from dpr_database_v2.backend.app.db.common import path_in

SUPPORTED_UPLOAD_EXTENSIONS = frozenset({".pdf", ".xlsx", ".pptx", ".kmz", ".kml", ".tif", ".tiff"})
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB bounded upload cap per file
_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9._-]+")


class UploadTooLargeError(ValueError):
    """Raised when an uploaded file exceeds MAX_UPLOAD_BYTES."""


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

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise UploadTooLargeError("Uploaded file exceeds maximum allowed size")
        chunks.append(chunk)

    if total == 0:
        raise ValueError("Empty upload is not permitted")

    data = b"".join(chunks)
    digest = hashlib.sha256(data).hexdigest()

    # Generate a non-overwriting relative path under uploads/.
    generated_name = f"{uuid.uuid4().hex[:16]}_{safe_stem}{ext}"
    relative_path = f"uploads/{generated_name}"
    run_root = db.op.run_root(run_id)
    target = path_in(run_root, relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    # Atomic exclusive creation guarantees existing files are never overwritten.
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
