# pathpraman

## Backend integration — V2
The offline-first database and FastAPI backend are available for team integration. Start with [setup](docs/SETUP.md), [database schema](docs/DATABASE_SCHEMA.md), [ERD](docs/DATABASE_ERD.md), [API contract](app_v2/API_CONTRACT.md), [OpenAPI](docs/openapi.json), [master pipeline](app_v2/MASTER_PIPELINE.md), and [development status](docs/DEVELOPMENT_STATUS.md).

- `app_v2/`: secured FastAPI and master orchestration; use this for the frontend.
- `dpr_database_v2/backend/app/db/`: SQLite operational, DuckDB analytical and derived semantic storage.
- `dpr_database_v2/tests/`, `tests/`: synthetic regression suites; V1 sources retained only for legacy regression.
- Optional GIS and OCR dependencies are documented in the setup guide. No private data or model weights are included.

Use a separate feature branch and reviewed pull request for future updates. No engineering approval is automatic.
