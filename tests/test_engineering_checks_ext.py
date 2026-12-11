"""Synthetic tests for Phase 4: KMZ/length, structure counts, pavement/traffic, and LibreOffice recalc."""
from __future__ import annotations

import io
import subprocess
from unittest.mock import MagicMock, patch

import openpyxl
from pptx import Presentation
from pptx.util import Inches

from dpr_database_v2.backend.app.db.engineering_checks_ext import (
    check_pptx_slide_36_vs_39_length,
    extract_dpr_corridor_lengths,
    extract_dpr_structure_counts,
    extract_pavement_traffic_summary,
    extract_pptx_structure_counts,
    reconcile_alignment_lengths,
    reconcile_pavement_traffic,
    reconcile_structure_counts,
    summarize_schedule_design_length,
)
from dpr_database_v2.backend.app.db.models import Finding, Source
from dpr_database_v2.backend.app.db.nh753b_hygiene import (
    VALID_SEVERITIES,
    _try_libreoffice_recalc,
    parse_kmz_alignment,
    scan_workbook_hygiene,
)
from dpr_database_v2.backend.app.db.schedule_parsers import parse_schedule_b_pdf_pages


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


def test_kmz_and_alignment_length_reconciliation() -> None:
    # Missing/empty KMZ geometry must NOT emit a confirmed length mismatch.
    empty_kml = b"<kml><Document><Placemark><name>Empty</name></Placemark></Document></kml>"
    empty_kmz = parse_kmz_alignment(empty_kml, file_name="empty.kml", file_id="f_empty")
    dpr_lens = extract_dpr_corridor_lengths(
        {1: "Total Project Length: 12.50 km (Design Chainage)\nExisting Chainage Project Length: 13.00 km"},
        "dpr.pdf",
        file_id="f_dpr",
    )
    assert len(dpr_lens) == 2
    assert reconcile_alignment_lengths(empty_kmz, dpr_lens)["findings"] == []

    # Valid ~10.0 km KMZ vs 12.50 km Design DPR & Schedule B; Existing length skipped.
    valid_kml = (
        b'<kml><Document><Placemark><name>CL</name><LineString>'
        b'<coordinates>73.0000,21.5000,0 73.0965,21.5000,0</coordinates>'
        b'</LineString></Placemark></Document></kml>'
    )
    kmz_res = parse_kmz_alignment(valid_kml, file_name="align.kml", file_id="f_kmz")
    kmz_res["file_id"] = "f_kmz"

    sched_b = parse_schedule_b_pdf_pages(
        {1: "Schedule B (Design Chainage)\nClause 2.1  0+000 to 12+500  12.50 km"},
        "sched_b.pdf",
        file_id="f_sb",
    )["schedule_rows"]
    sb_len = summarize_schedule_design_length(sched_b, file_name="sched_b.pdf", file_id="f_sb")
    assert sb_len is not None and sb_len["value_km"] == 12.5

    rec = reconcile_alignment_lengths(kmz_res, dpr_lens + [sb_len], run_id="run_4", tolerance_km=0.25)
    assert any(c.get("reason") == "existing_basis_not_compared_to_proposed_kmz" for c in rec["comparisons"])
    confirmed = [f for f in rec["findings"] if f["finding"]["status"] == "confirmed_document_difference"]
    assert len(confirmed) == 2
    for item in confirmed:
        f = Finding.model_validate(item["finding"])
        assert f.severity in VALID_SEVERITIES
        assert len(item["sources"]) == 2
        for s in item["sources"]:
            Source.model_validate(s)


def test_pptx_slide_36_vs_39_check() -> None:
    assert check_pptx_slide_36_vs_39_length([{"slide_number": 1, "value_km": 10.0}])["status"] == "not_evaluated"
    drift = check_pptx_slide_36_vs_39_length(
        [
            {"file_id": "f_p", "slide_number": 36, "value_km": 56.23, "raw": "56.23 km", "source_locator": "p.pptx: slide 36"},
            {"file_id": "f_p", "slide_number": 39, "value_km": 58.10, "raw": "58.10 km", "source_locator": "p.pptx: slide 39"},
        ]
    )
    assert drift["status"] == "confirmed_document_difference"
    assert len(drift["findings"]) == 1


