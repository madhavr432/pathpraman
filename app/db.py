"""Single-owner database bridge to the untouched dpr_database module."""
from __future__ import annotations

import sys
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DPR_DB_ROOT = WORKSPACE_ROOT / "dpr_database"


def _ensure_dpr_database_on_path() -> None:
    db_root_str = str(DPR_DB_ROOT)
    if db_root_str not in sys.path:
        sys.path.insert(0, db_root_str)


_ensure_dpr_database_on_path()

from src.core import prd_adapter  # noqa: E402
from src.core.database import DPRDatabase, chainage_metres  # noqa: E402

__all__ = ["DPRDatabase", "chainage_metres", "prd_adapter", "DPR_DB_ROOT", "WORKSPACE_ROOT"]
