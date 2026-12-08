"""Regression: importing the application must not initialize PortAudio."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
BLOCK_AUDIO_IMPORT = """
import builtins
import sys

_original_import = builtins.__import__
def _without_sounddevice(name, globals=None, locals=None, fromlist=(), level=0):
    if name == "sounddevice" or name.startswith("sounddevice."):
        raise RuntimeError("sounddevice import attempted during main import")
    return _original_import(name, globals, locals, fromlist, level)

builtins.__import__ = _without_sounddevice
import main
assert "sounddevice" not in sys.modules
"""


class MainImportWithoutAudioTests(unittest.TestCase):
    def test_main_import_does_not_load_sounddevice(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        result = subprocess.run(
            [sys.executable, "-c", BLOCK_AUDIO_IMPORT],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
