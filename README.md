# pathpraman

## Backend integration — V2
The offline-first database and FastAPI backend are available for team integration. Start with [setup](docs/SETUP.md), [database schema](docs/DATABASE_SCHEMA.md), [ERD](docs/DATABASE_ERD.md), [API contract](app_v2/API_CONTRACT.md), [OpenAPI](docs/openapi.json), [master pipeline](app_v2/MASTER_PIPELINE.md), and [development status](docs/DEVELOPMENT_STATUS.md).

- `app_v2/`: secured FastAPI, CAD CropBox/VLM orchestrator, Docling table adapter, PDF dossier export, and `audit_profile='full_dpr'` master pipeline.
- `dpr_database_v2/backend/app/db/`: SQLite operational store, DuckDB analytical engine, curated `IRC:SP:84-2019` baseline rules, Schedule A/B/TCS & NH-753B hygiene/reconciliation modules, and SQLite/FTS5 hybrid search.
- `eval/`: synthetic benchmark suite (`run_benchmark.py` and `benchmark_report.json`).
- `dpr_database_v2/tests/`, `tests/`: synthetic regression and integration suites.
- Two-tier local execution: full local AI (`Ollama qwen2.5vl:3b` + `qwen2.5:7b`, `RapidOCR`, offline `Docling`, offline `all-MiniLM-L6-v2`) or lightweight CPU mode (`ocr=false`, `max_vlm_pages=0`). No private DPR data, runtime DBs, or model weights are committed.

Use a separate feature branch and reviewed pull request for future updates. No engineering approval is automatic.
