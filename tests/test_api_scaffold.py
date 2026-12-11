"""Synthetic end-to-end tests for the FastAPI scaffold and specialist agent interfaces."""
from __future__ import annotations

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents import (
    AgentOrchestrator,
    AgentOutput,
    CompletenessDraft,
    DocumentDraft,
    EvidenceDraft,
    FindingDraft,
    JudgementItemDraft,
    RecordDraft,
    SameBasisComparisonAgent,
    SpecialistAgent,
)
from app.main import create_app


class _SyntheticIngestionAgent(SpecialistAgent):
    agent_name = "synthetic_ingestor"
    task_id = "ingest-synthetic"

    def run(self, run_id: str, payload: dict, db_view) -> AgentOutput:
        return AgentOutput(
            documents=[
                DocumentDraft(
                    relative_path="synthetic_schedule_a.pdf",
                    sha256=hashlib.sha256(b"synthetic_schedule_a.pdf").hexdigest(),
                    size_bytes=128,
                    format="pdf",
                    category="Technical schedule",
                    revision="R1",
                    page_count=3,
                ),
                DocumentDraft(
                    relative_path="synthetic_schedule_b.pdf",
                    sha256=hashlib.sha256(b"synthetic_schedule_b.pdf").hexdigest(),
                    size_bytes=256,
                    format="pdf",
                    category="Technical schedule",
                    revision="R1",
                    page_count=3,
                ),
                DocumentDraft(
                    relative_path="synthetic_existing_c.pdf",
                    sha256=hashlib.sha256(b"synthetic_existing_c.pdf").hexdigest(),
                    size_bytes=192,
                    format="pdf",
                    category="Existing alignment",
                    revision="R1",
                    page_count=2,
                ),
            ],
            evidence=[
                EvidenceDraft(
                    key="ev_a",
                    document_path="synthetic_schedule_a.pdf",
                    page=1,
                    ref="Table 1",
                    excerpt="TCS-1",
                    extraction_status="verified",
                ),
                EvidenceDraft(
                    key="ev_b",
                    document_path="synthetic_schedule_b.pdf",
                    page=2,
                    ref="Table 2",
                    crop_path="crops/synthetic_crop.png",
                    excerpt="TCS-2",
                    extraction_status="verified",
                ),
                EvidenceDraft(
                    key="ev_c",
                    document_path="synthetic_existing_c.pdf",
                    page=1,
                    ref="Table 1",
                    excerpt="TCS-3",
                    extraction_status="verified",
                ),
            ],
            records=[
                RecordDraft(
                    domain="schedule",
                    parameter="TCS",
                    evidence_key="ev_a",
                    normalized_value="TCS-1",
                    unit="code",
                    chainage_basis="Design",
                    alignment_id="SYN-MAIN",
                    start_m=100.0,
                    end_m=200.0,
                    revision="R1",
                ),
                RecordDraft(
                    domain="schedule",
                    parameter="TCS",
                    evidence_key="ev_b",
                    normalized_value="TCS-2",
                    unit="code",
                    chainage_basis="Design",
                    alignment_id="SYN-MAIN",
                    start_m=150.0,
                    end_m=250.0,
                    revision="R1",
                ),
                RecordDraft(
                    domain="schedule",
                    parameter="TCS",
                    evidence_key="ev_c",
                    normalized_value="TCS-3",
                    unit="code",
                    chainage_basis="Existing",
                    alignment_id="SYN-MAIN",
                    start_m=150.0,
                    end_m=250.0,
                    revision="R1",
                ),
            ],
            completeness=[
                CompletenessDraft(
                    category="Technical schedule",
                    status="Present",
                    evidence_key="ev_a",
                    notes="Synthetic schedule present",
                ),
                CompletenessDraft(
                    category="GAD",
                    status="Likely missing",
                    notes="Synthetic missing drawing",
                ),
            ],
            findings=[
                FindingDraft(
                    domain="Visual",
                    severity="Advisory",
                    status="Needs review",
                    title="Synthetic visual digit check",
                    rule_or_method="Manual visual inspection",
                    suggested_action="Inspect crop",
                    source_a_key="ev_b",
                    value_a="11",
                    tier=2,
                )
            ],
            judgement_items=[
                JudgementItemDraft(
                    item_id="J1",
                    title="Synthetic Tier-3 hydrology judgement",
                    source_ref="synthetic_schedule_a.pdf#p1",
                )
            ],
        )


