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
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from dpr_database_v2.backend.app.db.common import path_in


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
        self.setFillColor(colors.HexColor("#444444"))
        footer = (
            f"Page {self._pageNumber} of {total_pages} | "
            "Local Export Only — NO ENGINEERING APPROVAL (Officer Review Required)"
        )
        self.drawString(15 * mm, 10 * mm, footer)
        self.restoreState()


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    safe = escape("" if text is None else str(text))
    return Paragraph(safe, style)


_HEX_UPLOAD_PREFIX_RE = re.compile(r"(?:uploads[/\\])?[a-f0-9]{16}_", re.IGNORECASE)
_EXCEL_ERR_TOKEN_RE = re.compile(r"#(?:REF!|N/A|DIV/0!|VALUE!|NAME\?|NUM!|NULL!|SPILL!|CALC!)")
_SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2, "advisory": 3}


def _clean_display_text(text: Any) -> str:
    raw = "" if text is None else str(text)
    return _HEX_UPLOAD_PREFIX_RE.sub("", raw)


def _format_source_locator(src: dict[str, Any]) -> str:
    parts = [str(src.get("source_label") or "source")]
    if src.get("file"):
        parts.append(f"file={_clean_display_text(src['file'])}")
    loc_bits = []
    if src.get("page_number") is not None:
        loc_bits.append(f"page {src['page_number']}")
    if src.get("sheet_name"):
        sheet = f"sheet {src['sheet_name']}"
        if src.get("cell_ref"):
            sheet += f"!{src['cell_ref']}"
        loc_bits.append(sheet)
    if src.get("slide_number") is not None:
        loc_bits.append(f"slide {src['slide_number']}")
    if src.get("source_locator"):
        loc_bits.append(_clean_display_text(src["source_locator"]))
    if loc_bits:
        parts.append(" | ".join(loc_bits))
    if src.get("extraction_status"):
        parts.append(f"[{src['extraction_status']}]")
    if src.get("evidence_relative_path"):
        parts.append(f"crop={src['evidence_relative_path']}")
    return "; ".join(parts)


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
        max_w = 74 * mm
        max_h = 48 * mm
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
        loc = _clean_display_text(src0.get("source_locator") or "")
        sheet = str(src0.get("sheet_name") or "").strip()
        cell = str(src0.get("cell_ref") or "").strip()
        wb_name = _clean_display_text(src0.get("file") or "")
        if not wb_name and loc:
            wb_name = loc.split(":", 1)[0].strip()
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
        ref_str = f"{sheet_label}!{cell}" if cell else loc
        if ref_str and ref_str not in bucket["samples"] and len(bucket["samples"]) < 12:
            bucket["samples"].append(ref_str)
    return sorted(buckets.values(), key=lambda b: (-b["count"], b["workbook"], b["sheet"], b["token"]))


