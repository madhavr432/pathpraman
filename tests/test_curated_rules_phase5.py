"""Synthetic tests for Phase 5: Source-verified curated IRC rules & exception handling."""
from __future__ import annotations

from collections import Counter
import hashlib
import tempfile

import pytest

from dpr_database_v2.backend.app.db import DPRDatabase
from dpr_database_v2.backend.app.db.curated_rules import (
    CURATED_IRC_RULES,
    PENDING_VERIFICATION_RULES,
    list_curated_rules_catalog,
    seed_curated_rules_and_judgement,
)
from dpr_database_v2.backend.app.db.engineering_validation import EngineeringValidation
from dpr_database_v2.backend.app.db.finding_generation import FindingsGenerator


def _reg_file(db: DPRDatabase, run_id: str, name: str, data: bytes = b"synthetic") -> tuple[str, str]:
    (db.op.run_root(run_id) / "uploads" / name).write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    fid = db.register_uploaded_files(
        run_id,
        [
            {
                "original_name": name,
                "relative_path": f"uploads/{name}",
                "extension": ".pdf",
                "size_bytes": len(data),
                "sha256": sha,
                "ingestion_status": "processed",
            }
        ],
    )[0]
    return fid, sha


def test_curated_rules_catalog_has_verified_and_pending() -> None:
    catalog = list_curated_rules_catalog()
    exec_ids = {r["requirement_id"] for r in catalog["executable"]}
    pend_ids = {r["requirement_id"] for r in catalog["pending_verification"]}
    assert "IRC-SP84-PS-1500" in exec_ids
    assert {"IRC-SP84-VCR-KVALUE", "IRC-SP84-MEDIAN-WIDTH", "IRC-SP84-DESIGN-SPEED"} == pend_ids
    assert len(CURATED_IRC_RULES) == 5
    assert len(PENDING_VERIFICATION_RULES) == 3


def test_paved_shoulder_rule_pass_fail_missing_and_run_linkage() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        with DPRDatabase(tmp, engine="sqlite_test") as db:
            run_id = db.create_run("Phase5 Test")
            other_run = db.create_run("Other Run")
            seed = seed_curated_rules_and_judgement(db, run_id)
            assert seed["rules_seeded"] == 5

            fid, _ = _reg_file(db, run_id, "tcs.pdf")
            db.analytical.save_rows(
                run_id,
                "tcs_rows",
                [
                    {
                        "file_id": fid,
                        "source_locator": "tcs.pdf: page 1, row 1",
                        "tcs_id": "TCS-1",
                        "chainage": 1000.0,
                        "road_element": "Paved Shoulder",
                        "width_m": 1.5,
                        "side": "LHS",
                        "chainage_basis": "Design",
                        "units": {"chainage": "m", "width_m": "m"},
                        "extraction_status": "verified",
                    },
                    {
                        "file_id": fid,
                        "source_locator": "tcs.pdf: page 1, row 2",
                        "tcs_id": "TCS-2",
                        "chainage": 2000.0,
                        "road_element": "Paved Shoulder",
                        "width_m": 1.0,  # fails 1.5 m min
                        "side": "RHS",
                        "chainage_basis": "Design",
                        "units": {"chainage": "m", "width_m": "m"},
                        "extraction_status": "verified",
                    },
                    {
                        "file_id": fid,
                        "source_locator": "tcs.pdf: page 1, row 3",
                        "tcs_id": "TCS-3",
                        "chainage": 3000.0,
                        "road_element": "Paved Shoulder",
                        "width_m": None,  # missing input
                        "side": "LHS",
                        "chainage_basis": "Design",
                        "units": {"chainage": "m"},
                        "extraction_status": "verified",
                    },
                    {
                        "file_id": fid,
                        "source_locator": "tcs.pdf: page 1, row 4",
                        "tcs_id": "TCS-4",
                        "chainage": 4000.0,
                        "road_element": "Paved Shoulder",
                        "width_m": 1.0,
                        "side": "LHS",
                        "chainage_basis": "Unknown",  # unknown basis -> not_evaluated
                        "units": {"chainage": "m", "width_m": "m"},
                        "extraction_status": "verified",
                    },
                ],
            )

            ev = EngineeringValidation(db).evaluate_rule(run_id, "IRC-SP84-PS-1500", fid)
            assert ev["status"] == "evaluated"
            statuses = Counter(r["result_status"] for r in ev["results"])
            assert statuses == Counter({"match": 1, "difference": 1, "not_evaluated": 2})

            fg = FindingsGenerator(db).generate(run_id)
            assert fg["created"] == 1
            finding = db.list_findings(run_id)[0]
            assert finding["code_clause_ref"] == "IRC:SP:84-2019 Cl. 2.6"

            # Missing requirement in other_run must fail closed.
            other_fid, _ = _reg_file(db, other_run, "tcs_other.pdf")
            with pytest.raises(ValueError):
                EngineeringValidation(db).evaluate_rule(other_run, "IRC-SP84-PS-1500", other_fid)


