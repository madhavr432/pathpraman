"""Pydantic request schemas with strict size caps for the v2 FastAPI scaffold."""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

from app_v2.db import Decision, IngestionStatus, RunStatus, Source, UploadedFile


class BoundedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CreateRunRequest(BoundedModel):
    project_name: str = Field(..., min_length=1, max_length=256)
    package_mode: Literal["HAM", "EPC", "Unknown"] = "Unknown"
    revision_label: str = Field(default="R1", min_length=1, max_length=32)
    parent_run_id: str | None = Field(default=None, max_length=128)


class UpdateStageRequest(BoundedModel):
    stage: str = Field(..., min_length=1, max_length=128)
    status: RunStatus
    error_summary: str | None = Field(default=None, max_length=2000)


class LogEventRequest(BoundedModel):
    stage: str = Field(..., min_length=1, max_length=128)
    level: Literal["info", "warning", "error"]
    message: str = Field(..., min_length=1, max_length=4000)
    started_at: str | None = Field(default=None, max_length=64)
    ended_at: str | None = Field(default=None, max_length=64)


class RegisterFilesRequest(BoundedModel):
    files: list[UploadedFile] = Field(..., min_length=1, max_length=500)


class UpdateFileStatusRequest(BoundedModel):
    status: IngestionStatus
    error_message: str | None = Field(default=None, max_length=2000)


class ExtractionRecordInput(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    extractor_name: str = Field(..., min_length=1, max_length=128)
    record_type: str = Field(..., min_length=1, max_length=128)
    source_locator: str = Field(..., min_length=1, max_length=512)
    output_path: str | None = Field(default=None, max_length=512)
    status: IngestionStatus
    confidence: float | None = Field(default=None, ge=0, le=1)
    error_message: str | None = Field(default=None, max_length=2000)


class SaveExtractionsRequest(BoundedModel):
    records: list[ExtractionRecordInput] = Field(..., min_length=1, max_length=500)


class AnalyticalRowsRequest(BoundedModel):
    rows: list[dict[str, Any]] = Field(..., min_length=1, max_length=500)


class ScheduleCompareRequest(BoundedModel):
    left_file_id: str = Field(..., min_length=1, max_length=128)
    right_file_id: str = Field(..., min_length=1, max_length=128)


class CompletenessItemInput(BoundedModel):
    category: str = Field(..., min_length=1, max_length=128)
    required_document: str = Field(..., min_length=1, max_length=256)
    status: Literal["present", "blank", "missing", "uncertain"]
    source_file_id: str | None = Field(default=None, max_length=128)
    source_locator: str | None = Field(default=None, max_length=512)
    notes: str | None = Field(default=None, max_length=2000)


class SaveCompletenessRequest(BoundedModel):
    items: list[CompletenessItemInput] = Field(..., min_length=1, max_length=500)


class CompletenessDecisionRequest(BoundedModel):
    decision: Literal["stage_exempt", "required_pre_approval", "pending"]
    note: str | None = Field(default=None, max_length=2000)


class AddRequirementRequest(BoundedModel):
    requirement_id: str = Field(..., min_length=1, max_length=128)
    standard_title: str = Field(..., min_length=1, max_length=512)
    edition_year: int | None = Field(default=None, ge=1900, le=2100)
    clause_ref: str | None = Field(default=None, max_length=256)
    rule_logic: dict[str, Any] = Field(default_factory=dict)
    units: str | None = Field(default=None, max_length=64)
    verification_status: str = Field(default="unverified", max_length=64)
    applicability: str = Field(default="unknown", max_length=64)
    authoritative_source: str | None = Field(default=None, max_length=512)
    exception_source: str | None = Field(default=None, max_length=512)
    approval_note: str | None = Field(default=None, max_length=512)


class SaveFindingRequest(BoundedModel):
    finding: dict[str, Any]
    sources: list[Source] = Field(default_factory=list, max_length=32)


class FindingDecisionRequest(BoundedModel):
    run_id: str = Field(..., min_length=1, max_length=128)
    decision: Decision
    edited_value: str | None = Field(default=None, max_length=512)
    comment: str | None = Field(default=None, max_length=2000)


class BulkFindingDecisionRequest(BoundedModel):
    finding_ids: list[str] = Field(..., min_length=1, max_length=2000)
    decision: Literal["confirm", "dismiss", "needs_info"]
    comment: str | None = Field(default=None, max_length=2000)


class RevalidationStatusRequest(BoundedModel):
    status: Literal["running", "completed", "failed"]
    result_finding_id: str | None = Field(default=None, max_length=128)
    note: str | None = Field(default=None, max_length=2000)


class JudgementItemCreateRequest(BoundedModel):
    item_id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=512)
    source_ref: str | None = Field(default=None, max_length=512)
    category: str = Field(default="general", min_length=1, max_length=128)


