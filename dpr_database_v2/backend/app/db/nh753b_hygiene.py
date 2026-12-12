"""Deterministic, offline Tier-1 NH-753B domain hygiene & completeness scanners.

Zero LLM calls, zero network access, strict Finding/Source schema alignment.
"""
from __future__ import annotations

import io
import math
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from defusedxml.ElementTree import fromstring as xml_fromstring
from geographiclib.geodesic import Geodesic
import openpyxl
from pptx import Presentation
from pypdf import PdfReader
from shapely.geometry import LineString, MultiLineString
from shapely.ops import linemerge

from .common import safe_relative
from .models import Finding, Severity, Source

VALID_SEVERITIES: tuple[Severity, ...] = ("critical", "major", "minor", "advisory")
VALID_CHAINAGE_BASES: tuple[str, ...] = (
    "Existing",
    "Design",
    "Reverse",
    "Unknown",
    "Not applicable",
)

EXCEL_ERROR_LITERALS: frozenset[str] = frozenset(
    {
        "#REF!",
        "#N/A",
        "#DIV/0!",
        "#VALUE!",
        "#NAME?",
        "#NUM!",
        "#NULL!",
        "#SPILL!",
        "#CALC!",
    }
)

STALE_TEMPLATE_TERMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Pipli", re.compile(r"\bPipli\b", re.IGNORECASE)),
    ("Bhavnagar", re.compile(r"\bBhavnagar\b", re.IGNORECASE)),
    ("NH-20", re.compile(r"\bNH[-\s]?20\b", re.IGNORECASE)),
    ("Bijni", re.compile(r"\bBijni\b", re.IGNORECASE)),
    ("Mandi", re.compile(r"\bMandi\b", re.IGNORECASE)),
    ("NH-27", re.compile(r"\bNH[-\s]?27\b", re.IGNORECASE)),
    ("Sesa Bridge", re.compile(r"\bSesa\s+Bridge\b", re.IGNORECASE)),
)

LENGTH_KM_RE = re.compile(
    r"(?<![\d.+\-])(\d{1,4}(?:\.\d{1,4})?)\s*(?:km|kms)\b",
    re.IGNORECASE,
)
CHAINAGE_PREFIX_RE = re.compile(r"(?:ch\.?|chainage|station|at)\s*$", re.IGNORECASE)
CHAINAGE_CODE_RE = re.compile(r"\b(\d{1,4}\+\d{3}(?:\.\d+)?)\b")

APPENDIX_HEADING_RE = re.compile(
    r"(?im)^\s*((?:APPENDIX|ANNEXURE)\s*[-\s]?\s*(?:[A-Z]{1,3}(?:\s*[-\.]\s*[IVXLC0-9]+)+|[IVXLC]+|\d+(?:\.\d+)?))\b(.*)$"
)
TOC_LINE_RE = re.compile(
    r"(?i)(?:appendix|annexure)\s*[-\s]?[A-Z0-9IVXLC.\-]+.*(?:\.{2,}|\s)\d{1,4}\s*$"
)
PLACEHOLDER_TEXT_RE = re.compile(
    r"^(?:nil|n/?a|tbd|none|blank|to\s+be\s+(?:furnished|submitted|provided)|not\s+applicable|[-_.|\s]+)$",
    re.IGNORECASE,
)
RECAP_LABEL_KEYWORDS: tuple[str, ...] = (
    "grand total",
    "total",
    "civil cost",
    "tpc",
    "bpc",
    "estimated project cost",
    "project cost",
    "epc cost",
    "ham cost",
    "summary",
)

REQUIRED_DPR_CATEGORIES: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "main_dpr_report",
        "Main DPR Report",
        ("main report", "dpr", "detailed project report", "project report", "vol-i", "vol 1", "volume i"),
        (".pdf",),
    ),
    (
        "cost_estimate_boq",
        "Cost Estimate / BOQ / RECAP",
        ("boq", "cost", "estimate", "recap", "bill of quantities", "abstract"),
        (".xlsx", ".xls", ".pdf"),
    ),
    (
        "schedules_appendices",
        "Schedules & Appendices",
        ("schedule", "appendix", "annexure", "tcs"),
        (".pdf", ".xlsx"),
    ),
    (
        "alignment_gis",
        "Alignment KMZ/KML / Plan & Profile",
        ("alignment", "kmz", "kml", "plan & profile", "plan and profile", "corridor"),
        (".kmz", ".kml", ".pdf"),
    ),
    (
        "geometric_curve_report",
        "Curve & Geometric Design Report",
        ("curve", "hcr", "vcr", "geometric", "highway design"),
        (".xlsx", ".pdf"),
    ),
    (
        "executive_presentation",
        "Executive Presentation",
        ("presentation", "executive", "brief", "ppt"),
        (".pptx", ".ppt"),
    ),
)

MAX_KMZ_ENTRIES = 1000
MAX_KMZ_EXPANDED_BYTES = 256 * 1024 * 1024


def _snippet(text: str, start: int, end: int, radius: int = 40) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return " ".join(text[lo:hi].split())


def _find_stale_terms(text: str) -> list[dict[str, str]]:
    """Return unique canonical stale template matches found in text."""
    if not text:
        return []
    matches: list[dict[str, str]] = []
    for canonical, pattern in STALE_TEMPLATE_TERMS:
        m = pattern.search(text)
        if m:
            matches.append(
                {
                    "term": canonical,
                    "matched_text": m.group(0),
                    "snippet": _snippet(text, m.start(), m.end()),
                }
            )
    return matches


def _build_source(
    *,
    file_id: str,
    source_label: str,
    source_locator: str,
    source_role: str | None = None,
    sort_order: int = 0,
    page_number: int | None = None,
    sheet_name: str | None = None,
    cell_ref: str | None = None,
    slide_number: int | None = None,
    feature_id: str | None = None,
    extracted_value: str | None = None,
    extraction_status: str = "verified",
) -> dict[str, Any]:
    src = Source.model_validate(
        {
            "file_id": file_id,
            "source_label": source_label,
            "source_role": source_role,
            "sort_order": sort_order,
            "page_number": page_number,
            "sheet_name": sheet_name,
            "cell_ref": cell_ref,
            "slide_number": slide_number,
            "source_locator": source_locator,
            "feature_id": feature_id,
            "extracted_value": extracted_value,
            "extraction_status": extraction_status,
        }
    )
    return src.model_dump()


