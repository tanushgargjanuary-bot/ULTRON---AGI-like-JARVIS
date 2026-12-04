"""Bridge the app venv to the distro's system-Python AT-SPI binding.

Arch packages pyatspi against the system interpreter. ULTRON's isolated venv
may use a different Python ABI, so this adapter keeps the binding in a small
local worker and exchanges bounded JSON messages over stdin/stdout.
"""
from __future__ import annotations

import atexit
from collections import deque
import json
import logging
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

from core.ui_tree import Node

logger = logging.getLogger(__name__)

_WORKER = Path(__file__).resolve().parents[1] / "scripts" / "atspi_worker.py"
_SYSTEM_PYTHON: str | None = None
_SYSTEM_REASON = ""
_PROBED = False
_MAX_REQUEST_CHARS = 32_768
_MAX_RESPONSE_CHARS = 4_000_000


def _worker_env() -> dict[str, str]:
    """Pass desktop-session variables only; provider secrets never enter the sidecar."""
    allowed = (
        "HOME", "PATH", "LANG", "LC_ALL", "DBUS_SESSION_BUS_ADDRESS",
        "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE", "DISPLAY", "WAYLAND_DISPLAY",
        "XAUTHORITY", "GDK_BACKEND", "GTK_MODULES", "GIO_EXTRA_MODULES",
    )
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["PYTHONPATH"] = str(_WORKER.parents[1])
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _candidates() -> list[str]:
    values = ["/usr/bin/python", "/usr/bin/python3", shutil.which("python3"), shutil.which("python")]
    result: list[str] = []
    seen: set[str] = set()
    prefix = Path(sys.prefix).resolve()
    for value in values:
        if not value:
            continue
        resolved = Path(os.path.realpath(value))
        if str(resolved) in seen:
            continue
        seen.add(str(resolved))
        if resolved.is_relative_to(prefix):
            continue
        if resolved.is_file():
            result.append(str(resolved))
    return result


def find_system_python() -> tuple[str | None, str]:
    """Find a system interpreter that can import pyatspi and reach this session."""
    global _SYSTEM_PYTHON, _SYSTEM_REASON, _PROBED
    if _PROBED:
        return _SYSTEM_PYTHON, _SYSTEM_REASON
    _PROBED = True
    last_reason = "no system Python with an active AT-SPI session was found"
    for candidate in _candidates():
        try:
            result = subprocess.run(
                [candidate, str(_WORKER), "--check"],
                cwd=str(_WORKER.parents[1]),
                env=_worker_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
                check=False,
            )
            if result.returncode == 0:
                try:
                    payload = json.loads(result.stdout.strip().splitlines()[-1])
                except (IndexError, json.JSONDecodeError):
                    payload = {}
                if payload.get("ok") is True:
                    _SYSTEM_PYTHON = candidate
                    _SYSTEM_REASON = str(payload.get("reason") or f"system Python {candidate}")
                    return _SYSTEM_PYTHON, _SYSTEM_REASON
            detail = (result.stderr or result.stdout or "AT-SPI probe returned no detail").strip()
            last_reason = f"{candidate}: {detail[-240:]}"
        except (OSError, subprocess.TimeoutExpired) as exc:
            last_reason = f"{candidate}: {type(exc).__name__}"
    _SYSTEM_REASON = last_reason
    return None, last_reason


def system_python_available() -> tuple[bool, str]:
    python, reason = find_system_python()
    return (python is not None, f"system-Python AT-SPI sidecar ({python})" if python else reason)


def _node_bounds(payload: dict) -> tuple[int, int, int, int] | None:
    bounds = payload.get("bounds")
    if not isinstance(bounds, list) or len(bounds) != 4:
        return None
    return tuple(bounds) if all(type(value) is int for value in bounds) else None


def _node_actions(payload: dict) -> tuple[str, ...]:
    actions = payload.get("actions", [])
    if not isinstance(actions, list) or any(not isinstance(value, str) for value in actions):
        return ()
    return tuple(actions[:16])


def _node_children(payload: dict, budget: list[int], depth: int) -> tuple[Node, ...]:
    children = payload.get("children", [])
    if not isinstance(children, list):
        raise RuntimeError("AT-SPI worker returned malformed children")
    return tuple(_node_from_payload(child, budget=budget, depth=depth + 1) for child in children)


