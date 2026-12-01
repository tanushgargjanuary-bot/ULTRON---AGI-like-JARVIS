"""
core/undo.py — one shared undo stack for every action that changes state.

WHY THIS EXISTS
    A voice assistant misunderstands. When it does, "sorry" is not a remedy —
    the file is already in another folder and the brightness is already at 10%.
    Before this module the only recovery was to fix it by hand.

    The alternative — asking "are you sure?" before everything — is worse. Every
    confirmation is a round trip to the model and back, and an assistant that
    checks with you before turning the volume down is one you stop talking to.

    So: act immediately, remember how to reverse it, and let the user say
    "undo". Confirmation is then reserved for the handful of actions that
    genuinely cannot be reversed (see core/confirm.py).

HOW AN ACTION OPTS IN
    Actions do not have to know anything about this file's internals. They
    capture the "before" state and hand back a zero-argument callable:

        from core.undo import push_undo
        old = volume_get()
        volume_set(new)
        push_undo(f"volume → {new}%", lambda: volume_set(old))

    Only the action itself can know that the reverse of "move A to B" is "move
    B to A", which is why this cannot be fully centralised. What IS central is
    the stack, the ordering, the thread safety and the tool the model calls.

COST
    Pushing is a list append behind a lock: microseconds. Nothing in here runs
    until the user actually asks to undo something. This module cannot make the
    assistant slower.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import stat
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# How many reversible operations we keep. Ten is roughly "this conversation":
# far enough back to catch a mistake you noticed a few commands later, short
# enough that a closure holding a file's old contents cannot pile up in RAM.
MAX_DEPTH = 10
MAX_FILE_UNDO_BYTES = 1024 * 1024


@dataclass
class _Entry:
    """One undoable action: a sentence to speak back to the user, the function that undoes it
    (returning a short result), and when it was recorded.
    """

    label:   str                    # human sentence, spoken back to the user
    undo:    Callable[[], str]      # returns a short result string
    at:      float = field(default_factory=time.monotonic)


_stack: list[_Entry] = []
_lock = threading.Lock()


def push_undo(label: str, undo_fn: Callable[[], str]) -> bool:
    """Record that `label` just happened and `undo_fn()` reverses it.

    Called from action handlers, which run in executor threads — hence the
    lock. Never raises: a broken undo registration must not take down the
    action that actually succeeded. Returns whether the entry was recorded so
    callers that require a reversible write can roll it back if registration
    itself fails. Existing callers may continue to ignore the result."""
    if not callable(undo_fn):
        return False
    try:
        with _lock:
            _stack.append(_Entry(label=str(label)[:120], undo=undo_fn))
            # Drop the oldest rather than refusing the newest: the recent past
            # is what people ask to undo.
            while len(_stack) > MAX_DEPTH:
                _stack.pop(0)
        return True
    except Exception as e:                                  # pragma: no cover
        print(f"[Undo] push failed: {e}")
        return False


def can_undo() -> bool:
    with _lock:
        return bool(_stack)


def peek() -> str:
    """Label of the operation that `undo_last()` would reverse, or ''."""
    with _lock:
        return _stack[-1].label if _stack else ""


def history() -> list[str]:
    """Most recent first — used by the UI panel and the `undo` tool's list mode."""
    with _lock:
        return [e.label for e in reversed(_stack)]


def undo_last() -> str:
    """Reverse the most recent reversible operation.

    The entry is popped *before* running so a failing undo cannot be retried
    forever against a world that has already moved on (the file the user is
    trying to restore may have been deleted by something else since)."""
    with _lock:
        entry = _stack.pop() if _stack else None

    if entry is None:
        return ("There is nothing to undo. I only track things I changed myself — "
                "files I moved or wrote, and settings I adjusted.")

    try:
        detail = entry.undo() or ""
    except Exception as e:
        return f"Could not undo '{entry.label}': {e}"

    return f"Undone: {entry.label}." + (f" {detail}" if detail else "")


def clear() -> None:
    """Forget the stack. Called when the app shuts down so closures holding old
    file contents do not outlive the session."""
    with _lock:
        _stack.clear()