def _build_finding_record(
    *,
    run_id: str,
    domain: str,
    severity: Severity,
    title: str,
    description: str,
    rule_or_method: str,
    sources: list[dict[str, Any]],
    status: str = "potential_discrepancy",
    suggested_action: str | None = None,
    applicability_assumptions: str | None = None,
    confidence: float | None = 1.0,
    extraction_status: str = "verified",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if severity not in VALID_SEVERITIES:
        raise ValueError(f"Unsupported severity: {severity}")
    validated_sources = [Source.model_validate(s).model_dump() for s in sources]
    finding = Finding.model_validate(
        {
            "run_id": run_id,
            "domain": domain,
            "severity": severity,
            "tier": "tier_1",
            "status": status,
            "title": title,
            "description": description,
            "code_clause_ref": None,
            "requirement_id": None,
            "confidence": confidence,
            "rule_or_method": rule_or_method,
            "suggested_action": suggested_action,
            "applicability_assumptions": applicability_assumptions,
            "extraction_status": extraction_status,
        }
    ).model_dump()
    record: dict[str, Any] = {
        "finding": finding,
        "sources": validated_sources,
        "severity": finding["severity"],
        "domain": finding["domain"],
        "source_locator": validated_sources[0]["source_locator"] if validated_sources else None,
    }
    if extra:
        record.update(extra)
    return record


def scan_pdf_metadata_leaks(
    pdf_bytes: bytes,
    file_name: str,
    *,
    run_id: str = "offline",
    file_id: str | None = None,
) -> dict[str, Any]:
    """Scan PDF /Title, /Subject metadata and page 1 text for stale project template leaks."""
    fid = file_id or file_name
    reader = PdfReader(io.BytesIO(pdf_bytes))
    if reader.is_encrypted:
        loc = f"{file_name}: document"
        src = _build_source(
            file_id=fid,
            source_label="source_a",
            source_locator=loc,
            extraction_status="uncertain",
        )
        finding = _build_finding_record(
            run_id=run_id,
            domain="hygiene",
            severity="advisory",
            status="extraction_uncertain",
            title=f"Encrypted PDF skipped for metadata leak scan: {file_name}",
            description="PDF is password-protected; /Title, /Subject, and page 1 could not be inspected.",
            rule_or_method="nh753b_pdf_metadata_leak_v1",
            sources=[src],
            confidence=None,
            extraction_status="uncertain",
            suggested_action="Provide unencrypted PDF to verify metadata and cover-page hygiene.",
        )
        return {
            "file_name": file_name,
            "encrypted": True,
            "page_count": 0,
            "metadata": {"title": None, "subject": None},
            "leaks": [],
            "findings": [finding],
        }

    meta = reader.metadata or {}
    title_raw = meta.get("/Title")
    subject_raw = meta.get("/Subject")
    title = str(title_raw) if title_raw is not None else ""
    subject = str(subject_raw) if subject_raw is not None else ""
    page1_text = (reader.pages[0].extract_text() or "") if len(reader.pages) > 0 else ""

    targets: tuple[tuple[str, str, int | None], ...] = (
        ("metadata /Title", title, None),
        ("metadata /Subject", subject, None),
        ("page 1", page1_text, 1),
    )

    leaks: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for location, content, page_no in targets:
        for hit in _find_stale_terms(content):
            locator = f"{file_name}: {location}"
            leak_entry = {
                "term": hit["term"],
                "matched_text": hit["matched_text"],
                "location": location,
                "page_number": page_no,
                "source_locator": locator,
                "snippet": hit["snippet"],
            }
            leaks.append(leak_entry)
            src = _build_source(
                file_id=fid,
                source_label="source_a",
                source_role="source_a",
                source_locator=locator,
                page_number=page_no,
                extracted_value=hit["matched_text"],
                extraction_status="verified",
            )
            findings.append(
                _build_finding_record(
                    run_id=run_id,
                    domain="hygiene",
                    severity="minor",
                    status="potential_discrepancy",
                    title=f"Stale template leak '{hit['term']}' in {location}",
                    description=(
                        f"Found stale project/template reference '{hit['matched_text']}' "
                        f"at {locator} (snippet: {hit['snippet']})."
                    ),
                    rule_or_method="nh753b_pdf_metadata_leak_v1",
                    sources=[src],
                    suggested_action="Remove legacy template metadata/text and update to NH-753B project details.",
                    extra={"term": hit["term"], "location": location},
                )
            )

    return {
        "file_name": file_name,
        "encrypted": False,
        "page_count": len(reader.pages),
        "metadata": {"title": title or None, "subject": subject or None},
        "leaks": leaks,
        "findings": findings,
    }


def _iter_pptx_shape_texts(
    shapes: Any,
    file_name: str,
    slide_idx: int,
    prefix: str = "",
) -> list[tuple[str, str]]:
    """Recursively collect (source_locator, text) from PPTX shapes, group shapes, and tables."""
    collected: list[tuple[str, str]] = []
    for shape_idx, shape in enumerate(shapes, 1):
        label = getattr(shape, "name", "") or f"shape_{shape_idx}"
        qualified = f"{prefix}/{label}" if prefix else label
        if hasattr(shape, "shapes"):
            collected.extend(_iter_pptx_shape_texts(shape.shapes, file_name, slide_idx, qualified))
            continue
        if getattr(shape, "has_text_frame", False):
            txt = shape.text_frame.text or ""
            if txt.strip():
                collected.append((f"{file_name}: slide {slide_idx}, shape '{qualified}'", txt))
        if getattr(shape, "has_table", False):
            table = shape.table
            for r_idx, row in enumerate(table.rows, 1):
                for c_idx, cell in enumerate(row.cells, 1):
                    cell_txt = cell.text or ""
                    if cell_txt.strip():
                        collected.append(
                            (
                                f"{file_name}: slide {slide_idx}, table '{qualified}' R{r_idx}C{c_idx}",
                                cell_txt,
                            )
                        )
    return collected


def scan_pptx_deck(
    pptx_bytes: bytes,
    file_name: str,
    *,
    run_id: str = "offline",
    file_id: str | None = None,
    length_tolerance_km: float = 0.001,
) -> dict[str, Any]:
    """Scan PPTX shapes, tables, and notes for stale text and cross-check reported km lengths."""
    fid = file_id or file_name
    prs = Presentation(io.BytesIO(pptx_bytes))

    leaks: list[dict[str, Any]] = []
    reported_lengths: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    for slide_idx, slide in enumerate(prs.slides, 1):
        blocks = _iter_pptx_shape_texts(slide.shapes, file_name, slide_idx)
        if getattr(slide, "has_notes_slide", False):
            notes_tf = getattr(slide.notes_slide, "notes_text_frame", None)
            if notes_tf and (notes_tf.text or "").strip():
                blocks.append((f"{file_name}: slide {slide_idx}, notes", notes_tf.text))

        for locator, text in blocks:
            for hit in _find_stale_terms(text):
                leaks.append(
                    {
                        "term": hit["term"],
                        "matched_text": hit["matched_text"],
                        "slide_number": slide_idx,
                        "source_locator": locator,
                        "snippet": hit["snippet"],
                    }
                )
                src = _build_source(
                    file_id=fid,
                    source_label="source_a",
                    source_role="source_a",
                    source_locator=locator,
                    slide_number=slide_idx,
                    extracted_value=hit["matched_text"],
                )
                findings.append(
                    _build_finding_record(
                        run_id=run_id,
                        domain="hygiene",
                        severity="minor",
                        status="potential_discrepancy",
                        title=f"Stale project text '{hit['term']}' on slide {slide_idx}",
                        description=(
                            f"Slide {slide_idx} contains stale project text '{hit['matched_text']}' "
                            f"at {locator} (snippet: {hit['snippet']})."
                        ),
                        rule_or_method="nh753b_pptx_stale_text_v1",
                        sources=[src],
                        suggested_action="Replace stale project references with verified NH-753B wording.",
                        extra={"term": hit["term"], "slide_number": slide_idx},
                    )
                )

            for m in LENGTH_KM_RE.finditer(text):
                prefix_ctx = text[max(0, m.start() - 25) : m.start()]
                if CHAINAGE_PREFIX_RE.search(prefix_ctx):
                    continue
                val_km = float(m.group(1))
                reported_lengths.append(
                    {
                        "value_km": val_km,
                        "raw": m.group(0),
                        "slide_number": slide_idx,
                        "source_locator": locator,
                        "context": _snippet(text, m.start(), m.end()),
                    }
                )

    distinct_values = sorted({round(item["value_km"], 4) for item in reported_lengths})
    if len(distinct_values) >= 2 and (distinct_values[-1] - distinct_values[0]) > length_tolerance_km:
        min_item = min(reported_lengths, key=lambda x: x["value_km"])
        max_item = max(reported_lengths, key=lambda x: x["value_km"])
        delta_km = round(max_item["value_km"] - min_item["value_km"], 4)
        distinct_locators = len(
            {(min_item["slide_number"], min_item["source_locator"]), (max_item["slide_number"], max_item["source_locator"])}
        )
        src_a = _build_source(
            file_id=fid,
            source_label="source_a",
            source_role="source_a",
            sort_order=0,
            slide_number=min_item["slide_number"],
            source_locator=min_item["source_locator"],
            extracted_value=min_item["raw"],
        )
        src_b = _build_source(
            file_id=fid,
            source_label="source_b",
            source_role="source_b",
            sort_order=1,
            slide_number=max_item["slide_number"],
            source_locator=max_item["source_locator"],
            extracted_value=max_item["raw"],
        )
        status = "confirmed_document_difference" if distinct_locators >= 2 else "potential_discrepancy"
        sources = [src_a, src_b] if distinct_locators >= 2 else [src_a]
        findings.append(
            _build_finding_record(
                run_id=run_id,
                domain="geometry",
                severity="major",
                status=status,
                title=f"Inconsistent project length reported in presentation ({min_item['raw']} vs {max_item['raw']})",
                description=(
                    f"Presentation reports conflicting project lengths: {min_item['raw']} "
                    f"({min_item['source_locator']}) vs {max_item['raw']} ({max_item['source_locator']}); "
                    f"delta = {delta_km:.3f} km ({delta_km * 1000:.1f} m)."
                ),
                rule_or_method="nh753b_pptx_length_crosscheck_v1",
                sources=sources,
                suggested_action="Reconcile reported alignment length across all slides against verified KMZ/design chainage.",
                extra={"distinct_lengths_km": distinct_values, "delta_km": delta_km},
            )
        )

    cost_figures = extract_pptx_cost_figures(pptx_bytes, file_name, file_id=fid)

    return {
        "file_name": file_name,
        "slide_count": len(prs.slides),
        "leaks": leaks,
        "reported_lengths_km": reported_lengths,
        "distinct_lengths_km": distinct_values,
        "cost_figures": cost_figures,
        "findings": findings,
    }


def _try_libreoffice_recalc(xlsx_bytes: bytes, file_name: str) -> tuple[bytes, str]:
    """Optionally invoke `soffice --headless --convert-to xlsx` if LibreOffice exists."""
    soffice_bin = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice_bin:
        return xlsx_bytes, "skipped_no_libreoffice"

    safe_name = Path(file_name).name or "workbook.xlsx"
    if not safe_name.lower().endswith(".xlsx"):
        safe_name = f"{safe_name}.xlsx"

    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            src_path = tmp_path / safe_name
            out_dir = tmp_path / "recalc"
            out_dir.mkdir(parents=True, exist_ok=True)
            src_path.write_bytes(xlsx_bytes)
            proc = subprocess.run(
                [
                    soffice_bin,
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "xlsx",
                    "--outdir",
                    str(out_dir),
                    str(src_path),
                ],
                capture_output=True,
                check=False,
                timeout=60,
            )
            converted = out_dir / safe_name
            if proc.returncode == 0 and converted.is_file():
                return converted.read_bytes(), "recalculated"
            return xlsx_bytes, "recalc_failed"
    except (OSError, subprocess.SubprocessError):
        return xlsx_bytes, "recalc_failed"


def _normalize_chainage_basis(text: str | None) -> str:
    if not text:
        return "Unknown"
    low = " ".join(text.lower().split())
    if any(tok in low for tok in ("not applicable", "n/a")):
        return "Not applicable"
    has_existing = bool(re.search(r"\bexisting\b", low))
    has_design = bool(re.search(r"\bdesign\b", low))
    has_reverse = bool(re.search(r"\breverse\b", low))
    # Ambiguous if multiple mutually exclusive bases appear in the same context.
    if sum((has_existing, has_design, has_reverse)) > 1:
        return "Unknown"
    if has_existing:
        return "Existing"
    if has_design:
        return "Design"
    if has_reverse:
        return "Reverse"
    return "Unknown"


def _extract_recap_summaries(sheet_name: str, rows_by_idx: dict[int, list[tuple[int, str, Any]]]) -> list[dict[str, Any]]:
    """Extract summary total rows from RECAP (HAM) / RECAP (EPC) sheets."""
    mode = "HAM" if "ham" in sheet_name.lower() else "EPC" if "epc" in sheet_name.lower() else "Unknown"
    summaries: list[dict[str, Any]] = []
    for r_idx in sorted(rows_by_idx):
        cells = sorted(rows_by_idx[r_idx], key=lambda item: item[0])
        text_parts = [str(val).strip() for _, _, val in cells if isinstance(val, str) and str(val).strip()]
        if not text_parts:
            continue
        joined = " | ".join(text_parts)
        low = joined.lower()
        if not any(kw in low for kw in RECAP_LABEL_KEYWORDS):
            continue
        numeric_values = [
            {"cell_ref": coord, "value": float(val)}
            for _, coord, val in cells
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))
        ]
        if numeric_values:
            summaries.append(
                {
                    "sheet_name": sheet_name,
                    "mode": mode,
                    "row": r_idx,
                    "label": joined,
                    "values": numeric_values,
                }
            )
    return summaries


