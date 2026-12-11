# Backend setup for team members
Use Python 3.13 (tested on Windows). From repository root:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-vector.txt -r requirements-ingestion.txt -r requirements-gis.txt -r requirements-ocr.txt
python -m pip check
```
Optional LanceDB: install requirements-lancedb.txt. The default is SQLite + sqlite-vec. Provision an authorized local MiniLM-L6-v2 snapshot separately; never commit model weights or private inputs. RapidOCR uses its bundled local ONNX models if installed. Confirm dependency availability on your platform; a clean virtualenv installation has not been independently validated.
```powershell
$env:DPR_V2_DATA_DIR = "data_v2"
$env:DPR_VECTOR_BACKEND = "sqlite_vec"
$env:DPR_EMBED_MODEL = "C:\path\to\local\all-MiniLM-L6-v2"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
python -m app_v2.provision_tokens --auth-file data_v2/auth_tokens.json --principal admin-local --role admin --run-id "*"
python -m app_v2.main
```
The provisioning command prints a token once. Store it securely locally and never share or commit it. Access http://127.0.0.1:8000/docs, use the local token in Authorize. Do not expose the legacy V1 API. Use only one application owner/process, no multi-worker launch. See app_v2/DEPLOYMENT_SECURITY.md for approved deployment controls. No production claims.
API order: create run -> upload files -> POST /api/runs/{run_id}/pipeline/start -> poll GET /api/runs/{run_id}/pipeline/status concurrently -> review findings -> JSON/PDF export. Backend CORS is restricted; use a same-origin dev proxy or approved loopback frontend integration, never disable auth. Use synthetic fixtures for shared development.
Test from root:
```powershell
python -m unittest discover -s tests -v
Push-Location dpr_database_v2
python -m unittest discover -s tests -v
Pop-Location
Push-Location dpr_database
python -m unittest discover -s tests -v
Pop-Location
```
Real embedding tests require DPR_EMBED_MODEL. Optional LanceDB/GIS tests may skip if dependencies unavailable. The legacy V1 source is included only for compatibility/regression. V2 is the integration target.
