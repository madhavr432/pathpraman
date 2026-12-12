"""Synthetic end-to-end tests for the secured guide-aligned v2 FastAPI scaffold."""
from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app_v2.main import create_app
from app_v2.provision_tokens import provision_token


class AppV2Tests(unittest.TestCase):
    def exercise(self, engine: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_token = provision_token(
                auth_file, principal_id="admin-synth", role="admin", run_ids=["*"]
            )
            _, _, officer_token = provision_token(
                auth_file, principal_id="officer-synth", role="reviewer", run_ids=["*"]
            )
            admin_headers = {"Authorization": f"Bearer {admin_token}"}
            officer_headers = {"Authorization": f"Bearer {officer_token}"}

            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine=engine,
                auth_file=auth_file,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                health = client.get("/health").json()
                self.assertEqual(health["api_version"], "v2")
                self.assertTrue(health["auth_configured"])
                self.assertFalse(health["demo_mode"])

                # Create prior run and current run for revision linkage test.
                prior_run = client.post(
                    "/api/runs",
                    headers=admin_headers,
                    json={"project_name": "Synthetic Corridor", "package_mode": "HAM"},
                ).json()["run_id"]
                run_id = client.post(
                    "/api/runs",
                    headers=admin_headers,
                    json={"project_name": "Synthetic Corridor", "package_mode": "HAM"},
                ).json()["run_id"]

                # Truthful status endpoint (no fabricated telemetry).
                status_resp = client.get(
                    f"/api/runs/{run_id}/status", headers=officer_headers
                ).json()
                self.assertIsNone(status_resp["telemetry"])
                self.assertEqual(status_resp["telemetry_status"], "not_implemented_in_v2")

                # Register synthetic files with matching bytes + SHA-256 digests.
                sched_a_bytes = b"Synthetic Schedule A bytes for verification"
                sched_b_bytes = b"Synthetic Schedule B bytes for verification"
                run_root = tmp_path / "data_v2" / "runs" / run_id
                (run_root / "uploads" / "sched_a.pdf").write_bytes(sched_a_bytes)
                (run_root / "uploads" / "sched_b.pdf").write_bytes(sched_b_bytes)
                files_payload = [
                    {
                        "original_name": "sched_a.pdf",
                        "relative_path": "uploads/sched_a.pdf",
                        "extension": "pdf",
                        "size_bytes": len(sched_a_bytes),
                        "sha256": hashlib.sha256(sched_a_bytes).hexdigest(),
                        "page_count": 4,
                    },
                    {
                        "original_name": "sched_b.pdf",
                        "relative_path": "uploads/sched_b.pdf",
                        "extension": "pdf",
                        "size_bytes": len(sched_b_bytes),
                        "sha256": hashlib.sha256(sched_b_bytes).hexdigest(),
                        "page_count": 4,
                    },
                ]
                prior_fids = client.post(
                    f"/api/runs/{prior_run}/files",
                    headers=admin_headers,
                    json={"files": [files_payload[0]]},
                ).json()["file_ids"]
                file_ids = client.post(
                    f"/api/runs/{run_id}/files",
                    headers=admin_headers,
                    json={"files": files_payload},
                ).json()["file_ids"]
                left_fid, right_fid = file_ids

                # Create local synthetic extracted artifact & evidence crop under run_root.
                ext_file = run_root / "extracted" / "sched_a.json"
                ext_file.write_text('{"synthetic": true}', encoding="utf-8")
                crop_file = run_root / "evidence" / "visual_crop.png"
                crop_file.write_bytes(b"SYNTHETIC-PNG-V2")

                ext_resp = client.post(
                    f"/api/runs/{run_id}/extractions",
                    headers=admin_headers,
                    json={
                        "records": [
                            {
                                "file_id": left_fid,
                                "extractor_name": "synthetic_table_reader",
                                "record_type": "schedule",
                                "source_locator": "page 2",
                                "output_path": "extracted/sched_a.json",
                                "status": "processed",
                                "confidence": 0.95,
                            }
                        ]
                    },
                )
                self.assertEqual(ext_resp.status_code, 201)

                # Analytical schedule rows: Design matches with difference; Existing is isolated.
                schedule_rows = [
                    {
                        "file_id": left_fid,
                        "schedule_name": "TCS",
                        "row_key": "100-Design",
                        "chainage_start": 100.0,
                        "chainage_end": 200.0,
                        "length_m": 100.0,
                        "item_code": "TCS-1",
                        "source_locator": "page 2 row 1",
                        "raw": {"code": "TCS-1"},
                        "units": {"chainage_start": "m", "chainage_end": "m", "length_m": "m"},
                        "chainage_basis": "Design",
                        "alignment_id": "MAIN",
                        "revision": "R1",
                        "extraction_status": "verified",
                    },
                    {
                        "file_id": right_fid,
                        "schedule_name": "TCS",
                        "row_key": "100-Design",
                        "chainage_start": 100.0,
                        "chainage_end": 200.0,
                        "length_m": 100.0,
                        "item_code": "TCS-2",
                        "source_locator": "page 3 row 1",
                        "raw": {"code": "TCS-2"},
                        "units": {"chainage_start": "m", "chainage_end": "m", "length_m": "m"},
                        "chainage_basis": "Design",
                        "alignment_id": "MAIN",
                        "revision": "R1",
                        "extraction_status": "verified",
                    },
                    {
                        "file_id": right_fid,
                        "schedule_name": "TCS",
                        "row_key": "100-Existing",
                        "chainage_start": 100.0,
                        "chainage_end": 200.0,
                        "length_m": 100.0,
                        "item_code": "TCS-9",
                        "source_locator": "page 3 row 2",
                        "raw": {"code": "TCS-9"},
                        "units": {"chainage_start": "m", "chainage_end": "m", "length_m": "m"},
                        "chainage_basis": "Existing",
                        "alignment_id": "MAIN",
                        "revision": "R1",
                        "extraction_status": "verified",
                    },
                ]
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/analytical/schedule_rows",
                        headers=admin_headers,
                        json={"rows": schedule_rows},
                    ).status_code,
                    201,
                )

                # Run DuckDB schedule comparison + specialist agent via single DB owner.
                comparisons = client.post(
                    f"/api/runs/{run_id}/comparisons/schedules",
                    headers=admin_headers,
                    json={"left_file_id": left_fid, "right_file_id": right_fid},
                ).json()
                self.assertEqual(
                    sorted(c["result_status"] for c in comparisons),
                    ["difference", "not_evaluated"],
                )

                # Verify /api/rulebook includes curated_rules catalog.
                rulebook = client.get("/api/rulebook", headers=officer_headers).json()
                self.assertEqual(len(rulebook["curated_rules"]["executable"]), 5)
                self.assertEqual(len(rulebook["curated_rules"]["pending_verification"]), 3)

                # Generate tier-1 findings from persisted DuckDB comparison differences.
                gen_res = client.post(
                    f"/api/runs/{run_id}/findings/generate",
                    headers=admin_headers,
                    json={},
                )
                self.assertEqual(gen_res.status_code, 200)
                self.assertEqual(gen_res.json()["created"], 1)

                tier1_findings = client.get(
                    f"/api/runs/{run_id}/findings",
                    headers=officer_headers,
                    params={"tier": "tier_1"},
                ).json()
                self.assertEqual(len(tier1_findings), 1)
                self.assertEqual(len(tier1_findings[0]["sources"]), 2)

                # Create prior finding and link revision history.
                prior_finding = client.post(
                    f"/api/runs/{prior_run}/findings",
                    headers=admin_headers,
                    json={
                        "finding": {
                            "domain": "schedule",
                            "severity": "major",
                            "tier": "tier_1",
                            "status": "potential_discrepancy",
                            "title": "Prior TCS issue",
                            "rule_or_method": "manual check",
                        },
                        "sources": [
                            {
                                "file_id": prior_fids[0],
                                "source_label": "a",
                                "page_number": 1,
                                "extracted_value": "TCS-1",
                                "extraction_status": "verified",
                            }
                        ],
                    },
                ).json()["finding_id"]

                rev_link = client.post(
                    f"/api/runs/{run_id}/revision-links",
                    headers=officer_headers,
                    json={
                        "finding_id": tier1_findings[0]["finding_id"],
                        "prior_run_id": prior_run,
                        "prior_finding_id": prior_finding,
                        "note": "Explicit officer revision link",
                    },
                )
                self.assertEqual(rev_link.status_code, 201)
                self.assertEqual(rev_link.json()["reviewer"], "officer-synth")

                # Create Tier-2 visual finding with local crop.
                visual_finding = client.post(
                    f"/api/runs/{run_id}/findings",
                    headers=admin_headers,
                    json={
                        "finding": {
                            "domain": "visual",
                            "severity": "advisory",
                            "tier": "tier_2",
                            "status": "needs_review",
                            "title": "Synthetic visual digit check",
                            "rule_or_method": "manual crop review",
                        },
                        "sources": [
                            {
                                "file_id": left_fid,
                                "source_label": "crop_a",
                                "page_number": 2,
                                "extracted_value": "11",
                                "evidence_relative_path": "evidence/visual_crop.png",
                                "extraction_status": "unverified",
                            }
                        ],
                    },
                ).json()
                vf_id = visual_finding["finding_id"]
                self.assertEqual(visual_finding["evidence_crop_path"], "evidence/visual_crop.png")
                self.assertEqual(
                    len(client.get(f"/api/runs/{run_id}/visual-queue", headers=officer_headers).json()),
                    1,
                )

                # Crop route rejects missing auth and serves crop with verified bearer token.
                self.assertEqual(
                    client.get(f"/api/runs/{run_id}/findings/{vf_id}/crop").status_code, 401
                )
                crop_resp = client.get(
                    f"/api/runs/{run_id}/findings/{vf_id}/crop",
                    headers=officer_headers,
                )
                self.assertEqual(crop_resp.status_code, 200)
                self.assertEqual(crop_resp.content, b"SYNTHETIC-PNG-V2")

                # Edit digit decision queues revalidation and keeps original evidence unchanged.
                edit_resp = client.patch(
                    f"/api/findings/{vf_id}/decision",
                    headers=officer_headers,
                    json={"run_id": run_id, "decision": "edit_digit", "edited_value": "12"},
                )
                self.assertEqual(edit_resp.status_code, 200)
                self.assertEqual(edit_resp.json()["finding"]["review_status"], "edited")
                self.assertEqual(edit_resp.json()["finding"]["value_a"], "11")

                decision_id = edit_resp.json()["decision_id"]
                self.assertEqual(
                    client.patch(
                        f"/api/findings/{vf_id}/decision",
                        headers=officer_headers,
                        json={"run_id": run_id, "decision": "confirm"},
                    ).status_code,
                    400,
                )

                # Revalidation transition: pending -> running -> completed with new finding.
                self.assertEqual(
                    client.patch(
                        f"/api/runs/{run_id}/revalidation/{decision_id}",
                        headers=admin_headers,
                        json={"status": "running"},
                    ).status_code,
                    200,
                )
                reval_finding_id = client.post(
                    f"/api/runs/{run_id}/findings",
                    headers=admin_headers,
                    json={
                        "finding": {
                            "domain": "visual",
                            "severity": "advisory",
                            "tier": "tier_2",
                            "status": "needs_review",
                            "title": "Revalidated visual digit check",
                            "rule_or_method": "revalidation after edit_digit",
                        },
                        "sources": [
                            {
                                "file_id": left_fid,
                                "source_label": "crop_a",
                                "page_number": 2,
                                "extracted_value": "12",
                                "evidence_relative_path": "evidence/visual_crop.png",
                                "extraction_status": "verified",
                            }
                        ],
                    },
                ).json()["finding_id"]
                reval_done = client.patch(
                    f"/api/runs/{run_id}/revalidation/{decision_id}",
                    headers=admin_headers,
                    json={"status": "completed", "result_finding_id": reval_finding_id},
                )
                self.assertEqual(reval_done.status_code, 200)
                self.assertEqual(reval_done.json()["result_finding_id"], reval_finding_id)

                # Completeness items + officer exemption + Tier-3 judgement checklist.
                comp_ids = client.post(
                    f"/api/runs/{run_id}/completeness",
                    headers=admin_headers,
                    json={
                        "items": [
                            {
                                "category": "GAD",
                                "required_document": "Bridge GAD",
                                "status": "missing",
                            }
                        ]
                    },
                ).json()["item_ids"]
                comp_dec = client.patch(
                    f"/api/runs/{run_id}/completeness/{comp_ids[0]}/decision",
                    headers=officer_headers,
                    json={"decision": "stage_exempt", "note": "Not required at stage"},
                )
                self.assertEqual(comp_dec.status_code, 200)
                self.assertEqual(comp_dec.json()["status"], "missing")
                self.assertEqual(comp_dec.json()["effective_status"], "stage_exempt")

                self.assertEqual(
                    client.patch(
                        f"/api/runs/{run_id}/completeness/MISSING/decision",
                        headers=officer_headers,
                        json={"decision": "stage_exempt"},
                    ).status_code,
                    404,
                )

                client.post(
                    f"/api/runs/{run_id}/judgement",
                    headers=admin_headers,
                    json={"item_id": "J1", "title": "Hydrology engineering judgement"},
                )
                judg_dec = client.patch(
                    f"/api/runs/{run_id}/judgement/J1/decision",
                    headers=officer_headers,
                    json={"decision": "needs_info", "note": "Verify catchment area"},
                )
                self.assertEqual(judg_dec.status_code, 200)
                self.assertEqual(judg_dec.json()["officer_decision"]["decision"], "needs_info")

                # Summary & JSON export checks.
                summary = client.get(
                    f"/api/runs/{run_id}/summary", headers=officer_headers
                ).json()
                self.assertEqual(summary["file_count"], 2)
                self.assertEqual(summary["missing_blank_count"], 0)
                self.assertEqual(summary["findings_by_severity"]["advisory"], 3)

                export_payload = client.get(
                    f"/api/runs/{run_id}/export", headers=officer_headers
                ).json()
                self.assertEqual(len(export_payload["revision_links"]), 1)
                self.assertEqual(len(export_payload["revalidation_queue"]), 1)
                self.assertEqual(len(export_payload["judgement_checklist"]), 1)

    def test_app_v2_sqlite_test(self) -> None:
        self.exercise("sqlite_test")

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb not installed")
    def test_app_v2_duckdb(self) -> None:
        self.exercise("duckdb")


if __name__ == "__main__":
    unittest.main()
