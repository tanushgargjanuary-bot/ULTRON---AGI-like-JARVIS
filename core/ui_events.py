"""Window and foreground-state wait helpers (zero subprocesses on Windows).

Replaces blind ``time.sleep()`` calls in desktop automation with bounded
``wait_for_window`` polling over ``user32.dll`` ``EnumWindows`` /
``GetForegroundWindow``.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import platform
import time

_OS = platform.system()


def get_active_window_title() -> str:
    """Return the current foreground window title, or '' when unavailable."""
    if _OS != "Windows":
        return ""
    try:
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = u32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        u32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value
    except Exception:
        return ""


def find_window_titles(substring: str = "") -> list[str]:
    """Return visible top-level window titles matching *substring* (case-insensitive)."""
    if _OS != "Windows":
        return []
    needle = (substring or "").strip().lower()
    titles: list[str] = []
    try:
        u32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            if not u32.IsWindowVisible(hwnd):
                return True
            length = u32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                u32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if title and (not needle or needle in title.lower()):
                    titles.append(title)
            return True

        u32.EnumWindows(WNDENUMPROC(_cb), 0)
    except Exception:
        return []
    return titles


def wait_for_window(
    title_substring: str,
    *,
    timeout_s: float = 10.0,
    poll_s: float = 0.1,
) -> str | None:
    """Wait up to *timeout_s* for a visible window matching *title_substring*."""
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        matches = find_window_titles(title_substring)
        if matches:
            return matches[0]
        if time.monotonic() >= deadline:
            return None
        time.sleep(min(poll_s, max(0.01, deadline - time.monotonic())))
