"""Git worktree lifecycle for tasks."""

from __future__ import annotations

import subprocess
from pathlib import Path


class WorktreeError(RuntimeError):
    pass


class WorktreeManager:
    def __init__(self, worktree_root: Path) -> None:
        self.worktree_root = worktree_root

    def path_for(self, repo_name: str, task_id: str) -> Path:
        return self.worktree_root / repo_name / task_id

    @staticmethod
    def branch_for(task_id: str) -> str:
        return f"agent/{task_id}"

    def create(self, *, repo_path: Path, repo_name: str, task_id: str, base_branch: str) -> Path:
        wt = self.path_for(repo_name, task_id)
        wt.parent.mkdir(parents=True, exist_ok=True)
        branch = self.branch_for(task_id)
        cmd = ["git", "-C", str(repo_path), "worktree", "add", str(wt), "-b", branch, base_branch]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise WorktreeError(f"worktree add failed: {proc.stderr.strip()}")
        return wt

    def remove(self, *, repo_path: Path, repo_name: str, task_id: str) -> None:
        wt = self.path_for(repo_name, task_id)
        branch = self.branch_for(task_id)
        if wt.exists():
            subprocess.run(
                ["git", "-C", str(repo_path), "worktree", "remove", "--force", str(wt)],
                check=False,
                capture_output=True,
            )
        subprocess.run(
            ["git", "-C", str(repo_path), "branch", "-D", branch],
            check=False,
            capture_output=True,
        )

    def head_sha(self, worktree_path: Path) -> str:
        proc = subprocess.run(
            ["git", "-C", str(worktree_path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise WorktreeError(f"rev-parse failed: {proc.stderr}")
        return proc.stdout.strip()

    def files_changed(self, *, worktree_path: Path, base_branch: str) -> list[str]:
        proc = subprocess.run(
            ["git", "-C", str(worktree_path), "diff", "--name-only", f"{base_branch}..HEAD"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise WorktreeError(f"diff failed: {proc.stderr}")
        return [line for line in proc.stdout.splitlines() if line.strip()]

    def push_branch(self, *, worktree_path: Path) -> None:
        proc = subprocess.run(
            ["git", "-C", str(worktree_path), "push", "-u", "origin", "HEAD"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise WorktreeError(f"push failed: {proc.stderr.strip()}")
