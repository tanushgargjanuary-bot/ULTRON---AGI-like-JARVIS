"""Bounded local incident signatures and cooldowns, not an authorization policy."""

from __future__ import annotations

import re
import threading
import time
from collections import deque

from custom_jarvis.repair_judgment import fingerprint


def normalize_error_signature(error: str) -> str:
    """Reduce an error message to a shape that repeats: the first 1000 characters, lower-cased, with
    memory addresses, line and column numbers and quoted file paths replaced by placeholders and
    white space collapsed. Two failures of the same kind then give the same signature.
    """
    text = error[:1000].lower()
    text = re.sub(r"0x[0-9a-f]+", "<addr>", text)
    text = re.sub(r"\b(line|column)\s+\d+", r"\1 <n>", text)
    text = re.sub(r"""["'](?:[a-z]:[\\/]|/|\.\.?[\\/])[^"']*["']""", "<path>", text)
    return " ".join(text.split())


def compute_incident_fingerprint(tool, error_code, error, context_key):
    """A fingerprint for a failure made from the tool, the error code, the normalised error and the
    context. The same kind of failure in the same context always gets the same one.
    """
    return fingerprint(
        {
            "tool": tool,
            "code": error_code,
            "sig": normalize_error_signature(error),
            "ctx": context_key,
        }
    )


class RepairCircuitBreaker:
    """Stops automatic repair from going round in circles. For each tool and context it keeps the
    recent repair outcomes and rollbacks, and it opens, blocking further automatic repair for a
    cooldown, after too many failures in a row or too many rollbacks inside a time window. The
    limits are the constructor's arguments.
    """

    def __init__(
        self,
        max_consecutive_failures=3,
        max_rollbacks_in_window=2,
        window_seconds=900.0,
        cooldown_seconds=300.0,
    ):
        if (
            min(
                max_consecutive_failures,
                max_rollbacks_in_window,
                window_seconds,
                cooldown_seconds,
            )
            <= 0
        ):
            raise ValueError("Circuit limits must be positive")
        self.max_failures = max_consecutive_failures
        self.max_rollbacks = max_rollbacks_in_window
        self.window = window_seconds
        self.cooldown = cooldown_seconds
        self.states = {}
        self.lock = threading.RLock()

    def _state(self, tool, context):
        """The record for a tool and context: recent repair outcomes and rollbacks, the last versions,
        and the time until which it is tripped. Created on first use; at most 512 are kept, the
        oldest dropped first.
        """
        key = (tool, context)
        if key not in self.states:
            if len(self.states) >= 512:
                self.states.pop(next(iter(self.states)))
            self.states[key] = {
                "attempt_outcomes": deque(maxlen=128),
                "rollback_events": deque(maxlen=128),
                "version_history": deque(maxlen=3),
                "tripped_until": 0.0,
                "reason": "CLOSED",
            }
        return self.states[key]

    def check(self, tool, context_key, now=None):
        """Is automatic repair allowed for this tool and context now? Returns (allowed, reason,
        details).

        A tripped breaker closes again, with its history cleared, once its cooldown has passed.
        Entries older than the window are forgotten. While it is tripped the answer is False with
        the reason and how many seconds to wait.
        """
        now = time.monotonic() if now is None else now
        with self.lock:
            s = self._state(tool, context_key)
            if s["tripped_until"] and now >= s["tripped_until"]:
                s["attempt_outcomes"].clear()
                s["rollback_events"].clear()
                s["version_history"].clear()
                s["tripped_until"] = 0
                s["reason"] = "CLOSED"
            for key in ("attempt_outcomes", "rollback_events"):
                q = s[key]
                while (
                    q
                    and (q[0][0] if key == "attempt_outcomes" else q[0])
                    < now - self.window
                ):
                    q.popleft()
            if now < s["tripped_until"]:
                return (
                    False,
                    s["reason"],
                    {"retry_after_seconds": s["tripped_until"] - now},
                )
            failures = 0
            for _, passed in reversed(s["attempt_outcomes"]):
                if passed:
                    break
                failures += 1
            history = list(s["version_history"])
            reason = (
                "CIRCUIT_OPEN_VERSION_OSCILLATION"
                if len(history) == 3
                and history[0] == history[2]
                and history[0] != history[1]
                else "CIRCUIT_OPEN_ROLLBACK_STORM"
                if len(s["rollback_events"]) >= self.max_rollbacks
                else "CIRCUIT_OPEN_REPEATED_REPAIR_FAILURES"
                if failures >= self.max_failures
                else "CLOSED"
            )
            if reason != "CLOSED":
                s["tripped_until"] = now + self.cooldown
                s["reason"] = reason
            return (
                reason == "CLOSED",
                reason,
                {
                    "consecutive_failures": failures,
                    "rollbacks": len(s["rollback_events"]),
                    "tripped_until": s["tripped_until"],
                },
            )

    def record_repair_attempt(self, tool, context_key, passed, now=None):
        """Record whether a repair attempt passed, with the time."""
        with self.lock:
            self._state(tool, context_key)["attempt_outcomes"].append(
                (time.monotonic() if now is None else now, bool(passed))
            )

    def record_rollback(self, tool, context_key, from_version, to_version, now=None):
        """Record a rollback with its time and the versions it went from and to."""
        with self.lock:
            s = self._state(tool, context_key)
            s["rollback_events"].append(time.monotonic() if now is None else now)
            if not s["version_history"] or s["version_history"][-1] != from_version:
                s["version_history"].append(from_version)
            if to_version:
                s["version_history"].append(to_version)

    def reset(self, tool=None, context_key=None):
        """Forget the breaker's state for one tool and context, for one tool, or for all of them when
        no arguments are given.
        """
        with self.lock:
            for key in list(self.states):
                if (tool is None or key[0] == tool) and (
                    context_key is None or key[1] == context_key
                ):
                    del self.states[key]