def _assert_no_symlink_components(path: Path) -> None:
    """Reject symlinks in every existing component without resolving through them."""
    target = Path(os.path.abspath(os.fspath(path)))
    current = Path(target.anchor)
    for part in target.parts[1:]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise OSError(f"refusing symlink path component: {current}")


def _identity(path: Path) -> tuple[int, int, int]:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise OSError(f"refusing non-regular or symlink target: {path}")
    return info.st_dev, info.st_ino, info.st_mode


def _parent_identity(path: Path) -> tuple[int, int]:
    parent = path.parent
    _assert_no_symlink_components(parent)
    info = parent.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise OSError(f"parent is not a directory: {parent}")
    return info.st_dev, info.st_ino

def file_fingerprint(path: Path) -> tuple[int, str]:
    """Return `(size, sha256_hex)` for an existing file without loading it all at once."""
    target = Path(path)
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return info.st_size, digest.hexdigest()


def snapshot_file(
    path: Path,
    max_bytes: int = MAX_FILE_UNDO_BYTES,
) -> tuple[bool, bytes | None]:
    """Capture a bounded pre-write snapshot for undo.

    Returns `(undoable, before_bytes)`. `before_bytes` is `None` when `path` does
    not exist yet; `(False, None)` means the target is not a regular file or is
    larger than `max_bytes` so an undo snapshot should not be held in RAM.
    """
    target = Path(path)
    try:
        _assert_no_symlink_components(target)
        try:
            info = target.lstat()
        except FileNotFoundError:
            return True, None
        if not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
            return False, None
        with target.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                return False, None
            return True, stream.read()
    except OSError:
        return False, None



def push_file_write_undo(
    label: str,
    path: Path,
    before: bytes | None,
    *,
    after: tuple[int, str] | None = None,
    verify_unchanged: bool = True,
    push_fn: Callable[[str, Callable[[], str]], bool] = push_undo,
) -> bool:
    """Register a conflict-safe, symlink-rejecting undo entry for a file write."""
    target = Path(os.path.abspath(os.fspath(path)))
    try:
        _assert_no_symlink_components(target)
        parent_before = _parent_identity(target)
        target_identity = _identity(target)
        expected_after = after if after is not None else (
            file_fingerprint(target) if verify_unchanged else None
        )
    except OSError as error:
        print(f"[Undo] refusing unsafe file undo registration for {target}: {error}")
        return False

    def _undo_file_write() -> str:
        try:
            _assert_no_symlink_components(target)
            if _parent_identity(target) != parent_before:
                return f"Parent directory for '{target.name}' changed; left untouched."
            if _identity(target) != target_identity:
                return f"'{target.name}' was replaced; left untouched."
            if verify_unchanged and expected_after is not None:
                if file_fingerprint(target) != expected_after:
                    return f"'{target.name}' changed after it was written; left untouched."

            if before is None:
                target.unlink()
                return f"Removed '{target.name}'."

            temp = target.parent / f".{target.name}.undo-{secrets.token_hex(8)}"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            fd = os.open(temp, flags, 0o600)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(before)
                    stream.flush()
                    os.fsync(stream.fileno())
                _assert_no_symlink_components(target)
                if _parent_identity(target) != parent_before or _identity(target) != target_identity:
                    temp.unlink(missing_ok=True)
                    return f"'{target.name}' changed during restore; left untouched."
                os.replace(temp, target)
            except Exception:
                temp.unlink(missing_ok=True)
                raise
            return f"Restored the previous contents of '{target.name}'."
        except FileNotFoundError:
            return f"'{target.name}' is no longer there; left untouched."
        except OSError as error:
            return f"Could not safely undo '{target.name}': {error}"

    return push_fn(label, _undo_file_write)


def undo_command(action: str = "undo") -> str:
    """Unified `undo` tool command: reverse the last change, or list what can be undone."""
    cmd = str(action or "").strip().lower()
    if cmd == "list":
        items = history()
        return (
            "Things I can undo, most recent first:\n"
            + "\n".join(f"{i + 1}. {t}" for i, t in enumerate(items))
        ) if items else "I have not changed anything I can undo yet."
    if cmd in ("", "undo", "last"):
        return undo_last()
    return f"Unknown undo action '{cmd}'. Use 'undo' or 'list'."
