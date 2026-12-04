"""core/ui_atspi.py — a native Linux accessibility-tree adapter.

This is an optional AT-SPI2 bridge. It reads semantic controls exposed by desktop
applications and invokes only actions those controls explicitly publish. It does
not synthesize pointer or keyboard input, and it never falls back to coordinates.

The Python binding is supplied by the Linux distribution rather than pip because
it depends on the system AT-SPI/GObject stack. Availability checks the binding and
the session's desktop bus before the adapter is advertised.
"""
from __future__ import annotations

import importlib
import importlib.util
import platform
from typing import Any

from core.ui_tree import Node

MAX_WALK_NODES = 3000
WINDOW_ROLES = frozenset({"frame", "window", "dialog", "alert"})


def available() -> tuple[bool, str]:
    """Check direct pyatspi first, then a distro system-Python sidecar."""
    if platform.system() != "Linux":
        return False, f"AT-SPI is a Linux desktop API; this is {platform.system()}"
    direct_reason = "pyatspi is not visible in the application environment"
    try:
        present = importlib.util.find_spec("pyatspi") is not None
    except (ImportError, ValueError):
        present = False
    if present:
        try:
            module = importlib.import_module("pyatspi")
            registry = getattr(module, "Registry", None)
            desktop = registry.getDesktop(0) if registry is not None else None
            if desktop is not None:
                return True, "pyatspi"
            direct_reason = "the AT-SPI desktop is unavailable in the application environment"
        except Exception as exc:
            direct_reason = f"AT-SPI session is unavailable in the application environment ({type(exc).__name__}: {exc})"
    try:
        from core.ui_atspi_sidecar import system_python_available
        usable, reason = system_python_available()
        return (True, reason) if usable else (False, f"{direct_reason}; {reason}")
    except Exception as exc:
        return False, f"{direct_reason}; system-Python sidecar probe failed ({type(exc).__name__})"

def _safe_call(obj: Any, name: str, *args, default=None):
    """Call an optional AT-SPI method without making one broken widget abort a tree."""
    try:
        method = getattr(obj, name, None)
        return method(*args) if callable(method) else default
    except Exception:
        return default


def _role(control: Any) -> str:
    return str(_safe_call(control, "getRoleName", default="unknown") or "unknown").strip().lower()


def _name(control: Any) -> str:
    value = _safe_call(control, "getName", default=None)
    if value is None:
        value = getattr(control, "name", "")
    return str(value or "")[:240]


def _state(control: Any, module: Any, name: str, default: bool | None) -> bool | None:
    constant = getattr(module, name, None)
    if constant is None:
        return default
    states = _safe_call(control, "getState", default=None)
    contains = getattr(states, "contains", None)
    if not callable(contains):
        return default
    try:
        return bool(contains(constant))
    except Exception:
        return default


def _query(control: Any, name: str):
    return _safe_call(control, f"query{name}", default=None)


def _action_rows(control: Any) -> list[tuple[int, str]]:
    interface = _query(control, "Action")
    if interface is None:
        return []
    try:
        count = int(getattr(interface, "nActions", 0) or 0)
    except Exception:
        return []
    rows = []
    for index in range(max(0, min(count, 64))):
        label = _safe_call(interface, "getName", index, default="")
        if label:
            rows.append((index, str(label).strip().lower()))
    return rows


def _actions_for(control: Any) -> tuple[str, ...]:
    """Expose only semantic actions that the accessible object actually supports."""
    names = {name for _, name in _action_rows(control)}
    found = []
    if names.intersection({"click", "press", "activate", "show menu"}):
        found.append("invoke")
    if names.intersection({"toggle", "check", "uncheck"}):
        found.append("toggle")
    if names.intersection({"select", "choose"}):
        found.append("select")
    if names.intersection({"expand", "open"}):
        found.append("expand")
    if _query(control, "EditableText") is not None:
        found.append("set_value")
    return tuple(dict.fromkeys(found))


