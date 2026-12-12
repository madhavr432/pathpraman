"""Synthetic tests for Phase 2: Cost RECAP vs PPTX vs Draft DPR reconciliation."""
from __future__ import annotations

import io

import openpyxl
from pptx import Presentation
from pptx.util import Inches

from dpr_database_v2.backend.app.db.models import Finding, Source
from dpr_database_v2.backend.app.db.nh753b_hygiene import (
    VALID_SEVERITIES,
    classify_cost_category,
    extract_dpr_cost_figures,
    extract_pptx_cost_figures,
    normalize_cost_value,
    parse_indian_number,
    reconcile_cost_figures,
    scan_workbook_hygiene,
)


def _make_recap_xlsx(rows: list[list[object]], sheet_name: str = "RECAP (HAM)") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _make_pptx(slides_text: list[str]) -> bytes:
    prs = Presentation()
    blank = prs.slide_layouts[6]
    for text in slides_text:
        slide = prs.slides.add_slide(blank)
        tb = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(7), Inches(2))
        tb.text_frame.text = text
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _assert_valid_cost_findings(findings: list[dict]) -> None:
    for rec in findings:
        f = Finding.model_validate(rec["finding"])
        assert f.severity in VALID_SEVERITIES
        assert f.tier == "tier_1"
        assert f.domain == "cost"
        srcs = [Source.model_validate(s) for s in rec["sources"]]
        assert len(srcs) >= 1
        assert all(s.source_locator for s in srcs)


def test_indian_number_and_lakh_crore_normalization() -> None:
    assert parse_indian_number("1,25,00,000") == 12500000.0
    assert parse_indian_number("Rs. 1,250.50") == 1250.5
    assert parse_indian_number("invalid-num") is None

    cr_from_lakhs, unit_l, st_l = normalize_cost_value(12500.0, "Lakhs")
    assert st_l == "verified"
    assert unit_l == "INR_CR"
    assert cr_from_lakhs == 125.0

    cr_from_inr, unit_i, st_i = normalize_cost_value(1250000000.0, "INR")
    assert st_i == "verified"
    assert unit_i == "INR_CR"
    assert cr_from_inr == 125.0

    cr_unk, unit_u, st_u = normalize_cost_value(500.0, None)
    assert st_u == "uncertain"
    assert cr_unk is None and unit_u is None


def test_equivalent_formats_and_within_tolerance_match() -> None:
    xlsx_bytes = _make_recap_xlsx(
        [
            ["Item", "Amount (INR Cr)"],
            ["Total Civil Cost", "1,250.50"],
            ["Total Project Cost (HAM)", 1500.0],
        ]
    )
    wb_res = scan_workbook_hygiene(xlsx_bytes, "cost_estimate.xlsx", file_id="f_xlsx")
    assert wb_res["cost_figures"]

    pptx_bytes = _make_pptx(
        [
            "Slide 1: Civil Cost = INR 125050 Lakhs\nTotal Project Cost (HAM): Rs. 1500.20 Crore",
        ]
    )
    ppt_figs = extract_pptx_cost_figures(pptx_bytes, "patsc.pptx", file_id="f_pptx")

    dpr_figs = extract_dpr_cost_figures(
        {4: "Table 1.2: Project Cost Abstract\nTotal Project Cost (HAM): INR 15000000000"},
        "draft_dpr.pdf",
        file_id="f_pdf",
    )

    rec = reconcile_cost_figures(
        wb_res["cost_figures"] + ppt_figs + dpr_figs,
        abs_tolerance_cr=0.5,
        pct_tolerance=0.01,
    )
    assert rec["findings"] == []
    assert any(c["status"] == "match" for c in rec["comparisons"])


def test_genuine_cost_difference_emits_confirmed_finding_with_locators() -> None:
    xlsx_bytes = _make_recap_xlsx(
        [
            ["Description", "Cost (INR Cr)"],
            ["Total Project Cost (HAM)", 1420.0],
        ],
        sheet_name="RECAP (HAM)",
    )
    wb_res = scan_workbook_hygiene(xlsx_bytes, "boq.xlsx", file_id="f_xlsx")
    pptx_bytes = _make_pptx(["PATSC Summary\nHAM Total Project Cost: INR 1580.00 Crore"])
    ppt_figs = extract_pptx_cost_figures(pptx_bytes, "patsc.pptx", file_id="f_pptx")
    dpr_figs = extract_dpr_cost_figures(
        {12: "Table 8.1: Cost Summary\nTotal Project Cost (HAM) is Rs. 1420.00 Cr."},
        "dpr.pdf",
        file_id="f_pdf",
    )

    rec = reconcile_cost_figures(wb_res["cost_figures"] + ppt_figs + dpr_figs)
    _assert_valid_cost_findings(rec["findings"])
    confirmed = [
        f for f in rec["findings"] if f["finding"]["status"] == "confirmed_document_difference"
    ]
    assert len(confirmed) == 2  # xlsx vs pptx, pdf vs pptx
    for item in confirmed:
        assert item["finding"]["severity"] == "major"
        assert item["finding"]["rule_or_method"] == "nh753b_cost_reconciliation_v1"
        assert len(item["sources"]) == 2
        locs = {s["source_locator"] for s in item["sources"]}
        assert any("RECAP (HAM)!" in loc or "page 12" in loc for loc in locs)
        assert any("slide 1" in loc for loc in locs)