def _extract_curve_report_rows(sheet_name: str, rows_by_idx: dict[int, list[tuple[int, str, Any]]]) -> dict[str, Any]:
    """Extract HCR/VCR curve report rows from sparse worksheet cells."""
    header_row: int | None = None
    col_map: dict[int, str] = {}
    entries: list[dict[str, Any]] = []
    hcr_rows: list[dict[str, Any]] = []
    vcr_rows: list[dict[str, Any]] = []

    for r_idx in sorted(rows_by_idx):
        cells = sorted(rows_by_idx[r_idx], key=lambda item: item[0])
        if header_row is None:
            detected: dict[int, str] = {}
            for col_idx, _, val in cells:
                if not isinstance(val, str):
                    continue
                low = val.strip().lower()
                if any(tok in low for tok in ("chainage", "radius", "speed", "hcr", "vcr", "curve", "k-value", "k value", "length")):
                    detected[col_idx] = val.strip()
            if len(detected) >= 2:
                header_row = r_idx
                col_map = detected
                continue

        row_dict: dict[str, Any] = {}
        row_text_parts: list[str] = []
        for col_idx, coord, val in cells:
            key = col_map.get(col_idx, f"col_{col_idx}")
            row_dict[key] = val
            row_text_parts.append(f"{key}: {val}")

        row_blob = " ".join(row_text_parts)
        upper_blob = row_blob.upper()
        curve_kind = "HCR" if "HCR" in upper_blob or "hcr" in sheet_name.lower() else "VCR" if "VCR" in upper_blob or "vcr" in sheet_name.lower() else None
        has_numeric = any(
            isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))
            for _, _, val in cells
        )
        if header_row is not None and r_idx > header_row and (has_numeric or curve_kind):
            entry = {
                "sheet_name": sheet_name,
                "row": r_idx,
                "curve_category": curve_kind or "UNKNOWN",
                "chainage_basis": _normalize_chainage_basis(row_blob),
                "fields": row_dict,
            }
            entries.append(entry)
            if entry["curve_category"] == "HCR":
                hcr_rows.append(entry)
            elif entry["curve_category"] == "VCR":
                vcr_rows.append(entry)
        elif curve_kind and has_numeric:
            entry = {
                "sheet_name": sheet_name,
                "row": r_idx,
                "curve_category": curve_kind,
                "chainage_basis": _normalize_chainage_basis(row_blob),
                "fields": row_dict,
            }
            entries.append(entry)
            if curve_kind == "HCR":
                hcr_rows.append(entry)
            else:
                vcr_rows.append(entry)

    return {"entries": entries, "hcr_rows": hcr_rows, "vcr_rows": vcr_rows}


