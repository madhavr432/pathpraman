"""Regression tests verifying V2 alignment fixes: .zip intake, 4 severities, CORS, /api/rulebook, aliases & curated rules."""
from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
from pdf_fixture import make_synthetic_pdf

from app_v2.main import create_app
from app_v2.provision_tokens import provision_token


class V2ContractAlignmentTests(unittest.TestCase):
    def test_zip_upload_rulebook_cors_aliases_and_no_moderate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth = tmp_path / "auth.json"
            _, _, token = provision_token(auth, principal_id="admin-fix", role="admin", run_ids=["*"])
            h = {"Authorization": f"Bearer {token}"}
            app = create_app(data_dir=tmp_path / "data_v2", engine="duckdb", auth_file=auth)

            with TestClient(app, base_url="http://127.0.0.1") as client:
                # 1. Vite loopback CORS preflight succeeds; remote origin still 403.
                pre = client.options(
                    "/api/runs",
                    headers={
                        "Origin": "http://localhost:5173",
                        "Access-Control-Request-Method": "GET",
                        "Access-Control-Request-Headers": "Authorization",
                    },
                )
                self.assertEqual(pre.status_code, 200)
                self.assertEqual(pre.headers.get("access-control-allow-origin"), "http://localhost:5173")
                self.assertEqual(
                    client.get("/api/runs", headers={**h, "Origin": "https://evil.example"}).status_code,
                    403,
                )

                # 2. Rulebook endpoint returns structured guidance without fabricating missing clauses.
                rb = client.get("/api/rulebook", headers=h)
                self.assertEqual(rb.status_code, 200)
                self.assertGreaterEqual(len(rb.json()["standards"]), 4)

                # 3. Create run with revision_label & upload a multi-file ZIP package safely.
                run_resp = client.post(
                    "/api/runs",
                    headers=h,
                    json={"project_name": "ZIP Alignment Test", "package_mode": "HAM", "revision_label": "R2"},
                )
                self.assertEqual(run_resp.status_code, 201)
                run_id = run_resp.json()["run_id"]
                self.assertEqual(run_resp.json()["revision_label"], "R2")

                wb = Workbook()
                ws = wb.active
                ws.title = "BOQ"
                ws.append(["Quantity", "Rate", "Amount"])
                ws.append([2, 3, 6])
                xbuf = io.BytesIO()
                wb.save(xbuf)
                wb.close()

                zbuf = io.BytesIO()
                with zipfile.ZipFile(zbuf, "w") as zf:
                    zf.writestr("Schedules/Schedule_B.pdf", make_synthetic_pdf(["1 10+000 10+500 500 TCS-1A"]))
                    zf.writestr("Cost/Estimate.xlsx", xbuf.getvalue())
                    zf.writestr("ignored.txt", b"non-dpr")

                up = client.post(
                    f"/api/runs/{run_id}/uploads",
                    headers=h,
                    files={"file": ("dpr_package.zip", zbuf.getvalue(), "application/zip")},
                )
                self.assertEqual(up.status_code, 201, up.text)
                self.assertTrue(up.json()["is_archive"])
                self.assertEqual(len(up.json()["extracted_files"]), 2)
                self.assertEqual(len(client.get(f"/api/runs/{run_id}/files", headers=h).json()), 2)

                # 4. Strict 4 NHAI severities: 'moderate' must be rejected.
                pdf_fid = next(
                    f["file_id"] for f in up.json()["extracted_files"] if f["extension"] == "pdf"
                )
                bad_find = client.post(
                    f"/api/runs/{run_id}/findings",
                    headers=h,
                    json={
                        "finding": {
                            "domain": "schedule",
                            "severity": "moderate",
                            "tier": "tier_1",
                            "status": "potential_discrepancy",
                            "title": "Rejected severity",
                            "rule_or_method": "test",
                        },
                        "sources": [{"file_id": pdf_fid, "source_label": "source_a", "page_number": 1}],
                    },
                )
                self.assertEqual(bad_find.status_code, 422)

                # 5. Frontend alias routes (/judgement-checklist, /completeness/{id}, /export/json) work.
                c_save = client.post(
                    f"/api/runs/{run_id}/completeness",
                    headers=h,
                    json={"items": [{"category": "Schedules", "required_document": "Schedule A App A-IV", "status": "missing"}]},
                )
                self.assertEqual(c_save.status_code, 201)
                c_id = c_save.json()["item_ids"][0]
                self.assertEqual(
                    client.patch(
                        f"/api/runs/{run_id}/completeness/{c_id}",
                        headers=h,
                        json={"decision": "required_pre_approval", "note": "Needed before PATSC"},
                    ).status_code,
                    200,
                )

                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/judgement",
                        headers=h,
                        json={"item_id": "JUDG-1", "category": "Environment", "title": "Wildlife Sanctuary Check"},
                    ).status_code,
                    201,
                )
                self.assertEqual(len(client.get(f"/api/runs/{run_id}/judgement-checklist", headers=h).json()), 1)
                self.assertEqual(
                    client.patch(
                        f"/api/runs/{run_id}/judgement-checklist/JUDG-1",
                        headers=h,
                        json={"decision": "clarification_required", "note": "Check DFO NOC"},
                    ).status_code,
                    200,
                )
                self.assertIn("findings", client.get(f"/api/runs/{run_id}/export/json", headers=h).json())

                # 6. Curated YAML registry rule works without standard PDF bytes upload.
                app.state.db.analytical.save_rows(
                    run_id,
                    "curve_rows",
                    [
                        {
                            "file_id": pdf_fid,
                            "source_locator": "Curve HCR row 1",
                            "curve_type": "horizontal",
                            "radius_m": 200.0,
                            "units": {"radius_m": "m"},
                            "extraction_status": "verified",
                        }
                    ],
                )
                rule_resp = client.post(
                    f"/api/runs/{run_id}/requirements",
                    headers=h,
                    json={
                        "requirement_id": "IRC-SP84-RAD-100",
                        "standard_title": "IRC:SP:84-2019",
                        "edition_year": 2019,
                        "clause_ref": "Clause 2.9.4",
                        "units": "m",
                        "verification_status": "verified",
                        "applicability": "applicable",
                        "authoritative_source": "IRC:SP:84-2019 Table 2.2",
                        "approval_note": "Curated Hackathon baseline",
                        "rule_logic": {
                            "rule_source_type": "curated_registry",
                            "table": "curve_rows",
                            "parameter": "radius_m",
                            "operator": "min",
                            "minimum": 400,
                            "context": {"curve_type": "horizontal"},
                            "standard_locator": "IRC:SP:84-2019 Table 2.2",
                        },
                    },
                )
                self.assertEqual(rule_resp.status_code, 201, rule_resp.text)
                eval_resp = client.post(
                    f"/api/runs/{run_id}/engineering/evaluate-rule",
                    headers=h,
                    json={"requirement_id": "IRC-SP84-RAD-100", "file_id": pdf_fid},
                )
                self.assertEqual(eval_resp.status_code, 200, eval_resp.text)
                self.assertEqual(eval_resp.json()["evaluation_status"], "evaluated")
                self.assertEqual(eval_resp.json()["results"][0]["result_status"], "difference")
