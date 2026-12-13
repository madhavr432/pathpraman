# NHAI DPR Review Platform v2 — API & Integration Contract

Local loopback-only FastAPI contract backed by `dpr_database_v2` (`DPRDatabase`, `VectorRepository`, `EngineeringValidation`, `LocalIngestion`, `FindingsGenerator`).

## 1. Authentication & Authorization
- **Fail-closed default:** All `/api/*` endpoints require `Authorization: Bearer <token>` (provisioned locally via `python -m app_v2.provision_tokens` or validated OIDC JWT). Only `GET /health` is public with minimal metadata.
- **Reviewer identity:** Derived strictly from the verified bearer principal (`principal_id`); `X-Reviewer-Id` headers are ignored.
- **Roles:** `admin`, `reviewer`, `ingestion`, `service`, `read-only` — all endpoints enforce `run_id` scope (`*` or assigned run IDs).

## 2. Document Intake, Extraction & Findings Flow (Writer Scope: `admin`, `ingestion`, `service`)
1. `POST /api/runs` (requires wildcard `*` scope) → create run (`HAM | EPC | Unknown`).
2. `POST /api/runs/{run_id}/uploads` (`multipart/form-data`, field `file`):
   - Supported extensions: `.pdf`, `.xlsx`, `.pptx`, `.kmz`, `.kml`, `.tif`, `.tiff`, `.zip` (max `512 MiB` per upload; `.zip` packages expand safely up to `1 GiB` / 1,000 entries for supported inner DPR files and return `is_archive`, `archive_name`, and `extracted_files`).
   - Rejects directory traversal, empty files, and unsupported extensions (`400`); rejects oversize (`413`).
   - Stores under `runs/<run_id>/uploads/<uuid>_<safe_stem><ext>` (never overwrites) and hashes bytes server-side (`sha256`).
   - Returns `{run_id, file_id, original_name, relative_path, extension, size_bytes, sha256, ingestion_status}`.
3. `POST /api/runs/{run_id}/files/{file_id}/extract`:
   - Operates strictly on a registered `file_id` (no arbitrary filesystem paths).
   - Runs `LocalIngestion(db).extract(run_id, file_id)` and updates stage (`extraction`).
   - Returns `{file_id, status, summary, warnings, artifact, review_required: true}`. Status is `uncertain` or `protected` for partial/locked files; never infers units or chainage basis.
4. `POST /api/runs/{run_id}/engineering/{cost-checks|total-checks|geometry-checks|evaluate-rule}`:
   - Executes deterministic `EngineeringValidation` checks and persists `comparison_results`.
   - Returns `officer_review_required: true`, `approval_status: "pending_officer_review"`.
5. `POST /api/runs/{run_id}/findings/generate`:
   - Optional body `{comparison_ids?: string[], limit?: 1..2000}`.
   - Runs `FindingsGenerator(db).generate(...)` to convert persisted `difference` comparisons into pending `tier_1` findings linked to verified source locators.
   - Returns `{created, finding_ids, reused, skipped, remaining, review_required: true, approval_status: "pending_officer_review"}`.

## 3. Review, Checklists, Rulebook & Export Flow
- `GET /api/rulebook` (Read scope → offline-only standards catalog & `not_evaluated_label`)
- `GET /api/runs/{run_id}/findings` (4 severities only: `critical`, `major`, `minor`, `advisory`) / `GET /api/runs/{run_id}/visual-queue` (Read scope)
- `PATCH /api/findings/{finding_id}/decision` (`admin` / `reviewer`)
- `GET /api/runs/{run_id}/findings/{finding_id}/crop` (Read scope)
- `PATCH /api/runs/{run_id}/completeness/{item_id}/decision` (alias `PATCH /api/runs/{run_id}/completeness/{item_id}`, `admin` / `reviewer`)
- `GET /api/runs/{run_id}/judgement` (alias `GET /api/runs/{run_id}/judgement-checklist`, Read scope)
- `PATCH /api/runs/{run_id}/judgement/{item_id}/decision` (alias `PATCH /api/runs/{run_id}/judgement-checklist/{item_id}`, `admin` / `reviewer`)
- `GET /api/runs/{run_id}/export` (alias `GET /api/runs/{run_id}/export/json`, Read scope → JSON payload from `export_findings_json`)
- `GET /api/runs/{run_id}/export/pdf` (Read scope → `application/pdf` rendered locally via ReportLab with `"Page X of Y"`, source locators, and `"NO ENGINEERING APPROVAL"` disclaimer)
- `POST /api/runs/{run_id}/semantic/index` (Writer scope) & `POST /api/runs/{run_id}/semantic/search` (Read scope)