def scan_workbook_hygiene(
    xlsx_bytes: bytes,
    file_name: str,
    *,
    libreoffice_recalc: bool = False,
    run_id: str = "offline",
    file_id: str | None = None,
) -> dict[str, Any]:
    """Audit visible & hidden XLSX tabs sparsely via ws._cells for errors, stale names, RECAP & Curve Reports."""
    fid = file_id or file_name
    active_bytes = xlsx_bytes
    recalc_status = "not_requested"
    if libreoffice_recalc:
        active_bytes, recalc_status = _try_libreoffice_recalc(xlsx_bytes, file_name)

    wb = openpyxl.load_workbook(io.BytesIO(active_bytes), data_only=True, keep_links=False)
    sheet_summaries: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    leaks: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    recap_summaries: dict[str, list[dict[str, Any]]] = {}
    cost_figures: list[dict[str, Any]] = []
    curve_sheets: list[str] = []
    curve_entries: list[dict[str, Any]] = []
    hcr_rows: list[dict[str, Any]] = []
    vcr_rows: list[dict[str, Any]] = []

    try:
        for ws in wb.worksheets:
            sheet_name = ws.title
            sheet_state = ws.sheet_state
            is_hidden = sheet_state != "visible"
            sparse_count = len(ws._cells)
            non_empty_count = 0
            sheet_err_count = 0
            sheet_leak_count = 0
            rows_by_idx: dict[int, list[tuple[int, str, Any]]] = {}

            is_recap = "recap" in sheet_name.lower()
            is_curve = any(tok in sheet_name.lower() for tok in ("curve", "hcr", "vcr"))

            # Sparse traversal over ws._cells avoids materializing 1.04M formatted empty tail rows.
            for (r_idx, c_idx), cell in sorted(ws._cells.items()):
                val = cell.value
                if val is None:
                    continue
                if isinstance(val, str) and not val.strip():
                    continue
                non_empty_count += 1
                coord = cell.coordinate
                locator = f"{file_name}: {sheet_name}!{coord}"

                if is_recap or is_curve:
                    rows_by_idx.setdefault(r_idx, []).append((c_idx, coord, val))

                err_val: str | None = None
                if cell.data_type == "e":
                    err_val = str(val).strip()
                elif isinstance(val, str) and val.strip().upper() in EXCEL_ERROR_LITERALS:
                    err_val = val.strip().upper()

                if err_val:
                    sheet_err_count += 1
                    errors.append(
                        {
                            "sheet_name": sheet_name,
                            "sheet_state": sheet_state,
                            "is_hidden": is_hidden,
                            "cell_ref": coord,
                            "error_literal": err_val,
                            "source_locator": locator,
                        }
                    )
                    src = _build_source(
                        file_id=fid,
                        source_label="source_a",
                        source_role="source_a",
                        sheet_name=sheet_name,
                        cell_ref=coord,
                        source_locator=locator,
                        extracted_value=err_val,
                    )
                    visibility_note = f"hidden ({sheet_state}) sheet" if is_hidden else "visible sheet"
                    findings.append(
                        _build_finding_record(
                            run_id=run_id,
                            domain="cost",
                            severity="major",
                            status="potential_discrepancy",
                            title=f"Excel error literal {err_val} in {sheet_name}!{coord}",
                            description=(
                                f"Found cached/literal Excel error '{err_val}' on {visibility_note} "
                                f"'{sheet_name}' at cell {coord}."
                            ),
                            rule_or_method="nh753b_workbook_error_audit_v1",
                            sources=[src],
                            suggested_action="Inspect formula and upstream references causing spreadsheet error.",
                            extra={
                                "error_literal": err_val,
                                "sheet_name": sheet_name,
                                "sheet_state": sheet_state,
                                "is_hidden": is_hidden,
                                "cell_ref": coord,
                            },
                        )
                    )
                    continue

                if isinstance(val, str):
                    for hit in _find_stale_terms(val):
                        sheet_leak_count += 1
                        leaks.append(
                            {
                                "term": hit["term"],
                                "matched_text": hit["matched_text"],
                                "sheet_name": sheet_name,
                                "sheet_state": sheet_state,
                                "is_hidden": is_hidden,
                                "cell_ref": coord,
                                "source_locator": locator,
                                "snippet": hit["snippet"],
                            }
                        )
                        src = _build_source(
                            file_id=fid,
                            source_label="source_a",
                            source_role="source_a",
                            sheet_name=sheet_name,
                            cell_ref=coord,
                            source_locator=locator,
                            extracted_value=hit["matched_text"],
                        )
                        findings.append(
                            _build_finding_record(
                                run_id=run_id,
                                domain="hygiene",
                                severity="minor",
                                status="potential_discrepancy",
                                title=f"Stale template name '{hit['term']}' in {sheet_name}!{coord}",
                                description=(
                                    f"Worksheet '{sheet_name}' (state={sheet_state}) cell {coord} "
                                    f"contains stale template text '{hit['matched_text']}'."
                                ),
                                rule_or_method="nh753b_workbook_stale_name_v1",
                                sources=[src],
                                suggested_action="Replace legacy project name with verified NH-753B sheet label.",
                                extra={
                                    "term": hit["term"],
                                    "sheet_name": sheet_name,
                                    "sheet_state": sheet_state,
                                    "is_hidden": is_hidden,
                                    "cell_ref": coord,
                                },
                            )
                        )

            if is_recap and rows_by_idx:
                extracted_recap = _extract_recap_summaries(sheet_name, rows_by_idx)
                if extracted_recap:
                    recap_summaries[sheet_name] = extracted_recap
                cost_figures.extend(
                    _extract_recap_cost_figures(
                        sheet_name,
                        rows_by_idx,
                        file_name=file_name,
                        file_id=fid,
                    )
                )

            if is_curve and rows_by_idx:
                curve_sheets.append(sheet_name)
                parsed_curve = _extract_curve_report_rows(sheet_name, rows_by_idx)
                curve_entries.extend(parsed_curve["entries"])
                hcr_rows.extend(parsed_curve["hcr_rows"])
                vcr_rows.extend(parsed_curve["vcr_rows"])

            sheet_summaries.append(
                {
                    "sheet_name": sheet_name,
                    "sheet_state": sheet_state,
                    "is_hidden": is_hidden,
                    "sparse_cell_count": sparse_count,
                    "non_empty_cell_count": non_empty_count,
                    "error_count": sheet_err_count,
                    "stale_leak_count": sheet_leak_count,
                }
            )
    finally:
        wb.close()

    return {
        "file_name": file_name,
        "recalc_status": recalc_status,
        "sheet_count": len(sheet_summaries),
        "sheets": sheet_summaries,
        "errors": errors,
        "leaks": leaks,
        "recap_summaries": recap_summaries,
        "cost_figures": cost_figures,
        "curve_reports": {
            "sheets": curve_sheets,
            "entries": curve_entries,
            "hcr_rows": hcr_rows,
            "vcr_rows": vcr_rows,
        },
        "findings": findings,
    }


def _normalize_files_list(files_list: list[Any]) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for item in files_list:
        if isinstance(item, str):
            name = Path(item).name or item
            normalized.append({"file_id": item, "file_name": name, "ext": Path(name).suffix.lower()})
        elif isinstance(item, dict):
            raw_name = str(item.get("original_name") or item.get("file_name") or item.get("relative_path") or "")
            name = Path(raw_name).name or raw_name
            fid = str(item.get("file_id") or raw_name or name)
            ext = str(item.get("extension") or Path(name).suffix).lower()
            normalized.append({"file_id": fid, "file_name": name, "ext": ext})
        else:
            raise TypeError(f"Unsupported file entry type: {type(item).__name__}")
    return normalized


def _normalize_pdf_pages(payload: str | list[str] | tuple[str, ...] | dict[int, str]) -> list[tuple[int | None, str]]:
    if isinstance(payload, str):
        return [(None, payload)]
    if isinstance(payload, (list, tuple)):
        return [(idx, str(txt or "")) for idx, txt in enumerate(payload, 1)]
    if isinstance(payload, dict):
        return [(int(page_no), str(txt or "")) for page_no, txt in sorted(payload.items(), key=lambda kv: int(kv[0]))]
    raise TypeError(f"Unsupported PDF text payload type: {type(payload).__name__}")


def _is_toc_page(text: str) -> bool:
    low = text.lower()
    if any(marker in low for marker in ("table of contents", "list of appendices", "list of schedules")):
        return True
    toc_lines = sum(1 for line in text.splitlines() if TOC_LINE_RE.search(line.strip()))
    return toc_lines >= 2


def _is_substantive_appendix_body(body: str) -> bool:
    """Return True if appendix section body contains actual engineering rows or substantive prose."""
    non_empty_lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    meaningful_lines: list[str] = []
    for ln in non_empty_lines:
        if PLACEHOLDER_TEXT_RE.fullmatch(ln):
            continue
        if re.fullmatch(r"page\s*\d+(?:\s*of\s*\d+)?", ln, re.IGNORECASE):
            continue
        meaningful_lines.append(ln)

    if not meaningful_lines:
        return False

    joined = "\n".join(meaningful_lines)
    if CHAINAGE_CODE_RE.search(joined):
        return True

    # Multiple lines with numeric measurements/entries indicate populated table/text.
    numeric_lines = sum(1 for ln in meaningful_lines if re.search(r"\b\d+(?:\.\d+)?\b", ln))
    if numeric_lines >= 2:
        return True

    # Long prose paragraph after removing short table header lines.
    prose_chars = sum(len(ln) for ln in meaningful_lines)
    if len(meaningful_lines) >= 3 and prose_chars >= 120:
        return True
    if prose_chars >= 160:
        return True

    return False


def _detect_blank_appendices_in_text(text: str) -> list[dict[str, str]]:
    """Find appendix headings with empty table/content in a single page or text block."""
    if not text or _is_toc_page(text):
        return []
    matches = list(APPENDIX_HEADING_RE.finditer(text))
    if not matches:
        return []

    blank_sections: list[dict[str, str]] = []
    for idx, match in enumerate(matches):
        heading = " ".join(match.group(1).split())
        subtitle = (match.group(2) or "").strip()
        if TOC_LINE_RE.search(match.group(0).strip()):
            continue
        body_start = match.end()
        body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[body_start:body_end]
        if not _is_substantive_appendix_body(body):
            blank_sections.append(
                {
                    "appendix_name": heading,
                    "subtitle": subtitle,
                    "body_preview": " ".join(body.split())[:120],
                }
            )
    return blank_sections


