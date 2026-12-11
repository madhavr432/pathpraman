"""Synthetic tests for authenticated engineering validation endpoints in app_v2."""
from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from app_v2.main import create_app
from app_v2.provision_tokens import provision_token


class AppV2EngineeringTests(unittest.TestCase):
    def exercise(self, engine: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            auth_file = tmp_path / "auth_tokens.json"
            _, _, admin_tok = provision_token(
                auth_file, principal_id="admin-eng", role="admin", run_ids=["*"]
            )
            _, _, ingest_tok = provision_token(
                auth_file, principal_id="ingest-eng", role="ingestion", run_ids=["*"]
            )
            admin_h = {"Authorization": f"Bearer {admin_tok}"}
            ingest_h = {"Authorization": f"Bearer {ingest_tok}"}

            app = create_app(
                data_dir=tmp_path / "data_v2",
                engine=engine,
                auth_file=auth_file,
            )
            with TestClient(app, base_url="http://127.0.0.1") as client:
                run_id = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "Synthetic Engineering", "package_mode": "HAM"},
                ).json()["run_id"]
                other_run = client.post(
                    "/api/runs",
                    headers=admin_h,
                    json={"project_name": "Other Run", "package_mode": "HAM"},
                ).json()["run_id"]

                _, _, rev_tok = provision_token(
                    auth_file, principal_id="rev-eng", role="reviewer", run_ids=[run_id]
                )
                _, _, scoped_ingest_tok = provision_token(
                    auth_file, principal_id="ingest-scoped", role="ingestion", run_ids=[run_id]
                )
                app.state.auth_store.reload()
                rev_h = {"Authorization": f"Bearer {rev_tok}"}
                scoped_ingest_h = {"Authorization": f"Bearer {scoped_ingest_tok}"}

                import pymupdf
                fixture=pymupdf.open();fixture.new_page().insert_text((30,50),"Synthetic clause 1; test only");std_bytes=fixture.tobytes();fixture.close()
                file_ids = client.post(
                    f"/api/runs/{run_id}/files",
                    headers=ingest_h,
                    json={
                        "files": [
                            {
                                "original_name": "cost.xlsx",
                                "relative_path": "uploads/cost.xlsx",
                                "extension": "xlsx",
                                "size_bytes": 100,
                                "sha256": hashlib.sha256(b"cost").hexdigest(),
                                "ingestion_status": "processed",
                            },
                            {
                                "original_name": "geometry.pdf",
                                "relative_path": "uploads/geometry.pdf",
                                "extension": "pdf",
                                "size_bytes": 4,
                                "sha256": hashlib.sha256(b"geom").hexdigest(),
                                "ingestion_status": "processed",
                            },
                            {
                                "original_name": "synthetic_standard.pdf",
                                "relative_path": "uploads/synthetic_standard.pdf",
                                "extension": "pdf",
                                "size_bytes": len(std_bytes),
                                "sha256": hashlib.sha256(std_bytes).hexdigest(),
                                "ingestion_status": "processed",
                            },
                        ]
                    },
                ).json()["file_ids"]
                cost_fid, geom_fid, std_fid = file_ids
                (app.state.db.op.run_root(run_id)/"uploads/synthetic_standard.pdf").write_bytes(std_bytes)
                (app.state.db.op.run_root(run_id)/"uploads/geometry.pdf").write_bytes(b"geom")

                cost_rows = []
                for i, q, rate, amt, flag, verified in [
                    (1, 2, 3, 6, "ok", True),
                    (2, 2, 3, 8, "cached_ok", True),
                    (3, None, 3, 0, "ok", True),
                    (4, 2, 3, 6, "ok", False),
                    (5, None, None, None, "#REF!", True),
                    (6, 2, 3, 6, "ok", True),
                ]:
                    cost_rows.append(
                        {
                            "file_id": cost_fid,
                            "sheet_name": "BOQ",
                            "row_ref": str(i),
                            "source_locator": f"row {i}",
                            "quantity": q,
                            "rate": rate,
                            "amount": amt,
                            "formula_status": flag,
                            "extraction_status": "verified" if verified else "uncertain",
                            "raw": {"record_kind": "cached_error" if i == 5 else "line_item"},
                            "units": {
                                "quantity": "m",
                                "rate": "INR/km" if i == 6 else "INR/m",
                                "amount": "INR",
                            },
                        }
                    )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/analytical/cost_rows",
                        headers=scoped_ingest_h,
                        json={"rows": cost_rows},
                    ).status_code,
                    201,
                )

                # Unauthenticated / reviewer / cross-run callers are rejected.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/engineering/cost-checks",
                        json={"file_id": cost_fid},
                    ).status_code,
                    401,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/engineering/cost-checks",
                        headers=rev_h,
                        json={"file_id": cost_fid},
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{other_run}/engineering/cost-checks",
                        headers=scoped_ingest_h,
                        json={"file_id": cost_fid},
                    ).status_code,
                    403,
                )

                cost_resp = client.post(
                    f"/api/runs/{run_id}/engineering/cost-checks",
                    headers=scoped_ingest_h,
                    json={"file_id": cost_fid, "tolerance_inr": "0.01"},
                )
                self.assertEqual(cost_resp.status_code, 200)
                cost_body = cost_resp.json()
                self.assertTrue(cost_body["officer_review_required"])
                self.assertEqual(cost_body["approval_status"], "pending_officer_review")
                self.assertEqual(
                    Counter(r["result_status"] for r in cost_body["results"]),
                    {"match": 1, "difference": 2, "not_evaluated": 3},
                )

                # Negative tolerance fails cleanly with 400 and marks stage failed.
                bad_cost = client.post(
                    f"/api/runs/{run_id}/engineering/cost-checks",
                    headers=scoped_ingest_h,
                    json={"file_id": cost_fid, "tolerance_inr": "-1"},
                )
                self.assertEqual(bad_cost.status_code, 400)
                self.assertEqual(
                    client.get(f"/api/runs/{run_id}", headers=rev_h).json()["status"],
                    "failed",
                )

                # Geometry curve rows + admin-only synthetic rule registration + evaluation.
                curve_rows = [
                    {
                        "file_id": geom_fid,
                        "source_locator": f"row {i}",
                        "radius_m": radius,
                        "curve_type": curve,
                        "units": {"radius_m": "m"},
                        "extraction_status": status,
                    }
                    for i, radius, status, curve in [
                        (1, 100, "verified", "horizontal"),
                        (2, 60, "verified", "horizontal"),
                        (3, 100, "uncertain", "horizontal"),
                        (4, 100, "verified", "vertical"),
                    ]
                ]
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/analytical/curve_rows",
                        headers=scoped_ingest_h,
                        json={"rows": curve_rows},
                    ).status_code,
                    201,
                )

                cfg = {
                    "table": "curve_rows",
                    "parameter": "radius_m",
                    "operator": "min",
                    "minimum": 80,
                    "context": {"curve_type": "horizontal"},
                    "standard_file_id": std_fid,
                    "standard_locator": "page 1, Synthetic clause 1",
                }
                req_body = {
                    "requirement_id": "SYNTH-CURVE-1",
                    "standard_title": "Synthetic standard NOT IRC",
                    "edition_year": 2020,
                    "clause_ref": "Synthetic clause 1",
                    "units": "m",
                    "verification_status": "verified",
                    "applicability": "applicable",
                    "authoritative_source": "Synthetic fixture only",
                    "approval_note": "Synthetic test attestation",
                    "rule_logic": cfg,
                }
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/requirements", headers=scoped_ingest_h, json=req_body
                    ).status_code,
                    403,
                )
                reg_resp = client.post(
                    f"/api/runs/{run_id}/requirements", headers=admin_h, json=req_body
                )
                self.assertEqual(reg_resp.status_code, 201)
                self.assertEqual(reg_resp.json()["approved_by"], "admin-eng")

                eval_resp = client.post(
                    f"/api/runs/{run_id}/engineering/evaluate-rule",
                    headers=scoped_ingest_h,
                    json={"requirement_id": "SYNTH-CURVE-1", "file_id": geom_fid},
                )
                self.assertEqual(eval_resp.status_code, 200)
                eval_body = eval_resp.json()
                self.assertEqual(eval_body["evaluation_status"], "evaluated")
                self.assertTrue(eval_body["officer_review_required"])
                self.assertEqual(eval_body["approval_status"], "pending_officer_review")
                self.assertEqual(
                    Counter(r["result_status"] for r in eval_body["results"]),
                    {"match": 1, "difference": 1, "not_evaluated": 2},
                )

                # Total checks and geometry checks endpoints with synthetic fixtures.
                tot_fid = client.post(
                    f"/api/runs/{run_id}/files",
                    headers=ingest_h,
                    json={
                        "files": [
                            {
                                "original_name": "totals_fixture.xlsx",
                                "relative_path": "uploads/totals_fixture.xlsx",
                                "extension": "xlsx",
                                "size_bytes": 100,
                                "sha256": hashlib.sha256(b"totals").hexdigest(),
                                "ingestion_status": "processed",
                            }
                        ]
                    },
                ).json()["file_ids"][0]

                def save_cost_row(ref: str, amount: float, kind: str, members: list[str] | None = None) -> str:
                    resp = client.post(
                        f"/api/runs/{run_id}/analytical/cost_rows",
                        headers=scoped_ingest_h,
                        json={
                            "rows": [
                                {
                                    "file_id": tot_fid,
                                    "sheet_name": "BOQ",
                                    "row_ref": ref,
                                    "source_locator": ref,
                                    "amount": amount,
                                    "formula_status": "literal",
                                    "extraction_status": "verified",
                                    "units": {"amount": "INR"},
                                    "raw": {"record_kind": kind, "member_record_ids": members},
                                }
                            ]
                        },
                    )
                    self.assertEqual(resp.status_code, 201)
                    return resp.json()["record_ids"][0]

                x_id = save_cost_row("1", 20, "line_item")
                y_id = save_cost_row("2", 30, "line_item")
                sub_id = save_cost_row("3", 50, "subtotal", [x_id, y_id])
                save_cost_row("4", 51, "grand_total", [sub_id])
                save_cost_row("5", 70, "grand_total", [sub_id, x_id])

                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/engineering/total-checks",
                        headers=rev_h,
                        json={"file_id": tot_fid},
                    ).status_code,
                    403,
                )
                tot_resp = client.post(
                    f"/api/runs/{run_id}/engineering/total-checks",
                    headers=scoped_ingest_h,
                    json={"file_id": tot_fid, "tolerance_inr": "0.01"},
                )
                self.assertEqual(tot_resp.status_code, 200)
                tot_body = tot_resp.json()
                self.assertTrue(tot_body["officer_review_required"])
                self.assertEqual(tot_body["stage_status"], "completed_with_warnings")
                self.assertEqual(
                    sorted(r["result_status"] for r in tot_body["results"]),
                    ["difference", "match", "not_evaluated"],
                )

                # Geometry checks: simple circular arc + EPSG:4326 horizontal geodesic LineString.
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/analytical/curve_rows",
                        headers=scoped_ingest_h,
                        json={
                            "rows": [
                                {
                                    "file_id": tot_fid,
                                    "source_locator": "arc",
                                    "radius_m": 100,
                                    "curve_type": "horizontal",
                                    "units": {"radius_m": "m"},
                                    "raw": {
                                        "geometry_model": "simple_circular",
                                        "angle_unit": "deg",
                                        "arc_length_unit": "m",
                                        "deflection_angle": 90,
                                        "arc_length": 157.0796327,
                                    },
                                    "extraction_status": "verified",
                                }
                            ]
                        },
                    ).status_code,
                    201,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/analytical/kmz_features",
                        headers=scoped_ingest_h,
                        json={
                            "rows": [
                                {
                                    "file_id": tot_fid,
                                    "feature_id": "line",
                                    "source_locator": "line",
                                    "geometry_type": "LineString",
                                    "length_m": 111.31949,
                                    "units": {"length_m": "m"},
                                    "raw": {
                                        "crs": "EPSG:4326",
                                        "length_basis": "horizontal_geodesic",
                                        "coordinates": [[0, 0], [0.001, 0]],
                                    },
                                    "extraction_status": "verified",
                                }
                            ]
                        },
                    ).status_code,
                    201,
                )
                self.assertEqual(
                    client.post(
                        f"/api/runs/{run_id}/engineering/geometry-checks",
                        headers=rev_h,
                        json={"file_id": tot_fid},
                    ).status_code,
                    403,
                )
                geom_resp = client.post(
                    f"/api/runs/{run_id}/engineering/geometry-checks",
                    headers=scoped_ingest_h,
                    json={"file_id": tot_fid, "tolerance_m": "0.01"},
                )
                self.assertEqual(geom_resp.status_code, 200)
                geom_body = geom_resp.json()
                self.assertTrue(geom_body["officer_review_required"])
                self.assertEqual(geom_body["approval_status"], "pending_officer_review")
                self.assertEqual(
                    [r["result_status"] for r in geom_body["results"]],
                    ["match", "match"],
                )

                # Verify rule approval provenance logged in summary pipeline_events.
                events = client.get(f"/api/runs/{run_id}/summary", headers=rev_h).json()[
                    "pipeline_events"
                ]
                self.assertTrue(
                    any(
                        e["stage"] == "rule_registration" and "approved_by=admin-eng" in e["message"]
                        for e in events
                    )
                )

    def test_engineering_sqlite_test(self) -> None:
        self.exercise("sqlite_test")

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb not installed")
    def test_engineering_duckdb(self) -> None:
        self.exercise("duckdb")


if __name__ == "__main__":
    unittest.main()
