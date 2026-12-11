"""Architecture fitness tests for dependency direction.

These tests deliberately protect a small set of high-value boundaries. They do not
try to enforce every future target rule before the codebase has migrated to it.
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def imported_roots(path: Path) -> set[str]:
    """Return top-level absolute import names from one Python module."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


class ArchitectureBoundaryTests(unittest.TestCase):
    def test_provider_adapters_do_not_depend_on_application_layers(self):
        forbidden = {"main", "ui", "actions", "plugins", "custom_jarvis", "memory"}
        violations = []
        # _tests.py is a legacy test harness, not a runtime adapter.
        # engine_pipeline.py is orchestration/config glue currently co-located
        # with providers; it has its own narrower boundary test below.
        excluded = {"_tests.py", "engine_pipeline.py"}
        for path in sorted((ROOT / "providers").glob("*.py")):
            if path.name in excluded:
                continue
            bad = imported_roots(path) & forbidden
            if bad:
                violations.append(f"{path.relative_to(ROOT)} imports {sorted(bad)}")
        self.assertEqual(violations, [],
                         "Provider adapters must implement ports, not reach into the app: "
                         + "; ".join(violations))

    def test_safety_kernel_does_not_depend_on_planners_or_capabilities(self):
        forbidden = {"providers", "actions", "plugins", "custom_jarvis", "main", "ui"}
        modules = (
            "core/policy.py",
            "core/custom_gate.py",
            "core/confirm.py",
            "core/action_audit.py",
            "core/tool_gateway.py",
            "core/secret_store.py",
            "core/sandbox.py",
        )
        violations = []
        for relative in modules:
            path = ROOT / relative
            bad = imported_roots(path) & forbidden
            if bad:
                violations.append(f"{relative} imports {sorted(bad)}")
        self.assertEqual(violations, [],
                         "The safety kernel must remain independent of decision and adapter "
                         "layers: " + "; ".join(violations))

    def test_provider_engine_pipeline_avoids_ui_and_capability_layers(self):
        forbidden = {"main", "ui", "actions", "plugins", "custom_jarvis"}
        imports = imported_roots(ROOT / "providers" / "engine_pipeline.py")
        self.assertFalse(
            imports & forbidden,
            "The co-located provider orchestration bridge must not reach into UI or "
            "capability implementations.",
        )

    def test_provider_contract_is_framework_and_application_independent(self):
        allowed = {"__future__", "dataclasses", "typing"}
        imports = imported_roots(ROOT / "providers" / "base.py")
        self.assertLessEqual(
            imports, allowed,
            "providers.base is the port contract; keep it free of app frameworks and SDKs",
        )


if __name__ == "__main__":
    unittest.main()
