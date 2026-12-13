# PATHPRAMAN — Offline AI-Assisted NHAI DPR Review Platform (v2)

100% local, offline-first highway Detailed Project Report (DPR) auditing, multi-format cross-document verification, IRC/MoRTH standards grounding, and Human-in-the-Loop (HITL) officer workbench — built for **NHAI Innovation Hackathon 8.0**.

> **Engineering Governance:** Automated checks, comparisons, visual crops, and AI chat answers are **review assistance only** — never automatic engineering or compliance approval. Every finding requires verified source locators (`source_a` / `source_b`) and explicit reviewing officer action.

---

## Key Capabilities

- **Multi-Format Secure DPR Intake (`app_v2/intake.py`):** Accepts `.pdf`, `.xlsx`, `.pptx`, `.kmz`, `.kml`, `.tif`/`.tiff`, and `.zip` packages (`512 MiB` file cap, `1 GiB` safe ZIP expansion) with SHA-256 deduplication and tamper verification.
- **Deterministic Cross-Document Validation (`dpr_database_v2/` & `app_v2/full_dpr_runner.py`):**
  - Cross-checks Cost RECAP (HAM/EPC) vs Draft DPR vs PATSC PPTX (`reconcile_cost_figures`).
  - Reconciles Major/Minor Bridges, ROBs, Flyovers, and Culverts across Schedule A/B, Draft DPR, and PATSC decks.
  - Validates Horizontal/Vertical Curves, TCS Carriageway/Paved Shoulder widths, and Pavement layers against curated **IRC:SP:84-2019** baseline rules while enforcing **Existing vs. Design chainage basis separation** (`Appendix A-IV` guard).
  - Audits visible and hidden Excel BOQ tabs for `#REF!`, `#N/A`, `#DIV/0!`, stale template/city leaks, and blank Annexures (`Appendix A-IV`, `ANNEXURE III/VI`).
  - Measures KMZ alignment continuity and corridor lengths via Windows-safe pure-Python WGS84 UTM projection (`utm_utils.py` + `shapely`).
- **Offline OCR, Layout & Visual CAD Inspection:**
  - Local **RapidOCR** (`rapidocr` + `onnxruntime`) for empty-text/scanned PDF pages.
  - Offline **IBM Docling** (`docling_adapter.py` with `PyPdfiumDocumentBackend` fallback) for complex tabular schedules.
  - **CAD CropBox + Local Ollama `qwen2.5vl:3b` (`cad_vlm_extractor.py`)** to clip off-sheet CAD leaks, render anchored PNG evidence crops, and inspect drawing legends/figures.
- **Bilingual Grounded Officer Chatbot & Standards Library (`app_v2/chatbot.py`):**
  - Answers general **IRC / MoRTH / NHAI** questions on the Home screen and scoped DPR findings/evidence questions inside any review using local **Ollama `qwen2.5:7b`** (`temperature=0.1`) with deterministic `retrieval_only_fallback`.
  - Hybrid search across run documents (`sqlite-vec` `all-MiniLM-L6-v2` + SQLite FTS5) and admin-indexed official standard PDFs (`standard_documents` / `standard_doc_chunks_fts`).
- **React + TypeScript Officer Workbench (`frontend/`):**
  - **Upload & Run Validations:** Guided 4-step run creation, multi-file/ZIP upload progress, inventory inspection, and depth controls (`Standard` vs `Exhaustive` CAD).
  - **Agents & Data Flow:** Real-time connected multi-agent execution DAG showing live active node glow, current file accessed, elapsed runtime, adaptive ETA, and click-to-inspect details.
  - **Review & Fails:** Categorized diagnostics (**OCR Failures**, **Excel Errors**, **Calculation Mismatches**, **AI/VLM Defers**, **Unprocessed Pages**), bulk Excel sheet decisions, Tier-3 Judgement Checklist, R1 → R2 revision diff view, side-by-side PNG/full-PDF viewers, and clean **ReportLab PDF & JSON exports**.

---

## Repository Structure

```text
.
├── app_v2/                     # FastAPI v2 (74 endpoints), MasterPipeline, VLM/Docling/Chatbot services, PDF export
├── dpr_database_v2/            # Dual SQLite WAL (23 tables/FTS5) + DuckDB (6 analytical tables) + deterministic validators
├── frontend/                   # React 19 + TypeScript + Vite + Tailwind CSS Officer Workbench UI
├── eval/                       # 30-case synthetic Tier-1 deterministic evaluation benchmark (run_benchmark.py)
├── docs/                       # OpenAPI contract (docs/openapi.json), schema, ERD, handoff, and setup guides
└── requirements.txt            # Single consolidated Python dependency specification
```

---

## Prerequisites & Local Models

- **Python 3.13** and **Node.js 20+**
- **Ollama** (local inference server, `OLLAMA_MAX_LOADED_MODELS=1` recommended for 6 GB VRAM hosts):
  ```powershell
  ollama pull qwen2.5:7b
  ollama pull qwen2.5vl:3b
  ```
- **Offline Weights (gitignored under `models/`):**
  - `models/all-MiniLM-L6-v2` (local SentenceTransformer snapshot for offline CPU embeddings)
  - `models/docling` (offline IBM Docling layout/TableFormer artifacts)

---

## Quickstart Setup

### 1. Backend Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
```

Start the FastAPI backend in loopback demo mode:
```powershell
$env:DPR_V2_DEMO_MODE = "1"
$env:OLLAMA_MAX_LOADED_MODELS = "1"
$env:DPR_DOCLING_ARTIFACTS_PATH = "models\docling"
$env:DPR_EMBED_MODEL = "models\all-MiniLM-L6-v2"
.\.venv\Scripts\python.exe -m app_v2.main
```
*(For token-authenticated non-demo runs, omit `DPR_V2_DEMO_MODE`, provision tokens via `python -m app_v2.provision_tokens`, and see [DEPLOYMENT_SECURITY.md](app_v2/DEPLOYMENT_SECURITY.md).)*

### 2. Frontend Workbench
```powershell
Set-Location frontend
npm install
npm run dev
```
Open **http://127.0.0.1:5173/** (API runs on **http://127.0.0.1:8000**, OpenAPI docs at **http://127.0.0.1:8000/docs**).

---

## Testing & Verification

```powershell
# Core Database & Engine Suites (synthetic fixtures)
$env:PYTHONPATH = "dpr_database_v2"
.\.venv\Scripts\python.exe -m pytest -q dpr_database_v2\tests\

# Deterministic Tier-1 Benchmark (writes summary to stdout)
.\.venv\Scripts\python.exe eval\run_benchmark.py --output $env:TEMP\benchmark_report.json

# Frontend Typecheck & Production Build
Set-Location frontend ; npm run lint ; npm run build
```

---

## Documentation Index

- [Backend & Environment Setup](docs/SETUP.md)
- [API Integration Contract](app_v2/API_CONTRACT.md) & [OpenAPI Specification](docs/openapi.json)
- [Master Pipeline Architecture](app_v2/MASTER_PIPELINE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md) & [Entity Relationship Diagram](docs/DATABASE_ERD.md)
- [Frontend Integration Handoff](docs/FRONTEND_HANDOFF.md) & [Development Status](docs/DEVELOPMENT_STATUS.md)
- [Local Deployment Security](app_v2/DEPLOYMENT_SECURITY.md)
