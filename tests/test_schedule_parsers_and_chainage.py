"""Synthetic tests for Phase 3: TCS, Schedule A, Schedule B parsers & chainage integrity."""
from __future__ import annotations

from dpr_database_v2.backend.app.db.models import Finding, Source
from dpr_database_v2.backend.app.db.nh753b_hygiene import VALID_CHAINAGE_BASES, _normalize_chainage_basis
from dpr_database_v2.backend.app.db.schedule_parsers import (
    check_chainage_compatibility,
    parse_schedule_a_pdf_pages,
    parse_schedule_b_pdf_pages,
    parse_tcs_pdf_pages,
)


def test_tcs_parser_handles_wrapped_rows_repeated_headers_and_borders() -> None:
    pages = {
        1: (
            "Typical Cross Section Schedule (Design Chainage)\n"
            "Sl. No | From Chainage | To Chainage | Length | TCS Type | Carriageway\n"
            "┌────────────────────────────────────────────────────────────┐\n"
            "│ 1  10+000  11+500  1500 m  TCS-1A  NH-753B\n"
            "  Carriageway 7.0 m Paved Shoulder 1.5 m Median 4.5 m │\n"
            "Page 1 of 2\n"
        ),
        2: (
            "Sl. No | From Chainage | To Chainage | Length | TCS Type | Carriageway\n"
            "│ 2  11+500  13+000  1.5 km  TCS-2\n"
            "  Service Road 7.0 m │\n"
            "Page 2 of 2\n"
        ),
    }
    res = parse_tcs_pdf_pages(pages, "tcs_schedule.pdf", file_id="f_tcs")
    assert len(res["schedule_rows"]) == 2
    r1, r2 = res["schedule_rows"]
    assert r1["row_key"] == "1"
    assert r1["chainage_start"] == 10000.0
    assert r1["chainage_end"] == 11500.0
    assert r1["length_m"] == 1500.0
    assert r1["item_code"] == "TCS-1A"
    assert r1["chainage_basis"] == "Design"
    assert r1["extraction_status"] == "verified"
    assert r1["source_locator"] == "tcs_schedule.pdf: page 1, row 1"

    assert r2["row_key"] == "2"
    assert r2["length_m"] == 1500.0  # 1.5 km normalized to 1500.0 m
    assert r2["item_code"] == "TCS-2"
    assert r2["source_locator"] == "tcs_schedule.pdf: page 2, row 2"

    elements = {row["road_element"] for row in res["tcs_rows"]}
    assert {"Carriageway", "Paved Shoulder", "Median", "Service/Slip Road"}.issubset(elements)


def test_tcs_parser_preserves_malformed_and_missing_rows_without_inventing_zero() -> None:
    pages = {
        1: (
            "Typical Cross Section Schedule (Design Chainage)\n"
            "1  15+000  14+000  1000 m  TCS-1\n"  # reversed/malformed chainage
            "2  16+000  TCS-3\n"  # missing end chainage and length
        )
    }
    res = parse_tcs_pdf_pages(pages, "bad_tcs.pdf", file_id="f_bad")
    assert len(res["schedule_rows"]) == 2
    assert len(res["uncertain_rows"]) == 2

    r1, r2 = res["schedule_rows"]
    assert r1["extraction_status"] == "uncertain"
    assert r1["chainage_end"] is None  # nulled to satisfy SQL CHECK(chainage_end >= chainage_start)
    assert "chainage_end_before_start" in r1["raw"]["validation_errors"]

    assert r2["extraction_status"] == "uncertain"
    assert r2["chainage_end"] is None
    assert r2["length_m"] is None  # never silently converted to 0


