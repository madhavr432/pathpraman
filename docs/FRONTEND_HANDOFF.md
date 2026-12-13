# PATHPRAMAN V2 — Frontend integration handoff

Use the secured V2 API only. This guide is for synthetic development/demo inputs, not a production deployment or engineering approval. The generated docs/openapi.json is the route/schema reference. Start with docs/SETUP.md and app_v2/DEPLOYMENT_SECURITY.md. Use a local same-origin proxy; do not disable loopback host/origin checks or expose an administrator bearer token in client source, build environment, persistent browser storage, URL or logs. A trusted local operator provisions scoped tokens. For an organizational deployment, configure approved TLS, SSO, encrypted storage and access controls before handling sensitive DPRs.

## Minimal demonstration flow

| Screen | Request | Frontend behavior |
|---|---|---|
| Health | GET /health | Show service availability only. |
| Projects | GET /api/runs; POST /api/runs | Create using project_name and package_mode (HAM/EPC/Unknown); retain returned run_id. Creation requires wildcard writer scope. |
| Upload | POST /api/runs/{run_id}/uploads | multipart field file, one file/request, max 512 MiB; retain file_id and sha256. PDF/XLSX/PPTX/KML/KMZ/TIF/TIFF/ZIP (ZIP safe expansion budget 1 GiB; archive response includes `is_archive` and `extracted_files`). |
| File list | GET /api/runs/{run_id}/files | Display registered IDs and actual ingestion status; do not invent verification. |
| Start audit | POST /api/runs/{run_id}/jobs/pipeline | JSON example: {"file_ids":["registered-id"],"ocr":true,"semantic":true,"max_passages":25}. Selected files capped at 100 files / 1 GiB pipeline budget. 202 means accepted, not completed; retain job_id. |
| Job progress | GET /api/runs/{run_id}/jobs/{job_id} | Poll at 2–3 s initially, back off on 429 and use Retry-After. Use pipeline/status for stage/file counts after processing starts. Never start a second concurrent audit. Stop polling on terminal status; queued/running are not approval. |
| Findings | GET /api/runs/{run_id}/findings | Display actual severity (4 severities only: `critical`, `major`, `minor`, `advisory`), pending/confirmed/dismissed/edited/needs_info and source locators. |
| Review | PATCH /api/findings/{finding_id}/decision | Reviewer/admin only; JSON {"run_id":"registered-run","decision":"needs_info","comment":"Check source"}. Other supported decisions: confirm, dismiss, edit_digit (edited_value required). |
| Checklists | GET /api/runs/{run_id}/judgement-checklist (alias `/judgement`); PATCH `/judgement-checklist/{item_id}` (alias `/judgement/{item_id}/decision`); PATCH `/completeness/{item_id}` (alias `/completeness/{item_id}/decision`) | Officer judgement & completeness checklist review (`reviewer`/`admin`). |
| Rulebook | GET /api/rulebook | Offline-only IRC/MoRTH/NHAI standards catalog and `not_evaluated_label` (any authenticated role). |
| Evidence | GET /api/runs/{run_id}/findings/{finding_id}/crop | Use authenticated fetch and Blob; missing crop is a legitimate state. Never put tokens in image URLs. |
| Search | POST /api/runs/{run_id}/semantic/search | {"query":"road gradient","top_k":5}. Show source locators and review_required; retrieval is not an approval. |
| Chatbot | POST /api/chat; GET /api/chat/sessions; GET /api/chat/sessions/{session_id} | Pass `run_id: null` on Home screen (IRC/MoRTH/NHAI KB + saved runs) and `run_id` inside Review Workbench. Render structured `citations[]` (`finding_id`, `source_a`, `source_b`, `clause_ref`), `grounding_warnings`, and `disclaimer` alongside `answer` so prose never overrides exact DB source locators. Support `language: "en" \| "hi"` and `retrieval_only_fallback` mode cleanly. |
| Standards KB | GET /api/standards/kb; GET /api/standards/documents; GET /api/standards/documents/{doc_id}/pdf; POST /api/standards/index | Query curated IRC/MoRTH/NHAI entries and indexed PDF documents (`GET`), open bundled local PDFs or official portals, and index official PDFs (`POST`, admin-only). |
| Diagnostics & Bulk Review | GET /api/runs-overview; GET /api/runs/{run_id}/diagnostics; PATCH /api/runs/{run_id}/findings/bulk-decision; GET /api/runs/{run_id}/revision-diff; GET /api/system/ollama-status | Populate Previous Reviews cards, OCR/Excel/Calc/AI fail buckets, bulk Excel sheet confirm/decline actions, R1->R2 diffs, and local Ollama readiness. |
| Workbench Tabs (`frontend/`) | React + TypeScript (`DprReviewWorkbench.tsx`) | Dedicated top-level tabs for **Upload & Run Validations**, **Review & Fails**, **Agents & Data Flow** (`AgentWorkflowFlowView`), and **IRC & MoRTH Rules Library**. |
| Export | GET /api/runs/{run_id}/export/pdf and /export (alias /export/json) | Authenticated fetch; PDF as Blob, JSON as structured data. Keep disclaimer and human review status visible. |

Prefix the API routes with the local configured backend address in the proxy only. The synchronous pipeline/start route remains available for development but must not be mixed with queued processing. A job may end completed_with_warnings, failed or interrupted; show the result and retry_required. A queued job may not yet have a pipeline journal (404 is not failure). Send the same registered file IDs and budgets for retry. The semantic retry now counts already stored exact passages separately from new attempts. A zero passage budget checks persisted coverage without embedding new passages, but can still initialize the configured local model. No automatic restart/resume of entire pipeline. The frontend should retain job IDs and requests locally according to its privacy policy.

## Review inputs (do not infer engineering values)

Use docs/BOQ_REVIEW.md, docs/RASTER_REVIEW.md, docs/RULES_AND_POLYGONS.md and docs/GIS_AREA_VOLUME.md for schemas and explicit review gates. Show unverified candidate rows before reviewer attestation. BOQ mapping, raster review, polygon review and officer decisions require reviewer/admin. Standards registration requires admin and a registered processed standard PDF, actual page/edition/clause and explicit approval note. GIS calculations require verified inputs and explicit tolerances, not default compliance thresholds. Actual IRC rules and real GIS accuracy are not certified. Visual-table extraction may be deferred due to model files or memory. Unsupported formulas and missing data remain not_evaluated.

## Error handling and safeguards

401: missing/invalid authentication; 403: role or run scope; 400/422: invalid data; 404: missing run/object/journal; 409: active pipeline conflict; 413: size cap; 429: queue/rate limit; 503: unavailable local dependency or auth configuration. Do not blindly retry mutations or log raw request/response payloads containing private source data. Use an explicit retry action and show warnings. A PDF export is an advisory review report, not an engineering certificate. Never commit credentials, model weights, DPR documents, crops, reports or runtime data.

## Verification scope

The backend `TestClient` suites exercise upload, job orchestration, startup recovery of interrupted `processing` runs, chatbot/standards routes, officer diagnostics, and export APIs using synthetic fixtures, while `cd frontend && npm run lint && npm run build` verifies the React + TypeScript workbench bundle (`DprReviewWorkbench`, `AgentWorkflowFlowView`, `FloatingChatbot`, `RunDiagnosticsView`, `StandardsLibraryView`, `PreviousReviewsView`). Always use a separate `DPR_V2_DATA_DIR` for synthetic demos vs institutional deployments.
