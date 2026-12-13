"""Secured FastAPI integration for dpr_database_v2 (CG-007).

Security defaults:
- Fail-closed authentication: requires provisioned scrypt-hashed bearer tokens
  (defaulting to <data_dir>/auth_tokens.json or DPR_V2_AUTH_FILE).
- Synthetic demo mode is disabled by default, requires explicit opt-in,
  enforces loopback requests only, and uses a separate runtime directory.
- Loopback Host/origin enforcement, permissive CORS disabled, bounded request
  body/query sizes, sanitized error responses, and run-scoped RBAC.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from app_v2.auth import Principal, TokenAuthStore, UserAccountStore, VALID_ROLES
from app_v2.chatbot import DPRChatbotService
from app_v2.db import (
    DPRDatabase,
    EngineeringValidation,
    FindingsGenerator,
    FindingStatus,
    LocalIngestion,
    ReviewStatus,
    Severity,
    Tier,
    WORKSPACE_ROOT,
)
from dpr_database_v2.backend.app.db.common import path_in
from dpr_database_v2.backend.app.db.curated_rules import list_curated_rules_catalog
from dpr_database_v2.backend.app.db.local_ingestion import verified_bytes
from dpr_database_v2.backend.app.db.pdf_io import read_pdf_info
from dpr_database_v2.backend.app.db.raster_review import inspect_raster,review_raster,is_raster
from dpr_database_v2.backend.app.db.standards_kb import list_standards_kb, search_standards_kb
from app_v2.intake import MAX_UPLOAD_BYTES, UploadTooLargeError, store_uploaded_file
from app_v2.officer_views import (
    bulk_decide_findings,
    get_finding_evidence_context,
    get_ollama_readiness,
    get_revision_diff,
    get_run_diagnostics,
    get_sheet_preview,
    list_runs_overview,
    list_standard_pdf_catalog,
    render_file_page_png,
    resolve_standard_pdf_path,
)
from app_v2.pdf_export import render_findings_pdf
from app_v2.pipeline import MasterPipeline, PipelineBusy
from app_v2.job_guard import BoundedJobManager, JobConflictError, JobQueueFullError
from app_v2.rate_limit import AuthRateLimiter
from app_v2.schemas import (
    AddRequirementRequest,
    AuthLoginRequest,
    AuthSignupRequest,
    BOQReviewRequest,
    BulkFindingDecisionRequest,
    PolygonReviewRequest,
    AnalyticalRowsRequest,
    ChatAskRequest,
    CompletenessDecisionRequest,
    CostChecksRequest,
    CreateRunRequest,
    EvaluateRuleRequest,
    FindingDecisionRequest,
    GenerateFindingsRequest,
    GeometryChecksRequest,
    JudgementDecisionRequest,
    JudgementItemCreateRequest,
    LogEventRequest,
    MasterPipelineRequest,
    VisualTableTarget,
    EvidenceCropRequest,
    RegisterFilesRequest,
    RasterReviewRequest,
    RevalidationStatusRequest,
    RevisionLinkRequest,
    SaveCompletenessRequest,
    SaveExtractionsRequest,
    SaveFindingRequest,
    ScheduleCompareRequest,
    SemanticIndexRequest,
    SemanticSearchRequest,
    TotalChecksRequest,
    UpdateFileStatusRequest,
    UpdateStageRequest,
)
from app_v2.semantic import SemanticDisabledError, SemanticService
from app_v2.sso import OIDCJWTVerifier
from app_v2.storage_security import verify_production_startup
from app_v2.tls import LocalTLSConfig

MAX_BODY_BYTES = 1_048_576
MAX_UPLOAD_REQUEST_BYTES = MAX_UPLOAD_BYTES + 65_536
MAX_QUERY_LENGTH = 2048
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]", "testclient"})
_bearer_scheme = HTTPBearer(auto_error=False)
_PATH_REDACT_RE = re.compile(r"(?:[A-Za-z]:\\[^\s'\"]+|/(?:[^\s'\"]+/)*runs/[^\s'\"]+)")


def _extract_host(raw_host: str) -> str:
    value = raw_host.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[: end + 1] if end != -1 else value
    return value.split(":", 1)[0]


def _is_loopback_origin(origin: str) -> bool:
    parsed = urlparse(origin)
    return parsed.hostname in {"127.0.0.1", "localhost", "::1"}


class LocalSecurityMiddleware:
    """ASGI middleware enforcing localhost-only access, size caps, loopback CORS, and security headers."""

    def __init__(
        self,
        app: Any,
        *,
        max_upload_request_bytes: int = MAX_UPLOAD_REQUEST_BYTES,
        max_batch_upload_request_bytes: int | None = None,
    ) -> None:
        self.app = app
        self.max_upload_request_bytes = max_upload_request_bytes
        self.max_batch_upload_request_bytes = (
            max_batch_upload_request_bytes
            if max_batch_upload_request_bytes is not None
            else max(max_upload_request_bytes, 1024 * 1024 * 1024 + 256 * 1024)
        )

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v.decode("latin1") for k, v in scope.get("headers", [])}
        host_header = headers.get(b"host", "")
        if not host_header or _extract_host(host_header) not in LOOPBACK_HOSTS:
            await self._send_json(send, 403, {"detail": "Localhost access only"})
            return

        client = scope.get("client")
        if client and client[0] not in LOOPBACK_HOSTS:
            await self._send_json(send, 403, {"detail": "Localhost access only"})
            return

        origin = headers.get(b"origin")
        if origin and not _is_loopback_origin(origin):
            await self._send_json(send, 403, {"detail": "Cross-origin requests are disabled"})
            return

        cors_headers: list[tuple[bytes, bytes]] = []
        if origin:
            cors_headers = [
                (b"access-control-allow-origin", origin.encode("latin1")),
                (b"access-control-allow-methods", b"GET, POST, PATCH, PUT, DELETE, OPTIONS"),
                (b"access-control-allow-headers", b"Authorization, Content-Type"),
                (b"vary", b"Origin"),
            ]
            if scope.get("method") == "OPTIONS":
                await send(
                    {
                        "type": "http.response.start",
                        "status": 200,
                        "headers": [(b"content-length", b"0"), *cors_headers],
                    }
                )
                await send({"type": "http.response.body", "body": b""})
                return

        query_bytes = scope.get("query_string", b"")
        if len(query_bytes) > MAX_QUERY_LENGTH:
            await self._send_json(send, 414, {"detail": "Query string exceeds maximum length"})
            return

        req_path = scope.get("path", "")
        if scope.get("method") == "POST" and re.fullmatch(r"/api/runs/[^/]+/uploads/batch", req_path):
            body_limit = self.max_batch_upload_request_bytes
        elif scope.get("method") == "POST" and (
            re.fullmatch(r"/api/runs/[^/]+/uploads", req_path) or req_path == "/api/standards/index"
        ):
            body_limit = self.max_upload_request_bytes
        else:
            body_limit = MAX_BODY_BYTES
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > body_limit:
                    await self._send_json(send, 413, {"detail": "Request payload too large"})
                    return
            except ValueError:
                await self._send_json(send, 400, {"detail": "Invalid Content-Length header"})
                return

        received_bytes = 0

        async def bounded_receive() -> dict[str, Any]:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > body_limit:
                    raise _PayloadTooLargeError()
            return message

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                resp_headers = list(message.get("headers", []))
                resp_headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"cache-control", b"no-store"),
                        *cors_headers,
                    ]
                )
                message = {**message, "headers": resp_headers}
            await send(message)

        try:
            await self.app(scope, bounded_receive, send_with_headers)
        except _PayloadTooLargeError:
            await self._send_json(send, 413, {"detail": "Request payload too large"})

    @staticmethod
    async def _send_json(send: Any, status_code: int, payload: dict[str, Any]) -> None:
        import json

        body = json.dumps(payload).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class _PayloadTooLargeError(Exception):
    pass


def _sanitize_detail(message: str) -> str:
    return _PATH_REDACT_RE.sub("<path>", message)


def _map_db_error(exc: Exception) -> HTTPException:
    if isinstance(exc, SemanticDisabledError):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, UploadTooLargeError):
        return HTTPException(status_code=413, detail="Uploaded file exceeds maximum allowed size")
    if isinstance(exc, ValidationError):
        sanitized = [
            {"loc": err.get("loc"), "msg": err.get("msg"), "type": err.get("type")}
            for err in exc.errors()
        ]
        return HTTPException(status_code=422, detail=sanitized)
    if isinstance(exc, sqlite3.IntegrityError):
        return HTTPException(status_code=400, detail="Request conflicts with database constraints")
    if isinstance(exc, ValueError):
        message = _sanitize_detail(str(exc))
        lowered = message.lower()
        if "not found" in lowered or lowered.startswith("unknown "):
            return HTTPException(status_code=404, detail=message)
        return HTTPException(status_code=400, detail=message)
    return HTTPException(status_code=500, detail="Internal server error")


def get_db(request: Request) -> DPRDatabase:
    """Return the single backend-process DPRDatabase v2 owner."""
    return request.app.state.db


def get_semantic(request: Request) -> SemanticService:
    """Return the lazy local semantic retrieval service."""
    return request.app.state.semantic


def get_auth_store(request: Request) -> TokenAuthStore:
    return request.app.state.auth_store


def require_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    auth_store: TokenAuthStore = Depends(get_auth_store),
) -> Principal:
    """Authenticate caller from provisioned bearer tokens or OIDC JWT; rate-limited & fail-closed."""
    if request.app.state.demo_mode:
        client_host = request.client.host if request.client else ""
        if client_host not in LOOPBACK_HOSTS:
            raise HTTPException(status_code=403, detail="Demo mode is restricted to loopback")
        return Principal(
            principal_id="synthetic-demo-officer",
            role="admin",
            run_ids=frozenset({"*"}),
            token_id="demo",
            is_demo=True,
        )

    sso_verifier: OIDCJWTVerifier | None = request.app.state.sso_verifier
    if not auth_store.is_configured and sso_verifier is None:
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured; server is failing closed",
        )

    # Enforce bounded rate limiting BEFORE expensive scrypt/JWT signature checks.
    rate_limiter: AuthRateLimiter = request.app.state.auth_rate_limiter
    rate_limiter.enforce(request)

    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    raw_token = credentials.credentials
    principal: Principal | None = None
    if raw_token.count(".") == 2 and sso_verifier is not None:
        principal = sso_verifier.verify_jwt(raw_token)
    elif auth_store.is_configured:
        principal = auth_store.verify_bearer(raw_token)

    if principal is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or disabled credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return principal


def require_roles(*allowed_roles: str):
    if not set(allowed_roles).issubset(VALID_ROLES):
        raise ValueError("Invalid role in route policy")
    allowed = frozenset(allowed_roles)

    def _dependency(principal: Principal = Depends(require_principal)) -> Principal:
        if principal.role not in allowed:
            raise HTTPException(status_code=403, detail="Insufficient role permissions")
        return principal

    return _dependency


def authorize_run(principal: Principal, run_id: str) -> None:
    if not principal.allows_run(run_id):
        raise HTTPException(status_code=403, detail="Principal is not authorized for this run")


def _resolve_finding_crop(db: DPRDatabase, run_id: str, finding_id: str, source_label: str | None) -> Path:
    matches = [f for f in db.list_findings(run_id) if f["finding_id"] == finding_id]
    if not matches:
        raise HTTPException(status_code=404, detail="Finding not found in run")
    finding = matches[0]
    crop_rel: str | None = None
    if source_label is not None:
        for src in finding.get("sources", []):
            if src.get("source_label") == source_label:
                crop_rel = src.get("evidence_relative_path")
                break
    else:
        crop_rel = finding.get("evidence_crop_path")

    if not crop_rel:
        raise HTTPException(status_code=404, detail="No existing evidence crop registered for finding")

    run_root = (db.root / "runs" / run_id).resolve()
    candidate = (run_root / crop_rel).resolve()
    if not candidate.is_relative_to(run_root) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Evidence crop unavailable on local storage")
    return candidate


def create_app(
    *,
    data_dir: str | Path | None = None,
    engine: str | None = None,
    embed_model_dir: str | Path | None = None,
    embedder: Any | None = None,
    vector_backend: str | None = None,
    auth_file: str | Path | None = None,
    demo_mode: bool | None = None,
    sso_verifier: OIDCJWTVerifier | None = None,
    auth_rate_limiter: AuthRateLimiter | None = None,
    tls_config: LocalTLSConfig | None = None,
    production_guard: bool | None = None,
    docling_factory: Any | None = None,
    vlm_factory: Any | None = None,
    max_upload_bytes: int | None = None,
    standards_dir: str | Path | None = None,
) -> FastAPI:
    """Construct the secured v2 FastAPI app.

    By default, demo_mode is False and requests fail closed unless valid hashed
    bearer tokens are provisioned in auth_file / DPR_V2_AUTH_FILE or an explicit
    OIDCJWTVerifier is supplied.
    """
    resolved_demo_mode = (
        demo_mode
        if demo_mode is not None
        else os.environ.get("DPR_V2_DEMO_MODE", "").strip().lower() in {"1", "true", "yes"}
    )
    default_data_dir = WORKSPACE_ROOT / ("data_v2_demo" if resolved_demo_mode else "data_v2")
    resolved_data_dir = Path(data_dir or os.environ.get("DPR_V2_DATA_DIR", default_data_dir)).resolve()
    if resolved_demo_mode and resolved_data_dir == (WORKSPACE_ROOT / "data_v2").resolve():
        raise ValueError("Synthetic demo mode requires a separate runtime directory from data_v2")

    resolved_engine = engine or os.environ.get("DPR_V2_DB_ENGINE", "duckdb")
    resolved_model_dir = embed_model_dir if embed_model_dir is not None else os.environ.get("DPR_EMBED_MODEL")
    resolved_standards_dir = Path(
        standards_dir or os.environ.get("DPR_STANDARDS_PDF_DIR", WORKSPACE_ROOT / "standards_pdfs")
    ).resolve()
    resolved_auth_file = auth_file if auth_file is not None else os.environ.get("DPR_V2_AUTH_FILE")
    if resolved_auth_file is None and not resolved_demo_mode:
        resolved_auth_file = resolved_data_dir / "auth_tokens.json"

    resolved_tls = tls_config or LocalTLSConfig.from_env()
    resolved_tls.validate()
    resolved_max_upload = max_upload_bytes if max_upload_bytes is not None else MAX_UPLOAD_BYTES
    resolved_prod_guard = (
        production_guard
        if production_guard is not None
        else os.environ.get("DPR_V2_PRODUCTION_GUARD", "").strip().lower() in {"1", "true", "yes"}
    )
    resolved_limiter = auth_rate_limiter or AuthRateLimiter(
        per_client_limit=int(os.environ.get("DPR_V2_AUTH_RATE_LIMIT", "60")),
        global_limit=int(os.environ.get("DPR_V2_AUTH_GLOBAL_RATE_LIMIT", "300")),
        window_seconds=float(os.environ.get("DPR_V2_AUTH_WINDOW_SECONDS", "60")),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        auth_store = TokenAuthStore(None if resolved_demo_mode else resolved_auth_file)
        if resolved_prod_guard:
            verify_production_startup(
                resolved_data_dir,
                demo_mode=resolved_demo_mode,
                auth_store=auth_store,
                sso_verifier=sso_verifier,
                tls_config=resolved_tls,
                auth_file=resolved_auth_file,
            )
        with DPRDatabase(resolved_data_dir, engine=resolved_engine) as db:
            db.op.recover_orphaned_runs()
            app.state.db = db
            app.state.auth_store = auth_store
            app.state.user_store = UserAccountStore(resolved_data_dir / "users.json")
            app.state.sso_verifier = sso_verifier
            app.state.auth_rate_limiter = resolved_limiter
            app.state.tls_config = resolved_tls
            app.state.demo_mode = resolved_demo_mode
            app.state.semantic = SemanticService(
                db,
                model_dir=resolved_model_dir,
                embedder=embedder,
                backend=vector_backend,
            )
            try:
                from app_v2.docling_adapter import LocalDoclingTableAdapter
                app.state.docling = docling_factory(db) if docling_factory else LocalDoclingTableAdapter(db)
            except ImportError:
                app.state.docling = None
            app.state.pipeline = MasterPipeline(db, app.state.semantic, docling=app.state.docling, vlm_factory=vlm_factory)
            llm_for_chat = vlm_factory(db) if vlm_factory else None
            app.state.chatbot = DPRChatbotService(
                db,
                app.state.semantic,
                llm_client=llm_for_chat,
                pipeline=app.state.pipeline,
            )
            app.state.jobs = BoundedJobManager(db)
            try:
                yield
            finally:
                app.state.jobs.shutdown(wait=True,cancel_futures=True)

    app = FastAPI(
        title="NHAI DPR Review Platform API (v2 Secured)",
        version="0.3.0",
        description="Local fail-closed FastAPI integration for dpr_database_v2.",
        lifespan=lifespan,
    )
    single_limit = (
        max(resolved_max_upload, 1024 * 1024 * 1024) + 256 * 1024
        if resolved_max_upload >= 512 * 1024 * 1024
        else resolved_max_upload + 65_536
    )
    batch_limit = (
        1536 * 1024 * 1024
        if resolved_max_upload >= 512 * 1024 * 1024
        else max(resolved_max_upload * 2, resolved_max_upload + 65_536)
    )
    app.add_middleware(
        LocalSecurityMiddleware,
        max_upload_request_bytes=single_limit,
        max_batch_upload_request_bytes=batch_limit,
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    any_role = require_roles("admin", "reviewer", "ingestion", "service", "read-only")
    writer_role = require_roles("admin", "ingestion", "service")
    reviewer_role = require_roles("admin", "reviewer")
    admin_only = require_roles("admin")

    def _issue_session_token(request: Request, user: dict[str, Any]) -> str:
        if request.app.state.demo_mode:
            return "demo-loopback-token"
        return request.app.state.auth_store.issue_token(
            principal_id=user["email"],
            role=user["role"],
            run_ids=("*",),
        )

    @app.post("/api/auth/signup", status_code=201)
    def auth_signup(body: AuthSignupRequest, request: Request) -> dict[str, Any]:
        request.app.state.auth_rate_limiter.enforce(request)
        try:
            user = request.app.state.user_store.register_user(
                email=body.email,
                password=body.password,
                full_name=body.full_name,
                role="admin",
            )
            token = _issue_session_token(request, user)
        except FileExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"access_token": token, "token_type": "bearer", "user": user}

    @app.post("/api/auth/login")
    def auth_login(body: AuthLoginRequest, request: Request) -> dict[str, Any]:
        request.app.state.auth_rate_limiter.enforce(request)
        user = request.app.state.user_store.authenticate(
            email=body.email,
            password=body.password,
        )
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid email or password")
        token = _issue_session_token(request, user)
        return {"access_token": token, "token_type": "bearer", "user": user}

    def execute_pipeline(pipeline,run_id,req):
        return pipeline.run(run_id,file_ids=req.file_ids,ocr=req.ocr,semantic=req.semantic,
            max_ocr_pages=req.max_ocr_pages,max_passages=req.max_passages,
            schedule_pairs=[(x.left_file_id,x.right_file_id) for x in req.schedule_pairs],
            rule_targets=[(x.requirement_id,x.file_id) for x in req.rule_targets],max_findings=req.max_findings,
            gis_checks=[x.model_dump() for x in req.gis_checks],visual_tables=[x.model_dump() for x in req.visual_tables],
            audit_profile=req.audit_profile,cad_depth=req.cad_depth,hygiene=req.hygiene,cad_vlm=req.cad_vlm,
            seed_curated_rules=req.seed_curated_rules,max_vlm_pages=req.max_vlm_pages)

    @app.post("/api/runs/{run_id}/jobs/pipeline",status_code=202)
    def enqueue_pipeline(run_id: str, request: Request, body: MasterPipelineRequest | None = None,
                         principal: Principal = Depends(writer_role)) -> dict[str,Any]:
        authorize_run(principal,run_id)
        req=body or MasterPipelineRequest()
        pipeline=request.app.state.pipeline
        def work(progress):
            progress(0,1,"pipeline_started")
            result=execute_pipeline(pipeline,run_id,req)
            progress(1,1,"pipeline_finished")
            return result
        try:
            return request.app.state.jobs.submit(run_id,"master_pipeline",work,track_run_stage=False)
        except JobConflictError as exc:
            raise HTTPException(status_code=409,detail="Pipeline job already active for run") from exc
        except JobQueueFullError as exc:
            raise HTTPException(status_code=429,detail="Background job queue is full") from exc
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/jobs/{job_id}")
    def job_status(run_id: str, job_id: str, request: Request,
                   principal: Principal = Depends(any_role)) -> dict[str,Any]:
        authorize_run(principal,run_id)
        try:
            return request.app.state.jobs.get_job(run_id,job_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/docling/status")
    def docling_status(request: Request, principal: Principal = Depends(any_role)):
        adapter=request.app.state.docling
        if adapter is None:return {"available":False,"offline_only":True}
        result=adapter.status();result.pop("artifacts_path",None);return result

    @app.post("/api/runs/{run_id}/files/{file_id}/evidence-crop")
    def evidence_crop(run_id: str,file_id: str,body: EvidenceCropRequest,
                      principal: Principal = Depends(writer_role),db: DPRDatabase = Depends(get_db)):
        authorize_run(principal,run_id)
        try:
            from app_v2.evidence_crops import EvidenceCropper
            return EvidenceCropper(db).crop_pdf_region(run_id,file_id,**body.model_dump())
        except ImportError as exc:
            raise HTTPException(status_code=503,detail="PDF renderer unavailable") from exc
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/visual-tables")
    def visual_tables(run_id: str,request: Request,body: VisualTableTarget,
                      principal: Principal = Depends(writer_role)):
        authorize_run(principal,run_id)
        if not body.start_page<=body.end_page or body.end_page-body.start_page+1>20:
            raise HTTPException(status_code=400,detail="Select up to 20 consecutive pages")
        adapter=request.app.state.docling
        if adapter is None:raise HTTPException(status_code=503,detail="PDF renderer unavailable")
        try:
            return adapter.extract_tables(run_id,**body.model_dump())
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/pipeline/start")
    def start_master_pipeline(run_id: str, request: Request, body: MasterPipelineRequest | None = None,
                              principal: Principal = Depends(writer_role)) -> dict[str, Any]:
        authorize_run(principal, run_id)
        req = body or MasterPipelineRequest()
        try:
            return execute_pipeline(request.app.state.pipeline,run_id,req)
        except PipelineBusy as exc:
            raise HTTPException(status_code=409,detail="Another master pipeline is active") from exc
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/pipeline/status")
    def master_pipeline_status(run_id: str, request: Request,
                               principal: Principal = Depends(any_role)) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return request.app.state.pipeline.status(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/health")
    def health(request: Request) -> dict[str, Any]:
        return {
            "status": "ok",
            "api_version": "v2",
            "auth_configured": (
                request.app.state.auth_store.is_configured
                or request.app.state.sso_verifier is not None
            ),
            "demo_mode": request.app.state.demo_mode,
        }

    @app.get("/api/rulebook")
    def get_rulebook(_principal: Principal = Depends(any_role)) -> dict[str, Any]:
        return {
            "offline_only": True,
            "not_evaluated_label": "Not evaluated / मूल्यांकित नहीं",
            "standards": [
                {
                    "id": "IRC-SP-84-2019",
                    "title": "Manual of Specifications & Standards for Four Laning of Highways (IRC:SP:84-2019)",
                    "body": "IRC",
                    "edition": "2019",
                    "domains": ["Geometric Design", "Typical Cross Sections", "Pavement"],
                    "mvp_support_status": "Partially supported (curve/pavement numeric rules when verified)",
                },
                {
                    "id": "IRC-SP-23-1983",
                    "title": "Vertical Curves for Highways (IRC:SP:23)",
                    "body": "IRC",
                    "edition": "1983",
                    "domains": ["Vertical Alignment", "K-Value"],
                    "mvp_support_status": "Supported via deterministic Curve Reports check",
                },
                {
                    "id": "IRC-37-2018",
                    "title": "Guidelines for the Design of Flexible Pavements (IRC:37-2018)",
                    "body": "IRC",
                    "edition": "2018",
                    "domains": ["Pavement Crust", "MSA / CBR / IITPAVE"],
                    "mvp_support_status": "Tier 2 Visual Extraction + Officer Verification",
                },
                {
                    "id": "MORTH-REV5",
                    "title": "MoRTH Specifications for Road and Bridge Works (5th Revision)",
                    "body": "MoRTH",
                    "edition": "2013",
                    "domains": ["BOQ Items", "Quality & Earthwork"],
                    "mvp_support_status": "BOQ Arithmetic Automated; Specification Clauses Not Evaluated",
                },
                {
                    "id": "NHAI-SCHEDULES",
                    "title": "Concession Agreement Technical Schedules (Schedule A, B, C, D — HAM/EPC)",
                    "body": "NHAI / Contract",
                    "edition": "Project Specific",
                    "domains": ["Chainages", "TCS Scope", "Authorized Speed Exceptions"],
                    "mvp_support_status": "Supported (3-Way Schedule & Schedule D Exception Traceability)",
                },
            ],
            "curated_rules": list_curated_rules_catalog(),
        }

    @app.get("/api/semantic/status")
    def semantic_status(
        _principal: Principal = Depends(any_role),
        semantic: SemanticService = Depends(get_semantic),
    ) -> dict[str, Any]:
        return semantic.status()

    @app.post("/api/runs", status_code=201)
    def create_run(
        body: CreateRunRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        if "*" not in principal.run_ids:
            raise HTTPException(status_code=403, detail="Creating runs requires wildcard run scope")
        try:
            run_id = db.create_run(
                body.project_name,
                body.package_mode,
                revision_label=body.revision_label,
                parent_run_id=body.parent_run_id,
            )
            return db.get_run(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs")
    def list_runs(
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        return [row for row in db.list_runs() if principal.allows_run(row["run_id"])]

    @app.get("/api/runs-overview")
    def runs_overview(
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        try:
            return list_runs_overview(db, principal)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}")
    def get_run(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return db.get_run(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/summary")
    def get_run_summary(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return db.get_run_summary(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/status")
    def get_run_status(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            summary = db.get_run_summary(run_id)
            return {
                "run": summary["run"],
                "summary": summary,
                "telemetry": None,
                "telemetry_status": "not_implemented_in_v2",
            }
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.patch("/api/runs/{run_id}/stage")
    def update_stage(
        run_id: str,
        body: UpdateStageRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            db.update_run_stage(run_id, body.stage, body.status, error_summary=body.error_summary)
            return db.get_run(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/events", status_code=201)
    def log_event(
        run_id: str,
        body: LogEventRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
            db.log_event(
                run_id,
                body.stage,
                body.level,
                body.message,
                started_at=body.started_at,
                ended_at=body.ended_at,
            )
            return {"status": "logged", "run_id": run_id, "stage": body.stage}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/uploads", status_code=201)
    async def upload_file(
        run_id: str,
        file: UploadFile = File(...),
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return await store_uploaded_file(db, run_id, file, max_bytes=resolved_max_upload)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/uploads/batch", status_code=201)
    async def upload_files_batch(
        run_id: str,
        files: list[UploadFile] = File(...),
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        """Upload 1 to 50 DPR files and/or ZIP archives in a single multipart request."""
        authorize_run(principal, run_id)
        if not files or len(files) > 50:
            raise HTTPException(status_code=400, detail="Select 1 to 50 files per batch upload")
        uploaded: list[dict[str, Any]] = []
        try:
            for item in files:
                res = await store_uploaded_file(db, run_id, item, max_bytes=resolved_max_upload)
                if res.get("is_archive") and isinstance(res.get("extracted_files"), list):
                    uploaded.extend(res["extracted_files"])
                else:
                    uploaded.append(res)
            return {"run_id": run_id, "uploaded_count": len(uploaded), "files": uploaded}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/files/{file_id}/raster-inspection")
    def raster_inspection(run_id: str, file_id: str, principal: Principal = Depends(any_role), db: DPRDatabase = Depends(get_db)):
        authorize_run(principal, run_id)
        try:
            with db.lock: return inspect_raster(db,run_id,file_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/files/{file_id}/raster-review")
    def raster_review(run_id: str, file_id: str, body: RasterReviewRequest, principal: Principal = Depends(require_roles("admin","reviewer")), db: DPRDatabase = Depends(get_db)):
        authorize_run(principal, run_id)
        try:
            return review_raster(db,run_id,file_id,body.model_dump(),principal.principal_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/files/{file_id}/extract")
    def extract_registered_file(
        run_id: str,
        file_id: str,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            if is_raster(db.op.file(run_id,file_id)):
                raise ValueError("GeoTIFF uses raster-inspection and raster-review, not text extraction")
        except Exception as exc:
            raise _map_db_error(exc) from exc
        try:
            db.update_run_stage(run_id, "extraction", "processing")
            result = LocalIngestion(db).extract(run_id, file_id)
        except Exception as exc:
            try:
                db.update_run_stage(
                    run_id, "extraction", "failed", error_summary="Local extraction failed"
                )
            except Exception:
                pass
            raise _map_db_error(exc) from exc

        stage_status = (
            "completed_with_warnings"
            if result.get("status") in ("uncertain", "protected")
            else "completed"
        )
        db.update_run_stage(run_id, "extraction", stage_status)
        return result

    @app.post("/api/runs/{run_id}/files", status_code=201)
    def register_files(
        run_id: str,
        body: RegisterFilesRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            items=[item.model_dump() for item in body.files]
            if any(is_raster(item) and (item["ingestion_status"]!="queued" or item["metadata"]) for item in items):
                raise ValueError("Register GeoTIFF queued without metadata; use raster-review")
            file_ids = db.register_uploaded_files(run_id, items)
            return {"run_id": run_id, "file_ids": file_ids}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/files")
    def list_files(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            return db.list_files(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.patch("/api/runs/{run_id}/files/{file_id}/status")
    def update_file_status(
        run_id: str,
        file_id: str,
        body: UpdateFileStatusRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            with db.lock:
                if is_raster(db.op.file(run_id,file_id)) and body.status=="processed":
                    raise ValueError("GeoTIFF processed status requires raster-review")
                db.update_file_status(run_id, file_id, body.status, error_message=body.error_message)
            return db.op.file(run_id, file_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/extractions", status_code=201)
    def save_extractions(
        run_id: str,
        body: SaveExtractionsRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            record_ids = db.save_extracted_records(
                run_id, [item.model_dump() for item in body.records]
            )
            return {"run_id": run_id, "record_ids": record_ids}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/polygons/{record_id}/review",status_code=201)
    def polygon_review(run_id: str,record_id: str,body: PolygonReviewRequest,principal: Principal=Depends(reviewer_role),db: DPRDatabase=Depends(get_db)):
        authorize_run(principal,run_id)
        try:
            from dpr_database_v2.backend.app.db.polygon_ingestion import review_polygon
            return review_polygon(db,run_id,record_id,body.model_dump(),principal.principal_id)
        except ImportError as exc:
            raise HTTPException(status_code=503,detail="GIS geometry dependencies unavailable") from exc
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/boq/mappings",status_code=201)
    def reviewed_boq(run_id: str,body: BOQReviewRequest,principal: Principal=Depends(reviewer_role),db: DPRDatabase=Depends(get_db)):
        authorize_run(principal,run_id)
        try:
            from dpr_database_v2.backend.app.db.boq_review import save_reviewed_boq
            return save_reviewed_boq(db,run_id,body.file_id,body.sha256,[m.model_dump() for m in body.mappings],principal.principal_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/analytical/{table}", status_code=201)
    def save_analytical_rows(
        run_id: str,
        table: str,
        body: AnalyticalRowsRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            if table=="cost_rows" and any(isinstance(row.get("raw"),dict) and (set(row["raw"]) & {"boq_review_version","reviewed_by","recalculation"}) for row in body.rows):
                raise ValueError("Reviewed BOQ metadata is reserved for boq/mappings")
            if table=="kmz_features" and any(isinstance(row.get("raw"),dict) and (set(row["raw"]) & {"polygon_review_version","polygon_candidate_version","candidate_record_id","reviewed_by"}) for row in body.rows):
                raise ValueError("Polygon review metadata is reserved for source extraction and review")
            record_ids = db.analytical.save_rows(run_id, table, body.rows)
            return {"run_id": run_id, "table": table, "record_ids": record_ids}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/analytical/{table}")
    def list_analytical_rows(
        run_id: str,
        table: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            return db.analytical.list_rows(run_id, table)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/comparisons/schedules", status_code=201)
    def compare_schedules(
        run_id: str,
        body: ScheduleCompareRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            return db.analytical.compare_schedules(run_id, body.left_file_id, body.right_file_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/comparisons")
    def list_comparisons(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            return db.analytical.list_comparisons(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/requirements", status_code=201)
    def add_requirement(
        run_id: str,
        body: AddRequirementRequest,
        principal: Principal = Depends(admin_only),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            from dpr_database_v2.backend.app.db.rule_registry import register_rule
            return register_rule(db,run_id,body.model_dump(),principal.principal_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/requirements")
    def list_requirements(run_id: str, principal: Principal = Depends(any_role), db: DPRDatabase = Depends(get_db)):
        authorize_run(principal,run_id)
        try:
            db.get_run(run_id)
            return db.op.rows("SELECT * FROM requirements WHERE run_id=? ORDER BY requirement_id",(run_id,))
        except Exception as exc:
            raise _map_db_error(exc) from exc

    def _execute_engineering_check(
        run_id: str,
        file_id: str,
        stage_name: str,
        failure_summary: str,
        runner: Any,
    ) -> dict[str, Any]:
        try:
            db_inst = app.state.db
            db_inst.update_run_stage(run_id, stage_name, "processing")
            results = runner(EngineeringValidation(db_inst))
        except Exception as exc:
            try:
                app.state.db.update_run_stage(
                    run_id, stage_name, "failed", error_summary=failure_summary
                )
            except Exception:
                pass
            raise _map_db_error(exc) from exc

        has_unevaluated = any(row.get("result_status") == "not_evaluated" for row in results)
        final_status = "completed_with_warnings" if has_unevaluated else "completed"
        app.state.db.update_run_stage(run_id, stage_name, final_status)
        annotated = [dict(row, officer_review_status="pending_officer_review") for row in results]
        return {
            "run_id": run_id,
            "file_id": file_id,
            "stage_status": final_status,
            "officer_review_required": True,
            "approval_status": "pending_officer_review",
            "results": annotated,
        }

    @app.post("/api/runs/{run_id}/engineering/cost-checks")
    def run_cost_checks(
        run_id: str,
        body: CostChecksRequest,
        principal: Principal = Depends(writer_role),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        return _execute_engineering_check(
            run_id,
            body.file_id,
            "engineering_cost_checks",
            "Cost validation stage failed",
            lambda v: v.cost_checks(run_id, body.file_id, tolerance_inr=body.tolerance_inr),
        )

    @app.post("/api/runs/{run_id}/engineering/total-checks")
    def run_total_checks(
        run_id: str,
        body: TotalChecksRequest,
        principal: Principal = Depends(writer_role),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        return _execute_engineering_check(
            run_id,
            body.file_id,
            "engineering_total_checks",
            "Total validation stage failed",
            lambda v: v.total_checks(run_id, body.file_id, tolerance_inr=body.tolerance_inr),
        )

    @app.post("/api/runs/{run_id}/engineering/geometry-checks")
    def run_geometry_checks(
        run_id: str,
        body: GeometryChecksRequest,
        principal: Principal = Depends(writer_role),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        return _execute_engineering_check(
            run_id,
            body.file_id,
            "engineering_geometry_checks",
            "Geometry validation stage failed",
            lambda v: v.geometry_checks(run_id, body.file_id, tolerance_m=body.tolerance_m),
        )

    @app.post("/api/runs/{run_id}/engineering/evaluate-rule")
    def run_rule_evaluation(
        run_id: str,
        body: EvaluateRuleRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            db.update_run_stage(run_id, "engineering_rule_eval", "processing")
            validator = EngineeringValidation(db)
            outcome = validator.evaluate_rule(run_id, body.requirement_id, body.file_id)
        except Exception as exc:
            try:
                db.update_run_stage(
                    run_id,
                    "engineering_rule_eval",
                    "failed",
                    error_summary="Rule evaluation stage failed",
                )
            except Exception:
                pass
            raise _map_db_error(exc) from exc

        stage_status = "completed" if outcome["status"] == "evaluated" else "completed_with_warnings"
        db.update_run_stage(
            run_id,
            "engineering_rule_eval",
            stage_status,
            error_summary=outcome.get("reason"),
        )
        annotated = [
            dict(row, officer_review_status="pending_officer_review")
            for row in outcome.get("results", [])
        ]
        return {
            "run_id": run_id,
            "requirement_id": body.requirement_id,
            "file_id": body.file_id,
            "evaluation_status": outcome["status"],
            "reason": outcome.get("reason"),
            "officer_review_required": True,
            "approval_status": "pending_officer_review",
            "results": annotated,
        }

    @app.post("/api/runs/{run_id}/findings/generate")
    def generate_findings(
        run_id: str,
        body: GenerateFindingsRequest | None = None,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        req = body or GenerateFindingsRequest()
        try:
            db.update_run_stage(run_id, "findings_generation", "processing")
            result = FindingsGenerator(db).generate(
                run_id, comparison_ids=req.comparison_ids, limit=req.limit
            )
        except Exception as exc:
            try:
                db.update_run_stage(
                    run_id,
                    "findings_generation",
                    "failed",
                    error_summary="Findings generation failed",
                )
            except Exception:
                pass
            raise _map_db_error(exc) from exc

        stage_status = (
            "completed_with_warnings" if result.get("skipped") or result.get("remaining") else "completed"
        )
        db.update_run_stage(run_id, "findings_generation", stage_status)
        return {**result, "approval_status": "pending_officer_review"}

    @app.post("/api/runs/{run_id}/findings", status_code=201)
    def create_finding(
        run_id: str,
        body: SaveFindingRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            finding_payload = dict(body.finding, run_id=run_id)
            finding_id = db.save_finding(
                finding_payload, [src.model_dump() for src in body.sources]
            )
            return next(
                row for row in db.list_findings(run_id) if row["finding_id"] == finding_id
            )
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/findings")
    def list_findings(
        run_id: str,
        severity: Severity | None = None,
        domain: str | None = None,
        status: FindingStatus | None = None,
        tier: Tier | None = None,
        review_status: ReviewStatus | None = None,
        limit: int | None = Query(default=None, ge=1, le=2000),
        offset: int = Query(default=0, ge=0),
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            rows = db.list_findings(
                run_id,
                severity=severity,
                domain=domain,
                status=status,
                tier=tier,
                review_status=review_status,
            )
            if offset:
                rows = rows[offset:]
            if limit is not None:
                rows = rows[:limit]
            return rows
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/visual-queue")
    def get_visual_queue(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            return [
                row
                for row in db.list_findings(run_id, tier="tier_2")
                if row["review_status"] not in ("confirmed", "dismissed")
            ]
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.patch("/api/findings/{finding_id}/decision")
    def decide_finding(
        finding_id: str,
        body: FindingDecisionRequest,
        principal: Principal = Depends(reviewer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, body.run_id)
        try:
            decision_id = db.save_officer_decision(
                body.run_id,
                finding_id,
                {
                    "decision": body.decision,
                    "decided_by": principal.principal_id,
                    "edited_value": body.edited_value,
                    "comment": body.comment,
                },
            )
            updated = next(
                row for row in db.list_findings(body.run_id) if row["finding_id"] == finding_id
            )
            return {"decision_id": decision_id, "finding": updated}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/decisions")
    def list_decisions(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
            return db.list_decisions(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/revalidation")
    def list_revalidation(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
            return db.list_revalidation(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.patch("/api/runs/{run_id}/revalidation/{decision_id}")
    def update_revalidation(
        run_id: str,
        decision_id: str,
        body: RevalidationStatusRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            db.set_revalidation_status(
                run_id,
                decision_id,
                body.status,
                result_finding_id=body.result_finding_id,
                note=body.note,
            )
            return next(
                row for row in db.list_revalidation(run_id) if row["decision_id"] == decision_id
            )
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/revalidation/{decision_id}/execute")
    def execute_revalidation(
        run_id: str,
        decision_id: str,
        principal: Principal = Depends(reviewer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            from app_v2.full_dpr_runner import execute_digit_revalidation

            return execute_digit_revalidation(db, run_id, decision_id, principal.principal_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/completeness", status_code=201)
    def save_completeness(
        run_id: str,
        body: SaveCompletenessRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            item_ids = db.save_completeness_items(
                run_id, [item.model_dump() for item in body.items]
            )
            return {"run_id": run_id, "item_ids": item_ids}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/completeness")
    def list_completeness(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            return db.list_completeness(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.patch("/api/runs/{run_id}/completeness/{item_id}/decision")
    @app.patch("/api/runs/{run_id}/completeness/{item_id}")
    def decide_completeness(
        run_id: str,
        item_id: str,
        body: CompletenessDecisionRequest,
        principal: Principal = Depends(reviewer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            items = db.list_completeness(run_id)
            if not any(row["item_id"] == item_id for row in items):
                raise ValueError(f"Completeness item not found in run: {item_id}")
            db.review_completeness(
                run_id, item_id, principal.principal_id, body.decision, note=body.note
            )
            return next(row for row in db.list_completeness(run_id) if row["item_id"] == item_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/judgement")
    @app.get("/api/runs/{run_id}/judgement-checklist")
    def list_judgement(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
            return db.list_judgement(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/judgement", status_code=201)
    def add_judgement_item(
        run_id: str,
        body: JudgementItemCreateRequest,
        principal: Principal = Depends(writer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
            db.add_judgement_item(
                run_id,
                body.item_id,
                body.title,
                source_ref=body.source_ref,
                category=body.category,
            )
            return next(
                row for row in db.list_judgement(run_id) if row["item_id"] == body.item_id
            )
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.patch("/api/runs/{run_id}/judgement/{item_id}/decision")
    @app.patch("/api/runs/{run_id}/judgement-checklist/{item_id}")
    def decide_judgement(
        run_id: str,
        item_id: str,
        body: JudgementDecisionRequest,
        principal: Principal = Depends(reviewer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
            if not any(row["item_id"] == item_id for row in db.list_judgement(run_id)):
                raise ValueError(f"Judgement item not found in run: {item_id}")
            db.review_judgement(
                run_id, item_id, principal.principal_id, body.decision, note=body.note
            )
            return next(row for row in db.list_judgement(run_id) if row["item_id"] == item_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/revision-links", status_code=201)
    def link_prior_finding(
        run_id: str,
        body: RevisionLinkRequest,
        principal: Principal = Depends(reviewer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        authorize_run(principal, body.prior_run_id)
        try:
            db.link_prior_finding(
                run_id,
                body.finding_id,
                body.prior_run_id,
                body.prior_finding_id,
                principal.principal_id,
                body.note,
            )
            return {
                "run_id": run_id,
                "finding_id": body.finding_id,
                "prior_run_id": body.prior_run_id,
                "prior_finding_id": body.prior_finding_id,
                "reviewer": principal.principal_id,
            }
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/findings/{finding_id}/crop")
    def get_finding_crop(
        run_id: str,
        finding_id: str,
        source_label: str | None = None,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> FileResponse:
        authorize_run(principal, run_id)
        try:
            db.get_run(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc
        crop_path = _resolve_finding_crop(db, run_id, finding_id, source_label)
        return FileResponse(crop_path)

    @app.post("/api/runs/{run_id}/semantic/index", status_code=201)
    def semantic_index(
        run_id: str,
        body: SemanticIndexRequest,
        principal: Principal = Depends(writer_role),
        semantic: SemanticService = Depends(get_semantic),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            chunk_ids = semantic.index_passage(
                run_id,
                body.file_id,
                body.text,
                page=body.page,
                locator=body.locator,
                section=body.section,
                kind=body.kind,
                edition=body.edition,
                revision=body.revision,
            )
            return {
                "run_id": run_id,
                "file_id": body.file_id,
                "chunk_ids": chunk_ids,
                "chunk_count": len(chunk_ids),
            }
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/runs/{run_id}/semantic/search")
    def semantic_search(
        run_id: str,
        body: SemanticSearchRequest,
        principal: Principal = Depends(any_role),
        semantic: SemanticService = Depends(get_semantic),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            hits = semantic.search(
                run_id,
                body.query,
                top_k=body.top_k,
                kind=body.kind,
                edition=body.edition,
                revision=body.revision,
                file_id=body.file_id,
                mode=body.mode,
            )
            return {
                "run_id": run_id,
                "query": body.query,
                "mode": body.mode,
                "hits": hits,
                "review_required": True,
            }
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/export")
    @app.get("/api/runs/{run_id}/export/json")
    def export_run(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return db.export_findings_json(run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/export/pdf")
    def export_run_pdf(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> Response:
        authorize_run(principal, run_id)
        try:
            payload = db.export_findings_json(run_id)
            pdf_bytes = render_findings_pdf(payload, run_root=db.op.run_root(run_id))
        except Exception as exc:
            raise _map_db_error(exc) from exc
        safe_run_id = re.sub(r"[^A-Za-z0-9._-]+", "_", run_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="run_{safe_run_id}_findings.pdf"'
            },
        )

    @app.post("/api/chat")
    def chat_ask(
        request: Request,
        body: ChatAskRequest,
        principal: Principal = Depends(any_role),
    ) -> dict[str, Any]:
        if body.run_id is not None:
            authorize_run(principal, body.run_id)
        try:
            return request.app.state.chatbot.ask(
                message=body.message,
                run_id=body.run_id,
                session_id=body.session_id,
                language=body.language,
            )
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/chat/sessions")
    def list_chat_sessions(
        run_id: str | None = None,
        scope_type: Literal["home", "review"] | None = None,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> list[dict[str, Any]]:
        if run_id is not None:
            authorize_run(principal, run_id)
        try:
            rows = db.list_chat_sessions(run_id=run_id, scope_type=scope_type)
            if "*" in principal.run_ids:
                return rows
            return [
                r
                for r in rows
                if r["run_id"] is None or principal.allows_run(r["run_id"])
            ]
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/chat/sessions/{session_id}")
    def get_chat_session_messages(
        session_id: str,
        limit: int = Query(default=100, ge=1, le=500),
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        try:
            sess = db.get_chat_session(session_id)
            if sess["run_id"] is not None:
                authorize_run(principal, sess["run_id"])
            return {
                "session": sess,
                "messages": db.list_chat_messages(session_id, limit=limit),
            }
        except HTTPException:
            raise
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/standards/kb")
    def query_standards_kb(
        q: str | None = Query(default=None, max_length=500),
        body: Literal["IRC", "MoRTH", "NHAI", "Platform"] | None = None,
        domain: str | None = Query(default=None, max_length=128),
        top_k: int = Query(default=8, ge=1, le=20),
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        _ = principal
        try:
            if q and q.strip():
                entries = search_standards_kb(q, body=body, domain=domain, top_k=top_k)
                doc_hits = (
                    db.search_standard_documents(
                        q,
                        body=body if body in ("IRC", "MoRTH", "NHAI") else None,
                        top_k=min(5, top_k),
                    )
                    if body != "Platform"
                    else []
                )
            else:
                entries = list_standards_kb(body=body, domain=domain)[:top_k]
                doc_hits = []
            return {
                "offline_only": True,
                "entries": entries,
                "uploaded_standard_hits": doc_hits,
            }
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.post("/api/standards/index", status_code=201)
    async def index_standard_pdf(
        file: UploadFile = File(...),
        body: Literal["IRC", "MoRTH", "NHAI", "Other"] = Form(...),
        standard_title: str = Form(..., min_length=1, max_length=256),
        edition: str = Form(..., min_length=1, max_length=64),
        principal: Principal = Depends(admin_only),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        _ = principal
        fname = (file.filename or "").strip()
        if Path(fname).suffix.lower() != ".pdf":
            raise HTTPException(status_code=400, detail="Only .pdf standard documents are supported")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await file.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > resolved_max_upload:
                raise HTTPException(status_code=413, detail="Uploaded file exceeds maximum allowed size")
            chunks.append(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="Empty upload is not permitted")
        data = b"".join(chunks)
        digest = hashlib.sha256(data).hexdigest()
        try:
            total_pages, _, page_texts = read_pdf_info(
                data, extract_text=True, max_text_bytes=64 * 1024 * 1024
            )
        except PermissionError as exc:
            raise HTTPException(status_code=400, detail="Password-protected PDF is not supported") from exc
        except Exception as exc:
            raise _map_db_error(exc) from exc
        if total_pages > 1500 or not any(str(t or "").strip() for t in page_texts):
            raise HTTPException(status_code=400, detail="PDF has no extractable digital text or exceeds 1500 pages")
        try:
            return db.index_standard_document(body, standard_title, edition, digest, page_texts)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/standards/documents")
    def list_standard_documents(
        body: Literal["IRC", "MoRTH", "NHAI", "Other"] | None = None,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        _ = principal
        try:
            docs = list_standard_pdf_catalog(db, resolved_standards_dir)
            if body is not None:
                docs = [d for d in docs if d["body"] == body]
            return {"documents": docs, "total": len(docs)}
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/standards/documents/{doc_id}/pdf")
    def download_standard_pdf(
        doc_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> FileResponse:
        _ = principal
        try:
            pdf_path, title = resolve_standard_pdf_path(db, doc_id, resolved_standards_dir)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise _map_db_error(exc) from exc
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", title)[:80] + ".pdf"
        return FileResponse(
            pdf_path,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
        )

    @app.get("/api/runs/{run_id}/diagnostics")
    def run_diagnostics(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return get_run_diagnostics(db, run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/files/{file_id}/pages/{page_no}/image")
    def run_file_page_image(
        run_id: str,
        file_id: str,
        page_no: int,
        scale: float = Query(default=1.0, ge=0.4, le=2.0),
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> FileResponse:
        authorize_run(principal, run_id)
        try:
            img_path = render_file_page_png(db, run_id, file_id, page_no, scale=scale)
        except Exception as exc:
            raise _map_db_error(exc) from exc
        return FileResponse(img_path, media_type="image/png")

    @app.get("/api/runs/{run_id}/files/{file_id}/sheet-preview")
    def run_file_sheet_preview(
        run_id: str,
        file_id: str,
        sheet: str = Query(..., min_length=1, max_length=128),
        cell: str | None = Query(default=None, max_length=16),
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return get_sheet_preview(db, run_id, file_id, sheet_name=sheet, cell_ref=cell)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/findings/{finding_id}/context")
    def run_finding_context(
        run_id: str,
        finding_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return get_finding_evidence_context(db, run_id, finding_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/files/{file_id}/pdf")
    def stream_run_file_pdf(
        run_id: str,
        file_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> FileResponse:
        authorize_run(principal, run_id)
        try:
            f, _ = verified_bytes(db, run_id, file_id)
            if Path(f["relative_path"]).suffix.lower() != ".pdf":
                raise ValueError("Full PDF viewer is only supported for PDF files")
            pdf_path = path_in(db.op.run_root(run_id), f["relative_path"], exists=True)
        except Exception as exc:
            raise _map_db_error(exc) from exc
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(f.get("original_name") or pdf_path.name))[:96]
        if not safe_name.lower().endswith(".pdf"):
            safe_name += ".pdf"
        return FileResponse(
            pdf_path,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
        )

    @app.post("/api/runs/{run_id}/findings/bulk-decision")
    def bulk_decide_run_findings(
        run_id: str,
        body: BulkFindingDecisionRequest,
        principal: Principal = Depends(reviewer_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return bulk_decide_findings(
                db,
                run_id,
                body.finding_ids,
                decision=body.decision,
                reviewer=principal.principal_id,
                comment=body.comment,
            )
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/runs/{run_id}/revision-diff")
    def run_revision_diff(
        run_id: str,
        principal: Principal = Depends(any_role),
        db: DPRDatabase = Depends(get_db),
    ) -> dict[str, Any]:
        authorize_run(principal, run_id)
        try:
            return get_revision_diff(db, run_id)
        except Exception as exc:
            raise _map_db_error(exc) from exc

    @app.get("/api/system/ollama-status")
    def system_ollama_status(
        principal: Principal = Depends(any_role),
    ) -> dict[str, Any]:
        _ = principal
        return get_ollama_readiness()

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    tls_cfg = LocalTLSConfig.from_env()
    tls_cfg.validate()
    uvicorn_kwargs: dict[str, Any] = {
        "host": tls_cfg.host,
        "port": tls_cfg.port,
        "reload": False,
        "access_log": False,
    }
    if tls_cfg.enabled and tls_cfg.certfile and tls_cfg.keyfile:
        uvicorn_kwargs["ssl_certfile"] = str(tls_cfg.certfile)
        uvicorn_kwargs["ssl_keyfile"] = str(tls_cfg.keyfile)
    uvicorn.run("app_v2.main:app", **uvicorn_kwargs)
