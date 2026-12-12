"""Deterministic local-only PDF export built from db.export_findings_json(run_id)."""
from __future__ import annotations

import io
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


def _format_source_locator(src: dict[str, Any]) -> str:
    parts = [str(src.get("source_label") or "source")]
    if src.get("file"):
        parts.append(f"file={src['file']}")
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
        loc_bits.append(str(src["source_locator"]))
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


def render_findings_pdf(export_payload: dict[str, Any], *, run_root: Path | None = None) -> bytes:
    """Render a deterministic local PDF report from export_findings_json(run_id)."""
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
            _p("Counts", header_style),
            _p(
                f"Findings: {len(findings)} | Officer Decisions: {len(decisions)} | "
                f"Completeness Items: {len(completeness)} | Tier-3 Judgement Items: {len(judgement)}",
                body_style,
            ),
        ],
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

    if not findings:
        story.append(_p("No findings persisted for this run.", body_style))
    else:
        table_data = [
            [
                _p("Finding / Method", header_style),
                _p("Severity / Tier / Review", header_style),
                _p("Evidence Locators & Values", header_style),
            ]
        ]
        embedded_crops = 0
        for f in findings:
            col1 = (
                f"<b>{escape(str(f.get('finding_id')))}</b><br/>"
                f"{escape(str(f.get('title')))}<br/>"
                f"Domain: {escape(str(f.get('domain')))}<br/>"
                f"Method: {escape(str(f.get('rule_or_method')))}"
            )
            col2 = (
                f"Severity: {escape(str(f.get('severity')))}<br/>"
                f"Tier: {escape(str(f.get('tier')))}<br/>"
                f"Status: {escape(str(f.get('status')))}<br/>"
                f"Officer Review: {escape(str(f.get('review_status')))}"
            )
            sources = f.get("sources") or []
            loc_lines = [escape(_format_source_locator(s)) for s in sources]
            if f.get("value_a") is not None or f.get("value_b") is not None:
                loc_lines.append(
                    f"Values: A={escape(str(f.get('value_a')))} | B={escape(str(f.get('value_b')))}"
                )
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
            colWidths=[54 * mm, 42 * mm, 84 * mm],
            repeatRows=1,
        )
        findings_table.setStyle(
            TableStyle(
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
        )
        story.append(findings_table)

    if completeness:
        story.extend([Spacer(1, 10), _p("Package Completeness & Blank/Missing Disclosures", header_style), Spacer(1, 4)])
        comp_rows = [[_p("Category", header_style), _p("Required Document", header_style), _p("Status / Locator", header_style)]]
        for item in completeness:
            status_val = item.get("effective_status") or item.get("status")
            loc_val = item.get("source_locator") or item.get("notes") or "-"
            comp_rows.append(
                [
                    _p(item.get("category"), body_style),
                    _p(item.get("required_document"), body_style),
                    _p(f"{status_val} ({loc_val})", body_style),
                ]
            )
        comp_table = Table(comp_rows, colWidths=[38 * mm, 64 * mm, 78 * mm], repeatRows=1)
        comp_table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(comp_table)

    if judgement:
        story.extend([Spacer(1, 10), _p("Tier-3 Engineering Judgement Checklist (Human Authority Required)", header_style), Spacer(1, 4)])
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
        judg_table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9eef5")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(judg_table)

    doc.build(story, canvasmaker=_NumberedCanvas)
    return buf.getvalue()
