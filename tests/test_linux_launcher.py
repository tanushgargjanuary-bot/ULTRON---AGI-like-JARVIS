"""Regression tests for the sole approved Linux/Omarchy preview launcher."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")


@unittest.skipUnless(BASH, "Bash is not installed")
class LinuxLauncherTests(unittest.TestCase):
    def run_launcher(self, *args: str, cwd: Path = ROOT, env: dict | None = None):
        return subprocess.run(
            [BASH, str(cwd / "run.sh"), *args],
            cwd=cwd,
            env=dict(os.environ, **(env or {})),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def test_launcher_has_valid_bash_syntax(self):
        done = subprocess.run(
            [BASH, "-n", str(ROOT / "run.sh")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_help_does_not_require_a_bootstrapped_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copy2(ROOT / "run.sh", root / "run.sh")
            done = self.run_launcher("--help", cwd=root)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("--skip-browsers", done.stdout)
        self.assertIn("--force-setup", done.stdout)

    def test_unknown_option_is_rejected_before_side_effects(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copy2(ROOT / "run.sh", root / "run.sh")
            done = self.run_launcher("--install-system-wide", cwd=root)
        self.assertEqual(done.returncode, 2)
        self.assertIn("Unknown option", done.stderr)

    def test_incomplete_checkout_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copy2(ROOT / "run.sh", root / "run.sh")
            done = self.run_launcher(cwd=root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("ULTRON files are missing", done.stderr)

    def test_bootstrap_is_shared_and_app_is_started_from_local_venv(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "scripts").mkdir()
            (root / "main.py").write_text("# fixture\n", encoding="utf-8")
            (root / "requirements.txt").write_text("# fixture\n", encoding="utf-8")
            (root / "scripts" / "bootstrap.py").write_text("# fixture\n", encoding="utf-8")
            shutil.copy2(ROOT / "run.sh", root / "run.sh")
            bindir = root / "bin"
            bindir.mkdir()
            fake_python = bindir / "python3.12"
            fake_python.write_text(
                """#!/usr/bin/env bash
set -eu
if [[ ${1:-} == "-c" ]]; then exit 0; fi
if [[ ${1:-} == "-m" && ${2:-} == "venv" ]]; then
  mkdir -p "$3/bin"
  cat > "$3/bin/python" <<'PY'
#!/usr/bin/env bash
set -eu
if [[ ${1:-} == "-c" ]]; then exit 0; fi
if [[ ${1:-} == */scripts/bootstrap.py ]]; then
  printf 'bootstrap:%s:skip=%s\\n' "${2:-}" "${ULTRON_SKIP_BROWSERS:-}" >> "$ULTRON_TEST_LOG"
  exit 0
fi
if [[ ${1:-} == */main.py ]]; then
  printf 'app\\n' >> "$ULTRON_TEST_LOG"
  exit 0
fi
printf 'unexpected:%s\\n' "$*" >> "$ULTRON_TEST_LOG"
exit 91
PY
  chmod +x "$3/bin/python"
  exit 0
fi
exit 92
""",
                encoding="utf-8",
            )
            fake_python.chmod(0o755)
            log = root / "invocations.log"
            done = self.run_launcher(
                "--skip-browsers",
                "--force-setup",
                cwd=root,
                env={
                    "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
                    "DISPLAY": ":test",
                    "ULTRON_TEST_LOG": str(log),
                },
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            calls = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(calls, ["bootstrap:--force:skip=1", "app"])
            self.assertTrue((root / ".venv" / "bin" / "python").is_file())

    def test_policy_docs_limit_the_exception_to_linux_preview(self):
        docs = [
            ROOT / "DECISIONS.md",
            ROOT / "WORKING-PHILOSOPHY.md",
            ROOT / "AGENTS.md",
            ROOT / "docs" / "MAINTAINERS.md",
            ROOT / "docs" / "INSTALL.md",
        ]
        for path in docs:
            with self.subTest(path=path.name):
                content = path.read_text(encoding="utf-8")
                self.assertIn("run.sh", content)
                self.assertRegex(content.lower(), r"(sole|only|narrow).{0,100}(exception|launcher)|exception.{0,100}(sole|only|linux)")
        install = (ROOT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
        self.assertIn("Linux/Omarchy", install)
        self.assertIn("run.bat", install)
        self.assertIn("run.ps1", install)


if __name__ == "__main__":
    unittest.main()
