"""Offline unit tests for NH-753B Tier-1 deterministic hygiene & alignment scanners."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from unittest.mock import patch

from geographiclib.geodesic import Geodesic
import openpyxl
from openpyxl.styles import PatternFill
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from dpr_database_v2.backend.app.db.models import Finding, Source
from dpr_database_v2.backend.app.db.nh753b_hygiene import (
    VALID_CHAINAGE_BASES,
    VALID_SEVERITIES,
    check_completeness_package,
    parse_kmz_alignment,
    scan_pdf_metadata_leaks,
    scan_pptx_deck,
    scan_workbook_hygiene,
)


def _assert_valid_findings(result: dict) -> None:
    for item in result["findings"]:
        finding = Finding.model_validate(item["finding"])
        assert finding.severity in VALID_SEVERITIES
        assert finding.severity != "moderate"
        assert finding.tier == "tier_1"
        sources = [Source.model_validate(src) for src in item["sources"]]
        assert sources
        assert all(src.source_locator for src in sources)


def _make_pdf_with_metadata(
    pages: list[str],
    *,
    title: str | None = None,
    subject: str | None = None,
) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(500.0, 400.0))
    for page_text in pages:
        y = 350.0
        for line in page_text.splitlines() or [""]:
            c.drawString(36.0, y, line)
            y -= 14.0
        c.showPage()
    c.save()

    reader = PdfReader(io.BytesIO(buf.getvalue()))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    meta: dict[str, str] = {}
    if title is not None:
        meta["/Title"] = title
    if subject is not None:
        meta["/Subject"] = subject
    if meta:
        writer.add_metadata(meta)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_scan_pdf_metadata_leaks_flags_all_stale_terms_as_minor() -> None:
    pdf_bytes = _make_pdf_with_metadata(
        pages=[
            "NH-753B DPR Cover\nTemplate copied from NH-20 Bijni Mandi section and Sesa Bridge.",
            "Page 2 mentions NH-753B only.",
        ],
        title="Pipli - Bhavnagar Four Laning Template",
        subject="NH-27 East-West Corridor Reference",
    )

    res = scan_pdf_metadata_leaks(pdf_bytes, "NH753B_Main_DPR.pdf")
    _assert_valid_findings(res)

    assert res["encrypted"] is False
    assert res["page_count"] == 2
    found_terms = {leak["term"] for leak in res["leaks"]}
    assert found_terms == {"Pipli", "Bhavnagar", "NH-20", "Bijni", "Mandi", "NH-27", "Sesa Bridge"}
    assert all(f["severity"] == "minor" for f in res["findings"])

    locators = {f["source_locator"] for f in res["findings"]}
    assert "NH753B_Main_DPR.pdf: metadata /Title" in locators
    assert "NH753B_Main_DPR.pdf: metadata /Subject" in locators
    assert "NH753B_Main_DPR.pdf: page 1" in locators


def test_scan_pdf_metadata_leaks_clean_pdf_has_no_leaks() -> None:
    pdf_bytes = _make_pdf_with_metadata(
        pages=["NH-753B Morshi to Chandur Bazar Four Laning DPR"],
        title="NH-753B Final DPR",
        subject="Package-II Highway Upgradation",
    )
    res = scan_pdf_metadata_leaks(pdf_bytes, "clean_dpr.pdf")
    assert res["leaks"] == []
    assert res["findings"] == []


def test_scan_pptx_deck_detects_stale_text_and_length_mismatch() -> None:
    prs = Presentation()
    blank_layout = prs.slide_layouts[6]

    slide1 = prs.slides.add_slide(blank_layout)
    tb1 = slide1.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    tb1.text_frame.text = "NH-753B Executive Summary — Total Project Length: 56.230 km"
    slide1.notes_slide.notes_text_frame.text = "Template adapted from NH-20 corridor."

    slide2 = prs.slides.add_slide(blank_layout)
    table_shape = slide2.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(6), Inches(1.5))
    table = table_shape.table
    table.cell(0, 0).text = "Section"
    table.cell(0, 1).text = "Design Length"
    table.cell(1, 0).text = "Main Alignment (ref Bijni template)"
    table.cell(1, 1).text = "56.355 km"

    buf = io.BytesIO()
    prs.save(buf)

    res = scan_pptx_deck(buf.getvalue(), "NH753B_Executive_Deck.pptx")
    _assert_valid_findings(res)

    assert res["slide_count"] == 2
    assert {leak["term"] for leak in res["leaks"]} == {"NH-20", "Bijni"}
    assert res["distinct_lengths_km"] == [56.23, 56.355]

    minor_findings = [f for f in res["findings"] if f["severity"] == "minor"]
    major_findings = [f for f in res["findings"] if f["severity"] == "major"]
    assert len(minor_findings) == 2
    assert len(major_findings) == 1
    mismatch = major_findings[0]
    assert mismatch["finding"]["status"] == "confirmed_document_difference"
    assert len(mismatch["sources"]) == 2
    assert mismatch["sources"][0]["extracted_value"] == "56.230 km"
    assert mismatch["sources"][1]["extracted_value"] == "56.355 km"


def test_scan_workbook_hygiene_sparse_visible_hidden_recap_and_curves() -> None:
    wb = openpyxl.Workbook()
    ws_vis = wb.active
    ws_vis.title = "RECAP (HAM)"
    ws_vis["A1"] = "Item"
    ws_vis["B1"] = "Amount (Cr)"
    ws_vis["A2"] = "Civil Cost"
    ws_vis["B2"] = 842.50
    ws_vis["A3"] = "Grand Total"
    ws_vis["B3"] = 1025.75
    ws_vis["C3"] = "#REF!"
    ws_vis["D4"] = "Copied from Sesa Bridge and Pipli estimate"
    # Sparse formatted empty tail cell at row 100,000 must be skipped efficiently via ws._cells
    ws_vis["A100000"].number_format = "0.00"
    ws_vis["A100000"].fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")

    ws_hidden = wb.create_sheet("Hidden_Calc")
    ws_hidden.sheet_state = "hidden"
    ws_hidden["A1"] = "#DIV/0!"
    ws_hidden["B2"] = "#N/A"
    ws_hidden["C3"] = "Legacy NH-27 Bhavnagar link"

    ws_very_hidden = wb.create_sheet("RECAP (EPC)")
    ws_very_hidden.sheet_state = "veryHidden"
    ws_very_hidden["A1"] = "Estimated Project Cost (EPC)"
    ws_very_hidden["B1"] = 910.20
    ws_very_hidden["C1"] = "#VALUE!"
    ws_very_hidden["D1"] = "#NAME?"

    ws_curve = wb.create_sheet("Curve Reports")
    ws_curve["A1"] = "Curve Type"
    ws_curve["B1"] = "Chainage"
    ws_curve["C1"] = "Radius (m)"
    ws_curve["D1"] = "Design Speed (kmph)"
    ws_curve["E1"] = "Basis"
    ws_curve["A2"] = "HCR-1"
    ws_curve["B2"] = 120500
    ws_curve["C2"] = 450
    ws_curve["D2"] = 100
    ws_curve["E2"] = "Design"
    ws_curve["A3"] = "VCR-1"
    ws_curve["B3"] = 125400
    ws_curve["C3"] = 3000
    ws_curve["D3"] = 100
    ws_curve["E3"] = "Existing"

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    res = scan_workbook_hygiene(xlsx_bytes, "NH753B_Cost_And_Curves.xlsx", libreoffice_recalc=False)
    _assert_valid_findings(res)

    assert res["recalc_status"] == "not_requested"
    assert res["sheet_count"] == 4

    vis_stats = next(s for s in res["sheets"] if s["sheet_name"] == "RECAP (HAM)")
    assert vis_stats["is_hidden"] is False
    # Sparse cell count is tiny (<20), proving 100,000 rows were not materialized
    assert vis_stats["sparse_cell_count"] < 20

    err_literals = {(e["sheet_name"], e["error_literal"], e["is_hidden"]) for e in res["errors"]}
    assert ("RECAP (HAM)", "#REF!", False) in err_literals
    assert ("Hidden_Calc", "#DIV/0!", True) in err_literals
    assert ("Hidden_Calc", "#N/A", True) in err_literals
    assert ("RECAP (EPC)", "#VALUE!", True) in err_literals
    assert ("RECAP (EPC)", "#NAME?", True) in err_literals

    leak_terms = {(lk["term"], lk["is_hidden"]) for lk in res["leaks"]}
    assert ("Sesa Bridge", False) in leak_terms
    assert ("Pipli", False) in leak_terms
    assert ("NH-27", True) in leak_terms
    assert ("Bhavnagar", True) in leak_terms

    assert "RECAP (HAM)" in res["recap_summaries"]
    assert res["recap_summaries"]["RECAP (HAM)"][-1]["values"][0]["value"] == 1025.75
    assert "RECAP (EPC)" in res["recap_summaries"]
    assert res["recap_summaries"]["RECAP (EPC)"][0]["values"][0]["value"] == 910.20

    curves = res["curve_reports"]
    assert curves["sheets"] == ["Curve Reports"]
    assert len(curves["hcr_rows"]) == 1
    assert len(curves["vcr_rows"]) == 1
    for entry in curves["entries"]:
        assert entry["chainage_basis"] in VALID_CHAINAGE_BASES

    with patch("dpr_database_v2.backend.app.db.nh753b_hygiene.shutil.which", return_value=None):
        res_no_lo = scan_workbook_hygiene(xlsx_bytes, "NH753B_Cost_And_Curves.xlsx", libreoffice_recalc=True)
        assert res_no_lo["recalc_status"] == "skipped_no_libreoffice"

    def _fake_run(cmd, **_kwargs):
        out_dir = Path(cmd[cmd.index("--outdir") + 1])
        (out_dir / "NH753B_Cost_And_Curves.xlsx").write_bytes(xlsx_bytes)
        class _Done:
            returncode = 0
        return _Done()

    with (
        patch("dpr_database_v2.backend.app.db.nh753b_hygiene.shutil.which", return_value="/usr/bin/soffice"),
        patch("dpr_database_v2.backend.app.db.nh753b_hygiene.subprocess.run", side_effect=_fake_run) as mock_run,
    ):
        res_lo = scan_workbook_hygiene(xlsx_bytes, "NH753B_Cost_And_Curves.xlsx", libreoffice_recalc=True)
        assert res_lo["recalc_status"] == "recalculated"
        assert mock_run.call_args[0][0][:4] == ["/usr/bin/soffice", "--headless", "--norestore", "--convert-to"]


def test_check_completeness_package_flags_blank_appendices_as_critical() -> None:
    files = [
        "01_Main_DPR_Report.pdf",
        "02_BOQ_RECAP.xlsx",
        "03_Schedules_And_Appendices.pdf",
        "04_Alignment.kmz",
        "05_Curve_Report.xlsx",
        "06_Executive_Presentation.pptx",
    ]
    pdf_texts = {
        "03_Schedules_And_Appendices.pdf": [
            "TABLE OF CONTENTS\nAppendix A-I .... 2\nAppendix A-IV .... 3\nAppendix-A-IV .... 4",
            (
                "Appendix A-I\nDetails of Existing Road\n"
                "1  116+670  130+000  13.330  Two lane paved shoulder\n"
                "2  130+000  172+898  42.898  Four lane widening\n"
            ),
            "Appendix A-IV\nDetails of Road Over Bridges\nSl. No. | Chainage | Span | Remarks\n|---|---|---|---|\n",
            "Appendix-A-IV\n\nNIL\n",
        ]
    }

    res = check_completeness_package(files, pdf_texts)
    _assert_valid_findings(res)

    assert res["missing_categories"] == []
    assert len(res["blank_appendices"]) == 2
    assert {b["appendix_name"] for b in res["blank_appendices"]} == {"Appendix A-IV", "Appendix-A-IV"}

    critical_findings = [f for f in res["findings"] if f["severity"] == "critical"]
    assert len(critical_findings) == 2
    assert all(f["domain"] == "completeness" for f in critical_findings)

    blank_items = [c for c in res["completeness_items"] if c["status"] == "blank"]
    assert len(blank_items) == 2


def test_check_completeness_package_reports_missing_categories() -> None:
    res = check_completeness_package(["01_Main_DPR_Report.pdf"], {})
    _assert_valid_findings(res)
    assert "cost_estimate_boq" in res["missing_categories"]
    assert "alignment_gis" in res["missing_categories"]
    assert any(f["severity"] == "major" and f["domain"] == "completeness" for f in res["findings"])


def test_parse_kmz_alignment_merges_kml20_folders_and_extracts_chainage_points() -> None:
    # Two contiguous segments across separate folders, second segment reversed so linemerge must orient & join.
    p1 = (78.0000, 21.3000)
    p2 = (78.1000, 21.3000)
    p3 = (78.2000, 21.3000)
    expected_m = (
        Geodesic.WGS84.Inverse(p1[1], p1[0], p2[1], p2[0])["s12"]
        + Geodesic.WGS84.Inverse(p2[1], p2[0], p3[1], p3[0])["s12"]
    )

    kml_20 = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://earth.google.com/kml/2.0">
  <Document>
    <name>NH-753B Alignment</name>
    <Folder>
      <name>Centerline Part 1</name>
      <Placemark>
        <name>Segment A</name>
        <LineString><coordinates>{p1[0]},{p1[1]},0 {p2[0]},{p2[1]},0</coordinates></LineString>
      </Placemark>
    </Folder>
    <Folder>
      <name>Centerline Part 2</name>
      <Placemark>
        <name>Segment B (Reversed)</name>
        <LineString><coordinates>{p3[0]},{p3[1]} {p2[0]},{p2[1]}</coordinates></LineString>
      </Placemark>
    </Folder>
    <Folder>
      <name>Block Reference</name>
      <Placemark>
        <name>172+898</name>
        <Point><coordinates>{p3[0]},{p3[1]},0</coordinates></Point>
      </Placemark>
      <Placemark>
        <name>116+670</name>
        <Point><coordinates>{p1[0]},{p1[1]},0</coordinates></Point>
      </Placemark>
    </Folder>
  </Document>
</kml>
""".encode("utf-8")

    kmz_buf = io.BytesIO()
    with zipfile.ZipFile(kmz_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml_20)

    res = parse_kmz_alignment(kmz_buf.getvalue(), file_name="NH753B.kmz")
    _assert_valid_findings(res)

    assert res["chainage_basis"] in VALID_CHAINAGE_BASES
    assert res["raw_linestring_count"] == 2
    assert res["merged_segment_count"] == 1
    assert res["is_contiguous"] is True
    assert abs(res["total_length_m"] - expected_m) < 1e-6
    assert res["findings"] == []

    assert len(res["block_reference_points"]) == 2
    assert [pt["chainage"] for pt in res["block_reference_points"]] == ["116+670", "172+898"]
    assert res["chainage_min"] == "116+670"
    assert res["chainage_max"] == "172+898"
    assert res["chainage_span_m"] == 56228.0


