"""Narrow JSON-line worker for distro-provided pyatspi; no network or disk state."""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _check() -> tuple[bool, str]:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            import pyatspi
            registry = getattr(pyatspi, "Registry", None)
            getter = getattr(registry, "getDesktop", None)
            if not callable(getter):
                return False, "pyatspi.Registry.getDesktop is unavailable"
            desktop = getter(0)
            if desktop is None:
                return False, "AT-SPI desktop is unavailable; check the session bus"
        return True, "system Python pyatspi and AT-SPI session are available"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:240]}"


def _node_payload(node) -> dict:
    return {
        "role": node.role, "name": node.name, "value": node.value,
        "node_id": node.node_id, "enabled": bool(node.enabled),
        "visible": bool(node.visible),
        "bounds": list(node.bounds) if node.bounds is not None else None,
        "actions": list(node.actions), "sensitive": bool(node.sensitive),
        "children": [_node_payload(child) for child in node.children],
    }


def _reply(stream, payload: dict) -> None:
    stream.write(json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n")
    stream.flush()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    protocol_out = sys.stdout
    if "--check" in argv:
        ok, reason = _check()
        _reply(protocol_out, {"ok": ok, "reason": reason})
        return 0 if ok else 2

    from core.ui_action import UiError
    from core.ui_atspi import AtspiAdapter

    with contextlib.redirect_stdout(sys.stderr):
        adapter = AtspiAdapter(availability=(True, "system Python pyatspi"))
    for raw in sys.stdin:
        if len(raw) > 65_536:
            _reply(protocol_out, {"ok": False, "code": "INVALID_ARGS", "error": "request line too large"})
            continue
        try:
            request = json.loads(raw)
            if not isinstance(request, dict):
                raise ValueError("request must be an object")
            op = request.get("op")
            with contextlib.redirect_stdout(sys.stderr):
                if op == "ping":
                    response = {"ok": True}
                elif op == "set_snapshot_id":
                    adapter.set_snapshot_id(str(request.get("snapshot_id") or ""))
                    response = {"ok": True}
                elif op == "snapshot":
                    node = adapter.snapshot(
                        app=str(request.get("app") or ""),
                        root_ref=request.get("root_ref"),
                        max_depth=request.get("max_depth"),
                    )
                    response = {"ok": True, "node": _node_payload(node)}
                elif op == "perform":
                    entry = SimpleNamespace(node_id=str(request.get("node_id") or ""))
                    adapter.perform(entry, str(request.get("action") or ""), str(request.get("value") or ""))
                    response = {"ok": True}
                elif op == "probe":
                    entry = SimpleNamespace(node_id=str(request.get("node_id") or ""))
                    result = adapter.probe(entry)
                    response = {"ok": True, "probe": list(result) if result is not None else None}
                elif op == "close":
                    _reply(protocol_out, {"ok": True})
                    return 0
                else:
                    raise ValueError("unsupported worker operation")
        except UiError as exc:
            response = {"ok": False, "code": exc.code, "error": str(exc)[:500]}
        except Exception as exc:
            response = {"ok": False, "code": "ADAPTER_FAILED",
                        "error": f"{type(exc).__name__}: {str(exc)[:400]}"}
        _reply(protocol_out, response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
