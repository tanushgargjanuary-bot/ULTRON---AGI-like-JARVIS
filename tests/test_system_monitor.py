"""Tests for actions/system_monitor.py power, lock, and hardware telemetry."""
from __future__ import annotations

import unittest

from actions.system_monitor import (
    get_hardware_inventory,
    get_power_session_status,
    get_system_status,
)


class SystemMonitorTelemetryTests(unittest.TestCase):
    def test_power_session_status_shape(self):
        power = get_power_session_status()
        for key in ("battery_percent", "battery_plugged", "battery_saver", "battery_life_sec", "desktop_locked"):
            self.assertIn(key, power)

    def test_hardware_inventory_fields(self):
        inv = get_hardware_inventory()
        self.assertTrue(inv["os"])
        self.assertTrue(inv["arch"])
        self.assertGreater(inv["ram_total_gb"], 0)
        self.assertGreaterEqual(inv["cpu_cores_logical"] or 1, 1)

    def test_system_status_includes_power_and_lock_keys(self):
        snap = get_system_status()
        self.assertIn("cpu_percent", snap)
        self.assertIn("battery_saver", snap)
        self.assertIn("desktop_locked", snap)


if __name__ == "__main__":
    unittest.main()