def test_structure_counts_dedup_and_category_isolation() -> None:
    dpr_counts = extract_dpr_structure_counts(
        {
            2: "Major Bridges: 3\nBox Culverts: 14\nCulverts: 20",
            5: "Summary Table Repeated: Major Bridges: 3",  # duplicate within same doc
        },
        "dpr.pdf",
        file_id="f_dpr",
    )
    assert len([x for x in dpr_counts if x["category"] == "major_bridge"]) == 1

    pptx_bytes = _make_pptx(["Structures:\nMajor Bridges: 5\nPipe Culverts: 20"])
    pptx_counts = extract_pptx_structure_counts(pptx_bytes, "patsc.pptx", file_id="f_pptx")

    rec = reconcile_structure_counts(dpr_counts + pptx_counts, run_id="run_4")
    # Only major_bridge (3 vs 5) is compared; pipe_culvert vs box_culvert vs culvert are kept separate!
    assert len(rec["findings"]) == 1
    f = Finding.model_validate(rec["findings"][0]["finding"])
    assert f.domain == "structures"
    assert f.status == "confirmed_document_difference"
    assert "major_bridge" in f.title


def test_pavement_and_traffic_extraction_and_unit_normalization() -> None:
    dpr_pav = extract_pavement_traffic_summary(
        {
            10: "Design Traffic: 50 MSA\nDesign CBR: 8%\nDesign Speed: 100 km/h\nGSB: 200 mm\nDBM: 10 cm\nBC: 40 mm\nAADT: 12,500",
        },
        "dpr.pdf",
        file_id="f_dpr",
    )
    by_param = {x["parameter"]: x for x in dpr_pav}
    assert by_param["design_traffic_msa"]["normalized_value"] == 50.0
    assert by_param["cbr_percent"]["normalized_value"] == 8.0
    assert by_param["design_speed_kmph"]["normalized_value"] == 100.0
    assert by_param["dbm_mm"]["normalized_value"] == 100.0  # 10 cm -> 100 mm
    assert by_param["aadt"]["extraction_status"] == "uncertain"  # missing PCU/vehicles unit

    sb_pav = extract_pavement_traffic_summary(
        {3: "Schedule B Pavement\nDesign Traffic: 45 MSA\nDBM: 100 mm"},
        "sched_b.pdf",
        file_id="f_sb",
    )
    rec = reconcile_pavement_traffic(dpr_pav + sb_pav, run_id="run_4")
    assert any(c["parameter"] == "dbm_mm" and c["status"] == "match" for c in rec["comparisons"])
    assert len(rec["findings"]) == 1
    assert rec["findings"][0]["finding"]["status"] == "confirmed_document_difference"
    assert "design_traffic_msa" in rec["findings"][0]["finding"]["title"]


def test_libreoffice_recalc_available_unavailable_and_failed() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RECAP"
    ws.append(["Total Civil Cost", 100.0])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    raw_bytes = buf.getvalue()

    with patch("dpr_database_v2.backend.app.db.nh753b_hygiene.shutil.which", return_value=None):
        out_b, st = _try_libreoffice_recalc(raw_bytes, "test.xlsx")
        assert out_b == raw_bytes
        assert st == "skipped_no_libreoffice"

    with (
        patch("dpr_database_v2.backend.app.db.nh753b_hygiene.shutil.which", return_value="/usr/bin/soffice"),
        patch("dpr_database_v2.backend.app.db.nh753b_hygiene.subprocess.run", side_effect=subprocess.SubprocessError("timeout")),
    ):
        res = scan_workbook_hygiene(raw_bytes, "test.xlsx", libreoffice_recalc=True)
        assert res["recalc_status"] == "recalc_failed"

    def _fake_run(cmd, **kwargs):
        out_dir = cmd[cmd.index("--outdir") + 1]
        from pathlib import Path
        (Path(out_dir) / "test.xlsx").write_bytes(raw_bytes)
        return MagicMock(returncode=0)

    with (
        patch("dpr_database_v2.backend.app.db.nh753b_hygiene.shutil.which", return_value="/usr/bin/soffice"),
        patch("dpr_database_v2.backend.app.db.nh753b_hygiene.subprocess.run", side_effect=_fake_run),
    ):
        res_ok = scan_workbook_hygiene(raw_bytes, "test.xlsx", libreoffice_recalc=True)
        assert res_ok["recalc_status"] == "recalculated"
