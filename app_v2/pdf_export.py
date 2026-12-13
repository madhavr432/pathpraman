"""Deterministic local-only PDF export built from db.export_findings_json(run_id)."""
from __future__ import annotations

import io
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Image as RLImage, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from dpr_database_v2.backend.app.db.common import path_in

_NAVY = colors.HexColor("#102A43")
_SLATE_BG = colors.HexColor("#F4F6F8")
_ZEBRA_BG = colors.HexColor("#F8FAFC")
_GRID_CLR = colors.HexColor("#CBD5E1")

_HEX_UPLOAD_PREFIX_RE = re.compile(r"(?:uploads[/\\])?[a-f0-9]{16}_", re.IGNORECASE)
_FILENAME_UNDERSCORE_RE = re.compile(
    r"\b([A-Za-z0-9().,-]+(?:_[A-Za-z0-9().,-]+)+\.(?:pdf|xlsx|xls|pptx|kmz|kml|zip))\b",
    re.IGNORECASE,
)
_EXCEL_ERR_TOKEN_RE = re.compile(r"#(?:REF!|N/A|DIV/0!|VALUE!|NAME\?|NUM!|NULL!|SPILL!|CALC!)")
_CMP_METHOD_RE = re.compile(r"^comparison:CMP-[a-f0-9]+\b.*", re.IGNORECASE)
_ROW_LOC_RE = re.compile(r"\brow\s+(\d+)\b", re.IGNORECASE)
_SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2, "advisory": 3}

_METHOD_LABELS: dict[str, str] = {
    "nh753b_blank_appendix_v1": "Blank Appendix Detection",
    "nh753b_cost_reconciliation_v1": "Cost & RECAP Reconciliation",
    "nh753b_structure_count_reconciliation_v1": "Structure Count Reconciliation",
    "nh753b_pavement_traffic_reconciliation_v1": "Pavement & Traffic Reconciliation",
    "nh753b_alignment_length_reconciliation_v1": "Alignment Length Reconciliation",
    "nh753b_pptx_vs_kmz_length_v1": "PPTX vs KMZ Length Check",
    "nh753b_pptx_length_crosscheck_v1": "PPTX Internal Length Cross-Check",
    "nh753b_chainage_basis_guard_v1": "Cross-Basis Chainage Guard",
    "nh753b_kmz_alignment_v1": "KMZ Geometry Continuity Check",
    "nh753b_pdf_metadata_leak_v1": "PDF Metadata Hygiene Check",
    "nh753b_workbook_stale_name_v1": "Workbook Stale Template Check",
    "nh753b_pptx_stale_text_v1": "PPTX Stale Project Text Check",
    "cad_vlm_cropbox_large_raster_figure_v1": "CAD / Drawing VLM Visual Inspection",
    "cad_vlm_cropbox_v1": "CAD / Drawing VLM Inspection",
}

_STATUS_LABELS: dict[str, str] = {
    "confirmed_document_difference": "Confirmed Difference",
    "potential_discrepancy": "Potential Discrepancy",
    "needs_review": "Needs Review",
    "not_evaluated": "Not Evaluated",
    "matched": "Matched",
    "completed_with_warnings": "Completed with Warnings",
    "completed": "Completed",
    "present": "Present",
    "blank": "Blank Section",
    "missing": "Missing",
    "uncertain": "Uncertain",
    "pending": "Pending",
    "confirmed": "Confirmed",
    "declined": "Declined",
    "needs_info": "Needs Info",
}

_TIER_LABELS: dict[str, str] = {
    "tier_1": "Tier 1",
    "tier_2": "Tier 2",
    "tier_3": "Tier 3",
}

_SEVERITY_COLORS: dict[str, str] = {
    "critical": "#991B1B",
    "major": "#B45309",
    "minor": "#1E40AF",
    "advisory": "#475569",
}