def test_exception_evidence_and_incomplete_provenance() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        with DPRDatabase(tmp, engine="sqlite_test") as db:
            run_id = db.create_run("Exception Test")
            tcs_fid, _ = _reg_file(db, run_id, "tcs.pdf")
            sched_d_fid, sched_d_sha = _reg_file(db, run_id, "schedule_d.pdf", b"approved deviation")

            base_logic = {
                "rule_source_type": "curated_registry",
                "table": "tcs_rows",
                "parameter": "width_m",
                "operator": "min",
                "minimum": 1.5,
                "context": {"road_element": "Paved Shoulder", "chainage_basis": "Design"},
                "standard_locator": "IRC:SP:84-2019 Cl. 2.6",
            }

            # 1. Mere string exception_source without verified resolution -> not_evaluated
            db.add_requirement(
                run_id,
                "EXC-UNRES",
                "Unresolved Exception",
                edition_year=2019,
                clause_ref="IRC:SP:84-2019 Cl. 2.6",
                authoritative_source="IRC:SP:84-2019",
                exception_source="Schedule D",
                verification_status="verified",
                applicability="applicable",
                units="m",
                rule_logic=base_logic,
            )
            assert EngineeringValidation(db).evaluate_rule(run_id, "EXC-UNRES", tcs_fid)["status"] == "not_evaluated"

            # 2. Invalid SHA-256 in _exception_resolution -> not_evaluated
            db.add_requirement(
                run_id,
                "EXC-BADSHA",
                "Bad SHA Exception",
                edition_year=2019,
                clause_ref="IRC:SP:84-2019 Cl. 2.6",
                authoritative_source="IRC:SP:84-2019",
                exception_source="Schedule D Cl. 4.2",
                verification_status="verified",
                applicability="applicable",
                units="m",
                rule_logic={
                    **base_logic,
                    "_exception_resolution": {
                        "status": "approved",
                        "approved_by": "officer-1",
                        "exception_file_id": sched_d_fid,
                        "exception_sha256": "0" * 64,
                        "exception_locator": "schedule_d.pdf: page 2",
                    },
                },
            )
            assert EngineeringValidation(db).evaluate_rule(run_id, "EXC-BADSHA", tcs_fid)["status"] == "not_evaluated"

            # 3. Valid verified exception evidence -> status == "exception"
            db.add_requirement(
                run_id,
                "EXC-VALID",
                "Valid Schedule D Exception",
                edition_year=2019,
                clause_ref="IRC:SP:84-2019 Cl. 2.6",
                authoritative_source="IRC:SP:84-2019",
                exception_source="Schedule D Cl. 4.2",
                verification_status="verified",
                applicability="applicable",
                units="m",
                rule_logic={
                    **base_logic,
                    "_exception_resolution": {
                        "status": "approved",
                        "approved_by": "officer-1",
                        "exception_file_id": sched_d_fid,
                        "exception_sha256": sched_d_sha,
                        "exception_locator": "schedule_d.pdf: page 2",
                    },
                },
            )
            exc_res = EngineeringValidation(db).evaluate_rule(run_id, "EXC-VALID", tcs_fid)
            assert exc_res["status"] == "exception"
            assert exc_res["exception_locator"] == "schedule_d.pdf: page 2"

            # 4. Incomplete provenance on verified rule is rejected; unknown applicability -> not_evaluated
            with pytest.raises(ValueError):
                db.add_requirement(
                    run_id,
                    "INCOMPLETE-PROV",
                    "Incomplete Provenance",
                    edition_year=2019,
                    clause_ref=None,
                    authoritative_source="IRC:SP:84-2019",
                    verification_status="verified",
                    applicability="applicable",
                    units="m",
                    rule_logic=base_logic,
                )
            db.add_requirement(
                run_id,
                "UNK-APP",
                "Unknown Applicability",
                edition_year=2019,
                clause_ref="IRC:SP:84-2019 Cl. 2.6",
                authoritative_source="IRC:SP:84-2019",
                verification_status="verified",
                applicability="unknown",
                units="m",
                rule_logic=base_logic,
            )
            assert EngineeringValidation(db).evaluate_rule(run_id, "UNK-APP", tcs_fid)["status"] == "not_evaluated"