def _visible_windows(desktop: Any, module: Any, wanted: str) -> list[tuple[bool, Any]]:
    candidates = []
    app_count = int(_safe_call(desktop, "getChildCount", default=0) or 0)
    for app_index in range(app_count):
        application = _safe_call(desktop, "getChildAtIndex", app_index)
        if application is None:
            continue
        app_name = _name(application).casefold()
        window_count = int(_safe_call(application, "getChildCount", default=0) or 0)
        for index in range(window_count):
            window = _safe_call(application, "getChildAtIndex", index)
            if window is None or _role(window) not in WINDOW_ROLES:
                continue
            title = _name(window)
            if wanted and wanted not in title.casefold() and wanted not in app_name:
                continue
            active = _state(window, module, "STATE_ACTIVE", False) is True
            showing = _state(window, module, "STATE_SHOWING", None)
            visible = _state(window, module, "STATE_VISIBLE", None)
            # Missing state metadata is not evidence that a window is visible.
            if showing is True and visible is True:
                candidates.append((active, window))
    return candidates


class AtspiAdapter:
    """AT-SPI2 as an `core.ui_action.Adapter`, retaining native objects per snapshot."""

    name = "linux-atspi"

    def __init__(self, max_depth: int = 6, retain: bool = True,
                 availability: tuple[bool, str] | None = None) -> None:
        self.max_depth = max(1, int(max_depth))
        self.retain = retain
        self._availability = availability
        self._controls: dict[str, Any] = {}
        self._snapshot_refs: dict[str, str] = {}
        self._snapshot_id = ""
        self._sidecar = None

    def _ensure_sidecar(self) -> None:
        if self._sidecar is not None:
            return
        if self._availability is None:
            self._availability = available()
        if not self._availability[0]:
            return
        reason = str(self._availability[1] or "")
        if "system-Python AT-SPI sidecar" not in reason:
            return
        try:
            from core.ui_atspi_sidecar import SystemPythonAtspiAdapter
            self._sidecar = SystemPythonAtspiAdapter()
        except Exception as exc:
            self._availability = (
                False,
                f"system-Python sidecar failed ({type(exc).__name__}: {str(exc)[:180]})",
            )

    def capabilities(self) -> set[str]:
        self._ensure_sidecar()
        if self._sidecar is not None:
            return self._sidecar.capabilities()
        return {"atspi"} if self._availability and self._availability[0] else set()

    def close(self) -> None:
        """Release the optional system-Python worker when this adapter is discarded."""
        if self._sidecar is not None:
            self._sidecar.close()
            self._sidecar = None
        self._controls.clear()
        self._snapshot_refs.clear()

    def set_snapshot_id(self, snapshot_id: str) -> None:
        self._snapshot_id = str(snapshot_id or "")
        self._ensure_sidecar()
        if self._sidecar is not None:
            self._sidecar.set_snapshot_id(self._snapshot_id)

    def _module(self):
        try:
            import pyatspi
        except ImportError as exc:
            raise RuntimeError("the pyatspi binding is no longer importable") from exc
        return pyatspi

    def _desktop(self, module):
        registry = getattr(module, "Registry", None)
        getter = getattr(registry, "getDesktop", None)
        if not callable(getter):
            raise RuntimeError("pyatspi.Registry.getDesktop is unavailable")
        desktop = getter(0)
        if desktop is None:
            raise RuntimeError("AT-SPI returned no desktop; check the session bus")
        return desktop

    def _window(self, module, app: str = ""):
        desktop = self._desktop(module)
        wanted = str(app or "").strip().casefold()
        candidates = _visible_windows(desktop, module, wanted)
        if not candidates:
            if wanted:
                raise RuntimeError(f"no accessible window matches '{app}'")
            raise RuntimeError("no visible accessible application window was found")
        active = [window for is_active, window in candidates if is_active]
        if len(active) == 1:
            return active[0]
        from core.ui_action import ui_error
        if len(active) > 1:
            raise ui_error("AMBIGUOUS_TARGET", "multiple accessible windows report themselves active")
        if len(candidates) == 1:
            return candidates[0][1]
        raise ui_error(
            "AMBIGUOUS_TARGET",
            f"{len(candidates)} visible windows have no active marker; specify an application",
        )

    def snapshot(self, app: str = "", root_ref: str | None = None,
                 max_depth: int | None = None) -> Node:
        from core.ui_action import ui_error

        self._ensure_sidecar()
        if self._sidecar is not None:
            return self._sidecar.snapshot(app, root_ref, max_depth)
        try:
            module = self._module()
            if root_ref:
                native_id = self._snapshot_refs.get(str(root_ref))
                control = self._controls.get(native_id or "")
                if control is None:
                    raise ui_error("STALE_REF", "the region is no longer retained; take a new snapshot")
            else:
                control = self._window(module, app)
            self._controls = {}
            self._snapshot_refs = {}
            counter = [0]
            root = self._build(control, module,
                               self.max_depth if max_depth is None else max(1, int(max_depth)),
                               counter)
            if root is None:
                raise ui_error("NO_TREE", "the accessible window exposes no readable controls")
            # Public refs are assigned by Snapshot.capture's depth-first order.
            # Index the finished tree, not the raw AT-SPI walk: failed child
            # lookups are omitted from the public tree and must not shift refs.
            stack = [root]
            index = 0
            while stack:
                node = stack.pop()
                self._snapshot_refs[f"@{self._snapshot_id}:e{index}"] = str(node.node_id or "")
                index += 1
                stack.extend(reversed(node.children))
            return root
        except Exception as exc:
            if getattr(exc, "code", None):
                raise
            raise ui_error("NO_TREE", f"AT-SPI could not read the interface: {type(exc).__name__}: {exc}") from exc

    def _build(self, control: Any, module: Any, depth: int,
               counter: list[int]) -> Node | None:
        if counter[0] >= MAX_WALK_NODES:
            return None
        counter[0] += 1
        role = _role(control)
        name = _name(control)
        enabled_state = _state(control, module, "STATE_ENABLED", None)
        showing = _state(control, module, "STATE_SHOWING", None)
        visible_state = _state(control, module, "STATE_VISIBLE", None)
        enabled = enabled_state is True
        visible = showing is True and visible_state is True
        # AT-SPI exposes password fields through their role, not STATE_PROTECTED.
        # Failed per-control state queries also fail closed without hiding normal controls.
        state_unknown = enabled_state is None or showing is None or visible_state is None
        sensitive = "password" in role or role == "unknown" or state_unknown

        value = ""
        if not sensitive and role in {"entry", "text", "text field"}:
            text = _query(control, "Text")
            if text is not None:
                raw = _safe_call(text, "getText", 0, -1, default="")
                value = str(raw or "")[:160]

        bounds = None
        component = _query(control, "Component")
        if component is not None:
            rect = _safe_call(component, "getExtents",
                              getattr(module, "DESKTOP_COORDS", 0), default=None)
            if rect is not None:
                try:
                    bounds = (int(rect.x), int(rect.y),
                              int(rect.x + rect.width), int(rect.y + rect.height))
                except (AttributeError, TypeError, ValueError):
                    bounds = None

        children = self._build_children(control, module, depth, counter)

        node_id = str(id(control))
        actions = () if sensitive or not enabled or not visible else _actions_for(control)
        node = Node(
            role=role, name=name, value=value, node_id=node_id,
            enabled=enabled, visible=visible, bounds=bounds,
            actions=actions, children=tuple(children), sensitive=sensitive,
        )
        if self.retain:
            self._controls[node_id] = control
        return node

    def _build_children(self, control: Any, module: Any, depth: int,
                        counter: list[int]) -> tuple[Node, ...]:
        if depth <= 0:
            return ()
        count = int(_safe_call(control, "getChildCount", default=0) or 0)
        children = []
        for index in range(max(0, count)):
            if counter[0] >= MAX_WALK_NODES:
                break
            child = _safe_call(control, "getChildAtIndex", index)
            if child is None:
                # Failed child lookups also consume the traversal budget.
                counter[0] += 1
                continue
            node = self._build(child, module, depth - 1, counter)
            if node is not None:
                children.append(node)
        return tuple(children)

    def perform(self, entry, action: str, value: str = "") -> None:
        from core.ui_action import ui_error

        self._ensure_sidecar()
        if self._sidecar is not None:
            return self._sidecar.perform(entry, action, value)
        control = self._controls.get(str(getattr(entry, "node_id", "") or ""))
        if control is None:
            raise ui_error("STALE_REF", "the accessible object is no longer retained; take a new snapshot")
        verb = str(action or "").strip().lower()
        try:
            _perform_control_action(control, verb, value, self._module())
        except Exception as exc:
            if getattr(exc, "code", None):
                raise
            raise ui_error("ADAPTER_FAILED", f"{type(exc).__name__}: {exc}") from exc

    def probe(self, entry) -> tuple[bool, bool] | None:
        self._ensure_sidecar()
        if self._sidecar is not None:
            return self._sidecar.probe(entry)
        control = self._controls.get(str(getattr(entry, "node_id", "") or ""))
        if control is None:
            return None
        try:
            module = self._module()
            showing = _state(control, module, "STATE_SHOWING", None)
            visible_state = _state(control, module, "STATE_VISIBLE", None)
            enabled = _state(control, module, "STATE_ENABLED", None)
            return showing is True and visible_state is True, enabled is True
        except Exception:
            return None