class _NumberedCanvas(canvas.Canvas):
    """Canvas adding deterministic 'Page X of Y' and disclaimer footer."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#475569"))
        footer = (
            f"Page {self._pageNumber} of {total_pages} | "
            "Local Export Only — NO ENGINEERING APPROVAL (Officer Review Required)"
        )
        self.drawString(15 * mm, 10 * mm, footer)
        self.restoreState()


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    safe = escape("" if text is None else str(text))
    return Paragraph(safe, style)


def _humanize_filename(fname: str) -> str:
    stem, dot, ext = fname.rpartition(".")
    if not dot:
        return fname.replace("_", " ")
    cleaned = stem.replace("_-_", " - ").replace("_", " ")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return f"{cleaned}.{ext}"


def _clean_display_text(text: Any, *, humanize_files: bool = True) -> str:
    raw = "" if text is None else str(text).strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        raw = raw[1:-1]
    cleaned = _HEX_UPLOAD_PREFIX_RE.sub("", raw)
    if humanize_files:
        cleaned = _FILENAME_UNDERSCORE_RE.sub(lambda m: _humanize_filename(m.group(1)), cleaned)
    return cleaned


def _format_enum(value: Any, mapping: dict[str, str], *, default_title: bool = True) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "-"
    if key in mapping:
        return mapping[key]
    return key.replace("_", " ").title() if default_title else str(value)


def _format_method(method: Any) -> str:
    raw = str(method or "").strip()
    if not raw:
        return "-"
    if raw in _METHOD_LABELS:
        return _METHOD_LABELS[raw]
    if _CMP_METHOD_RE.match(raw):
        return "Registered Rule Evaluation"
    return raw.replace("_", " ")


def _truncate_text(text: str, limit: int = 220) -> str:
    norm = " ".join(text.split())
    if len(norm) <= limit:
        return norm
    return norm[: limit - 3].rstrip() + "..."


def _source_file_display(src: dict[str, Any]) -> str:
    raw_file = _clean_display_text(src.get("file") or "")
    if raw_file:
        return raw_file.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    loc = _clean_display_text(src.get("source_locator") or "")
    if ":" in loc:
        head = loc.split(":", 1)[0].strip()
        if "." in head:
            return head
    return ""


def _format_source_locator(src: dict[str, Any]) -> str:
    label_raw = str(src.get("source_label") or "source").strip().lower()
    label = {"source_a": "Source A", "source_b": "Source B", "supporting_rule": "Standard Ref"}.get(
        label_raw, label_raw.replace("_", " ").title()
    )
    fname = _source_file_display(src)
    loc_text = _clean_display_text(src.get("source_locator") or "")

    detail_parts: list[str] = []
    if src.get("sheet_name"):
        sheet = str(src["sheet_name"]).strip()
        if src.get("cell_ref"):
            detail_parts.append(f"{sheet}!{src['cell_ref']}")
        else:
            detail_parts.append(sheet)
    elif src.get("page_number") is not None:
        detail_parts.append(f"p.{src['page_number']}")
    elif src.get("slide_number") is not None:
        detail_parts.append(f"slide {src['slide_number']}")

    if loc_text:
        loc_body = loc_text
        if fname and loc_body.lower().startswith(fname.lower()):
            loc_body = loc_body[len(fname):].lstrip(": -")
        if src.get("page_number") is not None:
            pnum = str(src["page_number"])
            loc_body = re.sub(
                rf"^(?:page|p\.?)\s*{re.escape(pnum)}\b\s*(?:,\s*|\s*:\s*)?",
                "",
                loc_body,
                flags=re.IGNORECASE,
            ).strip()
            if loc_body.startswith("(") and loc_body.endswith(")"):
                loc_body = loc_body[1:-1].strip()
        if src.get("sheet_name"):
            sh = str(src["sheet_name"]).strip()
            cell = str(src.get("cell_ref") or "").strip()
            exact_sc = f"{sh}!{cell}" if cell else sh
            if loc_body.lower().startswith(exact_sc.lower()):
                loc_body = loc_body[len(exact_sc):].lstrip(" :,-")
        # Avoid repeating identical page/sheet info already extracted above.
        norm_existing = " ".join(detail_parts).lower()
        loc_low = loc_body.lower()
        if loc_body and not (
            norm_existing
            and (loc_low == norm_existing or "cropbox visual card" in loc_low)
        ):
            detail_parts.append(_truncate_text(loc_body, 90))

    location_str = " | ".join(detail_parts)
    if fname and location_str:
        main = f"{fname} ({location_str})"
    elif fname:
        main = fname
    elif location_str:
        main = location_str
    else:
        main = "-"

    ext_status = str(src.get("extraction_status") or "").strip().lower()
    badge = f" [{ext_status}]" if ext_status else ""
    return f"<b>{escape(label)}:</b> {escape(main)}{escape(badge)}"


def _embed_crop_flowable(run_root: Path | None, crop_rel: Any) -> RLImage | None:
    if run_root is None or not crop_rel:
        return None
    try:
        crop_file = path_in(run_root, str(crop_rel), exists=True)
        if crop_file.stat().st_size > 5 * 1024 * 1024:
            return None
        with PILImage.open(crop_file) as im:
            w, h = im.size
        if w <= 0 or h <= 0:
            return None
        max_w = 72 * mm
        max_h = 46 * mm
        scale = min(max_w / w, max_h / h)
        return RLImage(str(crop_file), width=w * scale, height=h * scale)
    except Exception:
        return None


def _load_pipeline_meta(run_root: Path | None) -> dict[str, Any]:
    if run_root is None:
        return {}
    mp_path = run_root / "extracted" / "master-pipeline.json"
    if not mp_path.is_file():
        return {}
    try:
        data = json.loads(mp_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _is_cached_excel_finding(f: dict[str, Any]) -> bool:
    method = str(f.get("rule_or_method") or "")
    title = str(f.get("title") or "")
    return "cost_cached_error_v1" in method or title.startswith("Cached spreadsheet error")


def _is_pending_chainage_guard(f: dict[str, Any]) -> bool:
    return (
        str(f.get("rule_or_method") or "") == "nh753b_chainage_basis_guard_v1"
        and str(f.get("review_status") or "pending").lower() == "pending"
    )


def _is_pending_bulk_rule_eval(f: dict[str, Any]) -> bool:
    return (
        bool(_CMP_METHOD_RE.match(str(f.get("rule_or_method") or "")))
        and str(f.get("review_status") or "pending").lower() == "pending"
    )


def _extract_excel_token(f: dict[str, Any]) -> str:
    sources = f.get("sources") or []
    candidates = [f.get("value_a"), f.get("title"), f.get("description")]
    for s in sources:
        candidates.append(s.get("extracted_value"))
    for item in candidates:
        if item is None:
            continue
        m = _EXCEL_ERR_TOKEN_RE.search(str(item))
        if m:
            return m.group(0)
    return "error"


def _group_cached_excel_findings(cached: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str, str], dict[str, Any]] = {}
    for f in cached:
        sources = f.get("sources") or []
        src0 = sources[0] if sources else {}
        loc = _clean_display_text(src0.get("source_locator") or "", humanize_files=False)
        sheet = str(src0.get("sheet_name") or "").strip()
        cell = str(src0.get("cell_ref") or "").strip()
        wb_name = _clean_display_text(src0.get("file") or "")
        if not wb_name and loc:
            wb_name = _clean_display_text(loc.split(":", 1)[0].strip())
        if not sheet and "!" in loc:
            after_colon = loc.split(":", 1)[-1].strip()
            if "!" in after_colon:
                sheet, maybe_cell = after_colon.split("!", 1)
                sheet = sheet.strip()
                if not cell:
                    cell = maybe_cell.strip()
        sheet_label = sheet or "Workbook Sheet"
        wb_label = wb_name or "Submitted Workbook"
        token = _extract_excel_token(f)
        key = (wb_label, sheet_label, token)
        bucket = buckets.get(key)
        if bucket is None:
            bucket = {
                "workbook": wb_label,
                "sheet": sheet_label,
                "token": token,
                "count": 0,
                "samples": [],
                "review_counts": Counter(),
            }
            buckets[key] = bucket
        bucket["count"] += 1
        bucket["review_counts"][str(f.get("review_status") or "pending")] += 1
        # Keep Sheet!Cell on first sample (e.g. BOQ!D2) and compact Cell refs afterwards.
        if cell:
            ref_str = f"{sheet_label}!{cell}" if not bucket["samples"] else cell
        else:
            ref_str = loc
        if ref_str and ref_str not in bucket["samples"] and len(bucket["samples"]) < 14:
            bucket["samples"].append(ref_str)
    return sorted(buckets.values(), key=lambda b: (-b["count"], b["workbook"], b["sheet"], b["token"]))


def _group_chainage_guard_findings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for f in items:
        sources = f.get("sources") or []
        src_a = _source_file_display(sources[0]) if len(sources) > 0 else "Source A"
        src_b = _source_file_display(sources[1]) if len(sources) > 1 else "Source B"
        val_a = str(f.get("value_a") or "Unknown")
        val_b = str(f.get("value_b") or "Unknown")
        key = (src_a, src_b, val_a, val_b)
        b = buckets.get(key)
        if b is None:
            b = {
                "source_a": src_a,
                "source_b": src_b,
                "basis_a": val_a,
                "basis_b": val_b,
                "severity": str(f.get("severity") or "major").lower(),
                "count": 0,
            }
            buckets[key] = b
        b["count"] += 1
    return sorted(buckets.values(), key=lambda x: (-x["count"], x["source_a"], x["source_b"]))


def _group_bulk_rule_findings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for f in items:
        sources = f.get("sources") or []
        src0 = sources[0] if sources else {}
        clause = str(f.get("code_clause_ref") or "Standard Rule")
        title = _clean_display_text(f.get("title") or "Registered rule evaluation")
        fname = _source_file_display(src0) or "Submitted File"
        sheet = str(src0.get("sheet_name") or "").strip()
        if not sheet:
            loc = _clean_display_text(src0.get("source_locator") or "", humanize_files=False)
            if "row " in loc.lower():
                sheet = loc.split(":", 1)[-1].split("row", 1)[0].strip()
        val_a = _clean_display_text(f.get("value_a") or "")
        key = (clause, title, fname, sheet, val_a)
        b = buckets.get(key)
        if b is None:
            b = {
                "clause": clause,
                "title": title,
                "file": fname,
                "sheet": sheet,
                "value": val_a,
                "severity": str(f.get("severity") or "advisory").lower(),
                "count": 0,
                "rows": [],
            }
            buckets[key] = b
        b["count"] += 1
        loc_raw = str(src0.get("source_locator") or "")
        m = _ROW_LOC_RE.search(loc_raw)
        if m:
            b["rows"].append(int(m.group(1)))
    return sorted(buckets.values(), key=lambda x: (-x["count"], x["clause"], x["file"], x["value"]))


def _compact_int_ranges(nums: list[int]) -> str:
    if not nums:
        return "-"
    uniq = sorted(set(nums))
    ranges: list[str] = []
    start = prev = uniq[0]
    for n in uniq[1:]:
        if n == prev + 1:
            prev = n
        else:
            ranges.append(str(start) if start == prev else f"{start}-{prev}")
            start = prev = n
    ranges.append(str(start) if start == prev else f"{start}-{prev}")
    if len(ranges) > 10:
        return ", ".join(ranges[:10]) + f" (+{len(ranges) - 10} more ranges)"
    return ", ".join(ranges)


def _navy_table_style(row_count: int) -> TableStyle:
    cmds: list[Any] = [
        ("GRID", (0, 0), (-1, -1), 0.5, _GRID_CLR),
        ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for idx in range(1, row_count):
        if idx % 2 == 0:
            cmds.append(("BACKGROUND", (0, idx), (-1, idx), _ZEBRA_BG))
    return TableStyle(cmds)


def _dedupe_warnings(warnings: list[Any]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for w in warnings:
        txt = _clean_display_text(w)
        if txt and txt not in seen:
            seen.add(txt)
            out.append(txt)
    return out


def render_findings_pdf(export_payload: dict[str, Any], *, run_root: Path | None = None) -> bytes:
    """Render a structured, officer-ready local PDF report from export_findings_json(run_id)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=17 * mm,
        invariant=1,
        title="NHAI DPR Review Findings Export",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ExportTitle",
        parent=styles["Heading1"],
        fontSize=15,
        leading=19,
        textColor=_NAVY,
        spaceAfter=5,
    )
    section_style = ParagraphStyle(
        "SectionHead",
        parent=styles["Heading2"],
        fontSize=11,
        leading=14,
        textColor=_NAVY,
        spaceBefore=6,
        spaceAfter=4,
        keepWithNext=True,
    )
    note_style = ParagraphStyle(
        "SectionNote",
        parent=styles["Normal"],
        fontSize=8.2,
        leading=10.5,
        textColor=colors.HexColor("#334155"),
        spaceAfter=4,
        keepWithNext=True,
    )
    notice_style = ParagraphStyle(
        "Notice",
        parent=styles["Normal"],
        fontSize=8.8,
        leading=11.5,
        textColor=colors.HexColor("#7F1D1D"),
        backColor=colors.HexColor("#FEF2F2"),
        borderPadding=6,
        spaceAfter=8,
    )
    body_style = ParagraphStyle("BodySmall", parent=styles["Normal"], fontSize=8.3, leading=11)
    bullet_style = ParagraphStyle("BulletSmall", parent=styles["Normal"], fontSize=8.0, leading=10.5)
    header_style = ParagraphStyle(
        "CellHead",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        fontName="Helvetica-Bold",
        textColor=colors.white,
    )
    meta_label_style = ParagraphStyle(
        "MetaLabel",
        parent=styles["Normal"],
        fontSize=8.4,
        leading=11,
        fontName="Helvetica-Bold",
        textColor=_NAVY,
    )

    run = export_payload.get("run", {})
    findings = export_payload.get("findings", [])
    completeness = export_payload.get("completeness", [])
    decisions = export_payload.get("officer_decisions", [])
    judgement = export_payload.get("judgement_checklist", [])
    pipeline_meta = _load_pipeline_meta(run_root)

    sev_counts = Counter(str(f.get("severity") or "advisory").lower() for f in findings)
    dom_counts = Counter(str(f.get("domain") or "general").lower() for f in findings)
    rev_counts = Counter(str(f.get("review_status") or "pending").lower() for f in findings)

    sev_summary = (
        f"Critical: {sev_counts.get('critical', 0)} | "
        f"Major: {sev_counts.get('major', 0)} | "
        f"Minor: {sev_counts.get('minor', 0)} | "
        f"Advisory: {sev_counts.get('advisory', 0)}"
    )
    review_summary = (
        f"Pending: {rev_counts.get('pending', 0)} | "
        f"Confirmed: {rev_counts.get('confirmed', 0)} | "
        f"Declined: {rev_counts.get('declined', 0)} | "
        f"Needs Info: {rev_counts.get('needs_info', 0)} "
        f"(Decisions Recorded: {len(decisions)})"
    )
    dom_summary = " | ".join(
        f"{k.replace('_', ' ').title()}: {v}" for k, v in dom_counts.most_common()
    ) or "None"

    story: list[Any] = [
        _p("NHAI DPR Review Platform — Findings & Evidence Export", title_style),
        _p(
            "NO ENGINEERING APPROVAL: Automated comparisons, extractions, and pending findings "
            "do not constitute IRC/engineering compliance approval. Independent verification and "
            "formal officer review are required.",
            notice_style,
        ),
    ]

    pkg_mode = str(run.get("package_mode") or "Unknown")
    meta_rows = [
        [_p("Run ID", meta_label_style), _p(run.get("run_id"), body_style)],
        [_p("Project Name", meta_label_style), _p(run.get("project_name"), body_style)],
        [_p("Package Mode", meta_label_style), _p(pkg_mode, body_style)],
        [_p("Run Status", meta_label_style), _p(_format_enum(run.get("status"), _STATUS_LABELS), body_style)],
        [
            _p("Executive Totals", meta_label_style),
            _p(
                f"Findings: {len(findings)} ({sev_summary}) | "
                f"Completeness Items: {len(completeness)} | Tier-3 Judgement Items: {len(judgement)}",
                body_style,
            ),
        ],
        [_p("Officer Review", meta_label_style), _p(review_summary, body_style)],
        [_p("Domains Covered", meta_label_style), _p(dom_summary, body_style)],
    ]
    meta_table = Table(meta_rows, colWidths=[38 * mm, 142 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, _GRID_CLR),
                ("BACKGROUND", (0, 0), (0, -1), _SLATE_BG),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    story.extend([meta_table, Spacer(1, 6)])

    # Extraction coverage & uncertainty disclosures
    p_counts = pipeline_meta.get("counts") or {}
    p_warnings = _dedupe_warnings(pipeline_meta.get("warnings") or [])
    if p_counts or p_warnings:
        cov_flowables: list[Any] = [_p("Extraction Coverage & Uncertainty Disclosures", section_style)]
        cov_bits = []
        if "pages" in p_counts:
            cov_bits.append(
                f"PDF Pages: {p_counts.get('pages', 0)} "
                f"(OCR processed: {p_counts.get('ocr_pages_processed', 0)}/{p_counts.get('ocr_pages_needed', 0)}, "
                f"CAD deferred: {p_counts.get('cad_deferred_pages', 0)})"
            )
        if "cad_flagged_pages" in p_counts:
            cov_bits.append(
                f"Visual Drawing Cards: {p_counts.get('vlm_pages_processed', 0)} VLM processed, "
                f"{p_counts.get('vlm_pages_deferred', 0)} deferred (of {p_counts.get('cad_flagged_pages', 0)} flagged)"
            )
        if "semantic_passages_discovered" in p_counts:
            cov_bits.append(
                f"Semantic Passages: {p_counts.get('semantic_passages_indexed', 0)} indexed / "
                f"{p_counts.get('semantic_passages_discovered', 0)} discovered "
                f"({p_counts.get('semantic_passages_deferred', 0)} deferred)"
            )
        if cov_bits:
            cov_flowables.append(_p(" | ".join(cov_bits), bullet_style))
        for w in p_warnings:
            cov_flowables.append(_p(f"- {w}", bullet_style))
        story.extend(cov_flowables)
        story.append(Spacer(1, 6))

    sec_num = 1

    # Package completeness upfront
    if completeness:
        comp_rows = [
            [
                _p("Category", header_style),
                _p("Required Document", header_style),
                _p("Status & Document Location", header_style),
            ]
        ]
        for item in completeness:
            status_raw = str(item.get("effective_status") or item.get("status") or "")
            status_lbl = _format_enum(status_raw, _STATUS_LABELS)
            loc_val = _clean_display_text(item.get("source_locator") or item.get("notes") or "-")
            clr = "#991B1B" if status_raw in ("missing", "blank") else "#0F766E" if status_raw == "present" else "#B45309"
            comp_rows.append(
                [
                    _p(str(item.get("category") or "").replace("_", " ").title(), body_style),
                    _p(item.get("required_document"), body_style),
                    Paragraph(
                        f"<b><font color='{clr}'>{escape(status_lbl)}</font></b> — {escape(loc_val)}",
                        body_style,
                    ),
                ]
            )
        comp_table = Table(comp_rows, colWidths=[38 * mm, 56 * mm, 86 * mm], repeatRows=1)
        comp_table.setStyle(_navy_table_style(len(comp_rows)))
        story.append(
            KeepTogether(
                [
                    _p(f"{sec_num}. Package Completeness & Blank/Missing Disclosures", section_style),
                    comp_table,
                    Spacer(1, 8),
                ]
            )
        )
        sec_num += 1

    # Tier-3 Engineering Judgement checklist kept cleanly with its heading
    if judgement:
        judg_rows = [
            [
                _p("Item ID & Category", header_style),
                _p("Review Area & Reference", header_style),
                _p("Officer Status", header_style),
            ]
        ]
        for j in judgement:
            dec = j.get("officer_decision") or {}
            status_lbl = _format_enum(dec.get("decision") or "pending", _STATUS_LABELS)
            if dec.get("reviewer"):
                status_lbl += f" ({dec['reviewer']})"
            cat = str(j.get("category") or "general").replace("_", " ").title()
            judg_rows.append(
                [
                    Paragraph(f"<b>{escape(str(j.get('item_id')))}</b><br/>{escape(cat)}", body_style),
                    _p(f"{j.get('title')} [{_clean_display_text(j.get('source_ref') or '-')}]", body_style),
                    _p(status_lbl, body_style),
                ]
            )
        judg_table = Table(judg_rows, colWidths=[40 * mm, 102 * mm, 38 * mm], repeatRows=1)
        judg_table.setStyle(_navy_table_style(len(judg_rows)))
        story.append(
            KeepTogether(
                [
                    _p(f"{sec_num}. Tier-3 Engineering Judgement Checklist (Human Authority Required)", section_style),
                    judg_table,
                    Spacer(1, 8),
                ]
            )
        )
        sec_num += 1

    # Partition findings into focused priority items vs repetitive bulk tables
    cached_excel = [f for f in findings if _is_cached_excel_finding(f)]
    chainage_guards = [f for f in findings if not _is_cached_excel_finding(f) and _is_pending_chainage_guard(f)]
    bulk_rules = [
        f
        for f in findings
        if not _is_cached_excel_finding(f)
        and not _is_pending_chainage_guard(f)
        and _is_pending_bulk_rule_eval(f)
    ]
    priority_findings = sorted(
        [
            f
            for f in findings
            if not _is_cached_excel_finding(f)
            and not _is_pending_chainage_guard(f)
            and not _is_pending_bulk_rule_eval(f)
        ],
        key=lambda f: (
            _SEVERITY_ORDER.get(str(f.get("severity") or "advisory").lower(), 9),
            str(f.get("domain") or ""),
            str(f.get("finding_id") or ""),
        ),
    )

    story.append(
        _p(
            f"{sec_num}. Priority Engineering, Completeness, Cost, Structure & Visual Findings ({len(priority_findings)})",
            section_style,
        )
    )
    sec_num += 1

    if not priority_findings:
        msg = (
            "No non-grouped priority discrepancies; see subsequent grouped sections."
            if (cached_excel or chainage_guards or bulk_rules)
            else "No findings persisted for this run."
        )
        story.append(_p(msg, body_style))
        story.append(Spacer(1, 6))
    else:
        table_data = [
            [
                _p("Finding ID / Title / Domain", header_style),
                _p("Severity & Status", header_style),
                _p("Evidence Locators, Values & Action", header_style),
            ]
        ]
        embedded_crops = 0
        for f in priority_findings:
            sev_raw = str(f.get("severity") or "advisory").lower()
            sev_clr = _SEVERITY_COLORS.get(sev_raw, "#475569")
            clause_line = (
                f"<br/><b>Clause:</b> {escape(str(f['code_clause_ref']))}"
                if f.get("code_clause_ref")
                else ""
            )
            col1 = (
                f"<font size='7.2' color='#334155'><b>{escape(str(f.get('finding_id')))}</b></font><br/>"
                f"<b>{escape(_clean_display_text(f.get('title')))}</b><br/>"
                f"Domain: {escape(str(f.get('domain') or '').replace('_', ' ').title())} | "
                f"Check: {escape(_format_method(f.get('rule_or_method')))}"
                f"{clause_line}"
            )
            col2 = (
                f"Severity: <b><font color='{sev_clr}'>{escape(sev_raw.upper())}</font></b><br/>"
                f"Tier: {escape(_format_enum(f.get('tier'), _TIER_LABELS))}<br/>"
                f"Status: {escape(_format_enum(f.get('status'), _STATUS_LABELS))}<br/>"
                f"Review: <b>{escape(_format_enum(f.get('review_status'), _STATUS_LABELS))}</b>"
            )
            sources = f.get("sources") or []
            loc_lines = [_format_source_locator(s) for s in sources]

            val_a = _clean_display_text(f.get("value_a")) if f.get("value_a") is not None else ""
            val_b = _clean_display_text(f.get("value_b")) if f.get("value_b") is not None else ""
            if val_a or val_b:
                val_a_disp = _truncate_text(val_a, 220) if val_a else "-"
                if val_b:
                    val_b_disp = _truncate_text(val_b, 220)
                    loc_lines.append(f"<b>Values:</b> A = {escape(val_a_disp)} | B = {escape(val_b_disp)}")
                else:
                    loc_lines.append(f"<b>Extracted Value:</b> {escape(val_a_disp)}")

            if f.get("suggested_action"):
                loc_lines.append(f"<b>Action:</b> {escape(_clean_display_text(f.get('suggested_action')))}")

            col3 = "<br/>".join(loc_lines) if loc_lines else "No source locators attached."
            col3_cell: Any = Paragraph(col3, body_style)
            if f.get("evidence_crop_path") and embedded_crops < 25:
                thumb = _embed_crop_flowable(run_root, f.get("evidence_crop_path"))
                if thumb is not None:
                    embedded_crops += 1
                    col3_cell = [Paragraph(col3, body_style), Spacer(1, 3), thumb]
            table_data.append(
                [
                    Paragraph(col1, body_style),
                    Paragraph(col2, body_style),
                    col3_cell,
                ]
            )

        findings_table = Table(
            table_data,
            colWidths=[64 * mm, 34 * mm, 82 * mm],
            repeatRows=1,
        )
        findings_table.setStyle(_navy_table_style(len(table_data)))
        story.extend([findings_table, Spacer(1, 8)])

    # Section: Blocked Cross-Basis Chainage Checks (Grouped)
    if chainage_guards:
        cg_groups = _group_chainage_guard_findings(chainage_guards)
        story.append(
            _p(
                f"{sec_num}. Blocked Cross-Basis Chainage Checks — Grouped Summary ({len(chainage_guards)} checks across {len(cg_groups)} document pairs)",
                section_style,
            )
        )
        sec_num += 1
        story.append(
            _p(
                "Cross-basis comparisons are withheld (Status: Not Evaluated) until verified Appendix A-IV Existing-to-Design chainage mapping is provided.",
                note_style,
            )
        )
        cg_rows = [
            [
                _p("Document Pair Compared", header_style),
                _p("Chainage Bases", header_style),
                _p("Checks & Status", header_style),
            ]
        ]
        for g in cg_groups:
            cg_rows.append(
                [
                    Paragraph(
                        f"<b>A:</b> {escape(g['source_a'])}<br/><b>B:</b> {escape(g['source_b'])}",
                        body_style,
                    ),
                    _p(f"{g['basis_a']} vs {g['basis_b']}", body_style),
                    Paragraph(
                        f"<b>{g['count']} check(s)</b> — Not Evaluated (Pending)",
                        body_style,
                    ),
                ]
            )
        cg_table = Table(cg_rows, colWidths=[88 * mm, 42 * mm, 50 * mm], repeatRows=1)
        cg_table.setStyle(_navy_table_style(len(cg_rows)))
        story.extend([cg_table, Spacer(1, 8)])

    # Section: Registered Rule Evaluations (Grouped)
    if bulk_rules:
        rule_groups = _group_bulk_rule_findings(bulk_rules)
        story.append(
            _p(
                f"{sec_num}. Registered IRC / MoRTH Rule Evaluations — Grouped Summary ({len(bulk_rules)} evaluations across {len(rule_groups)} groups)",
                section_style,
            )
        )
        sec_num += 1
        story.append(
            _p(
                "Repetitive per-row deterministic rule checks are grouped below by IRC/MoRTH clause, source sheet, and observed value.",
                note_style,
            )
        )
        rg_rows = [
            [
                _p("Clause & Source Workbook", header_style),
                _p("Observed Value / Count", header_style),
                _p("Row Locations & Officer Action", header_style),
            ]
        ]
        for g in rule_groups:
            loc_str = f"Sheet: {g['sheet']} | " if g["sheet"] else ""
            loc_str += f"Rows: {_compact_int_ranges(g['rows'])}" if g["rows"] else f"{g['count']} items"
            rg_rows.append(
                [
                    Paragraph(
                        f"<b>{escape(g['clause'])}</b><br/>{escape(g['file'])}",
                        body_style,
                    ),
                    Paragraph(
                        f"<b>Value: {escape(g['value'] or '-')}</b><br/>{g['count']} row(s) | {escape(g['severity'].upper())}",
                        body_style,
                    ),
                    Paragraph(
                        f"{escape(loc_str)}<br/>Review: Pending — Verify geometric/schedule basis before deciding.",
                        body_style,
                    ),
                ]
            )
        rg_table = Table(rg_rows, colWidths=[64 * mm, 38 * mm, 78 * mm], repeatRows=1)
        rg_table.setStyle(_navy_table_style(len(rg_rows)))
        story.extend([rg_table, Spacer(1, 8)])

    # Section: Cached Spreadsheet Formula Errors (Grouped)
    if cached_excel:
        grouped = _group_cached_excel_findings(cached_excel)
        story.append(
            _p(
                f"{sec_num}. Cached Spreadsheet Formula Errors — Grouped Summary ({len(cached_excel)} cell findings across {len(grouped)} sheet/error groups)",
                section_style,
            )
        )
        story.append(
            _p(
                "Note: Repetitive Cached spreadsheet error cells are grouped below by workbook, sheet, and Excel error token for readability. "
                "Full per-cell finding IDs and JSON audit records remain available in export/json.",
                note_style,
            )
        )
        ex_rows = [
            [
                _p("Workbook & Sheet", header_style),
                _p("Error / Count", header_style),
                _p("Sample Cell Locators & Officer Review", header_style),
            ]
        ]
        for g in grouped:
            rev_summary = ", ".join(
                f"{_format_enum(k, _STATUS_LABELS)}: {v}" for k, v in sorted(g["review_counts"].items())
            )
            samples_txt = ", ".join(g["samples"])
            if g["count"] > len(g["samples"]):
                samples_txt += f" (+{g['count'] - len(g['samples'])} more cells)"
            ex_rows.append(
                [
                    Paragraph(
                        f"<b>{escape(g['workbook'])}</b><br/>Sheet: {escape(g['sheet'])}",
                        body_style,
                    ),
                    Paragraph(
                        f"<b>{escape(g['token'])}</b><br/>{g['count']} cell(s)",
                        body_style,
                    ),
                    Paragraph(
                        f"Cells: {escape(samples_txt)}<br/>Review: {escape(rev_summary)}",
                        body_style,
                    ),
                ]
            )
        ex_table = Table(ex_rows, colWidths=[58 * mm, 34 * mm, 88 * mm], repeatRows=1)
        ex_table.setStyle(_navy_table_style(len(ex_rows)))
        story.append(ex_table)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