def test_parse_kmz_alignment_flags_disconnected_segments_on_raw_kml() -> None:
    kml_disconnected = b"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://earth.google.com/kml/2.0">
  <Document>
    <Placemark>
      <name>Seg 1</name>
      <LineString><coordinates>78.00,21.30 78.05,21.30</coordinates></LineString>
    </Placemark>
    <Placemark>
      <name>Seg 2</name>
      <LineString><coordinates>78.10,21.30 78.15,21.30</coordinates></LineString>
    </Placemark>
  </Document>
</kml>
"""
    res = parse_kmz_alignment(kml_disconnected, file_name="gap.kml")
    _assert_valid_findings(res)
    assert res["is_contiguous"] is False
    assert res["merged_segment_count"] == 2
    assert len(res["findings"]) == 1
    assert res["findings"][0]["severity"] == "minor"


def test_check_completeness_package_skips_divider_page_followed_by_substantive_data() -> None:
    files = [
        "01_Main_DPR_Report.pdf",
        "02_BOQ_RECAP.xlsx",
        "03_Traffic_Survey_Report.pdf",
        "04_Alignment.kmz",
        "05_Curve_Report.xlsx",
        "06_Executive_Presentation.pptx",
    ]
    pdf_texts = {
        "03_Traffic_Survey_Report.pdf": [
            "ANNEXURE-I\nFULVADI CHOKDI TURNING MOVEMENT COUNT SURVEY DATA",
            "Station 116+670  Two Wheeler  1245  Car  890\nStation 118+000  Truck  412  Bus  115",
            "ANNEXURE-II\nDEDIYAPADA BYPASS\nNIL",
        ]
    }
    res = check_completeness_package(files, pdf_texts)
    _assert_valid_findings(res)
    assert len(res["blank_appendices"]) == 1
    assert res["blank_appendices"][0]["appendix_name"] == "ANNEXURE-II"
