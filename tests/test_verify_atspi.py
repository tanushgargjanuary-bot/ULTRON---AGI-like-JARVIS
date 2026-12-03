"""Privacy and availability tests for the read-only AT-SPI diagnostic."""

import io
import unittest
from unittest.mock import patch

from core.ui_tree import Node
from scripts import verify_atspi


class VerifyAtspiTests(unittest.TestCase):
    def test_missing_session_reports_unavailable_without_constructing_adapter(self):
        with patch.object(verify_atspi, "available", return_value=(False, "no session bus")):
            with patch.object(verify_atspi, "AtspiAdapter") as adapter:
                output = io.StringIO()
                with patch("sys.stdout", output):
                    code = verify_atspi.main([])
        self.assertEqual(code, 2)
        self.assertIn("NOT AVAILABLE", output.getvalue())
        adapter.assert_not_called()

    def test_snapshot_reports_aggregates_without_exposing_names_or_values(self):
        tree = Node(
            role="window", name="Private Window Title",
            children=(
                Node(role="button", name="Save", actions=("invoke",)),
                Node(role="password_field", name="Password", value="top-secret",
                     sensitive=True, actions=()),
            ),
        )
        with patch.object(verify_atspi, "available", return_value=(True, "pyatspi")):
            with patch.object(verify_atspi.AtspiAdapter, "snapshot", return_value=tree):
                output = io.StringIO()
                with patch("sys.stdout", output):
                    code = verify_atspi.main(["--app", "notes"])
        self.assertEqual(code, 0)
        rendered = output.getvalue()
        self.assertIn("Accessible nodes: 3", rendered)
        self.assertIn("Actionable controls: 1", rendered)
        self.assertIn("Protected controls redacted: 1", rendered)
        self.assertNotIn("Private Window Title", rendered)
        self.assertNotIn("Password", rendered)
        self.assertNotIn("top-secret", rendered)
        self.assertIn("No actions performed", rendered)

    def test_tree_failure_is_not_reported_as_success(self):
        with patch.object(verify_atspi, "available", return_value=(True, "pyatspi")):
            with patch.object(verify_atspi.AtspiAdapter, "snapshot",
                                   side_effect=RuntimeError("Private Window Title must not leak")):
                output = io.StringIO()
                with patch("sys.stdout", output):
                    code = verify_atspi.main([])
        self.assertEqual(code, 3)
        self.assertIn("TREE CHECK FAILED", output.getvalue())
        self.assertNotIn("Private Window Title", output.getvalue())


if __name__ == "__main__":
    unittest.main()
