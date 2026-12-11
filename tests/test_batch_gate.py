"""Tests for core/custom_gate.py dispatch_batch — preventing same-turn confirmation bypasses."""
from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core import custom_gate


class BatchGateTests(unittest.TestCase):
    def test_batch_with_guarded_call_blocks_routine_but_allows_observe(self):
        calls = [
            SimpleNamespace(id="1", name="shutdown_jarvis", args={}),
            SimpleNamespace(id="2", name="computer_control", args={"action": "click"}),
            SimpleNamespace(id="3", name="system_status", args={}),
        ]
        executed = []

        async def _handler(fc):
            executed.append(fc.name)
            return SimpleNamespace(id=fc.id, name=fc.name, response={"result": "ran"})

        def _resp(id, name, response):
            return SimpleNamespace(id=id, name=name, response=response)

        with patch("core.confirm.pending_title", return_value=None), \
             patch("core.confirm.request", return_value="awaiting confirmation"):
            out = asyncio.run(custom_gate.dispatch_batch(calls, _handler, None, _resp))

        self.assertEqual(len(out), 3)
        self.assertIn("confirmation", out[0].response["result"].lower())
        self.assertIn("Another call in this turn requires user confirmation", out[1].response["result"])
        self.assertEqual(out[2].response["result"], "ran")
        self.assertEqual(executed, ["system_status"])


if __name__ == "__main__":
    unittest.main()
