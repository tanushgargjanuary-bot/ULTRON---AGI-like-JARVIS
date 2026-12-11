"""The system-Python AT-SPI sidecar has a bounded, secret-free JSON protocol."""
from __future__ import annotations

import json
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from core import ui_atspi, ui_atspi_sidecar
from core.ui_atspi_sidecar import SystemPythonAtspiAdapter, _node_from_payload, _worker_env


class _Pipe:
    def __init__(self, lines=()):
        self.lines = list(lines)
        self.writes = []

    def write(self, value):
        self.writes.append(value)
        return len(value)

    def flush(self):
        return None

    def readline(self):
        return self.lines.pop(0) if self.lines else ""

    def fileno(self):
        return 123


class _Process:
    def __init__(self, responses):
        self.stdin = _Pipe()
        self.stdout = _Pipe([json.dumps(row) + "\n" for row in responses])
        self.stderr = None
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 0
        return 0

    def terminate(self):
        self.returncode = -15

    def kill(self):
        self.returncode = -9


class SidecarProtocolTests(unittest.TestCase):
    def test_worker_environment_does_not_receive_provider_secrets(self):
        with mock.patch.dict(os.environ, {
            "OPENAI_API_KEY": "must-not-cross",
            "GEMINI_API_KEY": "must-not-cross",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            "WAYLAND_DISPLAY": "wayland-1",
        }, clear=True):
            env = _worker_env()
        self.assertNotIn("OPENAI_API_KEY", env)
        self.assertNotIn("GEMINI_API_KEY", env)
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/user/1000/bus")
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-1")

    def test_sidecar_round_trips_snapshot_actions_and_probe(self):
        node = {
            "role": "window", "name": "Notes", "node_id": "win-1",
            "enabled": True, "visible": True, "bounds": [1, 2, 300, 200],
            "actions": [], "sensitive": False,
            "children": [{
                "role": "button", "name": "Save", "node_id": "button-1",
                "enabled": True, "visible": True, "bounds": [5, 6, 50, 20],
                "actions": ["invoke"], "sensitive": False, "children": [],
            }],
        }
        process = _Process([
            {"ok": True}, {"ok": True, "node": node}, {"ok": True},
            {"ok": True, "probe": [True, False]}, {"ok": True}, {"ok": True},
        ])
        frames = [json.dumps(row).encode("utf-8") + b"\n" for row in [
            {"ok": True}, {"ok": True, "node": node}, {"ok": True},
            {"ok": True, "probe": [True, False]}, {"ok": True}, {"ok": True},
        ]]
        with mock.patch.object(ui_atspi_sidecar.subprocess, "Popen", return_value=process), \
             mock.patch.object(ui_atspi_sidecar.select, "select", side_effect=lambda r, w, x, t: (r, [], [])), \
             mock.patch.object(ui_atspi_sidecar.os, "read", side_effect=lambda _fd, _size: frames.pop(0)), \
             mock.patch.object(ui_atspi_sidecar.atexit, "register"), \
             mock.patch.object(ui_atspi_sidecar.atexit, "unregister"):
            adapter = SystemPythonAtspiAdapter("system-python")
            root = adapter.snapshot("Notes", max_depth=4)
            adapter.perform(SimpleNamespace(node_id="button-1"), "invoke")
            self.assertEqual(adapter.probe(SimpleNamespace(node_id="button-1")), (True, False))
            adapter.set_snapshot_id("snap-1")
            adapter.close()
        self.assertEqual(root.children[0].name, "Save")
        self.assertEqual(root.children[0].node_id, "button-1")
        operations = [json.loads(line)["op"] for line in process.stdin.writes]
        self.assertEqual(operations, ["ping", "snapshot", "perform", "probe", "set_snapshot_id", "close"])

    def test_response_size_limit_aborts_the_worker(self):
        process = _Process([{"ok": True}])
        frames = [b'{"ok":true}\n', b"x" * 101]
        with mock.patch.object(ui_atspi_sidecar.subprocess, "Popen", return_value=process), \
             mock.patch.object(ui_atspi_sidecar.select, "select", side_effect=lambda r, w, x, t: (r, [], [])), \
             mock.patch.object(ui_atspi_sidecar.os, "read", side_effect=lambda _fd, _size: frames.pop(0)), \
             mock.patch.object(ui_atspi_sidecar, "_MAX_RESPONSE_CHARS", 100), \
             mock.patch.object(ui_atspi_sidecar.atexit, "register"), \
             mock.patch.object(ui_atspi_sidecar.atexit, "unregister"):
            adapter = SystemPythonAtspiAdapter("system-python")
            with self.assertRaisesRegex(RuntimeError, "oversized response"):
                adapter._request({"op": "snapshot"})
        self.assertEqual(process.returncode, 0)

    def test_partial_response_times_out_and_aborts_the_worker(self):
        process = _Process([{"ok": True}])
        frames = [b'{"ok":true}\n']
        with mock.patch.object(ui_atspi_sidecar.subprocess, "Popen", return_value=process), \
             mock.patch.object(ui_atspi_sidecar.select, "select", side_effect=[
                 ([123], [], []), ([], [], [])
             ]), \
             mock.patch.object(ui_atspi_sidecar.os, "read", side_effect=lambda _fd, _size: frames.pop(0)), \
             mock.patch.object(ui_atspi_sidecar.atexit, "register"), \
             mock.patch.object(ui_atspi_sidecar.atexit, "unregister"):
            adapter = SystemPythonAtspiAdapter("system-python")
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                adapter._request({"op": "snapshot"})
        self.assertEqual(process.returncode, 0)

    def test_malformed_or_oversized_tree_is_rejected(self):
        with self.assertRaises(RuntimeError):
            _node_from_payload({"role": "window", "children": "not-a-list"})
        with self.assertRaises(RuntimeError):
            _node_from_payload({"role": "window"}, budget=[3000])

    def test_atspi_availability_can_use_system_python_sidecar(self):
        with mock.patch.object(ui_atspi.platform, "system", return_value="Linux"), \
             mock.patch.object(ui_atspi.importlib.util, "find_spec", return_value=None), \
             mock.patch.object(ui_atspi_sidecar, "system_python_available",
                        return_value=(True, "system-Python sidecar")):
            self.assertEqual(ui_atspi.available(), (True, "system-Python sidecar"))


if __name__ == "__main__":
    unittest.main()