def check_completeness_package(
    files_list: list[Any],
    pdf_texts_by_file: dict[str, Any],
    *,
    run_id: str = "offline",
) -> dict[str, Any]:
    """Check required DPR package categories and flag blank appendix sections as critical gaps."""
    files = _normalize_files_list(files_list)
    completeness_items: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    present_categories: list[str] = []
    missing_categories: list[str] = []
    blank_appendices: list[dict[str, Any]] = []

    for cat_id, display_name, keywords, allowed_exts in REQUIRED_DPR_CATEGORIES:
        matched_file: dict[str, str] | None = None
        for f in files:
            fname_low = f["file_name"].lower()
            ext = f["ext"]
            if any(kw in fname_low for kw in keywords) and (not allowed_exts or ext in allowed_exts):
                matched_file = f
                break
        if matched_file is None and cat_id in ("alignment_gis", "executive_presentation"):
            fallback_exts = (".kmz", ".kml") if cat_id == "alignment_gis" else (".pptx", ".ppt")
            matched_file = next((f for f in files if f["ext"] in fallback_exts), None)

        if matched_file is not None:
            present_categories.append(cat_id)
            completeness_items.append(
                {
                    "category": cat_id,
                    "required_document": display_name,
                    "status": "present",
                    "source_file_id": matched_file["file_id"],
                    "source_locator": matched_file["file_name"],
                    "notes": f"Matched submitted file '{matched_file['file_name']}'.",
                }
            )
        else:
            missing_categories.append(cat_id)
            completeness_items.append(
                {
                    "category": cat_id,
                    "required_document": display_name,
                    "status": "missing",
                    "source_file_id": None,
                    "source_locator": None,
                    "notes": f"No submitted file matched required category '{display_name}'.",
                }
            )
            anchor_fid = files[0]["file_id"] if files else "package_manifest"
            src = _build_source(
                file_id=anchor_fid,
                source_label="source_a",
                source_role="source_a",
                source_locator=f"package_manifest: missing {cat_id}",
                extracted_value=display_name,
            )
            findings.append(
                _build_finding_record(
                    run_id=run_id,
                    domain="completeness",
                    severity="major",
                    status="potential_discrepancy",
                    title=f"Missing required DPR category: {display_name}",
                    description=f"DPR submission package is missing required document category '{display_name}' ({cat_id}).",
                    rule_or_method="nh753b_completeness_category_v1",
                    sources=[src],
                    suggested_action=f"Obtain and register the '{display_name}' document for complete DPR review.",
                    extra={"category": cat_id},
                )
            )

    file_id_by_name = {f["file_name"]: f["file_id"] for f in files}
    for fname, raw_payload in (pdf_texts_by_file or {}).items():
        fid = file_id_by_name.get(fname, fname)
        pages = _normalize_pdf_pages(raw_payload)
        for idx_p, (page_no, page_text) in enumerate(pages):
            next_text = pages[idx_p + 1][1] if idx_p + 1 < len(pages) else ""
            for blank in _detect_blank_appendices_in_text(page_text):
                is_divider_with_next_data = (
                    bool(next_text.strip())
                    and not PLACEHOLDER_TEXT_RE.search(page_text)
                    and "|" not in page_text
                    and "---" not in page_text
                    and not APPENDIX_HEADING_RE.match(next_text.lstrip())
                    and _is_substantive_appendix_body(next_text)
                )
                if is_divider_with_next_data:
                    continue
                appendix_name = blank["appendix_name"]
                loc = (
                    f"{fname}: page {page_no} ({appendix_name})"
                    if page_no is not None
                    else f"{fname}: {appendix_name}"
                )
                entry = {
                    "file_name": fname,
                    "page_number": page_no,
                    "appendix_name": appendix_name,
                    "subtitle": blank["subtitle"],
                    "source_locator": loc,
                }
                blank_appendices.append(entry)
                completeness_items.append(
                    {
                        "category": "schedules_appendices",
                        "required_document": appendix_name,
                        "status": "blank",
                        "source_file_id": fid,
                        "source_locator": loc,
                        "notes": f"Heading '{appendix_name}' present without populated table/data.",
                    }
                )
                src = _build_source(
                    file_id=fid,
                    source_label="source_a",
                    source_role="source_a",
                    page_number=page_no,
                    source_locator=loc,
                    extracted_value=appendix_name,
                )
                findings.append(
                    _build_finding_record(
                        run_id=run_id,
                        domain="completeness",
                        severity="critical",
                        status="potential_discrepancy",
                        title=f"Blank appendix section: {appendix_name} in {fname}",
                        description=(
                            f"Section '{appendix_name}' at {loc} contains only a heading/empty table "
                            "with no substantive data."
                        ),
                        rule_or_method="nh753b_blank_appendix_v1",
                        sources=[src],
                        suggested_action=f"Require DPR consultant to furnish populated tables/content for {appendix_name}.",
                        extra={"appendix_name": appendix_name, "page_number": page_no},
                    )
                )

    return {
        "file_count": len(files),
        "present_categories": present_categories,
        "missing_categories": missing_categories,
        "blank_appendices": blank_appendices,
        "completeness_items": completeness_items,
        "findings": findings,
    }


def _parse_kml_coordinates(coord_text: str | None) -> list[tuple[float, float]]:
    coords: list[tuple[float, float]] = []
    for token in (coord_text or "").split():
        parts = token.split(",")
        if len(parts) not in (2, 3):
            raise ValueError(f"Invalid KML coordinate tuple: {token!r}")
        lon = float(parts[0])
        lat = float(parts[1])
        if not (math.isfinite(lon) and math.isfinite(lat)):
            raise ValueError("Non-finite coordinate")
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            raise ValueError(f"Coordinate out of WGS84 bounds: ({lon}, {lat})")
        coords.append((lon, lat))
    return coords


def _geodesic_length_m(coords: list[tuple[float, float]]) -> float:
    return sum(
        Geodesic.WGS84.Inverse(lat1, lon1, lat2, lon2)["s12"]
        for (lon1, lat1), (lon2, lat2) in zip(coords, coords[1:])
    )


def _chainage_to_metres(chainage_str: str) -> float:
    km_part, m_part = chainage_str.split("+", 1)
    return int(km_part) * 1000.0 + float(m_part)


def _extract_kml_payloads(kmz_or_kml_bytes: bytes) -> list[tuple[str, bytes]]:
    if kmz_or_kml_bytes[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(kmz_or_kml_bytes)) as zf:
            entries = zf.infolist()
            if len(entries) > MAX_KMZ_ENTRIES or sum(e.file_size for e in entries) > MAX_KMZ_EXPANDED_BYTES:
                raise ValueError("KMZ archive exceeds expansion limit")
            seen: set[str] = set()
            payloads: list[tuple[str, bytes]] = []
            for entry in entries:
                rel = safe_relative(entry.filename.rstrip("/")) if entry.filename.rstrip("/") else ""
                if entry.flag_bits & 1 or entry.filename in seen:
                    raise ValueError("Encrypted or duplicate KMZ entry")
                seen.add(entry.filename)
                if rel.lower().endswith(".kml"):
                    payloads.append((rel, zf.read(entry.filename)))
            if not payloads:
                raise ValueError("KMZ archive contains no .kml files")
            return payloads
    return [("source.kml", kmz_or_kml_bytes)]


def _local_tag(elem: Any) -> str:
    tag = str(elem.tag)
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _walk_kml_placemarks(root: Any, kml_name: str) -> list[tuple[str, Any]]:
    """Collect (folder_path, placemark_element) pairs across all nested KML Document/Folder nodes."""
    out: list[tuple[str, Any]] = []

    def visit(node: Any, folder_stack: list[str]) -> None:
        tag = _local_tag(node)
        if tag == "Placemark":
            folder_path = "/".join(folder_stack) if folder_stack else "root"
            out.append((folder_path, node))
            return
        next_stack = folder_stack
        if tag in ("Folder", "Document"):
            name_el = node.find("{*}name")
            label = (name_el.text or "").strip() if name_el is not None else ""
            if label:
                next_stack = [*folder_stack, label]
        for child in node:
            visit(child, next_stack)

    visit(root, [kml_name])
    return out


