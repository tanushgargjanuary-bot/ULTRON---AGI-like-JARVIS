"""Explicit execution boundaries for the native command center.

Approval is not an OS sandbox: approved shell commands retain the user's permissions.
Cancellation is cooperative and cannot interrupt an already running tool/API call.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, TypedDict

from custom_jarvis.tools import ToolResult


class Registry(Protocol):
    """Small engine contract; policy does not depend on a concrete registry."""

    def list_tools(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]: ...

    def execute(self, name: str, **kwargs: Any) -> ToolResult:
        """Apply policy and approval gates before invoking a registered tool."""
        ...


ApprovalCallback = Callable[[str, dict[str, Any]], bool]


class ControlledRegistry:
    """A tool registry that asks before it acts: it wraps another registry so that tools outside the
    read-only set (`READ_ONLY`) pass an approval check before they run.
    """

    READ_ONLY = frozenset(
        {
            "read_file",
            "list_dir",
            "find_files",
            "get_active_window",
            "take_screenshot",
            "background_status",
            "web_search",
            "fetch_web_page",
        }
    )

    def __init__(
        self, registry: Registry, approve: ApprovalCallback | None = None
    ) -> None:
        self.registry = registry
        self.approve = approve
        self.cancelled = threading.Event()
        self.preview = False
        self.on_approval: Callable[[str, dict[str, Any]], bool | None] | None = None

    def list_tools(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return self.registry.list_tools(*args, **kwargs)

    @staticmethod
    def blocked(message: str, code: str) -> ToolResult:
        """A failed `ToolResult` that says why a call was blocked, marked `requires_user_action`, with
        an error code.
        """
        return ToolResult(
            False,
            error=message,
            metadata={"requires_user_action": True, "error_code": code},
        )

    def execute(self, name: str, **kwargs: Any) -> ToolResult:
        """Apply policy and approval gates before invoking a registered tool."""
        if self.cancelled.is_set():
            return self.blocked(
                "Cancelled by user. No further tools were executed.", "CANCELLED"
            )
        if self.preview:
            return self.blocked(
                "Preview only: no tools were executed. Disable Preview to run this plan.",
                "PREVIEW",
            )
        if name not in self.READ_ONLY:
            # Unknown tools and aliases are deliberately not implicitly trusted.
            if self.approve is None or not self.approve(name, kwargs):
                return self.blocked("Action not approved. Execution stopped.", "DENIED")
            if self.on_approval is not None:
                try:
                    recorded = self.on_approval(name, kwargs)
                except Exception:
                    recorded = False
                if recorded is False:
                    return self.blocked(
                        "Approval could not be recorded safely; execution stopped.",
                        "APPROVAL_RECORD_FAILED",
                    )
        if self.cancelled.is_set():
            return self.blocked("Cancelled before tool execution.", "CANCELLED")
        return self.registry.execute(name, **kwargs)


class HistoryRecord(TypedDict):
    """One line of the run history: when it ended (UTC), the goal, whether it succeeded and how long it
    took.
    """

    time: str
    goal: str
    success: bool
    duration: float


class History:
    """Bounded local task metadata, with atomic replacement and per-instance locking.

    Multiple writers cannot share a temporary filename. Separate History instances
    do not provide transaction isolation: concurrent appends can still lose updates.
    Tool arguments, outputs, and API keys are never persisted here.
    """

    def __init__(self, path: str | Path, limit: int = 100) -> None:
        if limit < 1:
            raise ValueError("History limit must be positive")
        self.path = Path(path)
        self.limit = limit
        self.lock = threading.Lock()

    def read(self) -> list[dict[str, Any]]:
        with self.lock:
            return self._read()

    def _read(self) -> list[dict[str, Any]]:
        """Caller holds the lock; tolerate malformed or partially edited files."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [row for row in data[-self.limit :] if isinstance(row, dict)]

    def append(self, goal: str, success: bool, duration: float) -> None:
        """Add a run to the history (the goal cut to 500 characters), keep only the last `limit`
        entries, and save atomically: a temporary file in the same folder, closed before it replaces
        the real one because Windows will not replace an open file.
        """
        with self.lock:
            rows = self._read()
            record: HistoryRecord = {
                "time": datetime.now(timezone.utc).isoformat(),
                "goal": goal[:500],
                "success": bool(success),
                "duration": round(duration, 2),
            }
            rows.append(record)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            try:
                # Same directory ensures replace stays on the same filesystem.
                # Close before replacing: Windows will not replace an open file.
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=self.path.parent,
                    prefix=f".{self.path.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as stream:
                    temporary_path = Path(stream.name)
                    json.dump(rows[-self.limit :], stream, indent=2)
                os.replace(temporary_path, self.path)
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)

    def clear(self) -> None:
        with self.lock:
            self.path.unlink(missing_ok=True)
