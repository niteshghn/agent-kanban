import subprocess
from pathlib import Path

from agent_kanban.git_ops.worktree import WorktreeManager


def test_create_worktree_at_expected_path(tmp_repo: Path, tmp_path: Path):
    root = tmp_path / "wt-root"
    mgr = WorktreeManager(worktree_root=root)
    wt = mgr.create(repo_path=tmp_repo, repo_name="myrepo", task_id="01H", base_branch="main")
    assert wt == root / "myrepo" / "01H"
    assert (wt / ".git").exists()
    assert (wt / "README.md").exists()
    branches = subprocess.check_output(["git", "branch", "--list", "agent/01H"], cwd=wt, text=True)
    assert "agent/01H" in branches


def test_remove_worktree_and_branch(tmp_repo: Path, tmp_path: Path):
    root = tmp_path / "wt-root"
    mgr = WorktreeManager(worktree_root=root)
    mgr.create(repo_path=tmp_repo, repo_name="myrepo", task_id="01H", base_branch="main")
    mgr.remove(repo_path=tmp_repo, repo_name="myrepo", task_id="01H")
    assert not (root / "myrepo" / "01H").exists()
    branches = subprocess.check_output(["git", "branch"], cwd=tmp_repo, text=True)
    assert "agent/01H" not in branches


def test_files_changed(tmp_repo: Path, tmp_path: Path):
    root = tmp_path / "wt-root"
    mgr = WorktreeManager(worktree_root=root)
    wt = mgr.create(repo_path=tmp_repo, repo_name="myrepo", task_id="01H", base_branch="main")
    (wt / "new.txt").write_text("hi")
    subprocess.run(["git", "add", "."], cwd=wt, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "x"], cwd=wt, check=True, capture_output=True)
    files = mgr.files_changed(worktree_path=wt, base_branch="main")
    assert files == ["new.txt"]
