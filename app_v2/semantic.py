"""Lazy local semantic retrieval wrapper around VectorRepository (CG-008)."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from app_v2.db import DPRDatabase
from dpr_database_v2.backend.app.db.embedding_service import LocalEmbeddingService
from dpr_database_v2.backend.app.db.vector_repository import BACKENDS, VectorRepository

VALID_VECTOR_BACKENDS = frozenset(BACKENDS.keys())


class SemanticDisabledError(RuntimeError):
    """Raised when semantic retrieval is requested without an available local model."""


class SemanticService:
    """Lazy, CPU-only local semantic retrieval service bound to one DPRDatabase owner."""

    def __init__(
        self,
        db: DPRDatabase,
        *,
        model_dir: str | Path | None = None,
        embedder: Any | None = None,
        backend: str | None = None,
    ) -> None:
        selected_backend = backend or os.environ.get("DPR_VECTOR_BACKEND", "sqlite_vec")
        if selected_backend not in VALID_VECTOR_BACKENDS:
            raise ValueError(f"Unsupported vector backend: {selected_backend}")
        self._db = db
        self._backend = selected_backend
        self._model_dir = Path(model_dir) if model_dir else None
        self._injected_embedder = embedder
        self._embedder: Any | None = None
        self._repo: VectorRepository | None = None
        self._init_lock = threading.RLock()

    @property
    def backend(self) -> str:
        return self._backend

    @property
    def is_enabled(self) -> bool:
        if self._injected_embedder is not None:
            return True
        return self._model_dir is not None and self._model_dir.is_dir()

    def status(self) -> dict[str, Any]:
        if not self.is_enabled:
            return {
                "enabled": False,
                "backend": self._backend,
                "lazy_loaded": False,
                "model_id": None,
                "dimension": LocalEmbeddingService.dimension,
                "reason": "Local embedding model path is not configured or unavailable",
            }
        return {
            "enabled": True,
            "backend": self._backend,
            "lazy_loaded": self._repo is not None,
            "model_id": self._embedder.model_id if self._embedder is not None else None,
            "dimension": LocalEmbeddingService.dimension,
            "reason": None,
        }

    def _get_repo(self) -> VectorRepository:
        if not self.is_enabled:
            raise SemanticDisabledError(
                "Semantic retrieval is disabled: local embedding model path is not configured or unavailable"
            )
        with self._init_lock:
            if self._repo is None:
                if self._injected_embedder is not None:
                    self._embedder = self._injected_embedder
                else:
                    self._embedder = LocalEmbeddingService(self._model_dir)
                self._repo = VectorRepository(self._db, self._embedder, backend=self._backend)
            return self._repo

    def existing_passage(self, run_id: str, file_id: str, text: str, **context):
        return self._get_repo().existing_passage(run_id,file_id,text,**context)

    def index_passage(
        self,
        run_id: str,
        file_id: str,
        text: str,
        *,
        page: int | None = None,
        locator: str | None = None,
        section: str = "",
        kind: str = "dpr",
        edition: str = "",
        revision: str = "",
    ) -> list[str]:
        repo = self._get_repo()
        return repo.index_passage(
            run_id,
            file_id,
            text,
            page=page,
            locator=locator,
            section=section,
            kind=kind,
            edition=edition,
            revision=revision,
        )

    def search(
        self,
        run_id: str,
        query: str,
        *,
        top_k: int = 5,
        kind: str | None = None,
        edition: str | None = None,
        revision: str | None = None,
        file_id: str | None = None,
        mode: str = "hybrid",
    ) -> list[dict[str, Any]]:
        repo = self._get_repo()
        return repo.search(
            run_id,
            query,
            top_k=top_k,
            kind=kind,
            edition=edition,
            revision=revision,
            file_id=file_id,
            mode=mode,
        )