_ACTION_TARGETS = {
    "click": {"click", "press", "activate", "show menu"},
    "invoke": {"click", "press", "activate", "show menu"},
    "press": {"click", "press", "activate", "show menu"},
    "select": {"select", "choose"},
    "expand": {"expand", "open"},
}


def _set_text_value(control: Any, value: str) -> None:
    from core.ui_action import ui_error

    if len(str(value or "")) > 4000:
        raise ui_error("INVALID_ARGUMENT", "AT-SPI text value exceeds the 4000-character limit")
    editable = _query(control, "EditableText")
    if editable is None:
        raise ui_error("UNSUPPORTED_ACTION", "this control does not expose editable text")
    accepted = _safe_call(editable, "setTextContents", str(value), default=False)
    if accepted is False:
        raise ui_error("ADAPTER_FAILED", "AT-SPI rejected the text value")


def _toggle_targets(control: Any, rows, module: Any) -> set[str]:
    from core.ui_action import ui_error

    labels = {label for _, label in rows}
    if "toggle" in labels:
        return {"toggle"}
    checked = _state(control, module, "STATE_CHECKED", None)
    if checked is None:
        raise ui_error("UNSUPPORTED_ACTION", "the current checked state is unavailable; refusing to guess")
    return {"uncheck"} if checked else {"check"}


def _invoke_control_action(control: Any, verb: str, wanted: set[str], rows) -> None:
    from core.ui_action import ui_error

    if not wanted:
        raise ui_error("UNSUPPORTED_ACTION", f"'{verb}' is not supported by the AT-SPI adapter")
    interface = _query(control, "Action")
    for index, label in rows:
        if label not in wanted:
            continue
        accepted = _safe_call(interface, "doAction", index, default=False)
        if accepted is False:
            raise ui_error("ADAPTER_FAILED", f"AT-SPI action '{label}' was rejected")
        return
    raise ui_error("UNSUPPORTED_ACTION", f"the control exposes no AT-SPI action for '{verb}'")


def _perform_control_action(control: Any, verb: str, value: str, module: Any) -> None:
    if verb in {"type", "set_value"}:
        _set_text_value(control, value)
        return
    rows = _action_rows(control)
    wanted = _toggle_targets(control, rows, module) if verb == "toggle" else _ACTION_TARGETS.get(verb)
    _invoke_control_action(control, verb, wanted, rows)
