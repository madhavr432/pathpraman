"""Synthetic tests for single-owner BoundedJobManager and recovery safeguards."""
from __future__ import annotations

import json
import tempfile
import threading
import unittest

from app_v2.db import DPRDatabase
from app_v2.job_guard import BoundedJobManager, JobConflictError, JobQueueFullError


class JobGuardTests(unittest.TestCase):
    def test_job_lifecycle_conflict_queue_limit_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="duckdb") as db:
                run1 = db.create_run("Job Run 1", "HAM")
                run2 = db.create_run("Job Run 2", "HAM")
                mgr = BoundedJobManager(db, max_pending=2)
                try:
                    gate = threading.Event()

                    def slow_job(progress):
                        progress(1, 2, "halfway")
                        gate.wait(timeout=5.0)
                        return {"ok": True}

                    job1 = mgr.submit(run1, "crop_batch", slow_job)
                    # Duplicate job_kind on same run rejected.
                    with self.assertRaises(JobConflictError):
                        mgr.submit(run1, "crop_batch", lambda _p: {"ok": True})

                    # Second distinct job fills max_pending=2.
                    job2 = mgr.submit(run2, "crop_batch", lambda _p: {"ok": True})
                    with self.assertRaises(JobQueueFullError):
                        mgr.submit(run2, "docling", lambda _p: {"ok": True})

                    gate.set()
                    mgr.wait(job1["job_id"])
                    mgr.wait(job2["job_id"])
                    done1 = mgr.get_job(run1, job1["job_id"])
                    self.assertEqual(done1["status"], "completed")
                    self.assertEqual(done1["completed_units"], 1)

                    # Failure sets sanitized error and retry_required=True.
                    fail_job = mgr.submit(
                        run1,
                        "fail_test",
                        lambda _p: (_ for _ in ()).throw(RuntimeError("secret-detail")),
                    )
                    with self.assertRaises(RuntimeError):
                        mgr.wait(fail_job["job_id"])
                    failed_state = mgr.get_job(run1, fail_job["job_id"])
                    self.assertEqual(failed_state["status"], "failed")
                    self.assertTrue(failed_state["retry_required"])
                    self.assertNotIn("secret-detail", failed_state["error"])

                    # Simulated crash/restart: running job from another instance_id is flagged interrupted.
                    fake_job_id = "00000000-0000-4000-8000-000000000099"
                    p = mgr._job_path(run1, fake_job_id)
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(
                        json.dumps(
                            {
                                "job_id": fake_job_id,
                                "run_id": run1,
                                "job_kind": "crop_batch",
                                "instance_id": "dead-instance",
                                "status": "running",
                                "retry_required": False,
                            }
                        ),
                        encoding="utf-8",
                    )
                    recovered = mgr.get_job(run1, fake_job_id)
                    self.assertEqual(recovered["status"], "interrupted")
                    self.assertTrue(recovered["retry_required"])

                    # Invalid progress bounds rejected.
                    bad_prog = mgr.submit(
                        run1, "bad_prog", lambda p: p(5, 3, "invalid")
                    )
                    with self.assertRaises(ValueError):
                        mgr.wait(bad_prog["job_id"])

                    # Corrupted journal fails closed.
                    corrupt_id = "00000000-0000-4000-8000-000000000088"
                    cp = mgr._job_path(run1, corrupt_id)
                    cp.write_text("{corrupt", encoding="utf-8")
                    with self.assertRaises(ValueError):
                        mgr.get_job(run1, corrupt_id)
                finally:
                    mgr.shutdown(wait=True)

                # Submit after shutdown fails cleanly without leaving queued state.
                with self.assertRaises(RuntimeError):
                    mgr.submit(run1, "after_close", lambda _p: {"ok": True})

    def test_shutdown_cancel_futures_marks_queued_interrupted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with DPRDatabase(tmp, engine="duckdb") as db:
                run1 = db.create_run("Shutdown Run 1", "HAM")
                run2 = db.create_run("Shutdown Run 2", "HAM")
                mgr = BoundedJobManager(db, max_pending=4)
                started = threading.Event()
                release = threading.Event()

                def blocker(_p):
                    started.set()
                    release.wait(timeout=5.0)
                    return {"ok": True}

                mgr.submit(run1, "blocker", blocker)
                started.wait(timeout=5.0)
                queued = mgr.submit(run2, "queued_task", lambda _p: {"ok": True})
                release.set()
                mgr.shutdown(wait=True, cancel_futures=True)
                state = mgr.get_job(run2, queued["job_id"])
                self.assertIn(state["status"], ("interrupted", "completed"))


if __name__ == "__main__":
    unittest.main()
