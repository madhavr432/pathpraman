"""Single-owner database bridge to the untouched dpr_database_v2 module."""
from __future__ import annotations

import sys
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DPR_DB_V2_ROOT = WORKSPACE_ROOT / "dpr_database_v2"


def _ensure_workspace_on_path() -> None:
    root_str = str(WORKSPACE_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


_ensure_workspace_on_path()

from dpr_database_v2.backend.app.db import DPRDatabase  # noqa: E402
from dpr_database_v2.backend.app.db.engineering_validation import EngineeringValidation  # noqa: E402
from dpr_database_v2.backend.app.db.finding_generation import FindingsGenerator  # noqa: E402
from dpr_database_v2.backend.app.db.local_ingestion import LocalIngestion, ProtectedFile  # noqa: E402
from dpr_database_v2.backend.app.db.models import (  # noqa: E402
    Decision,
    Finding,
    FindingResponse,
    FindingStatus,
    IngestionStatus,
    OfficerDecision,
    ReviewStatus,
    RunStatus,
    Severity,
    Source,
    Tier,
    UploadedFile,
)

__all__ = [
    "DPRDatabase",
    "EngineeringValidation",
    "FindingsGenerator",
    "LocalIngestion",
    "ProtectedFile",
    "DPR_DB_V2_ROOT",
    "WORKSPACE_ROOT",
    "Decision",
    "Finding",
    "FindingResponse",
    "FindingStatus",
    "IngestionStatus",
    "OfficerDecision",
    "ReviewStatus",
    "RunStatus",
    "Severity",
    "Source",
    "Tier",
    "UploadedFile",
]