def parse_kmz_alignment(
    kmz_or_kml_bytes: bytes,
    *,
    file_name: str = "alignment.kmz",
    run_id: str = "offline",
    file_id: str | None = None,
) -> dict[str, Any]:
    """Merge fragmented KML LineStrings across all folders, compute WGS84 length, and extract chainage Points."""
    fid = file_id or file_name
    payloads = _extract_kml_payloads(kmz_or_kml_bytes)

    raw_lines: list[LineString] = []
    folders_seen: set[str] = set()
    chainage_points: list[dict[str, Any]] = []
    block_reference_points: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    for kml_name, xml_bytes in payloads:
        root = xml_fromstring(xml_bytes)
        for pm_idx, (folder_path, placemark) in enumerate(_walk_kml_placemarks(root, kml_name), 1):
            folders_seen.add(folder_path)
            pm_name_el = placemark.find("{*}name")
            pm_desc_el = placemark.find("{*}description")
            pm_name = (pm_name_el.text or "").strip() if pm_name_el is not None else ""
            pm_desc = (pm_desc_el.text or "").strip() if pm_desc_el is not None else ""

            for line_el in placemark.findall(".//{*}LineString"):
                coords_el = line_el.find("{*}coordinates")
                coords = _parse_kml_coordinates(coords_el.text if coords_el is not None else "")
                if len(coords) >= 2:
                    raw_lines.append(LineString(coords))

            for pt_idx, pt_el in enumerate(placemark.findall(".//{*}Point"), 1):
                coords_el = pt_el.find("{*}coordinates")
                coords = _parse_kml_coordinates(coords_el.text if coords_el is not None else "")
                if not coords:
                    continue
                lon, lat = coords[0]
                label_blob = " ".join(part for part in (pm_name, pm_desc) if part)
                ch_match = CHAINAGE_CODE_RE.search(label_blob)
                if not ch_match:
                    continue
                chainage_str = ch_match.group(1)
                chainage_m = _chainage_to_metres(chainage_str)
                is_block_ref = any(
                    kw in f"{folder_path} {pm_name} {pm_desc}".lower()
                    for kw in ("block reference", "block_reference", "block ref", "block")
                )
                pt_record = {
                    "chainage": chainage_str,
                    "chainage_m": chainage_m,
                    "chainage_basis": "Unknown",
                    "name": pm_name,
                    "folder": folder_path,
                    "lon": lon,
                    "lat": lat,
                    "is_block_reference": is_block_ref,
                    "source_locator": f"{kml_name}: {folder_path} placemark {pm_idx} point {pt_idx}",
                }
                chainage_points.append(pt_record)
                if is_block_ref:
                    block_reference_points.append(pt_record)

    chainage_points.sort(key=lambda item: item["chainage_m"])
    block_reference_points.sort(key=lambda item: item["chainage_m"])

    merged_segments: list[LineString] = []
    if raw_lines:
        merged = linemerge(raw_lines)
        if isinstance(merged, LineString):
            merged_segments = [merged]
        elif isinstance(merged, MultiLineString):
            merged_segments = list(merged.geoms)
        else:
            merged_segments = raw_lines

    segment_lengths_m = [_geodesic_length_m(list(seg.coords)) for seg in merged_segments]
    total_length_m = sum(segment_lengths_m)
    total_length_km = total_length_m / 1000.0
    is_contiguous = len(merged_segments) == 1

    if not raw_lines:
        src = _build_source(
            file_id=fid,
            source_label="source_a",
            source_role="source_a",
            feature_id="alignment_centerline",
            source_locator=f"{file_name}: LineString geometries",
            extracted_value="0",
        )
        findings.append(
            _build_finding_record(
                run_id=run_id,
                domain="geometry",
                severity="major",
                status="potential_discrepancy",
                title=f"No LineString centerline geometry found in {file_name}",
                description="KMZ/KML alignment file contains zero valid <LineString> segments.",
                rule_or_method="nh753b_kmz_alignment_v1",
                sources=[src],
                suggested_action="Verify KMZ export includes alignment centerline LineString geometries.",
            )
        )
    elif len(merged_segments) > 1:
        src = _build_source(
            file_id=fid,
            source_label="source_a",
            source_role="source_a",
            feature_id="alignment_centerline",
            source_locator=f"{file_name}: merged centerline ({len(merged_segments)} segments)",
            extracted_value=f"{total_length_km:.3f} km",
        )
        findings.append(
            _build_finding_record(
                run_id=run_id,
                domain="geometry",
                severity="minor",
                status="potential_discrepancy",
                title=f"Disconnected alignment segments after linemerge ({len(merged_segments)} parts)",
                description=(
                    f"Merged {len(raw_lines)} raw LineStrings across {len(folders_seen)} folders into "
                    f"{len(merged_segments)} disconnected segments (total geodesic length {total_length_km:.3f} km)."
                ),
                rule_or_method="nh753b_kmz_alignment_v1",
                sources=[src],
                suggested_action="Check for coordinate gaps or spurs between alignment LineString fragments.",
                extra={"merged_segment_count": len(merged_segments)},
            )
        )

    ref_points = block_reference_points or chainage_points
    chainage_min = ref_points[0]["chainage"] if ref_points else None
    chainage_max = ref_points[-1]["chainage"] if ref_points else None
    chainage_span_m = (ref_points[-1]["chainage_m"] - ref_points[0]["chainage_m"]) if len(ref_points) >= 2 else None

    return {
        "file_name": file_name,
        "crs": "EPSG:4326",
        "length_basis": "horizontal_geodesic",
        "chainage_basis": "Unknown",
        "folders": sorted(folders_seen),
        "raw_linestring_count": len(raw_lines),
        "merged_segment_count": len(merged_segments),
        "is_contiguous": is_contiguous,
        "segment_lengths_m": segment_lengths_m,
        "total_length_m": total_length_m,
        "total_length_km": total_length_km,
        "chainage_points": chainage_points,
        "block_reference_points": block_reference_points,
        "chainage_min": chainage_min,
        "chainage_max": chainage_max,
        "chainage_span_m": chainage_span_m,
        "findings": findings,
    }



# ---------------------------------------------------------------------------
# Phase 2: Cost RECAP vs PPTX vs Draft DPR extraction & reconciliation
# ---------------------------------------------------------------------------

_INDIAN_NUM_RE = re.compile(
    r"^(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?$"
)
_COST_UNIT_TOKEN_RE = re.compile(
    r"(?:inr|rs\.?|₹)?\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr\.?|lakhs?|lacs?|million|mn)\b",
    re.IGNORECASE,
)
_COST_CURRENCY_PREFIX_RE = re.compile(
    r"(?:inr|rs\.?|₹)\s*([\d,]+(?:\.\d+)?)\b(?!\s*(?:crores?|cr\.?|lakhs?|lacs?|million|mn)\b)",
    re.IGNORECASE,
)
_TABLE_HEADING_RE = re.compile(r"(?i)\b(table\s+\d+(?:\.\d+)*(?:\s*[:\-–]\s*[^\n]+)?)\b")
_SCALE_UNIT_HINT_RE = re.compile(
    r"\b(crores?|cr\.?|lakhs?|lacs?|million|mn)\b",
    re.IGNORECASE,
)
_CURRENCY_UNIT_HINT_RE = re.compile(
    r"\b(inr|rs\.?)\b|₹",
    re.IGNORECASE,
)


def _extract_unit_hint(text: str) -> str | None:
    """Prefer explicit scale units (Cr/Lakh/Million) over bare currency (INR/Rs)."""
    if not text:
        return None
    m = _SCALE_UNIT_HINT_RE.search(text)
    if m:
        return m.group(1)
    m_cur = _CURRENCY_UNIT_HINT_RE.search(text)
    return m_cur.group(0) if m_cur else None