def _default_table_style() -> TableStyle:
    return TableStyle(
        [
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef5")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
    )


def render_findings_pdf(export_payload: dict[str, Any], *, run_root: Path | None = None) -> bytes:
    """Render a structured, officer-ready local PDF report from export_findings_json(run_id)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
        invariant=1,
        title="NHAI DPR Review Findings Export",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ExportTitle", parent=styles["Heading1"], fontSize=14, leading=18, spaceAfter=6
    )
    section_style = ParagraphStyle(
        "SectionHead", parent=styles["Heading2"], fontSize=11, leading=14, spaceBefore=6, spaceAfter=4
    )
    notice_style = ParagraphStyle(
        "Notice",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#7a1c1c"),
        backColor=colors.HexColor("#fdf2f2"),
        borderPadding=6,
        spaceAfter=8,
    )
    body_style = ParagraphStyle("BodySmall", parent=styles["Normal"], fontSize=8.5, leading=11)
    header_style = ParagraphStyle(
        "CellHead", parent=styles["Normal"], fontSize=8.5, leading=11, fontName="Helvetica-Bold"
    )

    run = export_payload.get("run", {})
    findings = export_payload.get("findings", [])
    completeness = export_payload.get("completeness", [])
    decisions = export_payload.get("officer_decisions", [])
    judgement = export_payload.get("judgement_checklist", [])
    pipeline_meta = _load_pipeline_meta(run_root)

    sev_counts = Counter(str(f.get("severity") or "advisory").lower() for f in findings)
    dom_counts = Counter(str(f.get("domain") or "general").lower() for f in findings)
    sev_summary = (
        f"Critical: {sev_counts.get('critical', 0)} | "
        f"Major: {sev_counts.get('major', 0)} | "
        f"Minor: {sev_counts.get('minor', 0)} | "
        f"Advisory: {sev_counts.get('advisory', 0)}"
    )
    dom_summary = ", ".join(f"{k}: {v}" for k, v in dom_counts.most_common()) or "None"

    story: list[Any] = [
        _p("NHAI DPR Review Platform — Findings & Evidence Export", title_style),
        _p(
            "NO ENGINEERING APPROVAL: Automated comparisons, extractions, and pending findings "
            "do not constitute IRC/engineering compliance approval. Independent verification and "
            "formal officer review are required.",
            notice_style,
        ),
    ]

    meta_rows = [
        [_p("Run ID", header_style), _p(run.get("run_id"), body_style)],
        [_p("Project Name", header_style), _p(run.get("project_name"), body_style)],
        [_p("Package Mode", header_style), _p(run.get("package_mode"), body_style)],
        [_p("Run Status", header_style), _p(run.get("status"), body_style)],
        [
            _p("Executive Totals", header_style),
            _p(
                f"Findings: {len(findings)} ({sev_summary}) | Officer Decisions: {len(decisions)} | "
                f"Completeness Items: {len(completeness)} | Tier-3 Judgement Items: {len(judgement)}",
                body_style,
            ),
        ],
        [_p("Domains Covered", header_style), _p(dom_summary, body_style)],
    ]
    meta_table = Table(meta_rows, colWidths=[38 * mm, 142 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f4f6f8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.extend([meta_table, Spacer(1, 8)])

    # Processing coverage & uncertainty disclosures
    p_counts = pipeline_meta.get("counts") or {}
    p_warnings = pipeline_meta.get("warnings") or []
    if p_counts or p_warnings:
        story.append(_p("Extraction Coverage & Uncertainty Disclosures", section_style))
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
            story.append(_p(" | ".join(cov_bits), body_style))
        for w in p_warnings:
            story.append(_p(f"• {_clean_display_text(w)}", body_style))
        story.append(Spacer(1, 6))

    # Completeness upfront for officer review
    if completeness:
        story.append(_p("1. Package Completeness & Blank/Missing Disclosures", section_style))
        comp_rows = [[_p("Category", header_style), _p("Required Document", header_style), _p("Status / Locator", header_style)]]
        for item in completeness:
            status_val = item.get("effective_status") or item.get("status")
            loc_val = _clean_display_text(item.get("source_locator") or item.get("notes") or "-")
            comp_rows.append(
                [
                    _p(item.get("category"), body_style),
                    _p(item.get("required_document"), body_style),
                    _p(f"{status_val} ({loc_val})", body_style),
                ]
            )
        comp_table = Table(comp_rows, colWidths=[38 * mm, 64 * mm, 78 * mm], repeatRows=1)
        comp_table.setStyle(_default_table_style())
        story.extend([comp_table, Spacer(1, 8)])

    # Tier-3 Engineering Judgement checklist upfront
    if judgement:
        story.append(_p("2. Tier-3 Engineering Judgement Checklist (Human Authority Required)", section_style))
        judg_rows = [[_p("Item ID / Category", header_style), _p("Review Area & Reference", header_style), _p("Officer Status", header_style)]]
        for j in judgement:
            dec = j.get("officer_decision") or {}
            status_txt = dec.get("decision") or "pending"
            if dec.get("reviewer"):
                status_txt += f" by {dec['reviewer']}"
            judg_rows.append(
                [
                    _p(f"{j.get('item_id')} ({j.get('category', 'general')})", body_style),
                    _p(f"{j.get('title')} [{j.get('source_ref') or '-'}]", body_style),
                    _p(status_txt, body_style),
                ]
            )
        judg_table = Table(judg_rows, colWidths=[45 * mm, 92 * mm, 43 * mm], repeatRows=1)
        judg_table.setStyle(_default_table_style())
        story.extend([judg_table, Spacer(1, 8)])

    # Partition findings so priority engineering/IRC/visual findings are never buried under repetitive Excel cells
    cached_excel = [f for f in findings if _is_cached_excel_finding(f)]
    priority_findings = sorted(
        [f for f in findings if not _is_cached_excel_finding(f)],
        key=lambda f: (
            _SEVERITY_ORDER.get(str(f.get("severity") or "advisory").lower(), 9),
            str(f.get("domain") or ""),
            str(f.get("finding_id") or ""),
        ),
    )

    story.append(
        _p(
            f"3. Priority Engineering, Completeness, Hygiene, Standards & Visual Findings ({len(priority_findings)})",
            section_style,
        )
    )
    if not priority_findings:
        if cached_excel:
            story.append(_p("No non-Excel priority discrepancies; see Section 4 for grouped cached Excel errors.", body_style))
        else:
            story.append(_p("No findings persisted for this run.", body_style))
    else:
        table_data = [
            [
                _p("Finding / Clause / Method", header_style),
                _p("Severity / Tier / Review", header_style),
                _p("Evidence Locators & Action", header_style),
            ]
        ]
        embedded_crops = 0
        for f in priority_findings:
            clause_line = (
                f"<br/>Clause: {escape(str(f['code_clause_ref']))}"
                if f.get("code_clause_ref")
                else ""
            )
            col1 = (
                f"<b>{escape(str(f.get('finding_id')))}</b><br/>"
                f"{escape(_clean_display_text(f.get('title')))}<br/>"
                f"Domain: {escape(str(f.get('domain')))}<br/>"
                f"Method: {escape(str(f.get('rule_or_method')))}"
                f"{clause_line}"
            )
            col2 = (
                f"Severity: <b>{escape(str(f.get('severity')))}</b><br/>"
                f"Tier: {escape(str(f.get('tier')))}<br/>"
                f"Status: {escape(str(f.get('status')))}<br/>"
                f"Officer Review: {escape(str(f.get('review_status')))}"
            )
            sources = f.get("sources") or []
            loc_lines = [escape(_format_source_locator(s)) for s in sources]
            if f.get("value_a") is not None or f.get("value_b") is not None:
                loc_lines.append(
                    f"Values: A={escape(_clean_display_text(f.get('value_a')))} | B={escape(_clean_display_text(f.get('value_b')))}"
                )
            if f.get("suggested_action"):
                loc_lines.append(f"Action: {escape(_clean_display_text(f.get('suggested_action')))}")
            if f.get("evidence_crop_path"):
                loc_lines.append(f"Primary Crop: {escape(str(f.get('evidence_crop_path')))}")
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
            colWidths=[58 * mm, 38 * mm, 84 * mm],
            repeatRows=1,
        )
        findings_table.setStyle(_default_table_style())
        story.extend([findings_table, Spacer(1, 8)])

    if cached_excel:
        grouped = _group_cached_excel_findings(cached_excel)
        story.append(
            _p(
                f"4. Cached Spreadsheet Formula Errors — Grouped Summary ({len(cached_excel)} cell findings across {len(grouped)} sheet/error groups)",
                section_style,
            )
        )
        story.append(
            _p(
                "Note: Repetitive Cached spreadsheet error cells are grouped below by workbook, sheet, and Excel error token for readability. "
                "Full per-cell finding IDs and JSON audit records remain available in export/json.",
                body_style,
            )
        )
        story.append(Spacer(1, 4))
        ex_rows = [
            [
                _p("Workbook & Sheet", header_style),
                _p("Error / Count", header_style),
                _p("Sample Cell Locators & Officer Review Status", header_style),
            ]
        ]
        for g in grouped:
            rev_summary = ", ".join(f"{k}: {v}" for k, v in sorted(g["review_counts"].items()))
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
                        f"Cells: {escape(samples_txt)}<br/>Officer Review: {escape(rev_summary)}",
                        body_style,
                    ),
                ]
            )
        ex_table = Table(ex_rows, colWidths=[58 * mm, 34 * mm, 88 * mm], repeatRows=1)
        ex_table.setStyle(_default_table_style())
        story.append(ex_table)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
