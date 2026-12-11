"""Pydantic request and response schemas for the FastAPI scaffold."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class CreateRunRequest(BaseModel):
    project_name: str = Field(..., min_length=1)
    contract_mode: str = Field(default="Unknown", min_length=1)
    status: Literal["pending", "running", "completed", "partial", "failed"] | None = None


class TelemetryUpdateRequest(BaseModel):
    stage: str = Field(..., min_length=1)
    completed_units: int | None = Field(default=None, ge=0)
    total_units: int | None = Field(default=None, ge=0)
    ram_mb: float | None = Field(default=None, ge=0)
    vram_mb: float | None = Field(default=None, ge=0)
    model: str | None = None


class FindingDecisionRequest(BaseModel):
    run_id: str = Field(..., min_length=1)
    decision: Literal["confirm", "dismiss", "needs_info", "request_revision", "edit_digit"]
    note: str | None = None
    corrected_value: str | None = None


class CompletenessDecisionRequest(BaseModel):
    decision: Literal["required_pre_approval", "stage_exempt", "pending"]
    note: str | None = None


class JudgementItemCreateRequest(BaseModel):
    item_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    source_ref: str | None = None


class JudgementDecisionRequest(BaseModel):
    decision: Literal["pending", "reviewed", "needs_info", "not_applicable"]
    note: str | None = None


class RevalidationStatusRequest(BaseModel):
    status: Literal["running", "completed", "failed"]
    result_finding_id: str | None = None
    note: str | None = None
