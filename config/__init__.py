# config/__init__.py

"""Read access to `config/api_keys.json` and to the operating system Ultron should act as.

`get_config` returns the saved settings (an empty dict when the file is missing or unreadable).
`get_os` returns "windows", "mac" or "linux": the saved `os_system` setting, else the system that is
running. The `is_*` helpers compare against it. Settings are written through
`memory/config_manager.py`, never here.
"""

import json, os, platform
from pathlib import Path

_CONFIG_PATH = Path(__file__).parent / "api_keys.json"

def _platform_os() -> str:
    """Auto-detect OS when config file is absent."""
    return {"Windows": "windows", "Darwin": "mac", "Linux": "linux"}.get(
        platform.system(), "linux"
    )

def get_config() -> dict:
    """Return the saved settings from `api_keys.json`, or an empty dict when the file is missing or
    cannot be read.
    """
    try:
        with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def get_os() -> str:
    """Returns: 'windows' | 'mac' | 'linux'"""
    return get_config().get("os_system", _platform_os()).lower()

def is_windows() -> bool: return get_os() == "windows"
def is_mac()     -> bool: return get_os() == "mac"
def is_linux()   -> bool: return get_os() == "linux"
