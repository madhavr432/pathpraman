# Backend setup for team members
Use Python 3.13 (tested on Windows). From repository root:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-vector.txt -r requirements-ingestion.txt -r requirements-gis.txt -r requirements-ocr.txt
python -m pip check
```
The default semantic backend is SQLite + FTS5 (`sqlite_vec`; no external vector DB or LanceDB required). Provision an authorized local `all-MiniLM-L6-v2` snapshot separately; never commit model weights or private inputs. RapidOCR uses its bundled local ONNX models if installed. Confirm dependency availability on your platform.
```powershell
$env:DPR_V2_DATA_DIR = "data_v2"
$env:DPR_VECTOR_BACKEND = "sqlite_vec"
$env:DPR_EMBED_MODEL = "models\all-MiniLM-L6-v2"
$env:DPR_DOCLING_ARTIFACTS_PATH = "models\docling"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
python -m app_v2.provision_tokens --auth-file data_v2/auth_tokens.json --principal admin-local --role admin --run-id "*"
python -m app_v2.main
```
The provisioning command prints a token once (or set `$env:DPR_V2_DEMO_MODE = "1"` for loopback-only demo mode). Access http://127.0.0.1:8000/docs, use the local token in Authorize. Use only one application owner/process, no multi-worker launch (DuckDB single-writer lock). See app_v2/DEPLOYMENT_SECURITY.md for approved deployment controls. No production claims.
API order: create run -> upload files -> POST /api/runs/{run_id}/pipeline/start (`audit_profile: "full_dpr"`) -> poll GET /api/runs/{run_id}/pipeline/status -> review findings -> JSON/PDF export. Backend CORS is restricted; use a same-origin dev proxy or approved loopback frontend integration, never disable auth. Use synthetic fixtures for shared development.
Test from root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\
$env:PYTHONPATH = "dpr_database_v2"
.\.venv\Scripts\python.exe -m pytest -q dpr_database_v2\tests\
```
Real embedding tests require `DPR_EMBED_MODEL`. Optional LanceDB/rasterio tests skip cleanly when unbundled. V2 is the sole active integration target.