def test_different_categories_and_incompatible_scopes_not_compared() -> None:
    cat_civil, scope_civil = classify_cost_category("Total Civil Cost")
    cat_tpc, scope_tpc = classify_cost_category("Total Project Cost")
    cat_ham, scope_ham = classify_cost_category("Total Project Cost (HAM)")
    cat_epc, scope_epc = classify_cost_category("Total Project Cost (EPC)")
    assert (cat_civil, scope_civil) == ("civil_cost", "component")
    assert (cat_tpc, scope_tpc) == ("total_project_cost", "total")
    assert (cat_ham, scope_ham) == ("ham_cost", "total")
    assert (cat_epc, scope_epc) == ("epc_cost", "total")

    xlsx_bytes = _make_recap_xlsx(
        [
            ["Item", "Amount (INR Cr)"],
            ["Civil Cost", 900.0],
            ["Total Project Cost (HAM)", 1400.0],
        ]
    )
    wb_res = scan_workbook_hygiene(xlsx_bytes, "boq.xlsx", file_id="f_xlsx")
    pptx_bytes = _make_pptx(
        [
            "Total Project Cost (EPC): INR 1200.00 Cr\nBase Project Cost (BPC): INR 950.00 Cr",
        ]
    )
    ppt_figs = extract_pptx_cost_figures(pptx_bytes, "patsc.pptx", file_id="f_pptx")

    rec = reconcile_cost_figures(wb_res["cost_figures"] + ppt_figs)
    assert rec["findings"] == []
    assert rec["comparisons"] == []


def test_missing_values_uncertain_extraction_and_missing_locators() -> None:
    # Missing value in DPR text ("to be furnished") must not be treated as zero.
    dpr_missing = extract_dpr_cost_figures(
        {3: "Total Project Cost (HAM): To be furnished"},
        "dpr.pdf",
        file_id="f_pdf",
    )
    assert len(dpr_missing) == 1
    assert dpr_missing[0]["normalized_value_cr"] is None
    assert dpr_missing[0]["extraction_status"] == "uncertain"

    xlsx_bytes = _make_recap_xlsx(
        [
            ["Item", "Amount (INR Cr)"],
            ["Total Project Cost (HAM)", 1200.0],
        ]
    )
    wb_res = scan_workbook_hygiene(xlsx_bytes, "boq.xlsx", file_id="f_xlsx")

    rec_missing = reconcile_cost_figures(wb_res["cost_figures"] + dpr_missing)
    assert rec_missing["findings"] == []
    assert any(c["status"] == "not_evaluated" for c in rec_missing["comparisons"])

    # Uncertain extraction with numeric value must never produce confirmed_document_difference.
    uncertain_entry = {
        "file_id": "f_unc",
        "file_name": "uncertain.pdf",
        "source_type": "dpr_pdf",
        "source_locator": "uncertain.pdf: page 5",
        "category": "ham_cost",
        "scope_level": "total",
        "original_value": "1350.00",
        "original_unit": "Cr",
        "normalized_value_cr": 1350.0,
        "normalized_unit": "INR_CR",
        "extraction_status": "uncertain",
    }
    rec_unc = reconcile_cost_figures(wb_res["cost_figures"] + [uncertain_entry])
    _assert_valid_cost_findings(rec_unc["findings"])
    assert len(rec_unc["findings"]) == 1
    assert rec_unc["findings"][0]["finding"]["status"] == "needs_review"

    # Missing source_locator must never produce a finding.
    no_locator_entry = {**uncertain_entry, "source_locator": None, "extraction_status": "verified"}
    rec_no_loc = reconcile_cost_figures(wb_res["cost_figures"] + [no_locator_entry])
    assert rec_no_loc["findings"] == []


def test_gst_rows_not_classified_as_net_civil_cost() -> None:
    assert classify_cost_category("i | GST @ 18% on Civil Cost") == ("tax_and_cess", "component")
    assert classify_cost_category("(B) Total Estimated Civil Construction Cost with GST (A+i):") == (
        "tax_and_cess",
        "component",
    )
    assert classify_cost_category("Total Project Cost (incl. GST)") == ("total_project_cost", "total")