## 4. Master processing (CG-011)
- POST /api/runs/{run_id}/pipeline/start (writer scope): execute the selected registered files in a bounded local pipeline (1–100 files, `1 GiB` total pipeline budget). Empty body uses defaults. Optional file_ids, ocr, semantic, max_ocr_pages, max_passages, max_findings, schedule_pairs and rule_targets. See MASTER_PIPELINE.md.
- GET /api/runs/{run_id}/pipeline/status (read scope): durable stage journal, file progress, counts, warnings and review status. Check body status rather than assuming HTTP 200 means completion. Single-process synchronous execution; no simultaneous master jobs, no automatic resume. Export using existing JSON/PDF routes.

## 5. GIS area and volume checks
Master pipeline gis_checks now also accepts land_coverage (two verified Polygon records; tolerance in m2) and earthwork (verified corridor Polygon and two reviewed registered GeoTIFF files; tolerance in m3, design_file_id required). See docs/GIS_AREA_VOLUME.md. No schema migration or automatic legal/engineering approval.

## 6. GeoTIFF intake and raster review
Upload .tif/.tiff (directly or inside a .zip package) using existing multipart route (512 MiB upload cap; 1 GiB safe ZIP expansion budget). The file starts queued; GET /api/runs/{run_id}/files/{file_id}/raster-inspection checks hash and bounded physical raster metadata. POST /api/runs/{run_id}/files/{file_id}/raster-review requires admin or reviewer, run scope, source hash and CRS confirmation, explicit alignment and datum context and supporting source locator. Only this route can set processed via public raster API; generic file registration must be queued without metadata. No automated survey or engineering approval. See docs/RASTER_REVIEW.md.

## 7. Integrated background jobs and visual evidence (CG-016)
POST /api/runs/{run_id}/jobs/pipeline returns 202 with a persisted job_id; GET /api/runs/{run_id}/jobs/{job_id} returns its status. The original synchronous pipeline remains available. Poll pipeline/status for detailed stage progress once started. Jobs are bounded, single-worker, with interrupted-run detection; retry explicitly, no automatic resume. Do not mix synchronous processing and queued processing concurrently. Job results retain pipeline failed/partial status and retry_required. GET /api/docling/status, POST /api/runs/{run_id}/visual-tables and POST /api/runs/{run_id}/files/{file_id}/evidence-crop expose offline extraction and bounded source-linked crop functions. Optional visual_tables in pipeline requests selects explicit PDF page ranges (20 pages total). Missing model artifacts are deferred and reported. See docs/INTEGRATED_BACKEND.md.

## 8. Reviewed BOQ mapping (CG-017)
POST /api/runs/{run_id}/boq/mappings (reviewer/admin only, scoped run) reads exact source workbook cells after SHA-256 verification. Submit file_id, sha256 and 1..100 mappings. Line items require worksheet, amount/quantity/rate cell, explicit quantity unit, INR currency and reviewer note. Subtotal/grand total requires previously reviewed member record IDs (1..99, disjoint membership). Identical mappings reuse stable records; conflicting reviews require a new run. Existing cost and total checks and master pipeline evaluate these rows, including safe amount-formula recalculation vs cached values. See docs/BOQ_REVIEW.md for full limits and legacy interface caveats.

