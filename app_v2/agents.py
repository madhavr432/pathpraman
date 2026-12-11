"""Specialist agent interfaces and single-owner orchestrator for v2.

Operational writes go to SQLite via DPRDatabase.op and analytical writes go to
DuckDB via DPRDatabase.analytical under a single owning process. Stage completion
is recorded only after both stores finish without error.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app_v2.db import DPRDatabase
from app_v2.semantic import SemanticService


@dataclass
class AgentOutputV2:
    uploaded_files: list[dict[str, Any]] = field(default_factory=list)
    completeness_items: list[dict[str, Any]] = field(default_factory=list)
    extraction_records: list[dict[str, Any]] = field(default_factory=list)
    passages: list[dict[str, Any]] = field(default_factory=list)
    analytical_rows: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    requirements: list[dict[str, Any]] = field(default_factory=list)
    findings: list[tuple[dict[str, Any], list[dict[str, Any]]]] = field(default_factory=list)
    judgement_items: list[dict[str, Any]] = field(default_factory=list)


class ReadOnlyRunViewV2:
    """Scoped read-only facade exposing v2 operational and analytical queries."""

    def __init__(self, db: DPRDatabase, run_id: str) -> None:
        self._db = db
        self._run_id = run_id

    def list_files(self) -> list[dict[str, Any]]:
        return self._db.list_files(self._run_id)

    def list_completeness(self) -> list[dict[str, Any]]:
        return self._db.list_completeness(self._run_id)

    def list_findings(self, **filters: Any) -> list[dict[str, Any]]:
        return self._db.list_findings(self._run_id, **filters)

    def list_analytical_rows(self, table: str) -> list[dict[str, Any]]:
        return self._db.analytical.list_rows(self._run_id, table)

    def list_comparisons(self) -> list[dict[str, Any]]:
        return self._db.analytical.list_comparisons(self._run_id)

    def list_revalidation(self) -> list[dict[str, Any]]:
        return self._db.list_revalidation(self._run_id)


class SpecialistAgentV2(ABC):
    """Base contract for offline v2 specialist agents."""

    agent_name: str
    stage_name: str

    @abstractmethod
    def run(self, run_id: str, payload: dict[str, Any], db_view: ReadOnlyRunViewV2) -> AgentOutputV2:
        """Analyze run inputs and return structured operational/analytical drafts."""


class ScheduleComparisonAgentV2(SpecialistAgentV2):
    """Runs DuckDB schedule comparison and emits multi-source findings for differences."""

    agent_name = "schedule_comparator_v2"
    stage_name = "comparison"

    def run(self, run_id: str, payload: dict[str, Any], db_view: ReadOnlyRunViewV2) -> AgentOutputV2:
        # Differences are constructed from persisted comparison rows produced by DuckDB.
        comparisons = payload.get("comparisons")
        if comparisons is None:
            comparisons = db_view.list_comparisons()

        output = AgentOutputV2()
        for cmp_row in comparisons:
            if cmp_row.get("result_status") != "difference":
                continue
            left_src = json.loads(cmp_row["left_source"])
            right_src = json.loads(cmp_row["right_source"])
            left_val = json.loads(cmp_row["left_value"]) if cmp_row.get("left_value") else None
            right_val = json.loads(cmp_row["right_value"]) if cmp_row.get("right_value") else None
            finding = {
                "run_id": run_id,
                "domain": payload.get("domain", "schedule"),
                "severity": payload.get("severity", "major"),
                "tier": "tier_1",
                "status": "potential_discrepancy",
                "title": f"Schedule difference at {left_src.get('locator')}",
                "description": (
                    f"Delta={cmp_row.get('delta')} {cmp_row.get('unit')}; "
                    f"left={left_val}, right={right_val}"
                ),
                "rule_or_method": cmp_row["method"],
                "suggested_action": "Verify both schedule tables for the matched interval.",
            }
            sources = [
                {
                    "file_id": left_src["file_id"],
                    "source_label": "left",
                    "source_locator": left_src["locator"],
                    "extracted_value": json.dumps(left_val, sort_keys=True),
                    "extraction_status": "verified",
                },
                {
                    "file_id": right_src["file_id"],
                    "source_label": "right",
                    "source_locator": right_src["locator"],
                    "extracted_value": json.dumps(right_val, sort_keys=True),
                    "extraction_status": "verified",
                },
            ]
            output.findings.append((finding, sources))
        return output


class AgentOrchestratorV2:
    """Single-owner orchestrator committing v2 specialist outputs cleanly."""

    def __init__(self, db: DPRDatabase, *, semantic: SemanticService | None = None) -> None:
        self._db = db
        self._semantic = semantic

    def execute_agent(
        self,
        run_id: str,
        agent: SpecialistAgentV2,
        payload: dict[str, Any] | None = None,
        *,
        schedule_pairs: list[tuple[str, str]] | None = None,
        complete_run: bool = False,
    ) -> dict[str, Any]:
        """Run an offline agent and persist SQLite + DuckDB outputs sequentially."""
        self._db.update_run_stage(run_id, agent.stage_name, "processing")
        try:
            view = ReadOnlyRunViewV2(self._db, run_id)
            output = agent.run(run_id, payload or {}, view)
            persisted = self._commit_output(run_id, output, schedule_pairs=schedule_pairs)
        except Exception as exc:
            self._db.update_run_stage(run_id, agent.stage_name, "failed", error_summary=str(exc))
            raise
        if complete_run:
            self._db.update_run_stage(run_id, agent.stage_name, "completed")
        else:
            self._db.log_event(run_id, agent.stage_name, "info", f"{agent.agent_name} completed")
        return persisted

    def _commit_output(
        self,
        run_id: str,
        output: AgentOutputV2,
        *,
        schedule_pairs: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        file_ids = (
            self._db.register_uploaded_files(run_id, output.uploaded_files)
            if output.uploaded_files
            else []
        )
        completeness_ids = (
            self._db.save_completeness_items(run_id, output.completeness_items)
            if output.completeness_items
            else []
        )
        extraction_ids = (
            self._db.save_extracted_records(run_id, output.extraction_records)
            if output.extraction_records
            else []
        )
        indexed_chunk_ids: list[str] = []
        if output.passages:
            if self._semantic is None:
                raise RuntimeError("Semantic service is not configured for passage indexing")
            for p in output.passages:
                indexed_chunk_ids.extend(
                    self._semantic.index_passage(
                        run_id,
                        p["file_id"],
                        p["text"],
                        page=p.get("page"),
                        locator=p.get("locator"),
                        section=p.get("section", ""),
                        kind=p.get("kind", "dpr"),
                        edition=p.get("edition", ""),
                        revision=p.get("revision", ""),
                    )
                )
        analytical_ids: dict[str, list[str]] = {}
        for table, rows in output.analytical_rows.items():
            analytical_ids[table] = self._db.analytical.save_rows(run_id, table, rows)

        comparison_ids: list[str] = []
        for left_file_id, right_file_id in schedule_pairs or []:
            results = self._db.analytical.compare_schedules(run_id, left_file_id, right_file_id)
            comparison_ids.extend(r["comparison_id"] for r in results)

        for req in output.requirements:
            req_copy = dict(req)
            req_id = req_copy.pop("requirement_id")
            standard_title = req_copy.pop("standard_title")
            self._db.add_requirement(run_id, req_id, standard_title, **req_copy)

        finding_ids = [
            self._db.save_finding(finding, sources) for finding, sources in output.findings
        ]

        for item in output.judgement_items:
            self._db.add_judgement_item(
                run_id,
                item["item_id"],
                item["title"],
                source_ref=item.get("source_ref"),
            )

        return {
            "file_ids": file_ids,
            "completeness_ids": completeness_ids,
            "extraction_ids": extraction_ids,
            "indexed_chunk_ids": indexed_chunk_ids,
            "analytical_ids": analytical_ids,
            "comparison_ids": comparison_ids,
            "finding_ids": finding_ids,
        }