class APIScaffoldTests(unittest.TestCase):
    def exercise(self, engine: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            evidence_dir = root / "evidence"
            crop_file = evidence_dir / "crops" / "synthetic_crop.png"
            crop_file.parent.mkdir(parents=True, exist_ok=True)
            crop_file.write_bytes(b"PNG-SYNTHETIC-CROP")

            app = create_app(data_dir=data_dir, evidence_dir=evidence_dir, engine=engine)
            with TestClient(app) as client:
                self.assertEqual(client.get("/health").json()["engine"], engine)

                run_resp = client.post(
                    "/api/runs",
                    json={"project_name": "Synthetic NHAI Test", "contract_mode": "HAM", "status": "running"},
                )
                self.assertEqual(run_resp.status_code, 201)
                run_id = run_resp.json()["run_id"]

                # Telemetry must be null until explicitly measured.
                status_resp = client.get(f"/api/runs/{run_id}/status")
                self.assertEqual(status_resp.status_code, 200)
                self.assertIsNone(status_resp.json()["telemetry"])

                # Run specialist agents through the single DB owner on app.state.db.
                orchestrator = AgentOrchestrator(app.state.db)
                ingest_result = orchestrator.execute_agent(run_id, _SyntheticIngestionAgent())
                self.assertEqual(len(ingest_result["documents"]), 3)
                self.assertEqual(len(ingest_result["records"]), 3)

                compare_result = orchestrator.execute_agent(
                    run_id,
                    SameBasisComparisonAgent(),
                    {"parameters": ["TCS"], "domain": "Schedule", "severity": "Major"},
                )
                # Only Design vs Design overlaps; Existing vs Design is isolated.
                self.assertEqual(len(compare_result["findings"]), 1)

                overlaps = client.get(f"/api/runs/{run_id}/overlaps", params={"parameter": "TCS"}).json()
                self.assertEqual(len(overlaps), 1)

                # Update measured telemetry.
                tel_resp = client.put(
                    f"/api/runs/{run_id}/telemetry",
                    json={"stage": "comparison", "completed_units": 2, "total_units": 2, "ram_mb": 128.5},
                )
                self.assertEqual(tel_resp.status_code, 200)
                self.assertEqual(tel_resp.json()["telemetry"]["completed_units"], 2)

                # PRD-facing findings and Tier-2 visual queue.
                tier1 = client.get(f"/api/runs/{run_id}/findings", params={"tier": "Tier-1"}).json()
                self.assertEqual(len(tier1), 1)
                self.assertEqual(tier1[0]["tier"], "Tier-1")

                vq = client.get(f"/api/runs/{run_id}/visual-queue").json()
                self.assertEqual(len(vq), 1)
                visual_finding_id = vq[0]["finding_id"]
                crop_ev_id = vq[0]["source_a"]["evidence_id"]
                self.assertEqual(vq[0]["evidence_crop_path"], "crops/synthetic_crop.png")

                # Crop serving requires authenticated reviewer.
                self.assertEqual(
                    client.get(f"/api/runs/{run_id}/evidence/{crop_ev_id}/crop").status_code, 401
                )
                crop_resp = client.get(
                    f"/api/runs/{run_id}/evidence/{crop_ev_id}/crop",
                    headers={"X-Reviewer-Id": "officer-1"},
                )
                self.assertEqual(crop_resp.status_code, 200)
                self.assertEqual(crop_resp.content, b"PNG-SYNTHETIC-CROP")

                # Officer decision: missing auth rejected.
                self.assertEqual(
                    client.patch(
                        f"/api/findings/{visual_finding_id}/decision",
                        json={"run_id": run_id, "decision": "edit_digit", "corrected_value": "12"},
                    ).status_code,
                    401,
                )

                # Edit digit queues durable revalidation without changing original evidence.
                edit_resp = client.patch(
                    f"/api/findings/{visual_finding_id}/decision",
                    headers={"X-Reviewer-Id": "officer-1"},
                    json={"run_id": run_id, "decision": "edit_digit", "corrected_value": "12"},
                )
                self.assertEqual(edit_resp.status_code, 200)
                self.assertEqual(edit_resp.json()["source_a"]["excerpt"], "TCS-2")
                self.assertEqual(edit_resp.json()["latest_review"]["corrected_value"], "12")

                reval = client.get(f"/api/runs/{run_id}/revalidation", params={"status": "pending"}).json()
                self.assertEqual(len(reval), 1)
                event_id = reval[0]["event_id"]

                self.assertEqual(
                    client.patch(
                        f"/api/runs/{run_id}/revalidation/{event_id}",
                        json={"status": "running"},
                    ).status_code,
                    200,
                )
                revalidated_id = app.state.db.add_finding(
                    run_id,
                    domain="Visual",
                    severity="Advisory",
                    status="Needs review",
                    title="Revalidated synthetic visual digit check",
                    rule_or_method="Revalidation after officer edit",
                    suggested_action="Confirm revalidated reading",
                    source_a_id=crop_ev_id,
                    value_a="12",
                    tier=2,
                )
                done_reval = client.patch(
                    f"/api/runs/{run_id}/revalidation/{event_id}",
                    json={"status": "completed", "result_finding_id": revalidated_id},
                )
                self.assertEqual(done_reval.status_code, 200)
                self.assertEqual(done_reval.json()["result_finding_id"], revalidated_id)

                # Completeness exemption & Tier-3 judgement checklist.
                comp_resp = client.patch(
                    f"/api/runs/{run_id}/completeness/GAD/decision",
                    headers={"X-Reviewer-Id": "officer-1"},
                    json={"decision": "stage_exempt", "note": "Synthetic exemption"},
                )
                self.assertEqual(comp_resp.status_code, 200)
                self.assertEqual(comp_resp.json()["officer_decision"]["decision"], "stage_exempt")

                self.assertEqual(
                    client.patch(
                        f"/api/runs/{run_id}/judgement/MISSING/decision",
                        headers={"X-Reviewer-Id": "officer-1"},
                        json={"decision": "needs_info"},
                    ).status_code,
                    404,
                )
                judg_resp = client.patch(
                    f"/api/runs/{run_id}/judgement/J1/decision",
                    headers={"X-Reviewer-Id": "officer-1"},
                    json={"decision": "needs_info", "note": "Need site data"},
                )
                self.assertEqual(judg_resp.status_code, 200)
                self.assertEqual(judg_resp.json()["officer_decision"]["decision"], "needs_info")

                # Export includes PRD findings, history, checklist, and revalidation queue.
                export_resp = client.get(f"/api/runs/{run_id}/export")
                self.assertEqual(export_resp.status_code, 200)
                payload = export_resp.json()
                self.assertEqual(payload["telemetry"]["completed_units"], 2)
                self.assertEqual(len(payload["revalidation_queue"]), 1)
                self.assertEqual(len(payload["completeness_history"]), 1)
                self.assertEqual(len(payload["judgement_history"]), 1)

    def test_api_sqlite(self) -> None:
        self.exercise("sqlite")

    @unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb not installed")
    def test_api_duckdb(self) -> None:
        self.exercise("duckdb")


if __name__ == "__main__":
    unittest.main()
