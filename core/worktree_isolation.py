"""Ephemeral git worktree isolation for safe automated code edits and tests."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path


class WorktreeSession:
    """Context manager creating a detached temporary git worktree and cleaning it up."""

    def __init__(self, repo_root: str | Path, *, prefix: str = "ultron-wt-") -> None:
        self.repo_root = Path(repo_root).resolve()
        self.prefix = prefix
        self.worktree_dir: Path | None = None

    def __enter__(self) -> Path:
        base = Path(tempfile.mkdtemp(prefix=f"{self.prefix}{uuid.uuid4().hex[:6]}-"))
        self.worktree_dir = base / "wt"
        proc = subprocess.run(
            ["git", "worktree", "add", "--detach", str(self.worktree_dir), "HEAD"],
            cwd=str(self.repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            shutil.rmtree(base, ignore_errors=True)
            self.worktree_dir = None
            raise RuntimeError(f"git worktree add failed: {proc.stderr.strip()}")
        return self.worktree_dir

    def __exit__(self, *_exc: object) -> None:
        if self.worktree_dir is not None:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(self.worktree_dir)],
                cwd=str(self.repo_root),
                capture_output=True,
            )
            shutil.rmtree(self.worktree_dir.parent, ignore_errors=True)
            self.worktree_dir = None