def test_schedule_a_and_b_parsers_preserve_basis_and_optional_fields() -> None:
    sched_a_pages = {
        1: (
            "SCHEDULE-A: Site of the Project (Existing Chainage)\n"
            "1  NH-753B  0+000 to 12+500  12.50 km\n"
            "2  Ambiguous alignment description without chainage\n"
        )
    }
    res_a = parse_schedule_a_pdf_pages(sched_a_pages, "schedule_a.pdf", file_id="f_a")
    assert len(res_a["schedule_rows"]) == 2
    assert res_a["schedule_rows"][0]["chainage_basis"] == "Existing"
    assert res_a["schedule_rows"][0]["length_m"] == 12500.0
    assert res_a["schedule_rows"][0]["extraction_status"] == "verified"
    assert res_a["schedule_rows"][1]["extraction_status"] == "uncertain"

    sched_b_pages = {
        1: (
            "SCHEDULE-B: Development of the Project Highway (Design Chainage)\n"
            "Clause 2.1  0+000 to 12+500  Carriageway 7.0 m  LHS 1.5 m  RHS 1.5 m\n"
            "Clause 2.8  2+000 to 3+200  Service Road 7.5 m\n"
        )
    }
    res_b = parse_schedule_b_pdf_pages(sched_b_pages, "schedule_b.pdf", file_id="f_b")
    assert len(res_b["schedule_rows"]) == 2
    assert res_b["schedule_rows"][0]["chainage_basis"] == "Design"
    assert res_b["schedule_rows"][0]["item_code"] == "Clause 2.1"
    assert res_b["schedule_rows"][0]["extraction_status"] == "verified"
    sides = {r["side"] for r in res_b["tcs_rows"]}
    assert {"Both", "LHS", "RHS"}.issubset(sides)


def test_chainage_integrity_blocks_unsafe_cross_join_and_supports_valid_mapping() -> None:
    assert "Not applicable" in VALID_CHAINAGE_BASES
    assert _normalize_chainage_basis("Not Applicable for toll plaza") == "Not applicable"
    assert _normalize_chainage_basis("Existing vs Design mixed") == "Unknown"

    sched_a = parse_schedule_a_pdf_pages(
        {1: "Schedule A (Existing Chainage)\n1  NH-753B  0+000 to 10+000  10.00 km"},
        "sched_a.pdf",
        file_id="f_a",
    )["schedule_rows"]
    sched_b = parse_schedule_b_pdf_pages(
        {1: "Schedule B (Design Chainage)\nClause 2.1  0+000 to 9+500  9.50 km"},
        "sched_b.pdf",
        file_id="f_b",
    )["schedule_rows"]

    # Without Appendix A-IV mapping: must NOT produce confirmed discrepancy; must emit not_evaluated finding.
    blocked = check_chainage_compatibility(sched_a, sched_b, run_id="run_test")
    assert len(blocked["findings"]) == 1
    f = Finding.model_validate(blocked["findings"][0]["finding"])
    assert f.status == "not_evaluated"
    assert f.rule_or_method == "nh753b_chainage_basis_guard_v1"
    assert len(blocked["findings"][0]["sources"]) == 2
    for s in blocked["findings"][0]["sources"]:
        Source.model_validate(s)

    # With verified Appendix A-IV mapping: compares mapped interval safely.
    mapping = [
        {
            "existing_start_m": 0.0,
            "existing_end_m": 10000.0,
            "design_start_m": 0.0,
            "design_end_m": 9500.0,
            "source_locator": "appendix_a4.pdf: page 1, row 1",
            "extraction_status": "verified",
        }
    ]
    mapped_res = check_chainage_compatibility(sched_a, sched_b, mapping_records=mapping, run_id="run_test")
    assert mapped_res["findings"] == []
    assert mapped_res["comparisons"][0]["status"] == "difference"
    assert mapped_res["comparisons"][0]["delta_m"] == 500.0

    # Not applicable rows are never cross-joined.
    na_rows = [{**sched_a[0], "chainage_basis": "Not applicable"}]
    na_res = check_chainage_compatibility(na_rows, sched_b, run_id="run_test")
    assert na_res["findings"] == []
    assert all(c["status"] == "not_evaluated" for c in na_res["comparisons"])
