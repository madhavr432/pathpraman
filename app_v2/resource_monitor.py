"""Bounded process-scoped resource monitoring without exposing host details."""
from __future__ import annotations

import importlib.util
import math
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

DEFAULT_MIN_AVAILABLE_RAM_MB = 512.0
DEFAULT_MAX_PROCESS_RSS_MB = 2048.0
MAX_HISTORY_SAMPLES = 256
_MB = 1024.0 * 1024.0


class ResourceBudgetExceededError(RuntimeError):
    """Raised when current process or system RAM breaches configured execution budgets."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite_nonneg(value: float | int | None, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a finite nonnegative number")
    return float(value)


def _psutil_probe() -> dict[str, Any]:
    """Collect process RSS and numeric memory availability without host identifiers."""
    if importlib.util.find_spec("psutil") is None:
        return {
            "process_rss_mb": None,
            "system_available_ram_mb": None,
            "system_total_ram_mb": None,
            "telemetry_source": "stdlib_unavailable",
        }
    import psutil

    proc = psutil.Process()
    rss_mb = round(proc.memory_info().rss / _MB, 2)
    vm = psutil.virtual_memory()
    return {
        "process_rss_mb": rss_mb,
        "system_available_ram_mb": round(vm.available / _MB, 2),
        "system_total_ram_mb": round(vm.total / _MB, 2),
        "telemetry_source": "psutil",
    }


class ResourceMonitor:
    """Thread-safe bounded ring-buffer monitor exposing safe numeric metrics only."""

    def __init__(
        self,
        *,
        max_samples: int = 64,
        min_available_ram_mb: float = DEFAULT_MIN_AVAILABLE_RAM_MB,
        max_process_rss_mb: float | None = DEFAULT_MAX_PROCESS_RSS_MB,
        probe: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        if type(max_samples) is not int or not (1 <= max_samples <= MAX_HISTORY_SAMPLES):
            raise ValueError(f"max_samples must be 1..{MAX_HISTORY_SAMPLES}")
        min_avail = _finite_nonneg(min_available_ram_mb, "min_available_ram_mb")
        if min_avail is None:
            raise ValueError("min_available_ram_mb is required")
        max_rss = _finite_nonneg(max_process_rss_mb, "max_process_rss_mb")

        self.max_samples = max_samples
        self.min_available_ram_mb = min_avail
        self.max_process_rss_mb = max_rss
        self._probe = probe or _psutil_probe
        self._lock = threading.Lock()
        self._history: deque[dict[str, Any]] = deque(maxlen=max_samples)
        self._peak_rss_mb: float | None = None
        self._min_avail_observed_mb: float | None = None

    def sample(self) -> dict[str, Any]:
        """Take one bounded numeric snapshot; never includes hostname, user, paths, or PIDs."""
        raw = self._probe()
        rss = _finite_nonneg(raw.get("process_rss_mb"), "process_rss_mb")
        avail = _finite_nonneg(raw.get("system_available_ram_mb"), "system_available_ram_mb")
        total = _finite_nonneg(raw.get("system_total_ram_mb"), "system_total_ram_mb")
        source = str(raw.get("telemetry_source") or "unknown")

        pressure, budget_ok, reason = self._evaluate(rss, avail)
        snapshot = {
            "process_rss_mb": round(rss, 2) if rss is not None else None,
            "system_available_ram_mb": round(avail, 2) if avail is not None else None,
            "system_total_ram_mb": round(total, 2) if total is not None else None,
            "vram_mb": None,
            "ram_pressure": pressure,
            "budget_ok": budget_ok,
            "reason": reason,
            "telemetry_source": source,
            "captured_at": _now_iso(),
        }

        with self._lock:
            self._history.append(snapshot)
            if rss is not None and (self._peak_rss_mb is None or rss > self._peak_rss_mb):
                self._peak_rss_mb = round(rss, 2)
            if avail is not None and (
                self._min_avail_observed_mb is None or avail < self._min_avail_observed_mb
            ):
                self._min_avail_observed_mb = round(avail, 2)
        return dict(snapshot)

    def _evaluate(
        self, rss_mb: float | None, avail_mb: float | None
    ) -> tuple[str, bool, str | None]:
        if avail_mb is None and rss_mb is None:
            return "unknown", True, "Memory telemetry unavailable"
        if self.max_process_rss_mb is not None and rss_mb is not None and rss_mb > self.max_process_rss_mb:
            return "critical", False, "Process RSS exceeds configured memory budget"
        if avail_mb is not None and avail_mb < self.min_available_ram_mb:
            return "critical", False, "Available system RAM below minimum safety floor"
        if avail_mb is not None and avail_mb < self.min_available_ram_mb * 1.5:
            return "elevated", True, None
        return "normal", True, None

    def check_budget(
        self,
        *,
        required_headroom_mb: float = 0.0,
    ) -> dict[str, Any]:
        """Check whether starting a heavy task leaves at least required_headroom_mb above floor."""
        headroom = _finite_nonneg(required_headroom_mb, "required_headroom_mb") or 0.0
        snap = self.sample()
        avail = snap["system_available_ram_mb"]
        allowed = snap["budget_ok"]
        reason = snap["reason"]
        if allowed and avail is not None and avail < (self.min_available_ram_mb + headroom):
            allowed = False
            reason = "Insufficient RAM headroom for requested task"
        return {"allowed": allowed, "reason": reason, "snapshot": snap}

    def require_budget(self, *, required_headroom_mb: float = 0.0) -> dict[str, Any]:
        """Fail closed with ResourceBudgetExceededError if memory budget is insufficient."""
        decision = self.check_budget(required_headroom_mb=required_headroom_mb)
        if not decision["allowed"]:
            raise ResourceBudgetExceededError(decision["reason"] or "Memory budget exceeded")
        return decision["snapshot"]

    def summary(self) -> dict[str, Any]:
        with self._lock:
            latest = dict(self._history[-1]) if self._history else None
            return {
                "latest": latest,
                "peak_process_rss_mb": self._peak_rss_mb,
                "min_available_ram_mb": self._min_avail_observed_mb,
                "sample_count": len(self._history),
                "history_capacity": self.max_samples,
            }