## 9. Source-bound rules and polygon review (CG-018)
Verified rule registration requires a processed registered standard PDF, valid page locator, supported parameter/units/context/limit, and explicit approval note. GET /api/runs/{run_id}/requirements lists rule definitions and server-generated review metadata. KML/KMZ extraction discovers unverified polygon rows; POST /api/runs/{run_id}/polygons/{record_id}/review returns the reviewed record ID for GIS checks. See docs/RULES_AND_POLYGONS.md. No real IRC threshold or engineering approval inferred.

## 10. Grounded Officer Chatbot & Standards KB (Offline-Only)
- `POST /api/chat` (Any authenticated role; checks `authorize_run` when `run_id` is set): JSON `{message, run_id?, session_id?, language?: "en" | "hi"}`. Routes Home scope (`run_id=null`) over the `13` curated entries in `standards_kb.py`, any admin-indexed standard PDFs (`standard_documents`), and saved run summaries; routes Review scope (`run_id` set) over run findings, completeness, Tier-3 checklist, analytical rollups, and hybrid DPR semantic search using local Ollama `qwen2.5:7b` (`temperature=0.1`, `keep_alive=0`, `num_ctx<=2048`), with automatic `retrieval_only_fallback` when Ollama is unreachable or `MasterPipeline` is active. Returns `{session_id, message_id, user_message_id, scope_type, run_id, language, mode, llm_status, model, answer, citations, suggested_followups, grounding_warnings, review_required: true, disclaimer}`. Clients must render deterministic `citations[]` (`finding_id`, `source_a`, `source_b`, `clause_ref`) alongside `answer` so prose never overrides exact DB locators.
- `GET /api/chat/sessions` (Any authenticated role; optional `run_id`, `scope_type`): lists persisted chat sessions scoped to runs the principal may access.
- `GET /api/chat/sessions/{session_id}` (Any authenticated role; enforces run scope for review sessions; optional `limit`): returns `{session, messages}` with stored `citations`.
- `GET /api/standards/kb` (Any authenticated role; optional `q`, `body`, `domain`, `top_k`): returns `{offline_only: true, entries, uploaded_standard_hits}` combining curated baseline summaries (`IRC`, `MoRTH`, `NHAI`, `Platform`) with FTS5 hits across uploaded `standard_documents`.
- `POST /api/standards/index` (`admin` only, `201`): `multipart/form-data` (`file` `.pdf` <= max upload / 1,500 pages with digital text, `body`, `standard_title`, `edition`) — indexes full official IRC/MoRTH/NHAI PDF pages into SQLite `standard_documents` / `standard_doc_chunks_fts`.
- `GET /api/standards/documents` & `GET /api/standards/documents/{doc_id}/pdf` (Any authenticated role): lists indexed official standard documents and serves local PDF files when present under `DPR_STANDARDS_PDF_DIR` (or links to official IRC/MoRTH portals).

## 11. Officer Diagnostics, Previews & Bulk Decisions (React Workbench Routes)
- `GET /api/runs-overview` (Read scope): returns saved runs with severity counts, pending/confirmed/declined tallies, and deferred/unprocessed counts for `PreviousReviewsView`.
- `GET /api/runs/{run_id}/diagnostics` (Read scope): returns categorized officer failure & unprocessed buckets (`ocr_failures`, `excel_failures`, `calculation_failures`, `ai_failures`, `unprocessed_pages`) plus evidence preview pointers.
- `PATCH /api/runs/{run_id}/findings/bulk-decision` (`admin` / `reviewer`): applies a single confirm/dismiss/needs_info decision across grouped findings (e.g., per Excel `#REF!` sheet group).
- `GET /api/runs/{run_id}/revision-diff` (Read scope): compares open vs resolved findings against `parent_run_id` (`R1 -> R2`).
- `GET /api/runs/{run_id}/files/{file_id}/page/{page_number}/png`, `/sheet-preview`, `/pdf`: serves bounded evidence page PNGs, worksheet context snippets, and full DPR PDFs for side-by-side officer inspection.
- `GET /api/system/ollama-status` (Read scope): reports local Ollama connectivity and loaded vision/chat model readiness (`qwen2.5:7b`, `qwen2.5vl:3b`).