class JudgementDecisionRequest(BoundedModel):
    decision: Literal["pending", "reviewed", "needs_info", "clarification_required", "not_applicable"]
    note: str | None = Field(default=None, max_length=2000)


class RevisionLinkRequest(BoundedModel):
    finding_id: str = Field(..., min_length=1, max_length=128)
    prior_run_id: str = Field(..., min_length=1, max_length=128)
    prior_finding_id: str = Field(..., min_length=1, max_length=128)
    note: str = Field(..., min_length=1, max_length=2000)


class SemanticIndexRequest(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    text: str = Field(..., min_length=1, max_length=100_000)
    page: int | None = Field(default=None, ge=1, le=100_000)
    locator: str | None = Field(default=None, max_length=512)
    section: str = Field(default="", max_length=512)
    kind: Literal["dpr", "standard", "contract"] = "dpr"
    edition: str = Field(default="", max_length=256)
    revision: str = Field(default="", max_length=128)


class SemanticSearchRequest(BoundedModel):
    query: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=50)
    kind: Literal["dpr", "standard", "contract"] | None = None
    edition: str | None = Field(default=None, max_length=256)
    revision: str | None = Field(default=None, max_length=128)
    file_id: str | None = Field(default=None, max_length=128)
    mode: Literal["hybrid", "vector", "keyword"] = "hybrid"


