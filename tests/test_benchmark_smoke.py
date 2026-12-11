"""Smoke & safety tests for eval/run_benchmark.py (Phase 6)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from eval.run_benchmark import GROUND_TRUTH_CASES, run_benchmark


def test_benchmark_smoke_and_report_schema(tmp_path: Path) -> None:
    report_path = tmp_path / "benchmark_report.json"
    report = run_benchmark(write_report=True, output_path=report_path)

    assert report_path.is_file()
    parsed = json.loads(report_path.read_text(encoding="utf-8"))
    assert parsed["dataset_size"] == len(GROUND_TRUTH_CASES) == 30
    assert parsed["cases_executed"] == 30
    assert parsed["cases_unsupported"] == 0
    assert parsed["binary_detection_metrics"]["precision"] == 1.0
    assert parsed["binary_detection_metrics"]["recall"] == 1.0
    assert parsed["evidence_completeness_rate"] == 1.0
    assert parsed["multi_class_summary"]["correctly_unevaluated"] >= 5
    assert parsed["multi_class_summary"]["correctly_needs_review"] >= 3
    assert parsed["multi_class_summary"]["correctly_exception"] >= 1
    assert parsed["failed_cases"] == []

    by_id = {c["case_id"]: c for c in parsed["cases"]}
    # Safety check: Existing vs Design blocked without mapping
    assert by_id["TCS-07"]["actual_outcome"] == "not_evaluated"
    # Safety check: Pending/unsupported rule does not produce compliance failure
    assert by_id["CURVE-05"]["actual_outcome"] == "not_evaluated"
    # Safety check: Uncertain extraction not promoted to confirmed defect
    assert by_id["TCS-10"]["actual_outcome"] == "not_evaluated"
    assert by_id["HYG-05"]["actual_outcome"] == "needs_review"
    # Safety check: Missing TCS length not converted to zero
    assert by_id["TCS-06"]["details"]["length_m"] is None


def test_benchmark_cli_exits_cleanly() -> None:
    proc = subprocess.run(
        [sys.executable, "eval/run_benchmark.py"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["dataset_size"] == 30
    assert Path("eval/benchmark_report.json").is_file()
