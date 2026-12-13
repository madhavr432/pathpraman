"""Tests for officer convenience endpoints: runs overview, standards PDFs, diagnostics, page images, sheet preview, and finding context."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
from reportlab.pdfgen import canvas

from app_v2.main import create_app
from app_v2.provision_tokens import provision_token
from test_app_v2_semantic import _SyntheticEmbedding


def _make_pdf(texts: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595.0, 842.0))
    for txt in texts:
        if txt:
            c.drawString(40.0, 780.0, txt)
        c.showPage()
    c.save()
    return buf.getvalue()


def _make_xlsx_with_ref_error() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "UTILITY"
    ws["A1"] = "Item"
    ws["G28"] = 100
    ws["F50"] = 0
    ws["H28"] = "=G28/F50"
    # openpyxl creates formulas; save and inject cached #DIV/0! via data_only test or cached error cell
    ws["B2"] = "#REF!"
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


class OfficerViewsAPITests(unittest.TestCase):
    def test_standards_pdfs_diagnostics_context_and_rbac(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            auth = root / "auth.json"
            std_dir = root / "standards_pdfs"
            std_dir.mkdir(parents=True, exist_ok=True)
            std_pdf = _make_pdf(["IRC:SP:84-2019 Cl. 2.9.2 Horizontal curve minimum radius 400 m."])
            (std_dir / "irc.sp.84.pdf").write_bytes(std_pdf)

            _, _, admin = provision_token(auth, principal_id="officer-admin", role="admin", run_ids=["*"])
            admin_h = {"Authorization": f"Bearer {admin}"}

            app = create_app(
                data_dir=root / "runtime",
                auth_file=auth,
                embedder=_SyntheticEmbedding(),
                standards_dir=std_dir,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                # 1. Index a standard PDF and verify /api/standards/documents + /pdf
                idx_resp = client.post(
                    "/api/standards/index",
                    headers=admin_h,
                    files={"file": ("irc.sp.84.pdf", std_pdf, "application/pdf")},
                    data={
                        "body": "IRC",
                        "standard_title": "IRC:SP:84-2019 Manual",
                        "edition": "2019",
                    },
                )
                self.assertEqual(idx_resp.status_code, 201, idx_resp.text)
                doc_id = idx_resp.json()["doc_id"]

                docs_resp = client.get("/api/standards/documents", headers=admin_h)
                self.assertEqual(docs_resp.status_code, 200)
                docs = docs_resp.json()["documents"]
                self.assertEqual(len(docs), 1)
                self.assertTrue(docs[0]["pdf_available"])
                self.assertEqual(docs[0]["doc_id"], doc_id)

                pdf_stream = client.get(f"/api/standards/documents/{doc_id}/pdf", headers=admin_h)
                self.assertEqual(pdf_stream.status_code, 200)
                self.assertEqual(pdf_stream.headers["content-type"], "application/pdf")
                self.assertTrue(pdf_stream.content.startswith(b"%PDF-"))

                # 2. Create two runs, upload PDF + XLSX to run1
                run1 = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "NH-753B Officer UI", "package_mode": "HAM"},
                ).json()["run_id"]
                run2 = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "Other Run", "package_mode": "EPC"},
                ).json()["run_id"]

                _, _, run2_only = provision_token(
                    auth, principal_id="run2-ro", role="read-only", run_ids=[run2]
                )
                app.state.auth_store.reload()
                run2_h = {"Authorization": f"Bearer {run2_only}"}

                dpr_pdf = _make_pdf([
                    "NH-753B Draft DPR Main Report: 4-laning length 56.230 km.",
                    "Appendix A-IV",
                ])
                up_pdf = client.post(
                    f"/api/runs/{run1}/uploads",
                    headers=admin_h,
                    files={"file": ("Main_Report.pdf", dpr_pdf, "application/pdf")},
                )
                self.assertEqual(up_pdf.status_code, 201)
                pdf_fid = up_pdf.json()["file_id"]

                xlsx_bytes = _make_xlsx_with_ref_error()
                up_xlsx = client.post(
                    f"/api/runs/{run1}/uploads",
                    headers=admin_h,
                    files={
                        "file": (
                            "Cost_Estimate.xlsx",
                            xlsx_bytes,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        )
                    },
                )
                self.assertEqual(up_xlsx.status_code, 201)
                xlsx_fid = up_xlsx.json()["file_id"]

                # Run full_dpr pipeline
                pipe = client.post(
                    f"/api/runs/{run1}/pipeline/start",
                    headers=admin_h,
                    json={"audit_profile": "full_dpr", "ocr": False, "max_vlm_pages": 2},
                )
                self.assertEqual(pipe.status_code, 200, pipe.text)

                # 3. Verify /api/runs-overview
                ov = client.get("/api/runs-overview", headers=admin_h)
                self.assertEqual(ov.status_code, 200)
                ov_ids = [r["run_id"] for r in ov.json()]
                self.assertIn(run1, ov_ids)

                # 4. Verify page PNG rendering & sheet preview
                img_resp = client.get(
                    f"/api/runs/{run1}/files/{pdf_fid}/pages/1/image?scale=0.8",
                    headers=admin_h,
                )
                self.assertEqual(img_resp.status_code, 200)
                self.assertEqual(img_resp.headers["content-type"], "image/png")
                self.assertTrue(img_resp.content.startswith(b"\x89PNG"))

                sh_resp = client.get(
                    f"/api/runs/{run1}/files/{xlsx_fid}/sheet-preview?sheet=UTILITY&cell=H28",
                    headers=admin_h,
                )
                self.assertEqual(sh_resp.status_code, 200, sh_resp.text)
                sh_body = sh_resp.json()
                self.assertEqual(sh_body["target_cell"], "H28")
                self.assertEqual(sh_body["formula"], "=G28/F50")

                # 5. Verify /diagnostics buckets and zero Windows OS path leakage
                diag_resp = client.get(f"/api/runs/{run1}/diagnostics", headers=admin_h)
                self.assertEqual(diag_resp.status_code, 200, diag_resp.text)
                diag = diag_resp.json()
                self.assertIn("ocr_fails", diag)
                self.assertIn("excel_fails", diag)
                self.assertIn("calculation_issues", diag)
                self.assertIn("ai_fails", diag)
                self.assertIn("unprocessed", diag)
                self.assertGreaterEqual(diag["summary"]["excel_fail_cells"], 1)
                self.assertNotIn(":\\", json.dumps(diag))

                # 6. Verify /findings/{fid}/context returns clean evidence snippet / table / image
                findings = client.get(f"/api/runs/{run1}/findings", headers=admin_h).json()
                self.assertGreater(len(findings), 0)
                target_fid = findings[0]["finding_id"]
                ctx_resp = client.get(
                    f"/api/runs/{run1}/findings/{target_fid}/context",
                    headers=admin_h,
                )
                self.assertEqual(ctx_resp.status_code, 200, ctx_resp.text)
                ctx = ctx_resp.json()
                self.assertEqual(ctx["finding_id"], target_fid)
                self.assertNotIn(":\\", json.dumps(ctx))

                # 7. Verify full DPR PDF viewer, bulk decision, revision diff (R1 -> R2), and Ollama status
                full_pdf = client.get(f"/api/runs/{run1}/files/{pdf_fid}/pdf", headers=admin_h)
                self.assertEqual(full_pdf.status_code, 200)
                self.assertEqual(full_pdf.headers["content-type"], "application/pdf")
                self.assertTrue(full_pdf.content.startswith(b"%PDF-"))

                excel_fids = diag["excel_fails"][0]["finding_ids"]
                bulk_resp = client.post(
                    f"/api/runs/{run1}/findings/bulk-decision",
                    headers=admin_h,
                    json={"finding_ids": excel_fids, "decision": "dismiss", "comment": "Bulk sheet decline"},
                )
                self.assertEqual(bulk_resp.status_code, 200, bulk_resp.text)
                self.assertEqual(bulk_resp.json()["updated_count"], len(excel_fids))

                # Create Revision R2 linked to run1 with clean workbook -> verify R1 -> R2 resolved diff
                r2_id = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={
                        "project_name": "NH-753B Officer UI",
                        "package_mode": "HAM",
                        "revision_label": "R2",
                        "parent_run_id": run1,
                    },
                ).json()["run_id"]
                clean_pdf = _make_pdf(["NH-753B Final DPR Main Report: 4-laning length 56.230 km."])
                client.post(
                    f"/api/runs/{r2_id}/uploads",
                    headers=admin_h,
                    files={"file": ("Main_Report.pdf", clean_pdf, "application/pdf")},
                )
                client.post(
                    f"/api/runs/{r2_id}/pipeline/start",
                    headers=admin_h,
                    json={"audit_profile": "full_dpr", "ocr": False, "max_vlm_pages": 2},
                )
                diff_resp = client.get(f"/api/runs/{r2_id}/revision-diff", headers=admin_h)
                self.assertEqual(diff_resp.status_code, 200, diff_resp.text)
                diff = diff_resp.json()
                self.assertTrue(diff["has_prior_run"])
                self.assertEqual(diff["prior_run"]["run_id"], run1)
                self.assertGreaterEqual(diff["summary"]["resolved_count"], 1)

                ol_resp = client.get("/api/system/ollama-status", headers=admin_h)
                self.assertEqual(ol_resp.status_code, 200)
                self.assertEqual(ol_resp.json()["chat_model"], "qwen2.5:7b")

                # 8. Verify cross-run RBAC isolation blocks run2 token from run1 endpoints
                self.assertEqual(
                    client.get(f"/api/runs/{run1}/diagnostics", headers=run2_h).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(f"/api/runs/{run1}/files/{pdf_fid}/pages/1/image", headers=run2_h).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(f"/api/runs/{run1}/files/{pdf_fid}/pdf", headers=run2_h).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(f"/api/runs/{run1}/revision-diff", headers=run2_h).status_code,
                    403,
                )
                self.assertEqual(
                    client.get(f"/api/runs/{run1}/findings/{target_fid}/context", headers=run2_h).status_code,
                    403,
                )


if __name__ == "__main__":
    unittest.main()