def parse_indian_number(raw: Any) -> float | None:
    """Parse an int, float, or Indian-comma formatted numeric string without guessing."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) else None
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    cleaned = re.sub(r"^(?:inr|rs\.?|₹)\s*", "", cleaned, flags=re.IGNORECASE).strip()
    if not _INDIAN_NUM_RE.match(cleaned):
        return None
    try:
        val = float(cleaned.replace(",", ""))
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def normalize_cost_value(
    value: float | None,
    unit_text: str | None,
) -> tuple[float | None, str | None, str]:
    """Normalize a numeric cost value to INR_CR when unit is unambiguous."""
    if value is None or not math.isfinite(value):
        return None, None, "uncertain"
    if not unit_text or not isinstance(unit_text, str):
        return None, None, "uncertain"
    low = unit_text.strip().lower()
    if not low:
        return None, None, "uncertain"
    if any(tok in low for tok in ("crore", "cr.", "cr")):
        return round(value, 6), "INR_CR", "verified"
    if any(tok in low for tok in ("lakh", "lac")):
        return round(value / 100.0, 6), "INR_CR", "verified"
    if "million" in low or re.search(r"\bmn\b", low):
        return round(value / 10.0, 6), "INR_CR", "verified"
    if any(tok in low for tok in ("inr", "rs", "₹")):
        return round(value / 10_000_000.0, 6), "INR_CR", "verified"
    return None, None, "uncertain"


def classify_cost_category(
    label: str,
    *,
    sheet_or_context: str = "",
) -> tuple[str, str]:
    """Map a cost label + context to (category, scope_level).

    Returns ("unknown", "unknown") when no explicit cost category is matched.
    """
    low = " ".join((label or "").lower().split())
    ctx = " ".join((sheet_or_context or "").lower().split())
    if not low:
        return "unknown", "unknown"

    # Explicit component-level costs must never be confused with grand totals.
    if any(k in low for k in ("utility shifting", "shifting of utilities", "electrical shifting")):
        return "utility_shifting", "component"
    if any(k in low for k in ("land acquisition", "la cost", "r&r", "rehabilitation")):
        return "la_cost", "component"
    if any(k in low for k in ("centages", "agency charges", "escalation", "contingency", "contingencies")):
        return "centages", "component"
    if any(k in low for k in ("o&m", "maintenance cost", "operation & maintenance", "operation and maintenance")):
        return "maintenance", "component"
    if any(k in low for k in ("structures cost", "bridge cost", "rob cost")):
        return "structures_cost", "component"
    if any(k in low for k in ("gst @", "gst on ", "goods and services tax", "labour cess")) or (
        re.search(r"\bgst\b", low)
        and not any(
            k in low for k in ("total project cost", "estimated project cost", "grand total", "tpc")
        )
    ):
        return "tax_and_cess", "component"
    if any(k in low for k in ("civil cost", "civil work", "construction cost")):
        return "civil_cost", "component"
    if "base project cost" in low or re.search(r"\bbpc\b", low):
        return "bpc", "component"

    # Mode-qualified or overall project totals.
    is_total_phrase = any(
        k in low
        for k in ("total project cost", "estimated project cost", "grand total", "total cost", "project cost")
    ) or bool(re.search(r"\btpc\b", low))

    has_ham = bool(re.search(r"\bham\b", low)) or (is_total_phrase and bool(re.search(r"\bham\b", ctx)))
    has_epc = bool(re.search(r"\bepc\b", low)) or (is_total_phrase and bool(re.search(r"\bepc\b", ctx)))

    if has_ham and (is_total_phrase or "ham cost" in low):
        return "ham_cost", "total"
    if has_epc and (is_total_phrase or "epc cost" in low):
        return "epc_cost", "total"
    if is_total_phrase:
        return "total_project_cost", "total"

    return "unknown", "unknown"


def _detect_sheet_column_units(rows_by_idx: dict[int, list[tuple[int, str, Any]]]) -> dict[int, str]:
    """Detect column-level unit hints from the top header rows of a RECAP sheet."""
    col_units: dict[int, str] = {}
    for r_idx in sorted(rows_by_idx)[:10]:
        for col_idx, _, val in rows_by_idx[r_idx]:
            if not isinstance(val, str):
                continue
            unit = _extract_unit_hint(val)
            if unit and any(w in val.lower() for w in ("amount", "cost", "total", "inr", "rs", "crore", "lakh", "cr")):
                col_units[col_idx] = unit
    return col_units


def _extract_recap_cost_figures(
    sheet_name: str,
    rows_by_idx: dict[int, list[tuple[int, str, Any]]],
    *,
    file_name: str,
    file_id: str,
) -> list[dict[str, Any]]:
    """Extract structured, unit-normalized cost figures from an Excel RECAP sheet."""
    col_units = _detect_sheet_column_units(rows_by_idx)
    entries: list[dict[str, Any]] = []

    for r_idx in sorted(rows_by_idx):
        cells = sorted(rows_by_idx[r_idx], key=lambda item: item[0])
        text_parts = [str(val).strip() for _, _, val in cells if isinstance(val, str) and str(val).strip()]
        if not text_parts:
            continue
        joined = " | ".join(text_parts)
        low = joined.lower()
        if not any(kw in low for kw in RECAP_LABEL_KEYWORDS):
            continue

        category, scope_level = classify_cost_category(joined, sheet_or_context=sheet_name)
        if category == "unknown":
            continue

        row_unit_hint = _extract_unit_hint(joined)

        for col_idx, coord, val in cells:
            num_val = parse_indian_number(val)
            if num_val is None:
                continue
            unit_hint = col_units.get(col_idx) or row_unit_hint
            norm_val, norm_unit, unit_status = normalize_cost_value(num_val, unit_hint)
            status = "verified" if unit_status == "verified" else "uncertain"
            entries.append(
                {
                    "file_id": file_id,
                    "file_name": file_name,
                    "source_type": "xlsx_recap",
                    "sheet_name": sheet_name,
                    "cell_ref": coord,
                    "slide_number": None,
                    "page_number": None,
                    "table_ref": None,
                    "source_locator": f"{file_name}: {sheet_name}!{coord}",
                    "category": category,
                    "scope_level": scope_level,
                    "original_label": joined,
                    "original_value": str(val),
                    "original_unit": unit_hint,
                    "normalized_value_cr": norm_val,
                    "normalized_unit": norm_unit,
                    "extraction_status": status,
                    "confidence": 0.95 if status == "verified" else 0.55,
                    "context": joined,
                }
            )
    return entries


def _extract_cost_figures_from_text_block(
    text: str,
    *,
    file_id: str,
    file_name: str,
    source_type: str,
    source_locator: str,
    slide_number: int | None = None,
    page_number: int | None = None,
) -> list[dict[str, Any]]:
    """Extract contextual cost figures from a text block (PPTX shape/table or DPR page)."""
    if not text or not text.strip():
        return []
    entries: list[dict[str, Any]] = []
    current_table: str | None = None

    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            continue
        tbl_m = _TABLE_HEADING_RE.search(line)
        if tbl_m:
            current_table = tbl_m.group(1).strip()

        category, scope_level = classify_cost_category(line)
        if category == "unknown":
            continue

        matches: list[tuple[str, str | None, str]] = []
        for m in _COST_UNIT_TOKEN_RE.finditer(line):
            matches.append((m.group(1), m.group(2), m.group(0)))
        if not matches:
            for m in _COST_CURRENCY_PREFIX_RE.finditer(line):
                matches.append((m.group(1), "INR", m.group(0)))

        if not matches:
            # Label matched but no numeric value with unit; record as uncertain without inventing zero.
            entries.append(
                {
                    "file_id": file_id,
                    "file_name": file_name,
                    "source_type": source_type,
                    "sheet_name": None,
                    "cell_ref": None,
                    "slide_number": slide_number,
                    "page_number": page_number,
                    "table_ref": current_table,
                    "source_locator": source_locator if not current_table else f"{source_locator}, {current_table}",
                    "category": category,
                    "scope_level": scope_level,
                    "original_label": line,
                    "original_value": None,
                    "original_unit": None,
                    "normalized_value_cr": None,
                    "normalized_unit": None,
                    "extraction_status": "uncertain",
                    "confidence": 0.4,
                    "context": line,
                }
            )
            continue

        for raw_num, unit_str, full_match in matches:
            num_val = parse_indian_number(raw_num)
            norm_val, norm_unit, unit_status = normalize_cost_value(num_val, unit_str)
            status = "verified" if (num_val is not None and unit_status == "verified") else "uncertain"
            loc = source_locator if not current_table else f"{source_locator}, {current_table}"
            entries.append(
                {
                    "file_id": file_id,
                    "file_name": file_name,
                    "source_type": source_type,
                    "sheet_name": None,
                    "cell_ref": None,
                    "slide_number": slide_number,
                    "page_number": page_number,
                    "table_ref": current_table,
                    "source_locator": loc,
                    "category": category,
                    "scope_level": scope_level,
                    "original_label": line,
                    "original_value": full_match.strip(),
                    "original_unit": unit_str,
                    "normalized_value_cr": norm_val,
                    "normalized_unit": norm_unit,
                    "extraction_status": status,
                    "confidence": 0.9 if status == "verified" else 0.5,
                    "context": line,
                }
            )
    return entries


def extract_pptx_cost_figures(
    pptx_bytes: bytes,
    file_name: str,
    *,
    file_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract contextual cost figures from PATSC PowerPoint slides, tables, and notes."""
    fid = file_id or file_name
    prs = Presentation(io.BytesIO(pptx_bytes))
    results: list[dict[str, Any]] = []
    for slide_idx, slide in enumerate(prs.slides, 1):
        blocks = _iter_pptx_shape_texts(slide.shapes, file_name, slide_idx)
        if getattr(slide, "has_notes_slide", False):
            notes_tf = getattr(slide.notes_slide, "notes_text_frame", None)
            if notes_tf and (notes_tf.text or "").strip():
                blocks.append((f"{file_name}: slide {slide_idx}, notes", notes_tf.text))
        for locator, text in blocks:
            results.extend(
                _extract_cost_figures_from_text_block(
                    text,
                    file_id=fid,
                    file_name=file_name,
                    source_type="pptx_slide",
                    source_locator=locator,
                    slide_number=slide_idx,
                )
            )
    return results


