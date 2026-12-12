"""Synthetic tests for authenticated upload intake, extraction, findings generation, and PDF export."""
from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
from pdf_fixture import make_synthetic_pdf
from app_v2.pdf_utils import read_pdf_info

from app_v2.intake import MAX_UPLOAD_BYTES, store_uploaded_file
from app_v2.main import create_app
from app_v2.provision_tokens import provision_token


class AppV2IngestionExportTests(unittest.TestCase):
    def exercise(self, engine: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_tok = provision_token(
                auth_file, principal_id="admin-intake", role="admin", run_ids=["*"]
            )
            _, _, ingest_tok = provision_token(
                auth_file, principal_id="ingest-intake", role="ingestion", run_ids=["*"]
            )
            admin_h = {"Authorization": f"Bearer {admin_tok}"}
            ingest_h = {"Authorization": f"Bearer {ingest_tok}"}

            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine=engine,
                auth_file=auth_file,
                max_upload_bytes=16384,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_id = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "Synthetic Intake Run", "package_mode": "HAM"},
                ).json()["run_id"]
                other_run = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "Other Run", "package_mode": "HAM"},
                ).json()["run_id"]

                _, _, rev_tok = provision_token(
                    auth_file, principal_id="rev-intake", role="reviewer", run_ids=[run_id]
                )
                _, _, ro_tok = provision_token(
                    auth_file, principal_id="ro-intake", role="read-only", run_ids=[run_id]
                )
                app.state.auth_store.reload()
                rev_h = {"Authorization": f"Bearer {rev_tok}"}
                ro_h = {"Authorization": f"Bearer {ro_tok}"}

                # Build synthetic XLSX workbook with 1 candidate BOQ row and 1 cached error (#REF!).
                wb = Workbook()
                ws = wb.active
                ws.title = "BOQ"
                ws.append(["Quantity", "Rate", "Amount"])
                ws.append([2, 3, 6])
                ws["D2"] = "#REF!"
                xlsx_buf = io.BytesIO()
                wb.save(xlsx_buf)
                wb.close()
                xlsx_bytes = xlsx_buf.getvalue()

                # Auth, role, cross-run, extension, traversal, and size rejections.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/uploads",
                        files={"file": ("fixture.xlsx", xlsx_bytes, "application/octet-stream")},
                    ).status_code,
                    401,
                )
                for bad_headers in (rev_h, ro_h):
                    self.assertEqual(
                        client.post(
                            f"/api/runs/{run_id}/uploads",
                            headers=bad_headers,
                            files={"file": ("fixture.xlsx", xlsx_bytes, "application/octet-stream")},
                        ).status_code,
                        403,
                    )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/uploads",
                        headers=ingest_h,
                        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
                    ).status_code,
                    400,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/uploads",
                        headers=ingest_h,
                        files={"file": ("../../traversal.xlsx", xlsx_bytes, "application/octet-stream")},
                    ).status_code,
                    400,
                )
                oversize = b"0" * (16384 + 1)
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/uploads",
                        headers=ingest_h,
                        files={"file": ("big.pdf", oversize, "application/pdf")},
                    ).status_code,
                    413,
                )

                # Upload identical filename twice -> safe non-overwriting filenames generated.
                up1 = client.post(
                    f"/api/runs/{run_id}/uploads",
                    headers=ingest_h,
                    files={"file": ("fixture.xlsx", xlsx_bytes, "application/octet-stream")},
                )
                up2 = client.post(
                    f"/api/runs/{run_id}/uploads",
                    headers=ingest_h,
                    files={"file": ("fixture.xlsx", xlsx_bytes, "application/octet-stream")},
                )
                self.assertEqual(up1.status_code, 201)
                self.assertEqual(up2.status_code, 201)
                self.assertNotEqual(up1.json()["relative_path"], up2.json()["relative_path"])
                self.assertTrue(up1.json()["relative_path"].startswith("uploads/"))
                fid = up1.json()["file_id"]

                # Extraction rejects reviewer/read-only and unknown file IDs.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/files/{fid}/extract", headers=ro_h
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/files/{fid}/extract", headers=rev_h
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/files/MISSING/extract", headers=ingest_h
                    ).status_code,
                    404,
                )

                ext_resp = client.post(
                    f"/api/runs/{run_id}/files/{fid}/extract", headers=ingest_h
                )
                self.assertEqual(ext_resp.status_code, 200)
                ext_body = ext_resp.json()
                self.assertEqual(ext_body["status"], "uncertain")
                self.assertEqual(ext_body["summary"]["boq_candidates"], 1)
                self.assertEqual(ext_body["summary"]["cached_errors"], 1)
                self.assertTrue(ext_body["review_required"])

                # Run deterministic cost check -> cached error difference.
                cost_resp = client.post(
                    f"/api/runs/{run_id}/engineering/cost-checks",
                    headers=ingest_h,
                    json={"file_id": fid},
                )
                self.assertEqual(cost_resp.status_code, 200)

                # Findings generation rejects read-only/reviewer; succeeds for writer.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/findings/generate", headers=ro_h
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/findings/generate", headers=rev_h
                    ).status_code,
                    403,
                )
                gen_resp = client.post(
                    f"/api/runs/{run_id}/findings/generate", headers=ingest_h
                )
                self.assertEqual(gen_resp.status_code, 200)
                gen_body = gen_resp.json()
                self.assertEqual(gen_body["created"], 1)
                self.assertTrue(gen_body["review_required"])
                self.assertEqual(gen_body["approval_status"], "pending_officer_review")

                # Re-running generation is idempotent (reused=1).
                gen_again = client.post(
                    f"/api/runs/{run_id}/findings/generate", headers=ingest_h
                ).json()
                self.assertEqual(gen_again["created"], 0)
                self.assertEqual(gen_again["reused"], 1)

                all_f = client.get(f"/api/runs/{run_id}/findings", headers=ro_h)
                self.assertEqual(all_f.status_code, 200)
                self.assertEqual(len(all_f.json()), 1)
                paged_f = client.get(f"/api/runs/{run_id}/findings?limit=1&offset=0", headers=ro_h)
                self.assertEqual(paged_f.status_code, 200)
                self.assertEqual(len(paged_f.json()), 1)
                empty_page = client.get(f"/api/runs/{run_id}/findings?limit=1&offset=1", headers=ro_h)
                self.assertEqual(empty_page.status_code, 200)
                self.assertEqual(empty_page.json(), [])

                # PDF export enforces auth & run scope and renders readable paginated PDF.
                self.assertEqual(client.get(f"/api/runs/{run_id}/export/pdf").status_code, 401)
                self.assertEqual(
                    client.get(f"/api/runs/{other_run}/export/pdf", headers=ro_h).status_code,
                    403,
                )
                pdf_resp = client.get(f"/api/runs/{run_id}/export/pdf", headers=ro_h)
                self.assertEqual(pdf_resp.status_code, 200)
                self.assertEqual(pdf_resp.headers["content-type"], "application/pdf")
                self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))

                total_pages, _, page_texts = read_pdf_info(pdf_resp.content, extract_text=True)
                self.assertGreaterEqual(total_pages, 1)
                full_text = "\n".join(page_texts)
                self.assertIn("NO ENGINEERING APPROVAL", full_text)
                self.assertIn(f"Page 1 of {total_pages}", full_text)
                self.assertIn("BOQ!D2", full_text)
                self.assertIn("Cached spreadsheet error", full_text)

                # Also verify synthetic PDF upload + extraction end-to-end.
                pdf_in_bytes = make_synthetic_pdf(["1 10+000 10+500 500 TCS-1A"])

                up_pdf = client.post(
                    f"/api/runs/{run_id}/uploads",
                    headers=ingest_h,
                    files={"file": ("synthetic_sched.pdf", pdf_in_bytes, "application/pdf")},
                )
                self.assertEqual(up_pdf.status_code, 201)
                ext_pdf = client.post(
                    f"/api/runs/{run_id}/files/{up_pdf.json()['file_id']}/extract",
                    headers=ingest_h,
                )
                self.assertEqual(ext_pdf.status_code, 200)
                self.assertEqual(ext_pdf.json()["summary"]["schedule_candidates"], 1)
                self.assertEqual(ext_pdf.json()["status"], "uncertain")

    def test_ingestion_export_sqlite_test(self) -> None:
        self.exercise("sqlite_test")

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb not installed")
    def test_ingestion_export_duckdb(self) -> None:
        self.exercise("duckdb")


if __name__ == "__main__":
    unittest.main()
