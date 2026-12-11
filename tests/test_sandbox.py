"""Tests for core/sandbox.py — Windows Job Objects and POSIX rlimit containment."""
from __future__ import annotations

import sys
import unittest

from core.sandbox import JobSandbox, run_sandboxed


class SandboxTests(unittest.TestCase):
    def test_run_sandboxed_executes_and_captures_output(self):
        res = run_sandboxed([sys.executable, "-c", "print('sandbox_ok')"], timeout_s=10.0)
        self.assertEqual(res.returncode, 0)
        self.assertFalse(res.timed_out)
        self.assertIn("sandbox_ok", res.stdout)

    def test_run_sandboxed_terminates_on_timeout(self):
        res = run_sandboxed([sys.executable, "-c", "import time; time.sleep(5)"], timeout_s=0.2)
        self.assertTrue(res.timed_out)
        self.assertNotEqual(res.returncode, 0)

    def test_job_sandbox_context_manager(self):
        with JobSandbox(memory_mb=256, max_processes=4) as job:
            self.assertIsNotNone(job)


if __name__ == "__main__":
    unittest.main()
