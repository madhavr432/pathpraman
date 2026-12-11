"""Single-owner bounded background job runner with durable recovery metadata."""
from __future__ import annotations

import json
import os
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable

from dpr_database_v2.backend.app.db.common import js, now, path_in


class JobQueueFullError(RuntimeError):
    """Raised when bounded pending job queue is full."""


class JobConflictError(RuntimeError):
    """Raised when an identical active job is already queued or running for a run."""


class BoundedJobManager:
    """Serialized single-worker background executor keeping one DB writer owner."""

    def __init__(self, db: Any, *, max_pending: int = 16) -> None:
        if type(max_pending) is not int or not (1 <= max_pending <= 128):
            raise ValueError("max_pending must be 1..128")
        self.db = db
        self.max_pending = max_pending
        self._instance_id = str(uuid.uuid4())
        self._lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._closed = False
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="dpr-job")
        self._active_keys: set[tuple[str, str]] = set()
        self._futures: dict[str, tuple[str, tuple[str, str], Future[Any]]] = {}

    def _job_path(self, run_id: str, job_id: str):
        if str(uuid.UUID(run_id)) != run_id:
            raise ValueError("Invalid run_id")
        if str(uuid.UUID(job_id)) != job_id:
            raise ValueError("Invalid job_id")
        return path_in(self.db.root, f"runs/{run_id}/extracted/job-{job_id}.json")

    def _write_state(self, run_id: str, job_id: str, state: dict[str, Any]) -> None:
        target = self._job_path(run_id, job_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.tmp")
        with self._io_lock:
            try:
                tmp.write_text(js(state), encoding="utf-8")
                os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)

    def submit(
        self,
        run_id: str,
        job_kind: str,
        work: Callable[[Callable[[int, int, str], None]], dict[str, Any]],
        *, track_run_stage: bool = True,
    ) -> dict[str, Any]:
        """Submit bounded single-owner work; rejects duplicate active keys or full queue."""
        if not isinstance(job_kind, str) or not job_kind.strip():
            raise ValueError("job_kind is required")
        self.db.get_run(run_id)
        key = (run_id, job_kind.strip())

        with self._lock:
            if self._closed:
                raise RuntimeError("Job manager is shut down")
            done_ids = [jid for jid, (_, _, fut) in self._futures.items() if fut.done()]
            for jid in done_ids:
                del self._futures[jid]
            if len(self._futures) >= self.max_pending:
                raise JobQueueFullError("Background job queue is at capacity")
            if key in self._active_keys:
                raise JobConflictError(f"Job '{key[1]}' is already active for this run")

            job_id = str(uuid.uuid4())
            state = {
                "job_id": job_id,
                "run_id": run_id,
                "job_kind": key[1],
                "instance_id": self._instance_id,
                "status": "queued",
                "stage": "queued",
                "completed_units": 0,
                "total_units": None,
                "error": None,
                "result": None,
                "retry_required": False,
                "created_at": now(),
                "updated_at": now(),
            }
            state_lock = threading.Lock()
            self._write_state(run_id, job_id, dict(state))
            self._active_keys.add(key)

            def progress_cb(completed: int, total: int | None, stage: str) -> None:
                if type(completed) is not int or completed < 0:
                    raise ValueError("completed units must be a nonnegative integer")
                if total is not None and (type(total) is not int or total < 0 or completed > total):
                    raise ValueError("invalid total progress units")
                if not isinstance(stage, str) or not stage.strip():
                    raise ValueError("stage must be nonempty")
                with state_lock:
                    if state["status"] in ("completed", "completed_with_warnings", "failed", "interrupted"):
                        return
                    state.update(
                        completed_units=completed,
                        total_units=total,
                        stage=stage.strip(),
                        updated_at=now(),
                    )
                    snapshot = dict(state)
                self._write_state(run_id, job_id, snapshot)

            def runner() -> dict[str, Any]:
                try:
                    with state_lock:
                        state.update(status="running", stage="running", updated_at=now())
                        snapshot = dict(state)
                    self._write_state(run_id, job_id, snapshot)
                    if track_run_stage:self.db.update_run_stage(run_id, f"job_{key[1]}", "processing")
                    result = work(progress_cb)
                    final_status = result.get("status") if isinstance(result,dict) else None
                    if final_status not in ("completed","completed_with_warnings","failed","interrupted"):
                        final_status="completed_with_warnings" if isinstance(result,dict) and result.get("warnings") else "completed"
                    with state_lock:
                        state.update(
                            status=final_status,
                            stage="finished",
                            result=result,
                            retry_required=bool(result.get("retry_required",False) or final_status in ("failed","interrupted")) if isinstance(result,dict) else False,
                            updated_at=now(),
                        )
                        snapshot = dict(state)
                    self._write_state(run_id, job_id, snapshot)
                    if track_run_stage:self.db.update_run_stage(run_id, f"job_{key[1]}", "failed" if final_status=="interrupted" else final_status)
                    return snapshot
                except Exception:
                    with state_lock:
                        state.update(
                            status="failed",
                            stage="failed",
                            error="Background job failed; inspect local logs and retry",
                            retry_required=True,
                            updated_at=now(),
                        )
                        snapshot = dict(state)
                    self._write_state(run_id, job_id, snapshot)
                    try:
                        if track_run_stage:self.db.update_run_stage(
                            run_id, f"job_{key[1]}", "failed", error_summary="Background job failed"
                        )
                    except Exception:
                        pass
                    raise
                finally:
                    with self._lock:
                        self._active_keys.discard(key)

            try:
                fut = self._executor.submit(runner)
            except Exception:
                self._active_keys.discard(key)
                with state_lock:
                    state.update(
                        status="interrupted",
                        stage="shutdown",
                        retry_required=True,
                        updated_at=now(),
                    )
                    snapshot = dict(state)
                self._write_state(run_id, job_id, snapshot)
                raise

            self._futures[job_id] = (run_id, key, fut)
            with state_lock:
                return dict(state)

    def get_job(self, run_id: str, job_id: str) -> dict[str, Any]:
        """Read persisted job state and flag orphaned running jobs as interrupted."""
        path = self._job_path(run_id, job_id)
        if not path.is_file():
            raise ValueError("Job not found in run")
        with self._io_lock:
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError("Corrupted job state journal") from exc
        if state.get("status") in ("queued", "running") and (
            state.get("instance_id") != self._instance_id or self._closed
        ):
            state["status"] = "interrupted"
            state["retry_required"] = True
        return state

    def wait(self, job_id: str, timeout: float = 10.0) -> dict[str, Any]:
        with self._lock:
            entry = self._futures.get(job_id)
        if entry is None:
            raise ValueError("Unknown active job_id")
        return entry[2].result(timeout=timeout)

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        with self._lock:
            self._closed = True
            pending = list(self._futures.items())
        self._executor.shutdown(wait=wait, cancel_futures=cancel_futures)
        if cancel_futures:
            for job_id, (run_id, key, fut) in pending:
                if fut.cancelled():
                    path = self._job_path(run_id, job_id)
                    if path.is_file():
                        try:
                            state = json.loads(path.read_text(encoding="utf-8"))
                            state.update(
                                status="interrupted",
                                stage="cancelled_on_shutdown",
                                retry_required=True,
                                updated_at=now(),
                            )
                            self._write_state(run_id, job_id, state)
                        except (OSError, json.JSONDecodeError):
                            pass
                    with self._lock:
                        self._active_keys.discard(key)
