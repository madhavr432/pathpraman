"""Officer-friendly diagnostics, standards PDF catalog, and inline evidence helpers."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter

from dpr_database_v2.backend.app.db.common import path_in
from dpr_database_v2.backend.app.db.local_ingestion import ProtectedFile, verified_bytes
from dpr_database_v2.backend.app.db.pdf_io import render_pdf_page_or_crop

_HEX_PREFIX_RE = re.compile(r"(?:uploads[/\\])?[a-f0-9]{16}_", re.IGNORECASE)
_CELL_REF_RE = re.compile(r"^([A-Za-z]{1,3})([1-9]\d*)$")
_EXCEL_ERR_RE = re.compile(r"#(?:REF!|N/A|DIV/0!|VALUE!|NAME\?|NUM!|NULL!|SPILL!|CALC!)")

_STD_PDF_CACHE_LOCK = threading.Lock()
_STD_PDF_CACHE: dict[str, tuple[int, int, str]] = {}  # abs_path -> (mtime_ns, size, sha256)

_OFFICIAL_PORTALS: dict[str, str] = {
    "IRC": "https://irc.gov.in/",
    "MoRTH": "https://morth.nic.in/",
    "NHAI": "https://nhai.gov.in/",
    "Other": "https://irc.gov.in/",
}

_CALC_METHOD_PREFIXES = (
    "nh753b_cost_reconciliation",
    "nh753b_structure_count_reconciliation",
    "nh753b_alignment_length_reconciliation",
    "nh753b_pavement_traffic_reconciliation",
    "nh753b_pptx_length_crosscheck",
    "nh753b_pptx_vs_kmz_length",
    "cost_line_arithmetic",
    "cost_formula_cache",
)


def clean_display_name(raw: Any) -> str:
    """Return human-readable DPR file/locator text without upload hash prefixes or OS paths."""
    txt = "" if raw is None else str(raw)
    txt = _HEX_PREFIX_RE.sub("", txt)
    if "\\" in txt or txt.startswith("/"):
        txt = Path(txt).name
    return txt


def _load_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _standards_sha_map(standards_dir: Path) -> dict[str, Path]:
    if not standards_dir.is_dir():
        return {}
    by_sha: dict[str, Path] = {}
    with _STD_PDF_CACHE_LOCK:
        for pdf_path in sorted(standards_dir.glob("*.pdf")):
            try:
                st = pdf_path.stat()
            except OSError:
                continue
            key = str(pdf_path.resolve())
            cached = _STD_PDF_CACHE.get(key)
            if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
                digest = cached[2]
            else:
                h = hashlib.sha256()
                with pdf_path.open("rb") as fh:
                    for chunk in iter(lambda: fh.read(65536), b""):
                        h.update(chunk)
                digest = h.hexdigest()
                _STD_PDF_CACHE[key] = (st.st_mtime_ns, st.st_size, digest)
            by_sha[digest] = pdf_path
    return by_sha


def list_standard_pdf_catalog(db: Any, standards_dir: Path) -> list[dict[str, Any]]:
    """Return indexed standard documents paired with local PDF availability and official portal links."""
    sha_map = _standards_sha_map(standards_dir)
    rows = db.op.rows(
        "SELECT doc_id, body, standard_title, edition, sha256, page_count, created_at "
        "FROM standard_documents ORDER BY body, standard_title"
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        digest = str(r.get("sha256") or "").lower()
        body = str(r.get("body") or "Other")
        pdf_path = sha_map.get(digest)
        out.append(
            {
                "doc_id": r["doc_id"],
                "body": body,
                "standard_title": r["standard_title"],
                "edition": r["edition"],
                "page_count": r.get("page_count") or 0,
                "pdf_available": pdf_path is not None,
                "pdf_filename": pdf_path.name if pdf_path is not None else None,
                "pdf_url": f"/api/standards/documents/{r['doc_id']}/pdf" if pdf_path is not None else None,
                "official_url": _OFFICIAL_PORTALS.get(body, "https://irc.gov.in/"),
            }
        )
    return out


def resolve_standard_pdf_path(db: Any, doc_id: str, standards_dir: Path) -> tuple[Path, str]:
    """Resolve verified local PDF file for a standard_documents doc_id."""
    row = db.op.one("SELECT * FROM standard_documents WHERE doc_id=?", (doc_id,))
    digest = str(row.get("sha256") or "").lower()
    pdf_path = _standards_sha_map(standards_dir).get(digest)
    if pdf_path is None or not pdf_path.is_file():
        raise FileNotFoundError("Local PDF file not present for this standard document")
    return pdf_path, str(row.get("standard_title") or pdf_path.name)


def render_file_page_png(
    db: Any,
    run_id: str,
    file_id: str,
    page_no: int,
    *,
    scale: float = 1.0,
) -> Path:
    """Render and cache a PNG preview of a verified uploaded PDF page inside run evidence/."""
    if not (0.4 <= float(scale) <= 2.0):
        raise ValueError("scale must be between 0.4 and 2.0")
    f, data = verified_bytes(db, run_id, file_id)
    if Path(f["relative_path"]).suffix.lower() != ".pdf":
        raise ValueError("Page image preview is only supported for PDF files")

    scale_tag = int(round(float(scale) * 100))
    rel = f"evidence/page_thumbs/{file_id}_p{int(page_no)}_s{scale_tag}.png"
    out_path = path_in(db.op.run_root(run_id), rel)
    if out_path.is_file() and out_path.stat().st_size > 0:
        return out_path

    _, png_bytes = render_pdf_page_or_crop(data, int(page_no), scale=float(scale))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_bytes(png_bytes)
    os.replace(tmp, out_path)
    return out_path


def get_sheet_preview(
    db: Any,
    run_id: str,
    file_id: str,
    *,
    sheet_name: str,
    cell_ref: str | None = None,
    radius: int = 3,
) -> dict[str, Any]:
    """Extract a compact row/column window and formula around an Excel cell for officer UI review."""
    f, data = verified_bytes(db, run_id, file_id)
    if Path(f["relative_path"]).suffix.lower() != ".xlsx":
        raise ValueError("Sheet preview is only supported for .xlsx files")

    import io

    wb_vals = load_workbook(io.BytesIO(data), data_only=True, keep_links=False)
    wb_form = load_workbook(io.BytesIO(data), data_only=False, keep_links=False)
    try:
        if sheet_name not in wb_vals.sheetnames:
            raise ValueError("Sheet not found in workbook")
        ws_v = wb_vals[sheet_name]
        ws_f = wb_form[sheet_name]

        target_col = 1
        target_row = 1
        norm_cell = (cell_ref or "").strip().upper()
        m = _CELL_REF_RE.fullmatch(norm_cell)
        if m:
            target_col = column_index_from_string(m.group(1))
            target_row = int(m.group(2))
        else:
            norm_cell = ""

        r_min = max(1, target_row - radius)
        r_max = min(max(1, ws_v.max_row or 1), target_row + radius)
        c_min = max(1, target_col - radius)
        c_max = min(max(1, ws_v.max_column or 1), target_col + radius)

        columns = [get_column_letter(c) for c in range(c_min, c_max + 1)]
        rows: list[dict[str, Any]] = []
        target_formula = None
        if norm_cell:
            raw_f = ws_f[norm_cell].value
            if isinstance(raw_f, str) and raw_f.startswith("="):
                target_formula = raw_f

        for r_idx in range(r_min, r_max + 1):
            cells: list[dict[str, Any]] = []
            for c_idx in range(c_min, c_max + 1):
                coord = f"{get_column_letter(c_idx)}{r_idx}"
                val = ws_v.cell(row=r_idx, column=c_idx).value
                f_val = ws_f.cell(row=r_idx, column=c_idx).value
                cells.append(
                    {
                        "coord": coord,
                        "value": "" if val is None else str(val),
                        "formula": str(f_val) if isinstance(f_val, str) and f_val.startswith("=") else None,
                        "is_target": bool(norm_cell and coord == norm_cell),
                    }
                )
            rows.append({"row_number": r_idx, "cells": cells})

        return {
            "file_id": file_id,
            "file_name": clean_display_name(f.get("original_name") or f.get("relative_path")),
            "sheet_name": sheet_name,
            "target_cell": norm_cell or None,
            "formula": target_formula,
            "columns": columns,
            "rows": rows,
        }
    finally:
        wb_vals.close()
        wb_form.close()


def _snippet_from_text(text: str, terms: list[str], *, limit: int = 550) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    if len(clean) <= limit:
        return clean
    lowered = clean.lower()
    for t in terms:
        tok = t.strip().lower()
        if len(tok) >= 2:
            pos = lowered.find(tok)
            if pos != -1:
                start = max(0, pos - 140)
                end = min(len(clean), start + limit)
                prefix = "... " if start > 0 else ""
                suffix = " ..." if end < len(clean) else ""
                return prefix + clean[start:end].strip() + suffix
    return clean[:limit].strip() + " ..."


def get_finding_evidence_context(db: Any, run_id: str, finding_id: str) -> dict[str, Any]:
    """Return non-OS-path inline evidence (paragraph/table/Excel cells/page image URLs) for a finding."""
    db.get_run(run_id)
    matches = [f for f in db.list_findings(run_id) if f["finding_id"] == finding_id]
    if not matches:
        raise ValueError("Finding not found in run")
    finding = matches[0]
    run_root = db.op.run_root(run_id)
    files_by_id = {f["file_id"]: f for f in db.list_files(run_id)}

    search_terms: list[str] = []
    if finding.get("title"):
        search_terms.extend(re.findall(r"[A-Za-z0-9.+-]{3,}", str(finding["title"]))[:6])

    contexts: list[dict[str, Any]] = []
    for src in finding.get("sources") or []:
        fid = src.get("file_id")
        f_meta = files_by_id.get(fid, {})
        ext = str(f_meta.get("extension") or Path(str(f_meta.get("relative_path") or "")).suffix.lstrip(".")).lower()
        fname = clean_display_name(f_meta.get("original_name") or src.get("source_locator") or fid)
        page_no = src.get("page_number")
        slide_no = src.get("slide_number")
        sheet_name = src.get("sheet_name")
        cell_ref = src.get("cell_ref")
        extracted_val = src.get("extracted_value")
        loc_terms = list(search_terms)
        if extracted_val:
            loc_terms.insert(0, str(extracted_val))

        loc_parts = [fname]
        if page_no is not None:
            loc_parts.append(f"Page {page_no}")
        if slide_no is not None:
            loc_parts.append(f"Slide {slide_no}")
        if sheet_name:
            loc_parts.append(f"Sheet {sheet_name}" + (f"!{cell_ref}" if cell_ref else ""))
        location_label = " • ".join(loc_parts)

        image_url: str | None = None
        if src.get("evidence_relative_path"):
            image_url = f"/api/runs/{run_id}/findings/{finding_id}/crop"
            if src.get("source_label"):
                image_url += f"?source_label={src['source_label']}"
        elif ext == "pdf" and page_no is not None and fid:
            image_url = f"/api/runs/{run_id}/files/{fid}/pages/{int(page_no)}/image?scale=1.0"

        text_excerpt: str | None = None
        if fid and ext in ("pdf", "pptx"):
            art = _load_json_if_exists(run_root / "extracted" / f"{fid}-local-v1.json")
            if art:
                target_loc = f"page {page_no}" if page_no is not None else (f"slide {slide_no}" if slide_no is not None else "")
                for doc in art.get("documents") or []:
                    if target_loc and doc.get("locator") == target_loc:
                        text_excerpt = _snippet_from_text(str(doc.get("text") or ""), loc_terms)
                        break
            if not text_excerpt and page_no is not None and ext == "pdf":
                ocr_art = _load_json_if_exists(run_root / "extracted" / f"{fid}-ocr-page-{int(page_no)}.json")
                if ocr_art:
                    joined = " ".join(str(x.get("text") or "") for x in ocr_art.get("lines") or [])
                    text_excerpt = _snippet_from_text(joined, loc_terms)

        sheet_preview: dict[str, Any] | None = None
        if fid and ext == "xlsx" and sheet_name:
            try:
                sheet_preview = get_sheet_preview(
                    db, run_id, fid, sheet_name=str(sheet_name), cell_ref=cell_ref
                )
            except Exception:
                sheet_preview = None

        contexts.append(
            {
                "source_label": src.get("source_label") or "source",
                "file_id": fid,
                "file_name": fname,
                "extension": ext,
                "page_number": page_no,
                "slide_number": slide_no,
                "sheet_name": sheet_name,
                "cell_ref": cell_ref,
                "location_label": location_label,
                "extracted_value": extracted_val,
                "extraction_status": src.get("extraction_status"),
                "image_url": image_url,
                "pdf_url": f"/api/runs/{run_id}/files/{fid}/pdf" if ext == "pdf" and fid else None,
                "text_excerpt": text_excerpt,
                "sheet_preview": sheet_preview,
            }
        )

    return {
        "run_id": run_id,
        "finding_id": finding_id,
        "title": clean_display_name(finding.get("title")),
        "severity": finding.get("severity"),
        "tier": finding.get("tier"),
        "domain": finding.get("domain"),
        "sources": contexts,
    }


def _extract_excel_token(f: dict[str, Any]) -> str:
    sources = f.get("sources") or []
    candidates = [f.get("title"), f.get("description")]
    for s in sources:
        candidates.append(s.get("extracted_value"))
    for c in candidates:
        if c is None:
            continue
        m = _EXCEL_ERR_RE.search(str(c))
        if m:
            return m.group(0)
    return "error"


def get_run_diagnostics(db: Any, run_id: str) -> dict[str, Any]:
    """Classify OCR fails, Excel fails, calculation issues, AI fails, and unprocessed pages/tables."""
    db.get_run(run_id)
    run_root = db.op.run_root(run_id)
    files = db.list_files(run_id)
    files_by_id = {f["file_id"]: f for f in files}
    findings = db.list_findings(run_id)
    completeness = db.list_completeness(run_id)
    ext_records = db.op.rows("SELECT * FROM extraction_records WHERE run_id=?", (run_id,))
    mp = _load_json_if_exists(run_root / "extracted" / "master-pipeline.json") or {}
    mp_counts = mp.get("counts") or {}

    # 1. OCR fails / deferred / machine-read unverified pages
    ocr_fails: list[dict[str, Any]] = []
    seen_ocr_keys: set[tuple[str, str]] = set()
    for rec in ext_records:
        if rec.get("extractor_name") != "rapidocr-local":
            continue
        fid = rec["file_id"]
        f_meta = files_by_id.get(fid, {})
        fname = clean_display_name(f_meta.get("original_name") or fid)
        loc = str(rec.get("source_locator") or "")
        m_page = re.search(r"(\d+)", loc)
        page_no = int(m_page.group(1)) if m_page else None
        out_rel = rec.get("output_path")
        ocr_art = _load_json_if_exists(run_root / out_rel) if out_rel else None
        lines = (ocr_art or {}).get("lines") or []
        sample_text = " | ".join(str(x.get("text") or "") for x in lines[:5])
        status = str(rec.get("status") or "uncertain")
        tag = "OCR_FAILED" if status == "failed" else "OCR_UNVERIFIED"
        key = (fid, f"p{page_no}")
        if key in seen_ocr_keys:
            continue
        seen_ocr_keys.add(key)
        ocr_fails.append(
            {
                "file_id": fid,
                "file_name": fname,
                "page_number": page_no,
                "location_label": f"{fname}" + (f" • Page {page_no}" if page_no else ""),
                "tag": tag,
                "status": status,
                "line_count": len(lines),
                "sample_text": sample_text,
                "error_message": rec.get("error_message"),
                "image_url": f"/api/runs/{run_id}/files/{fid}/pages/{page_no}/image?scale=0.8" if page_no else None,
                "pdf_url": f"/api/runs/{run_id}/files/{fid}/pdf" if fid else None,
            }
        )

    # 2. Excel fails (grouped by workbook, sheet, error token) + 3. Calculation issues
    excel_buckets: dict[tuple[str, str, str], dict[str, Any]] = {}
    calculation_issues: list[dict[str, Any]] = []
    for f in findings:
        method = str(f.get("rule_or_method") or "")
        title = str(f.get("title") or "")
        if "cost_cached_error_v1" in method or title.startswith("Cached spreadsheet error"):
            src0 = (f.get("sources") or [{}])[0]
            fid = src0.get("file_id") or ""
            f_meta = files_by_id.get(fid, {})
            fname = clean_display_name(f_meta.get("original_name") or src0.get("source_locator") or "Workbook")
            sheet = str(src0.get("sheet_name") or "").strip() or "Workbook Sheet"
            cell = str(src0.get("cell_ref") or "").strip()
            token = _extract_excel_token(f)
            b_key = (fid, sheet, token)
            b = excel_buckets.get(b_key)
            if b is None:
                b = {
                    "file_id": fid,
                    "file_name": fname,
                    "sheet_name": sheet,
                    "error_token": token,
                    "location_label": f"{fname} • Sheet {sheet}",
                    "count": 0,
                    "sample_cells": [],
                    "finding_ids": [],
                    "preview_url": (
                        f"/api/runs/{run_id}/files/{fid}/sheet-preview?sheet={quote(sheet, safe='')}&cell={quote(cell, safe='')}"
                        if fid and sheet
                        else None
                    ),
                }
                excel_buckets[b_key] = b
            b["count"] += 1
            if cell and cell not in b["sample_cells"] and len(b["sample_cells"]) < 12:
                b["sample_cells"].append(cell)
            if len(b["finding_ids"]) < 2000:
                b["finding_ids"].append(f["finding_id"])
        elif method.startswith(_CALC_METHOD_PREFIXES) or "rule_numeric" in method:
            locs = []
            img_url = None
            for src in f.get("sources") or []:
                s_fid = src.get("file_id")
                f_meta = files_by_id.get(s_fid, {})
                s_name = clean_display_name(f_meta.get("original_name") or src.get("source_locator") or s_fid)
                if src.get("page_number") is not None:
                    locs.append(f"{s_name} • Page {src['page_number']}")
                    if img_url is None and s_fid:
                        img_url = f"/api/runs/{run_id}/files/{s_fid}/pages/{int(src['page_number'])}/image?scale=0.8"
                elif src.get("sheet_name"):
                    locs.append(f"{s_name} • Sheet {src['sheet_name']}" + (f"!{src['cell_ref']}" if src.get("cell_ref") else ""))
                elif src.get("slide_number") is not None:
                    locs.append(f"{s_name} • Slide {src['slide_number']}")
                else:
                    locs.append(clean_display_name(src.get("source_locator") or s_name))
            calculation_issues.append(
                {
                    "finding_id": f["finding_id"],
                    "severity": f.get("severity"),
                    "tier": f.get("tier"),
                    "domain": f.get("domain"),
                    "title": clean_display_name(title),
                    "review_status": f.get("review_status"),
                    "method": method,
                    "locations": locs,
                    "image_url": img_url,
                }
            )

    excel_fails = sorted(excel_buckets.values(), key=lambda x: (-x["count"], x["file_name"], x["sheet_name"]))

    # 4. AI fails & deferred VLM/semantic items + 5. Unprocessed items WITH page images
    ai_fails: list[dict[str, Any]] = []
    unprocessed: list[dict[str, Any]] = []
    seen_unproc_pages: set[tuple[str, int]] = set()

    for cad_item in mp.get("cad_vlm") or []:
        fid = cad_item.get("file_id") or ""
        f_meta = files_by_id.get(fid, {})
        fname = clean_display_name(f_meta.get("original_name") or cad_item.get("file_name") or fid)
        for fp in cad_item.get("flagged_pages") or []:
            pno = int(fp.get("page") or 0)
            vstat = str(fp.get("vlm_status") or "deferred")
            if vstat != "ok":
                fid_ref = fp.get("finding_id")
                crop_url = f"/api/runs/{run_id}/findings/{fid_ref}/crop" if fid_ref else (
                    f"/api/runs/{run_id}/files/{fid}/pages/{pno}/image?scale=0.8" if pno > 0 else None
                )
                ai_fails.append(
                    {
                        "tag": "AI_UNAVAILABLE" if vstat == "unavailable" else "AI_DEFERRED",
                        "file_id": fid,
                        "file_name": fname,
                        "page_number": pno,
                        "location_label": f"{fname} • Page {pno}",
                        "reasons": fp.get("reasons") or ["visual_drawing"],
                        "finding_id": fid_ref,
                        "image_url": crop_url,
                        "pdf_url": f"/api/runs/{run_id}/files/{fid}/pdf" if fid else None,
                    }
                )
                if pno > 0 and (fid, pno) not in seen_unproc_pages:
                    seen_unproc_pages.add((fid, pno))
                    unprocessed.append(
                        {
                            "tag": "UNPROCESSED",
                            "kind": "ai_visual_deferred",
                            "file_id": fid,
                            "file_name": fname,
                            "page_number": pno,
                            "location_label": f"{fname} • Page {pno}",
                            "reason": "AI visual verification unavailable/deferred",
                            "image_url": crop_url,
                            "pdf_url": f"/api/runs/{run_id}/files/{fid}/pdf" if fid else None,
                        }
                    )

    if int(mp_counts.get("semantic_passages_deferred") or 0) > 0:
        ai_fails.append(
            {
                "tag": "SEMANTIC_DEFERRED",
                "file_id": None,
                "file_name": "Narrative Passages Budget",
                "page_number": None,
                "location_label": "Semantic Indexing Stage",
                "reasons": [
                    f"{mp_counts.get('semantic_passages_deferred')} of {mp_counts.get('semantic_passages_discovered')} passages deferred"
                ],
                "finding_id": None,
                "image_url": None,
            }
        )

    # Deferred CAD sheets + blank appendices + failed/protected files
    deferred_cad_files: list[dict[str, Any]] = []
    for f in files:
        fid = f["file_id"]
        fname = clean_display_name(f.get("original_name") or f.get("relative_path") or fid)
        f_status = str(f.get("ingestion_status") or "").lower()
        if f_status in ("failed", "protected", "error"):
            unprocessed.append(
                {
                    "tag": "UNPROCESSED",
                    "kind": "failed_or_protected_file",
                    "file_id": fid,
                    "file_name": fname,
                    "page_number": None,
                    "location_label": fname,
                    "reason": f.get("error_message") or f"File status: {f_status}",
                    "image_url": None,
                }
            )
            continue

        if str(f.get("extension") or "").lower() == "pdf":
            art = _load_json_if_exists(run_root / "extracted" / f"{fid}-local-v1.json")
            if art:
                def_pages: list[int] = []
                for doc in art.get("documents") or []:
                    if doc.get("status") == "cad_sheet_deferred":
                        m = re.fullmatch(r"page (\d+)", str(doc.get("locator") or ""))
                        if m:
                            def_pages.append(int(m.group(1)))
                if def_pages:
                    sample_thumbs = [
                        {
                            "page_number": pno,
                            "location_label": f"{fname} • Page {pno}",
                            "image_url": f"/api/runs/{run_id}/files/{fid}/pages/{pno}/image?scale=0.6",
                        }
                        for pno in def_pages[:12]
                    ]
                    deferred_cad_files.append(
                        {
                            "tag": "UNPROCESSED",
                            "kind": "cad_pages_deferred",
                            "file_id": fid,
                            "file_name": fname,
                            "deferred_count": len(def_pages),
                            "deferred_pages": def_pages,
                            "pdf_url": f"/api/runs/{run_id}/files/{fid}/pdf",
                            "sample_thumbnails": sample_thumbs,
                        }
                    )

    for c in completeness:
        c_stat = str(c.get("effective_status") or c.get("status") or "").lower()
        if c_stat in ("blank", "missing"):
            fid = c.get("source_file_id")
            f_meta = files_by_id.get(fid, {}) if fid else {}
            fname = clean_display_name(f_meta.get("original_name") or c.get("source_locator") or c.get("required_document"))
            m_page = re.search(r"page\s+(\d+)", str(c.get("source_locator") or ""), re.IGNORECASE)
            page_no = int(m_page.group(1)) if m_page else None
            unprocessed.append(
                {
                    "tag": "UNPROCESSED",
                    "kind": "blank_or_missing_section",
                    "file_id": fid,
                    "file_name": fname,
                    "page_number": page_no,
                    "location_label": f"{fname}" + (f" • Page {page_no}" if page_no else f" • {c.get('required_document')}"),
                    "reason": c.get("notes") or f"Section status: {c_stat}",
                    "image_url": (
                        f"/api/runs/{run_id}/files/{fid}/pages/{page_no}/image?scale=0.8"
                        if fid and page_no and str(f_meta.get("extension") or "").lower() == "pdf"
                        else None
                    ),
                    "pdf_url": (
                        f"/api/runs/{run_id}/files/{fid}/pdf"
                        if fid and str(f_meta.get("extension") or "").lower() == "pdf"
                        else None
                    ),
                }
            )

    return {
        "run_id": run_id,
        "summary": {
            "ocr_fails_count": len(ocr_fails) + int(mp_counts.get("ocr_pages_deferred") or 0),
            "excel_fail_groups": len(excel_fails),
            "excel_fail_cells": sum(x["count"] for x in excel_fails),
            "calculation_issues_count": len(calculation_issues),
            "ai_fails_count": len(ai_fails),
            "unprocessed_items_count": len(unprocessed) + sum(x["deferred_count"] for x in deferred_cad_files),
            "cad_deferred_pages": int(mp_counts.get("cad_deferred_pages") or 0),
            "ocr_pages_deferred": int(mp_counts.get("ocr_pages_deferred") or 0),
            "vlm_pages_deferred": int(mp_counts.get("vlm_pages_deferred") or 0),
        },
        "ocr_fails": ocr_fails,
        "excel_fails": excel_fails,
        "calculation_issues": calculation_issues,
        "ai_fails": ai_fails,
        "unprocessed": unprocessed,
        "deferred_cad_files": deferred_cad_files,
    }


def list_runs_overview(db: Any, principal: Any) -> list[dict[str, Any]]:
    """Return enriched DPR run cards for the Previous DPR Reviews view in a single query sweep."""
    runs = [r for r in db.list_runs() if principal.allows_run(r["run_id"])]
    runs.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    out: list[dict[str, Any]] = []
    for r in runs:
        rid = r["run_id"]
        file_count = db.op.one("SELECT COUNT(*) AS n FROM files WHERE run_id=?", (rid,))["n"]
        sev_rows = db.op.rows(
            "SELECT severity, COUNT(*) AS n FROM findings WHERE run_id=? GROUP BY severity",
            (rid,),
        )
        rev_rows = db.op.rows(
            "SELECT review_status, COUNT(*) AS n FROM findings WHERE run_id=? GROUP BY review_status",
            (rid,),
        )
        sev_map = {str(x["severity"]).lower(): int(x["n"]) for x in sev_rows}
        rev_counts = {str(x["review_status"]).lower(): int(x["n"]) for x in rev_rows}
        mp = _load_json_if_exists(db.op.run_root(rid) / "extracted" / "master-pipeline.json") or {}
        mp_c = mp.get("counts") or {}
        out.append(
            {
                **r,
                "file_count": int(file_count),
                "findings_total": sum(sev_map.values()),
                "severity_counts": {
                    "critical": sev_map.get("critical", 0),
                    "major": sev_map.get("major", 0),
                    "minor": sev_map.get("minor", 0),
                    "advisory": sev_map.get("advisory", 0),
                },
                "review_counts": {
                    "pending": rev_counts.get("pending", 0) + rev_counts.get("needs_info", 0),
                    "confirmed": rev_counts.get("confirmed", 0) + rev_counts.get("edited", 0),
                    "declined": rev_counts.get("dismissed", 0),
                },
                "cad_deferred_pages": int(mp_c.get("cad_deferred_pages") or 0),
                "vlm_pages_deferred": int(mp_c.get("vlm_pages_deferred") or 0),
            }
        )
    return out


def bulk_decide_findings(
    db: Any,
    run_id: str,
    finding_ids: list[str],
    *,
    decision: str,
    reviewer: str,
    comment: str | None = None,
) -> dict[str, Any]:
    """Record an officer decision across many findings (e.g. all #REF! cells in an Excel sheet)."""
    db.get_run(run_id)
    unique_ids = list(dict.fromkeys(str(fid).strip() for fid in finding_ids if str(fid).strip()))
    if not unique_ids:
        raise ValueError("At least one finding_id is required")
    existing_ids = {f["finding_id"] for f in db.list_findings(run_id)}
    missing = [fid for fid in unique_ids if fid not in existing_ids]
    if missing:
        raise ValueError(f"Finding not found in run: {missing[0]}")

    updated: list[str] = []
    skipped: list[str] = []
    for fid in unique_ids:
        try:
            db.save_officer_decision(
                run_id,
                fid,
                {
                    "decision": decision,
                    "decided_by": reviewer,
                    "comment": comment or None,
                },
            )
            updated.append(fid)
        except ValueError:
            skipped.append(fid)
    return {
        "run_id": run_id,
        "decision": decision,
        "updated_count": len(updated),
        "skipped_count": len(skipped),
        "finding_ids": updated,
    }


def _finding_signature(f: dict[str, Any]) -> tuple[str, str, str]:
    domain = str(f.get("domain") or "").lower()
    method = str(f.get("rule_or_method") or "").lower()
    if method.startswith("comparison:"):
        method = method.split(" ", 1)[-1]
    title = clean_display_name(f.get("title") or "").strip().lower()
    return (domain, method, title)


def get_revision_diff(db: Any, run_id: str) -> dict[str, Any]:
    """Compare current DPR run findings against its parent_run_id (or prior revision with same project)."""
    run = db.get_run(run_id)
    prior_id = run.get("parent_run_id")
    if not prior_id:
        links = db.op.rows(
            "SELECT prior_run_id FROM revision_links WHERE run_id=? ORDER BY created_at DESC LIMIT 1",
            (run_id,),
        )
        if links:
            prior_id = links[0]["prior_run_id"]
    if not prior_id:
        earlier = db.op.rows(
            "SELECT run_id FROM runs WHERE project_name=? AND created_at < ? AND run_id != ? "
            "ORDER BY created_at DESC LIMIT 1",
            (run.get("project_name"), run.get("created_at"), run_id),
        )
        if earlier:
            prior_id = earlier[0]["run_id"]

    if not prior_id:
        return {
            "run_id": run_id,
            "has_prior_run": False,
            "prior_run": None,
            "summary": {"resolved_count": 0, "still_open_count": 0, "new_count": 0},
            "resolved_from_prior": [],
            "still_open_ids": [],
            "new_in_current_ids": [],
        }

    prior_run = db.get_run(prior_id)
    curr_findings = db.list_findings(run_id)
    prior_findings = db.list_findings(prior_id)

    curr_sigs = {_finding_signature(f) for f in curr_findings}
    prior_sigs = {_finding_signature(f) for f in prior_findings}

    resolved_from_prior: list[dict[str, Any]] = []
    for pf in prior_findings:
        if _finding_signature(pf) not in curr_sigs:
            resolved_from_prior.append(
                {
                    "prior_finding_id": pf["finding_id"],
                    "severity": pf.get("severity"),
                    "domain": pf.get("domain"),
                    "title": clean_display_name(pf.get("title")),
                }
            )

    still_open_ids: list[str] = []
    new_in_current_ids: list[str] = []
    for cf in curr_findings:
        if _finding_signature(cf) in prior_sigs:
            still_open_ids.append(cf["finding_id"])
        else:
            new_in_current_ids.append(cf["finding_id"])

    return {
        "run_id": run_id,
        "has_prior_run": True,
        "prior_run": {
            "run_id": prior_run["run_id"],
            "project_name": prior_run.get("project_name"),
            "revision_label": prior_run.get("revision_label") or "R1",
            "created_at": prior_run.get("created_at"),
            "findings_total": len(prior_findings),
        },
        "summary": {
            "resolved_count": len(resolved_from_prior),
            "still_open_count": len(still_open_ids),
            "new_count": len(new_in_current_ids),
        },
        "resolved_from_prior": resolved_from_prior[:200],
        "still_open_ids": still_open_ids,
        "new_in_current_ids": new_in_current_ids,
    }


def get_ollama_readiness(
    *,
    chat_model: str = "qwen2.5:7b",
    vlm_model: str = "qwen2.5vl:3b",
    endpoint: str = "http://127.0.0.1:11434",
) -> dict[str, Any]:
    """Check loopback Ollama service and verify chat LLM + VLM models are installed/loaded."""
    import httpx

    out: dict[str, Any] = {
        "reachable": False,
        "endpoint": endpoint,
        "installed_models": [],
        "loaded_in_vram": [],
        "chat_model": chat_model,
        "chat_model_ready": False,
        "vlm_model": vlm_model,
        "vlm_model_ready": False,
        "max_loaded_models_env": os.environ.get("OLLAMA_MAX_LOADED_MODELS"),
        "reason": None,
    }
    try:
        with httpx.Client(timeout=2.0) as client:
            tags_resp = client.get(f"{endpoint.rstrip('/')}/api/tags")
            if tags_resp.status_code != 200:
                out["reason"] = f"HTTP {tags_resp.status_code}"
                return out
            installed = [
                str(m.get("name") or "")
                for m in (tags_resp.json().get("models") or [])
                if m.get("name")
            ]
            out["reachable"] = True
            out["installed_models"] = installed
            out["chat_model_ready"] = any(m == chat_model or m.startswith(chat_model + ":") or chat_model.startswith(m) for m in installed)
            out["vlm_model_ready"] = any(m == vlm_model or m.startswith(vlm_model + ":") or vlm_model.startswith(m) for m in installed)
            try:
                ps_resp = client.get(f"{endpoint.rstrip('/')}/api/ps")
                if ps_resp.status_code == 200:
                    out["loaded_in_vram"] = [
                        str(m.get("name") or "")
                        for m in (ps_resp.json().get("models") or [])
                        if m.get("name")
                    ]
            except Exception:
                pass
            return out
    except Exception as exc:
        out["reason"] = type(exc).__name__
        return out