def _node_from_payload(payload: Any, *, budget: list[int] | None = None, depth: int = 0) -> Node:
    if not isinstance(payload, dict):
        raise RuntimeError("AT-SPI worker returned a malformed node")
    budget = budget if budget is not None else [0]
    budget[0] += 1
    if budget[0] > 3000 or depth > 8:
        raise RuntimeError("AT-SPI worker returned a tree beyond the safety budget")
    role = payload.get("role")
    if not isinstance(role, str) or len(role) > 80:
        raise RuntimeError("AT-SPI worker returned an invalid role")
    children = _node_children(payload, budget, depth)
    return Node(
        role=role,
        name=str(payload.get("name") or "")[:240],
        value=str(payload.get("value") or "")[:160],
        node_id=str(payload.get("node_id") or "")[:128],
        enabled=payload.get("enabled") is True,
        visible=payload.get("visible") is True,
        bounds=_node_bounds(payload),
        actions=_node_actions(payload),
        children=children,
        sensitive=payload.get("sensitive") is True,
    )


class SystemPythonAtspiAdapter:
    """The normal adapter contract, backed by a local system-Python worker."""

    name = "linux-atspi-system-python"

    def __init__(self, python: str | None = None) -> None:
        reason = ""
        if python is None:
            python, reason = find_system_python()
        if not python:
            raise RuntimeError(reason or "no system Python AT-SPI binding is available")
        self._lock = threading.RLock()
        self._closed = False
        self._stderr_tail = deque(maxlen=20)
        self._process = subprocess.Popen(
            [python, str(_WORKER)],
            cwd=str(_WORKER.parents[1]),
            env=_worker_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._stderr_thread = threading.Thread(
            target=self._drain_stderr, name="ultron-atspi-stderr", daemon=True
        )
        self._stderr_thread.start()
        try:
            self._request({"op": "ping"})
        except Exception:
            self.close()
            raise
        atexit.register(self.close)
        self._atexit_registered = True

    def _drain_stderr(self) -> None:
        stream = self._process.stderr
        if stream is None:
            return
        pending = bytearray()
        try:
            descriptor = stream.fileno()
            while True:
                chunk = os.read(descriptor, 4096)
                if not chunk:
                    break
                pending.extend(chunk)
                while b"\n" in pending:
                    line, _, remainder = pending.partition(b"\n")
                    pending = bytearray(remainder)
                    detail = line.decode("utf-8", errors="replace").strip()
                    if detail:
                        bounded = detail[:1000]
                        self._stderr_tail.append(bounded)
                        logger.warning("AT-SPI worker: %s", bounded)
                if len(pending) > 4096:
                    bounded = pending[:1000].decode("utf-8", errors="replace") + " [truncated]"
                    self._stderr_tail.append(bounded)
                    logger.warning("AT-SPI worker: %s", bounded)
                    pending = pending[-1000:]
            if pending.strip():
                bounded = pending.decode("utf-8", errors="replace").strip()[:1000]
                self._stderr_tail.append(bounded)
                logger.warning("AT-SPI worker: %s", bounded)
        except (OSError, ValueError) as exc:
            logger.debug("AT-SPI worker stderr reader stopped: %s", type(exc).__name__)

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        encoded = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
        if len(encoded) > _MAX_REQUEST_CHARS:
            raise RuntimeError("AT-SPI sidecar request exceeds the size limit")
        with self._lock:
            if self._closed or self._process.poll() is not None:
                raise RuntimeError("AT-SPI system-Python worker is not running")
            if self._process.stdin is None or self._process.stdout is None:
                raise RuntimeError("AT-SPI system-Python worker pipes are unavailable")
            self._process.stdin.write(encoded + "\n")
            self._process.stdin.flush()
            deadline = time.monotonic() + 8.0
            frame = bytearray()
            descriptor = self._process.stdout.fileno()
            while b"\n" not in frame:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._abort_worker()
                    raise RuntimeError("AT-SPI system-Python worker timed out")
                ready, _, _ = select.select([descriptor], [], [], remaining)
                if not ready:
                    self._abort_worker()
                    raise RuntimeError("AT-SPI system-Python worker timed out")
                chunk = os.read(descriptor, min(65536, _MAX_RESPONSE_CHARS + 1 - len(frame)))
                if not chunk:
                    break
                frame.extend(chunk)
                if len(frame) > _MAX_RESPONSE_CHARS:
                    self._abort_worker()
                    raise RuntimeError("AT-SPI system-Python worker returned an oversized response")
            if not frame or not frame.endswith(b"\n"):
                self._abort_worker()
                raise RuntimeError("AT-SPI system-Python worker returned an incomplete response")
            line = frame.split(b"\n", 1)[0].decode("utf-8", errors="replace")
            try:
                response = json.loads(line)
            except json.JSONDecodeError as exc:
                self._abort_worker()
                raise RuntimeError("AT-SPI system-Python worker returned invalid JSON") from exc
            if not isinstance(response, dict) or response.get("ok") is not True:
                from core.ui_action import ui_error
                code = str(response.get("code") or "ADAPTER_FAILED") if isinstance(response, dict) else "ADAPTER_FAILED"
                message = str(response.get("error") or "AT-SPI worker failed") if isinstance(response, dict) else "AT-SPI worker failed"
                raise ui_error(code, message[:500])
            return response

    def capabilities(self) -> set[str]:
        return {"atspi"} if not self._closed and self._process.poll() is None else set()

    def set_snapshot_id(self, snapshot_id: str) -> None:
        self._request({"op": "set_snapshot_id", "snapshot_id": str(snapshot_id or "")[:64]})

    def snapshot(self, app: str = "", root_ref: str | None = None,
                 max_depth: int | None = None) -> Node:
        response = self._request({
            "op": "snapshot", "app": str(app or "")[:240],
            "root_ref": str(root_ref)[:128] if root_ref else None,
            "max_depth": max_depth,
        })
        return _node_from_payload(response.get("node"))

    def perform(self, entry, action: str, value: str = "") -> None:
        node_id = str(getattr(entry, "node_id", "") or "")
        if not node_id:
            from core.ui_action import ui_error
            raise ui_error("STALE_REF", "the accessible object has no retained system reference")
        text_value = str(value or "")
        if str(action or "").strip().lower() in {"type", "set_value"} and len(text_value) > 4000:
            from core.ui_action import ui_error
            raise ui_error("INVALID_ARGUMENT", "AT-SPI text value exceeds the 4000-character limit")
        self._request({
            "op": "perform", "node_id": node_id[:128],
            "action": str(action or "")[:40], "value": text_value,
        })

    def probe(self, entry) -> tuple[bool, bool] | None:
        node_id = str(getattr(entry, "node_id", "") or "")
        if not node_id:
            return None
        response = self._request({"op": "probe", "node_id": node_id[:128]})
        value = response.get("probe")
        if not isinstance(value, list) or len(value) != 2:
            return None
        return value[0] is True, value[1] is True

    def _abort_worker(self) -> None:
        if self._closed:
            return
        if self._process.poll() is not None:
            self._closed = True
            if getattr(self, "_atexit_registered", False):
                atexit.unregister(self.close)
                self._atexit_registered = False
            return
        try:
            self._process.terminate()
        except OSError as exc:
            logger.warning("Could not terminate AT-SPI worker: %s", exc)
        try:
            self._process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                self._process.kill()
            except OSError as exc:
                logger.warning("Could not kill AT-SPI worker: %s", exc)
            try:
                self._process.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired) as exc:
                logger.warning("AT-SPI worker did not exit after kill: %s", exc)
        self._closed = True
        if getattr(self, "_atexit_registered", False):
            atexit.unregister(self.close)
            self._atexit_registered = False

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._process.poll() is None:
                try:
                    self._request({"op": "close"})
                    self._process.wait(timeout=1.0)
                except Exception as exc:
                    logger.warning("Graceful AT-SPI worker shutdown failed: %s", exc)
                    self._abort_worker()
            self._closed = True
            if getattr(self, "_atexit_registered", False):
                atexit.unregister(self.close)
                self._atexit_registered = False
