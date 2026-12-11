"""FastAPI application scaffold wired to the local DPRDatabase owner and PRD adapter."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse

from app.db import DPRDatabase, WORKSPACE_ROOT, prd_adapter
from app.schemas import (
    CompletenessDecisionRequest,
    CreateRunRequest,
    FindingDecisionRequest,
    JudgementDecisionRequest,
    JudgementItemCreateRequest,
    RevalidationStatusRequest,
    TelemetryUpdateRequest,
)


def _map_value_error(exc: ValueError) -> HTTPException:
    message = str(exc)
    lowered = message.lower()
    if lowered.startswith("unknown ") or "not found" in lowered:
        return HTTPException(status_code=404, detail=message)
    return HTTPException(status_code=400, detail=message)


def get_db(request: Request) -> DPRDatabase:
    """Return the single backend-process DPRDatabase owner."""
    return request.app.state.db


def get_evidence_root(request: Request) -> Path:
    """Return the configured local evidence directory."""
    return request.app.state.evidence_dir


def require_reviewer(
    x_reviewer_id: str | None = Header(default=None, alias="X-Reviewer-Id"),
) -> str:
    """Require an authenticated reviewer identifier from the request context."""
    if x_reviewer_id is None or not x_reviewer_id.strip():
        raise HTTPException(
            status_code=401,
            detail="Authenticated reviewer header X-Reviewer-Id is required",
        )
    return x_reviewer_id.strip()


def _resolve_registered_crop(
    db: DPRDatabase,
    run_id: str,
    evidence_id: str,
    evidence_root: Path,
) -> Path:
    """Resolve an authorized crop path registered on a finding within run_id."""
    crop_rel: str | None = None
    found_evidence = False
    for row in prd_adapter.findings(db, run_id):
        for side in ("source_a", "source_b"):
            src = row.get(side)
            if src and src.get("evidence_id") == evidence_id:
                found_evidence = True
                crop_rel = src.get("crop_path")
                break
        if found_evidence:
            break

    if not found_evidence:
        raise HTTPException(status_code=404, detail=f"Unknown evidence_id in this run: {evidence_id}")
    if not crop_rel:
        raise HTTPException(status_code=404, detail="No crop is registered for this evidence")

    base = evidence_root.resolve()
    candidate = (base / crop_rel).resolve()
    if not candidate.is_relative_to(base):
        raise HTTPException(status_code=403, detail="Invalid crop path")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Evidence crop file not found on local storage")
    return candidate


def create_app(
    *,
    data_dir: str | Path | None = None,
    evidence_dir: str | Path | None = None,
    engine: str | None = None,
) -> FastAPI:
    """Construct the FastAPI app with one local DPRDatabase owner."""
    resolved_data_dir = Path(data_dir or os.environ.get("DPR_DATA_DIR", WORKSPACE_ROOT / "data"))
    resolved_evidence_dir = Path(
        evidence_dir or os.environ.get("DPR_EVIDENCE_DIR", WORKSPACE_ROOT / "evidence")
    )
    resolved_engine = engine or os.environ.get("DPR_DB_ENGINE", "duckdb")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with DPRDatabase(resolved_data_dir, engine=resolved_engine) as db:
            app.state.db = db
            app.state.evidence_dir = resolved_evidence_dir
            yield

    app = FastAPI(
        title="NHAI DPR Review Platform API",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "engine": resolved_engine}

    @app.post("/api/runs", status_code=201)
    def create_run(body: CreateRunRequest, db: DPRDatabase = Depends(get_db)) -> dict[str, Any]:
        try:
            run_id = db.create_run(body.project_name, body.contract_mode)
            if body.status is not None:
                db.set_run_status(run_id, body.status)
            return db.get_run(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs")
    def list_runs(db: DPRDatabase = Depends(get_db)) -> list[dict[str, Any]]:
        return db.list_runs()

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str, db: DPRDatabase = Depends(get_db)) -> dict[str, Any]:
        try:
            return db.get_run(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/status")
    def get_run_status(run_id: str, db: DPRDatabase = Depends(get_db)) -> dict[str, Any]:
        try:
            return db.get_status(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.put("/api/runs/{run_id}/telemetry")
    def update_telemetry(
        run_id: str,
        body: TelemetryUpdateRequest,
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            db.set_telemetry(
                run_id,
                stage=body.stage,
                completed_units=body.completed_units,
                total_units=body.total_units,
                ram_mb=body.ram_mb,
                vram_mb=body.vram_mb,
                model=body.model,
            )
            return db.get_status(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/documents")
    def list_documents(run_id: str, db: DPRDatabase = Depends(get_db)) -> list[dict[str, Any]]:
        try:
            db.get_run(run_id)
            return db.list_documents(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/records")
    def list_records(run_id: str, db: DPRDatabase = Depends(get_db)) -> list[dict[str, Any]]:
        try:
            db.get_run(run_id)
            return db.list_records(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/overlaps")
    def list_overlaps(
        run_id: str,
        parameter: str = Query(..., min_length=1),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        try:
            db.get_run(run_id)
            return db.overlap_pairs(run_id, parameter)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/findings")
    def list_findings(
        run_id: str,
        severity: str | None = None,
        domain: str | None = None,
        status: str | None = None,
        tier: str | None = None,
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        try:
            db.get_run(run_id)
            return prd_adapter.findings(
                db,
                run_id,
                severity=severity,
                domain=domain,
                status=status,
                tier=tier,
            )
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/visual-queue")
    def get_visual_queue(run_id: str, db: DPRDatabase = Depends(get_db)) -> list[dict[str, Any]]:
        try:
            db.get_run(run_id)
            return prd_adapter.visual_queue(db, run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.patch("/api/findings/{finding_id}/decision")
    def decide_finding(
        finding_id: str,
        body: FindingDecisionRequest,
        reviewer: str = Depends(require_reviewer),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            return prd_adapter.save_decision(
                db,
                body.run_id,
                finding_id,
                reviewer,
                body.decision,
                note=body.note,
                corrected_value=body.corrected_value,
            )
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/revalidation")
    def list_revalidation(
        run_id: str,
        status: str | None = None,
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        try:
            return db.list_revalidation(run_id, status=status)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.patch("/api/runs/{run_id}/revalidation/{event_id}")
    def update_revalidation(
        run_id: str,
        event_id: int,
        body: RevalidationStatusRequest,
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            db.set_revalidation_status(
                run_id,
                event_id,
                body.status,
                result_finding_id=body.result_finding_id,
                note=body.note,
            )
            return next(item for item in db.list_revalidation(run_id) if item["event_id"] == event_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/completeness")
    def get_completeness(run_id: str, db: DPRDatabase = Depends(get_db)) -> list[dict[str, Any]]:
        try:
            return db.completeness_review(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.patch("/api/runs/{run_id}/completeness/{category}/decision")
    def decide_completeness(
        run_id: str,
        category: str,
        body: CompletenessDecisionRequest,
        reviewer: str = Depends(require_reviewer),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            db.review_completeness(run_id, category, reviewer, body.decision, note=body.note)
            return next(
                row for row in db.completeness_review(run_id) if row["category"] == category
            )
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/judgement")
    def list_judgement(run_id: str, db: DPRDatabase = Depends(get_db)) -> list[dict[str, Any]]:
        try:
            return db.list_judgement(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.post("/api/runs/{run_id}/judgement", status_code=201)
    def add_judgement_item(
        run_id: str,
        body: JudgementItemCreateRequest,
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            db.add_judgement_item(run_id, body.item_id, body.title, source_ref=body.source_ref)
            return next(
                item for item in db.list_judgement(run_id) if item["item_id"] == body.item_id
            )
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.patch("/api/runs/{run_id}/judgement/{item_id}/decision")
    def decide_judgement(
        run_id: str,
        item_id: str,
        body: JudgementDecisionRequest,
        reviewer: str = Depends(require_reviewer),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            items = db.list_judgement(run_id)
            if not any(item["item_id"] == item_id for item in items):
                raise ValueError(f"Unknown item_id in this run: {item_id}")
            db.review_judgement(run_id, item_id, reviewer, body.decision, note=body.note)
            return next(
                item for item in db.list_judgement(run_id) if item["item_id"] == item_id
            )
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    @app.get("/api/runs/{run_id}/evidence/{evidence_id}/crop")
    def get_evidence_crop(
        run_id: str,
        evidence_id: str,
        _reviewer: str = Depends(require_reviewer),
        db: DPRDatabase = Depends(get_db),
        evidence_root: Path = Depends(get_evidence_root),
    ) -> FileResponse:
        try:
            db.get_run(run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc
        crop_file = _resolve_registered_crop(db, run_id, evidence_id, evidence_root)
        return FileResponse(crop_file)

    @app.get("/api/runs/{run_id}/export")
    def export_run(run_id: str, db: DPRDatabase = Depends(get_db)) -> dict[str, Any]:
        try:
            return prd_adapter.export_payload(db, run_id)
        except ValueError as exc:
            raise _map_value_error(exc) from exc

    return app


app = create_app()