class CostChecksRequest(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    tolerance_inr: str = Field(default="0.01", min_length=1, max_length=32)


class TotalChecksRequest(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    tolerance_inr: str = Field(default="0.01", min_length=1, max_length=32)


class GeometryChecksRequest(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    tolerance_m: str = Field(default="0.01", min_length=1, max_length=32)


class EvaluateRuleRequest(BoundedModel):
    requirement_id: str = Field(..., min_length=1, max_length=128)
    file_id: str = Field(..., min_length=1, max_length=128)


class GenerateFindingsRequest(BoundedModel):
    comparison_ids: list[str] | None = Field(default=None, max_length=2000)
    limit: int = Field(default=200, ge=1, le=2000)


class PipelineRuleTarget(BoundedModel):
    requirement_id: str = Field(..., min_length=1, max_length=128)
    file_id: str = Field(..., min_length=1, max_length=128)

class GISCheckRequest(BoundedModel):
    kind: Literal["alignment", "gradient", "terrain", "land_coverage", "earthwork"]
    record_id: str = Field(..., min_length=1, max_length=128)
    other_record_id: str | None = Field(default=None, max_length=128)
    dem_file_id: str | None = Field(default=None, max_length=128)
    design_file_id: str | None = Field(default=None, max_length=128)
    tolerance: float = Field(..., gt=0, le=100000)


class VisualTableTarget(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    start_page: int = Field(default=1, ge=1, le=1500)
    end_page: int = Field(..., ge=1, le=1500)
    crop_tables: bool = True


class EvidenceCropRequest(BoundedModel):
    page: int = Field(..., ge=1, le=1500)
    bbox: list[float] = Field(..., min_length=4, max_length=4)
    coord_space: Literal["pdf_points", "pdf_bottom_left", "normalized"] = "pdf_points"
    scale: float = Field(default=2.0, ge=0.5, le=3.0)
    source_label: str = Field(default="crop_a", min_length=1, max_length=128)


class MasterPipelineRequest(BoundedModel):
    file_ids: list[str] | None = Field(default=None, min_length=1, max_length=100)
    ocr: bool = True
    semantic: bool = True
    max_ocr_pages: int | None = Field(default=None, ge=0, le=500)
    max_passages: int | None = Field(default=None, ge=0, le=5000)
    schedule_pairs: list[ScheduleCompareRequest] = Field(default_factory=list, max_length=30)
    rule_targets: list[PipelineRuleTarget] = Field(default_factory=list, max_length=50)
    gis_checks: list[GISCheckRequest] = Field(default_factory=list, max_length=20)
    visual_tables: list[VisualTableTarget] = Field(default_factory=list, max_length=10)
    max_findings: int = Field(default=2000, ge=1, le=2000)
    audit_profile: Literal["standard", "full_dpr"] = "standard"
    cad_depth: Literal["standard", "exhaustive"] = "standard"
    hygiene: bool = False
    cad_vlm: bool = False
    seed_curated_rules: bool = False
    max_vlm_pages: int | None = Field(default=None, ge=0, le=100)


class RasterReviewRequest(BoundedModel):
    sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    epsg: int = Field(..., gt=0, le=999999)
    alignment_id: str = Field(..., min_length=1, max_length=128)
    revision: str = Field(..., min_length=1, max_length=128)
    chainage_basis: Literal["Existing", "Design", "Reverse"]
    coverage_id: str = Field(..., min_length=1, max_length=128)
    vertical_datum: str = Field(..., min_length=1, max_length=256)
    elevation_unit: Literal["m"]
    surface_type: Literal["existing_ground", "proposed_formation"]
    source_locator: str = Field(..., min_length=1, max_length=512)
    review_note: str = Field(..., min_length=1, max_length=2000)


class BOQMapping(BoundedModel):
    sheet_name: str = Field(..., min_length=1, max_length=128)
    record_kind: Literal["line_item", "subtotal", "grand_total"]
    amount_cell: str = Field(..., min_length=2, max_length=10)
    quantity_cell: str | None = Field(default=None, max_length=10)
    rate_cell: str | None = Field(default=None, max_length=10)
    quantity_unit: str | None = Field(default=None, max_length=64)
    currency: Literal["INR"]
    member_record_ids: list[str] = Field(default_factory=list, max_length=99)
    review_note: str = Field(..., min_length=1, max_length=2000)


class BOQReviewRequest(BoundedModel):
    file_id: str = Field(..., min_length=1, max_length=128)
    sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    mappings: list[BOQMapping] = Field(..., min_length=1, max_length=100)


class PolygonReviewRequest(BoundedModel):
    sha256: str = Field(..., pattern=r"^[a-f0-9]{64}$")
    geometry_role: Literal["required_land", "documented_acquired_land", "earthwork_corridor"]
    alignment_id: str = Field(..., min_length=1, max_length=128)
    revision: str = Field(..., min_length=1, max_length=128)
    chainage_basis: Literal["Existing", "Design", "Reverse"]
    coverage_id: str = Field(..., min_length=1, max_length=128)
    review_note: str = Field(..., min_length=1, max_length=2000)
    vertical_datum: str | None = Field(default=None, max_length=256)
    elevation_unit: Literal["m"] | None = None
    volume_basis: Literal["unadjusted_in_situ_geometric"] | None = None
    stated_cut_m3: float | None = Field(default=None, ge=0, le=1e12)
    stated_fill_m3: float | None = Field(default=None, ge=0, le=1e12)


class ChatAskRequest(BoundedModel):
    message: str = Field(..., min_length=1, max_length=2000)
    run_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    language: Literal["en", "hi"] = "en"


class AuthSignupRequest(BoundedModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=128)


class AuthLoginRequest(BoundedModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)
