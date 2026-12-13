"""End-to-end integration tests for audit_profile='full_dpr' wiring in MasterPipeline."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from test_app_v2_semantic import _SyntheticEmbedding


def _make_nh753b_pdf() -> bytes:
    """Create synthetic Draft DPR PDF with metadata leak, blank Appendix A-IV, and wide raster CAD page."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595.0, 842.0))
    # Page 1: substantive page
    c.drawString(40.0, 780.0, "NH-753B Four Laning Project Draft DPR Main Report")
    c.drawString(40.0, 760.0, "Length of corridor: 56.23 km in Design Chainage.")
    c.showPage()
    # Page 2: blank Appendix A-IV placeholder
    c.drawString(40.0, 780.0, "Appendix A-IV")
    c.drawString(40.0, 760.0, "Pavement Design Output")
    c.showPage()
    # Page 3: pure raster CAD drawing (zero vector text chars) to trigger CAD CropBox + VLM
    c.setPageSize((2000.0, 1200.0))
    img = Image.new("RGB", (64, 48), color=(30, 80, 140))
    c.drawImage(ImageReader(img), 100.0, 400.0, width=400.0, height=300.0)
    c.showPage()
    c.save()

    reader = PdfReader(io.BytesIO(buf.getvalue()))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({"/Title": "Pipli Four Laning Template Report"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _make_cost_and_curve_xlsx() -> bytes:
    wb = Workbook()
    recap = wb.active
    recap.title = "RECAP Summary"
    recap.append(["Item", "Amount (INR Cr)"])
    recap.append(["Total Civil Cost", 1250.5])

    hidden = wb.create_sheet("Old Working Sheet")
    hidden.sheet_state = "hidden"
    hidden["A1"] = "Pipli-Jodhpur Old Template"
    hidden["B2"] = "=#REF!"

    curve = wb.create_sheet("Curve Reports HCR")
    curve.append(["Chainage", "Curve Type", "Design Speed", "Radius"])
    # Radius 280 m at 100 km/h Design speed violates IRC:SP:84 Cl. 2.9.2 (min 400 m)
    curve.append(["10+500", "HCR Design", 100, 280])

    out = io.BytesIO()
    wb.save(out)
    wb.close()
    return out.getvalue()


def _make_patsc_pptx() -> bytes:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "PATSC Review - NH-20 Corridor"
    slide.placeholders[1].text = "Total Project Length: 60.00 km (HAM)"
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _make_alignment_kmz() -> bytes:
    # Touching two segments ~10.0 km total so PPTX (60.00 km) vs KMZ (~10.0 km) differs.
    kml = """<?xml version="1.0" encoding="UTF-8"?>
<kml>
  <Document>
    <Folder>
      <name>Centerline</name>
      <Placemark>
        <name>Seg 1</name>
        <LineString><coordinates>73.0000,21.5000,0 73.0450,21.5000,0</coordinates></LineString>
      </Placemark>
      <Placemark>
        <name>Seg 2</name>
        <LineString><coordinates>73.0450,21.5000,0 73.0950,21.5000,0</coordinates></LineString>
      </Placemark>
    </Folder>
  </Document>
</kml>"""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml.encode("utf-8"))
    return out.getvalue()


class _FakeOnlineVLM:
    def extract_crop_text(self, image_bytes: bytes, prompt: str = "") -> dict[str, object]:
        return {
            "status": "ok",
            "model": "qwen2.5vl:3b",
            "response": "TCS-II Carriageway 7.0 m (RHS)",
        }


class _FakeOfflineVLM:
    def extract_crop_text(self, image_bytes: bytes, prompt: str = "") -> dict[str, object]:
        return {
            "status": "unavailable",
            "model": "qwen2.5vl:3b",
            "error": "Ollama server not running",
        }


class MasterNH753BWiringTests(unittest.TestCase):
    def _upload_sample_package(self, client: TestClient, headers: dict[str, str], run_id: str) -> None:
        batch_url = f"/api/runs/{run_id}/uploads/batch"
        files = [
            ("files", ("NH753B_Draft_DPR_Report.pdf", _make_nh753b_pdf(), "application/pdf")),
            ("files", ("Cost_Estimate_and_Curve_Report.xlsx", _make_cost_and_curve_xlsx(), "application/octet-stream")),
            ("files", ("PATSC_PPT_NH753B.pptx", _make_patsc_pptx(), "application/octet-stream")),
            ("files", ("NH753B_Alignment.kmz", _make_alignment_kmz(), "application/octet-stream")),
        ]
        r = client.post(batch_url, headers=headers, files=files)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["uploaded_count"], 4)

    def test_full_dpr_profile_wires_hygiene_cad_vlm_and_curated_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            auth = root / "auth.json"
            _, _, admin = provision_token(auth, principal_id="admin-full", role="admin", run_ids=["*"])
            headers = {"Authorization": f"Bearer {admin}"}
            app = create_app(
                data_dir=root / "runtime",
                auth_file=auth,
                embedder=_SyntheticEmbedding(),
                vlm_factory=lambda _db: _FakeOnlineVLM(),
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_id = client.post(
                    "/api/runs",
                    headers=headers,
                    json={"project_name": "NH-753B Wired Audit", "package_mode": "HAM"},
                ).json()["run_id"]
                self._upload_sample_package(client, headers, run_id)

                res = client.post(
                    f"/api/runs/{run_id}/pipeline/start",
                    headers=headers,
                    json={"audit_profile": "full_dpr", "ocr": False, "max_vlm_pages": 3},
                )
                self.assertEqual(res.status_code, 200, res.text)
                body = res.json()
                self.assertEqual(body["files_done"], 4)
                self.assertGreaterEqual(body["counts"]["curated_rules_seeded"], 4)
                self.assertEqual(body["counts"]["judgement_items_seeded"], 6)
                self.assertGreaterEqual(body["counts"]["pdf_leaks"], 1)
                self.assertGreaterEqual(body["counts"]["pptx_leaks"], 1)
                self.assertGreaterEqual(body["counts"]["workbook_leaks"], 1)
                self.assertGreaterEqual(body["counts"]["curve_rows_persisted"], 1)
                self.assertGreaterEqual(body["counts"]["blank_appendices"], 1)
                self.assertGreaterEqual(body["counts"]["cad_flagged_pages"], 1)
                self.assertEqual(body["counts"]["vlm_pages_processed"], 1)
                self.assertEqual(body["counts"].get("vlm_pages_deferred", 0), 0)

                # Verify Completeness checklist saved blank Appendix A-IV + present/missing categories
                comp = client.get(f"/api/runs/{run_id}/completeness", headers=headers).json()
                self.assertTrue(any(c["effective_status"] == "blank" and "Appendix A-IV" in c["required_document"] for c in comp))
                self.assertTrue(any(c["effective_status"] == "missing" for c in comp))

                # Verify Tab 4 judgement checklist was seeded
                judgement = client.get(f"/api/runs/{run_id}/judgement-checklist", headers=headers).json()
                self.assertEqual(len(judgement), 6)

                # Verify findings across domains, curated IRC rule clause, and Tier-2 PNG crop
                findings = client.get(f"/api/runs/{run_id}/findings", headers=headers).json()
                methods = [f.get("rule_or_method") for f in findings]
                self.assertTrue(any(m == "nh753b_pdf_metadata_leak_v1" for m in methods))
                self.assertTrue(any(m == "nh753b_pptx_stale_text_v1" for m in methods))
                self.assertTrue(any(m == "nh753b_workbook_stale_name_v1" for m in methods))
                self.assertTrue(any(m == "nh753b_pptx_vs_kmz_length_v1" for m in methods))
                self.assertTrue(any(m == "nh753b_blank_appendix_v1" for m in methods))

                irc_findings = [f for f in findings if f.get("code_clause_ref") == "IRC:SP:84-2019 Cl. 2.9.2"]
                self.assertEqual(len(irc_findings), 1, findings)

                vlm_findings = [f for f in findings if f["domain"] == "drawing_visual" and f["tier"] == "tier_2"]
                self.assertEqual(len(vlm_findings), 1)
                crop_path = vlm_findings[0]["evidence_crop_path"]
                self.assertTrue(crop_path and crop_path.startswith("evidence/"))
                crop_resp = client.get(
                    f"/api/runs/{run_id}/findings/{vlm_findings[0]['finding_id']}/crop",
                    headers=headers,
                )
                self.assertEqual(crop_resp.status_code, 200)
                self.assertTrue(crop_resp.content.startswith(b"\x89PNG"))

                # PDF export succeeds cleanly with all findings
                pdf_resp = client.get(f"/api/runs/{run_id}/export/pdf", headers=headers)
                self.assertEqual(pdf_resp.status_code, 200)
                self.assertTrue(pdf_resp.content.startswith(b"%PDF"))

    def test_full_dpr_graceful_degradation_when_ollama_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            auth = root / "auth.json"
            _, _, admin = provision_token(auth, principal_id="admin-offline", role="admin", run_ids=["*"])
            headers = {"Authorization": f"Bearer {admin}"}
            app = create_app(
                data_dir=root / "runtime",
                auth_file=auth,
                embedder=_SyntheticEmbedding(),
                vlm_factory=lambda _db: _FakeOfflineVLM(),
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_id = client.post(
                    "/api/runs",
                    headers=headers,
                    json={"project_name": "NH-753B Offline VLM", "package_mode": "EPC"},
                ).json()["run_id"]
                self._upload_sample_package(client, headers, run_id)

                res = client.post(
                    f"/api/runs/{run_id}/pipeline/start",
                    headers=headers,
                    json={"audit_profile": "full_dpr", "ocr": False, "max_vlm_pages": 2},
                )
                self.assertEqual(res.status_code, 200, res.text)
                body = res.json()
                self.assertEqual(body["status"], "completed_with_warnings")
                self.assertEqual(body["counts"]["vlm_pages_deferred"], 1)
                self.assertTrue(body["retry_required"])
                self.assertTrue(any("VLM unavailable" in w for w in body["warnings"]))

                # Officer edits digit -> revalidation_queue -> execute transitions cleanly to completed
                findings = client.get(f"/api/runs/{run_id}/findings", headers=headers).json()
                irc_finding = next(f for f in findings if f.get("code_clause_ref") == "IRC:SP:84-2019 Cl. 2.9.2")
                dec_resp = client.patch(
                    f"/api/findings/{irc_finding['finding_id']}/decision",
                    headers=headers,
                    json={"run_id": run_id, "decision": "edit_digit", "edited_value": "420", "comment": "Verified against GAD Table"},
                )
                self.assertEqual(dec_resp.status_code, 200, dec_resp.text)
                decision_id = dec_resp.json()["decision_id"]

                reval_resp = client.post(
                    f"/api/runs/{run_id}/revalidation/{decision_id}/execute",
                    headers=headers,
                )
                self.assertEqual(reval_resp.status_code, 200, reval_resp.text)
                reval = reval_resp.json()
                self.assertEqual(reval["status"], "completed")
                self.assertTrue(reval["result_finding_id"])

                updated_findings = client.get(f"/api/runs/{run_id}/findings", headers=headers).json()
                revalidated = next(f for f in updated_findings if f["finding_id"] == reval["result_finding_id"])
                self.assertEqual(revalidated["status"], "no_issue_detected")

    def test_full_dpr_auto_budgets_and_cad_depth_exhaustive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            auth = root / "auth.json"
            _, _, admin = provision_token(auth, principal_id="admin-depth", role="admin", run_ids=["*"])
            headers = {"Authorization": f"Bearer {admin}"}
            app = create_app(
                data_dir=root / "runtime",
                auth_file=auth,
                embedder=_SyntheticEmbedding(),
                vlm_factory=lambda _db: _FakeOfflineVLM(),
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_id = client.post(
                    "/api/runs",
                    headers=headers,
                    json={"project_name": "NH-753B Exhaustive Depth", "package_mode": "HAM"},
                ).json()["run_id"]
                # Upload a 120-page PDF (exceeds standard 100-passage cap) using reportlab canvas
                buf = io.BytesIO()
                cv = canvas.Canvas(buf, pagesize=(595.0, 842.0))
                for i in range(1, 121):
                    cv.drawString(40.0, 780.0, f"Chainage {i}+000 flexible pavement design notes.")
                    cv.showPage()
                cv.save()
                pdf_bytes = buf.getvalue()
                up = client.post(
                    f"/api/runs/{run_id}/uploads",
                    headers=headers,
                    files={"file": ("long_report.pdf", pdf_bytes, "application/pdf")},
                )
                self.assertEqual(up.status_code, 201, up.text)

                res = client.post(
                    f"/api/runs/{run_id}/pipeline/start",
                    headers=headers,
                    json={"audit_profile": "full_dpr", "cad_depth": "exhaustive", "ocr": True},
                )
                self.assertEqual(res.status_code, 200, res.text)
                body = res.json()
                self.assertEqual(body["options"]["audit_profile"], "full_dpr")
                self.assertEqual(body["options"]["cad_depth"], "exhaustive")
                self.assertEqual(body["options"]["max_ocr_pages"], 500)
                self.assertEqual(body["options"]["max_passages"], 5000)
                self.assertEqual(body["options"]["max_vlm_pages"], 25)
                # All 120 passages indexed automatically (none deferred under full_dpr)
                self.assertEqual(body["counts"]["semantic_passages_discovered"], 120)
                self.assertEqual(body["counts"]["semantic_passages_indexed"], 120)
                self.assertEqual(body["counts"].get("semantic_passages_deferred", 0), 0)


if __name__ == "__main__":
    unittest.main()
