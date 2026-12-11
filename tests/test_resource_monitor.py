"""Synthetic tests for bounded ResourceMonitor (no host details exposed)."""
from __future__ import annotations

import unittest

from app_v2.resource_monitor import ResourceBudgetExceededError, ResourceMonitor


class ResourceMonitorTests(unittest.TestCase):
    def test_live_psutil_snapshot_excludes_host_details(self) -> None:
        mon = ResourceMonitor(max_samples=4)
        snap = mon.sample()
        expected_keys = {
            "process_rss_mb",
            "system_available_ram_mb",
            "system_total_ram_mb",
            "vram_mb",
            "ram_pressure",
            "budget_ok",
            "reason",
            "telemetry_source",
            "captured_at",
        }
        self.assertEqual(set(snap.keys()), expected_keys)
        self.assertIsNone(snap["vram_mb"])
        if snap["telemetry_source"] == "psutil":
            self.assertGreater(snap["process_rss_mb"], 0)
            self.assertGreater(snap["system_total_ram_mb"], 0)

    def test_ring_buffer_bounds_and_budget_enforcement(self) -> None:
        samples = iter(
            [
                {"process_rss_mb": 120.0, "system_available_ram_mb": 2000.0, "system_total_ram_mb": 8000.0, "telemetry_source": "synthetic"},
                {"process_rss_mb": 250.0, "system_available_ram_mb": 700.0, "system_total_ram_mb": 8000.0, "telemetry_source": "synthetic"},
                {"process_rss_mb": 300.0, "system_available_ram_mb": 400.0, "system_total_ram_mb": 8000.0, "telemetry_source": "synthetic"},
                {"process_rss_mb": 2200.0, "system_available_ram_mb": 2000.0, "system_total_ram_mb": 8000.0, "telemetry_source": "synthetic"},
                {"process_rss_mb": 100.0, "system_available_ram_mb": 600.0, "system_total_ram_mb": 8000.0, "telemetry_source": "synthetic"},
            ]
        )
        mon = ResourceMonitor(
            max_samples=3,
            min_available_ram_mb=512.0,
            max_process_rss_mb=2048.0,
            probe=lambda: next(samples),
        )

        # Sample 1: normal
        s1 = mon.require_budget(required_headroom_mb=256.0)
        self.assertEqual(s1["ram_pressure"], "normal")
        self.assertTrue(s1["budget_ok"])

        # Sample 2: elevated (700 < 512 * 1.5 = 768)
        s2 = mon.sample()
        self.assertEqual(s2["ram_pressure"], "elevated")
        self.assertTrue(s2["budget_ok"])

        # Sample 3: below floor (400 < 512) -> fail closed
        with self.assertRaises(ResourceBudgetExceededError):
            mon.require_budget()

        # Sample 4: RSS exceeds max_process_rss_mb -> fail closed
        with self.assertRaises(ResourceBudgetExceededError):
            mon.require_budget()

        # Sample 5: above floor (600 >= 512) but insufficient headroom (600 < 512 + 256)
        with self.assertRaises(ResourceBudgetExceededError):
            mon.require_budget(required_headroom_mb=256.0)

        summary = mon.summary()
        self.assertEqual(summary["sample_count"], 3)
        self.assertEqual(summary["history_capacity"], 3)
        self.assertEqual(summary["peak_process_rss_mb"], 2200.0)
        self.assertEqual(summary["min_available_ram_mb"], 400.0)

    def test_unavailable_telemetry_and_invalid_config(self) -> None:
        mon = ResourceMonitor(
            probe=lambda: {
                "process_rss_mb": None,
                "system_available_ram_mb": None,
                "system_total_ram_mb": None,
                "telemetry_source": "stdlib_unavailable",
            }
        )
        snap = mon.sample()
        self.assertEqual(snap["ram_pressure"], "unknown")
        self.assertTrue(snap["budget_ok"])
        with self.assertRaises(ValueError):
            ResourceMonitor(max_samples=0)
        with self.assertRaises(ValueError):
            ResourceMonitor(min_available_ram_mb=-1)
        with self.assertRaises(ValueError):
            mon.check_budget(required_headroom_mb=float("nan"))

    def test_exact_boundary_and_concurrent_sampling(self) -> None:
        import threading

        # Exact boundary: avail == min_available_ram_mb (512.0) and rss == max_process_rss_mb (1024.0) is allowed.
        boundary_mon = ResourceMonitor(
            max_samples=8,
            min_available_ram_mb=512.0,
            max_process_rss_mb=1024.0,
            probe=lambda: {
                "process_rss_mb": 1024.0,
                "system_available_ram_mb": 512.0,
                "system_total_ram_mb": 8000.0,
                "telemetry_source": "synthetic",
            },
        )
        dec = boundary_mon.check_budget(required_headroom_mb=0.0)
        self.assertTrue(dec["allowed"])
        self.assertEqual(dec["snapshot"]["ram_pressure"], "elevated")

        # Thread-safe sampling under concurrent calls keeps bounded ring buffer intact.
        errors: list[Exception] = []

        def worker() -> None:
            try:
                for _ in range(10):
                    boundary_mon.sample()
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(boundary_mon.summary()["sample_count"], 8)


if __name__ == "__main__":
    unittest.main()
