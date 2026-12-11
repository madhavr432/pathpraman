"""Specialist agent interfaces and single-owner orchestrator.

All specialist agents operate offline, return structured outputs to the single
DPRDatabase owner, and never open independent DuckDB write connections.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.db import DPRDatabase


@dataclass(frozen=True)
class DocumentDraft:
    relative_path: str
    sha256: str
    size_bytes: int
    format: str
    category: str | None = None
    revision: str | None = None
    page_count: int | None = None
    status: str = "discovered"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvidenceDraft:
    key: str
    document_path: str
    page: int | None = None
    sheet: str | None = None
    cell: str | None = None
    slide: int | None = None
    ref: str | None = None
    bbox: list[float] | None = None
    crop_path: str | None = None
    excerpt: str | None = None
    extraction_method: str = "native"
    extraction_status: str = "unverified"
    confidence_score: float | None = None


@dataclass(frozen=True)
class RecordDraft:
    domain: str
    parameter: str
    evidence_key: str
    asset_id: str | None = None
    raw_value: Any = None
    normalized_value: Any = None
    unit: str | None = None
    numeric_value: float | None = None
    chainage_basis: str = "Unknown"
    alignment_id: str | None = None
    start_m: float | None = None
    end_m: float | None = None
    revision: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RequirementDraft:
    requirement_id: str
    standard_title: str
    edition_year: int | None = None
    clause_ref: str | None = None
    rule_logic: dict[str, Any] = field(default_factory=dict)
    units: str | None = None
    applicability: str = "Unknown"
    verification_status: str = "Unverified"
    authoritative_source: str | None = None
    exception_source: str | None = None


@dataclass(frozen=True)
class CompletenessDraft:
    category: str
    status: str
    evidence_key: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class FindingDraft:
    domain: str
    severity: str
    status: str
    title: str
    rule_or_method: str
    suggested_action: str
    source_a_key: str | None = None
    source_b_key: str | None = None
    source_a_id: str | None = None
    source_b_id: str | None = None
    value_a: Any = None
    value_b: Any = None
    requirement_id: str | None = None
    code_clause_ref: str | None = None
    applicability_assumptions: str | None = None
    extraction_status: str = "unverified"
    confidence_score: float | None = None
    tier: int = 1


@dataclass(frozen=True)
class JudgementItemDraft:
    item_id: str
    title: str
    source_ref: str | None = None


@dataclass
class AgentOutput:
    documents: list[DocumentDraft] = field(default_factory=list)
    evidence: list[EvidenceDraft] = field(default_factory=list)
    records: list[RecordDraft] = field(default_factory=list)
    requirements: list[RequirementDraft] = field(default_factory=list)
    completeness: list[CompletenessDraft] = field(default_factory=list)
    findings: list[FindingDraft] = field(default_factory=list)
    judgement_items: list[JudgementItemDraft] = field(default_factory=list)


class SpecialistAgent(ABC):
    """Base contract for offline specialist agents (no direct DB ownership)."""

    agent_name: str
    task_id: str

    @abstractmethod
    def run(self, run_id: str, payload: dict[str, Any], db_view: "ReadOnlyRunView") -> AgentOutput:
        """Analyze inputs or read-only DB views and return structured drafts."""


class ReadOnlyRunView:
    """Scoped read-only facade exposing run queries to specialist agents."""

    def __init__(self, db: DPRDatabase, run_id: str) -> None:
        self._db = db
        self._run_id = run_id

    def overlap_pairs(self, parameter: str) -> list[dict[str, Any]]:
        """Query candidate pairs sharing basis, alignment, revision, and unit."""
        return self._db.overlap_pairs(self._run_id, parameter)

    def list_documents(self) -> list[dict[str, Any]]:
        return self._db.list_documents(self._run_id)

    def list_records(self) -> list[dict[str, Any]]:
        return self._db.list_records(self._run_id)

    def list_revalidation(self, status: str | None = None) -> list[dict[str, Any]]:
        return self._db.list_revalidation(self._run_id, status=status)


class SameBasisComparisonAgent(SpecialistAgent):
    """Compares overlapping records strictly within matching chainage basis."""

    agent_name = "same_basis_comparator"
    task_id = "compare-overlaps"

    def run(self, run_id: str, payload: dict[str, Any], db_view: ReadOnlyRunView) -> AgentOutput:
        parameters = payload.get("parameters", [])
        domain = payload.get("domain", "Technical Schedule Validation")
        severity = payload.get("severity", "Major")
        output = AgentOutput()

        for parameter in parameters:
            for pair in db_view.overlap_pairs(parameter):
                if pair["value_a"] == pair["value_b"]:
                    continue
                output.findings.append(
                    FindingDraft(
                        domain=domain,
                        severity=severity,
                        status="Potential discrepancy",
                        title=f"{parameter} mismatch across overlapping documents",
                        rule_or_method="same-basis interval comparison",
                        suggested_action="Verify both source documents at overlapping chainage",
                        source_a_id=pair["source_a_id"],
                        source_b_id=pair["source_b_id"],
                        value_a=pair["value_a"],
                        value_b=pair["value_b"],
                        applicability_assumptions=(
                            f"Matched basis/alignment/revision/unit on "
                            f"[{pair['start_a']}, {pair['end_a']}) vs [{pair['start_b']}, {pair['end_b']})"
                        ),
                        extraction_status="unverified",
                        tier=1,
                    )
                )
        return output


class AgentOrchestrator:
    """Single-writer orchestrator committing specialist outputs to DPRDatabase."""

    def __init__(self, db: DPRDatabase) -> None:
        self._db = db

    def execute_agent(
        self,
        run_id: str,
        agent: SpecialistAgent,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, list[str]]:
        """Run a specialist agent and persist its drafts through the single DB owner."""
        self._db.set_task(run_id, agent.task_id, agent.agent_name, "running")
        try:
            view = ReadOnlyRunView(self._db, run_id)
            output = agent.run(run_id, payload or {}, view)
            persisted = self._commit_output(run_id, output)
        except Exception as exc:
            self._db.set_task(run_id, agent.task_id, agent.agent_name, "failed", error=str(exc))
            raise
        self._db.set_task(run_id, agent.task_id, agent.agent_name, "completed")
        return persisted

    def _commit_output(self, run_id: str, output: AgentOutput) -> dict[str, list[str]]:
        doc_ids_by_path: dict[str, str] = {
            doc["relative_path"]: doc["document_id"] for doc in self._db.list_documents(run_id)
        }
        evidence_ids_by_key: dict[str, str] = {}
        record_ids: list[str] = []
        finding_ids: list[str] = []

        for doc in output.documents:
            doc_id = self._db.add_document(
                run_id,
                relative_path=doc.relative_path,
                sha256=doc.sha256,
                size_bytes=doc.size_bytes,
                format=doc.format,
                category=doc.category,
                revision=doc.revision,
                page_count=doc.page_count,
                status=doc.status,
                metadata=doc.metadata,
            )
            doc_ids_by_path[doc.relative_path.replace("\\", "/")] = doc_id

        for ev in output.evidence:
            doc_path = ev.document_path.replace("\\", "/")
            if doc_path not in doc_ids_by_path:
                raise ValueError(f"Unknown document_path for evidence key {ev.key}: {ev.document_path}")
            ev_id = self._db.add_evidence(
                run_id,
                doc_ids_by_path[doc_path],
                page=ev.page,
                sheet=ev.sheet,
                cell=ev.cell,
                slide=ev.slide,
                ref=ev.ref,
                bbox=ev.bbox,
                crop_path=ev.crop_path,
                excerpt=ev.excerpt,
                extraction_method=ev.extraction_method,
                extraction_status=ev.extraction_status,
                confidence_score=ev.confidence_score,
            )
            evidence_ids_by_key[ev.key] = ev_id

        for rec in output.records:
            rec_id = self._db.add_record(
                run_id,
                domain=rec.domain,
                parameter=rec.parameter,
                evidence_id=self._resolve_evidence(rec.evidence_key, evidence_ids_by_key),
                asset_id=rec.asset_id,
                raw_value=rec.raw_value,
                normalized_value=rec.normalized_value,
                unit=rec.unit,
                numeric_value=rec.numeric_value,
                chainage_basis=rec.chainage_basis,
                alignment_id=rec.alignment_id,
                start_m=rec.start_m,
                end_m=rec.end_m,
                revision=rec.revision,
                attributes=rec.attributes,
            )
            record_ids.append(rec_id)

        for req in output.requirements:
            self._db.add_requirement(
                run_id,
                requirement_id=req.requirement_id,
                standard_title=req.standard_title,
                edition_year=req.edition_year,
                clause_ref=req.clause_ref,
                rule_logic=req.rule_logic,
                units=req.units,
                applicability=req.applicability,
                verification_status=req.verification_status,
                authoritative_source=req.authoritative_source,
                exception_source=req.exception_source,
            )

        for comp in output.completeness:
            ev_id = self._resolve_evidence(comp.evidence_key, evidence_ids_by_key) if comp.evidence_key else None
            self._db.set_completeness(run_id, comp.category, comp.status, evidence_id=ev_id, notes=comp.notes)

        for finding in output.findings:
            src_a = finding.source_a_id or (
                self._resolve_evidence(finding.source_a_key, evidence_ids_by_key)
                if finding.source_a_key
                else None
            )
            src_b = finding.source_b_id or (
                self._resolve_evidence(finding.source_b_key, evidence_ids_by_key)
                if finding.source_b_key
                else None
            )
            f_id = self._db.add_finding(
                run_id,
                domain=finding.domain,
                severity=finding.severity,
                status=finding.status,
                title=finding.title,
                rule_or_method=finding.rule_or_method,
                suggested_action=finding.suggested_action,
                source_a_id=src_a,
                source_b_id=src_b,
                value_a=finding.value_a,
                value_b=finding.value_b,
                requirement_id=finding.requirement_id,
                code_clause_ref=finding.code_clause_ref,
                applicability_assumptions=finding.applicability_assumptions,
                extraction_status=finding.extraction_status,
                confidence_score=finding.confidence_score,
                tier=finding.tier,
            )
            finding_ids.append(f_id)

        for item in output.judgement_items:
            self._db.add_judgement_item(run_id, item.item_id, item.title, source_ref=item.source_ref)

        return {
            "documents": list(doc_ids_by_path.values()),
            "evidence": list(evidence_ids_by_key.values()),
            "records": record_ids,
            "findings": finding_ids,
        }

    @staticmethod
    def _resolve_evidence(key: str, mapping: dict[str, str]) -> str:
        if key not in mapping:
            raise ValueError(f"Unknown evidence key: {key}")
        return mapping[key]