def extract_dpr_cost_figures(
    pdf_pages: str | list[str] | tuple[str, ...] | dict[int, str],
    file_name: str,
    *,
    file_id: str | None = None,
) -> list[dict[str, Any]]:
    """Extract contextual cost figures from Draft DPR PDF pages with page/table references."""
    fid = file_id or file_name
    results: list[dict[str, Any]] = []
    for page_no, page_text in _normalize_pdf_pages(pdf_pages):
        locator = f"{file_name}: page {page_no}" if page_no is not None else f"{file_name}: document"
        results.extend(
            _extract_cost_figures_from_text_block(
                page_text,
                file_id=fid,
                file_name=file_name,
                source_type="dpr_pdf",
                source_locator=locator,
                page_number=page_no,
            )
        )
    return results


def _cost_entry_to_source(
    entry: dict[str, Any],
    *,
    source_label: str,
    sort_order: int,
) -> dict[str, Any]:
    val_repr = entry.get("original_value")
    if entry.get("normalized_value_cr") is not None:
        val_repr = f"{entry.get('original_value')} ({entry['normalized_value_cr']:.4f} INR Cr)"
    return _build_source(
        file_id=str(entry["file_id"]),
        source_label=source_label,
        source_role=source_label,
        sort_order=sort_order,
        page_number=entry.get("page_number"),
        sheet_name=entry.get("sheet_name"),
        cell_ref=entry.get("cell_ref"),
        slide_number=entry.get("slide_number"),
        source_locator=str(entry["source_locator"]),
        extracted_value=str(val_repr) if val_repr is not None else None,
        extraction_status="verified" if entry.get("extraction_status") == "verified" else "uncertain",
    )


def reconcile_cost_figures(
    cost_entries: list[dict[str, Any]],
    *,
    run_id: str = "offline",
    abs_tolerance_cr: float = 0.5,
    pct_tolerance: float = 0.01,
) -> dict[str, Any]:
    """Reconcile semantically equivalent cost figures across distinct DPR sources."""
    if abs_tolerance_cr < 0 or pct_tolerance < 0:
        raise ValueError("Cost reconciliation tolerances must be nonnegative")

    findings: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    for i, left in enumerate(cost_entries):
        for right in cost_entries[i + 1 :]:
            if left.get("file_id") == right.get("file_id"):
                continue
            if not left.get("source_locator") or not right.get("source_locator"):
                continue
            if not left.get("file_id") or not right.get("file_id"):
                continue

            cat_l, scope_l = left.get("category"), left.get("scope_level")
            cat_r, scope_r = right.get("category"), right.get("scope_level")
            if cat_l == "unknown" or cat_r == "unknown" or cat_l != cat_r:
                continue
            if scope_l == "unknown" or scope_r == "unknown" or scope_l != scope_r:
                continue

            pair_key = (
                cat_l,
                min(str(left["source_locator"]), str(right["source_locator"])),
                max(str(left["source_locator"]), str(right["source_locator"])),
            )
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            val_l = left.get("normalized_value_cr")
            val_r = right.get("normalized_value_cr")
            if val_l is None or val_r is None:
                comparisons.append(
                    {
                        "category": cat_l,
                        "status": "not_evaluated",
                        "reason": "missing_or_unnormalized_value",
                        "left_locator": left["source_locator"],
                        "right_locator": right["source_locator"],
                    }
                )
                continue

            abs_delta = round(abs(float(val_l) - float(val_r)), 6)
            denom = max(abs(float(val_l)), abs(float(val_r)), 1e-9)
            pct_delta = abs_delta / denom
            exceeds = abs_delta > abs_tolerance_cr and pct_delta > pct_tolerance

            if not exceeds:
                comparisons.append(
                    {
                        "category": cat_l,
                        "status": "match",
                        "abs_delta_cr": abs_delta,
                        "pct_delta": round(pct_delta, 6),
                        "left_locator": left["source_locator"],
                        "right_locator": right["source_locator"],
                    }
                )
                continue

            both_verified = (
                left.get("extraction_status") == "verified"
                and right.get("extraction_status") == "verified"
            )
            src_a = _cost_entry_to_source(left, source_label="source_a", sort_order=0)
            src_b = _cost_entry_to_source(right, source_label="source_b", sort_order=1)

            if both_verified:
                status = "confirmed_document_difference"
                severity: Severity = "major"
                ext_status = "verified"
                conf = 0.95
                title = (
                    f"Cost discrepancy for {cat_l}: "
                    f"{val_l:.2f} Cr vs {val_r:.2f} Cr (delta {abs_delta:.2f} Cr)"
                )
            else:
                status = "needs_review"
                severity = "minor"
                ext_status = "uncertain"
                conf = 0.5
                title = (
                    f"Potential cost discrepancy (uncertain extraction) for {cat_l}: "
                    f"{val_l:.2f} Cr vs {val_r:.2f} Cr"
                )

            desc = (
                f"Category '{cat_l}' (scope={scope_l}) differs between "
                f"{left['source_locator']} [{left.get('original_value')} {left.get('original_unit') or ''} -> {val_l:.4f} INR Cr] "
                f"and {right['source_locator']} [{right.get('original_value')} {right.get('original_unit') or ''} -> {val_r:.4f} INR Cr]. "
                f"Delta = {abs_delta:.4f} INR Cr ({pct_delta * 100:.2f}%)."
            )
            comparisons.append(
                {
                    "category": cat_l,
                    "status": status,
                    "abs_delta_cr": abs_delta,
                    "pct_delta": round(pct_delta, 6),
                    "left_locator": left["source_locator"],
                    "right_locator": right["source_locator"],
                }
            )
            findings.append(
                _build_finding_record(
                    run_id=run_id,
                    domain="cost",
                    severity=severity,
                    status=status,
                    title=title,
                    description=desc,
                    rule_or_method="nh753b_cost_reconciliation_v1",
                    sources=[src_a, src_b],
                    confidence=conf,
                    extraction_status=ext_status,
                    applicability_assumptions=(
                        f"Semantic category '{cat_l}' ({scope_l} scope) compared with "
                        f"abs_tolerance={abs_tolerance_cr} INR Cr, pct_tolerance={pct_tolerance:.2%}."
                    ),
                    suggested_action="Verify cost tables and reconcile figures across RECAP, PATSC PPTX, and Draft DPR.",
                    extra={
                        "category": cat_l,
                        "scope_level": scope_l,
                        "abs_delta_cr": abs_delta,
                        "pct_delta": round(pct_delta, 6),
                    },
                )
            )

    return {
        "comparisons": comparisons,
        "findings": findings,
    }
