import uuid
from unittest.mock import patch

from agent_kanban.db import init_db
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.models import Base, Repo, Task
from agent_kanban.scheduler import poll_prs


def _seed_pr_task(session, state="READY_TO_SHIP", pr_url="https://github.com/o/r/pull/1"):
    unique_id = uuid.uuid4().hex[:8]
    repo = Repo(
        name=f"r_{unique_id}",
        path=f"/tmp/r_{unique_id}",
        default_base_branch="main",
        github_remote="o/r",
    )
    session.add(repo)
    session.flush()
    task = Task(
        id=f"01H_{unique_id}",
        title="t",
        description="",
        repo_id=repo.id,
        base_branch="main",
        branch_name=f"agent/01H_{unique_id}",
        worktree_path=f"/tmp/wt/01H_{unique_id}",
        code_agent="claude",
        review_agent="codex",
        test_agent="claude",
        state=state,
        pr_url=pr_url,
        pr_number=1,
    )
    session.add(task)
    session.commit()
    return task


def test_merged_pr_transitions_to_completed(session_factory, engine, tmp_path):
    Base.metadata.drop_all(engine)
    init_db(engine)

    with session_factory() as s:
        task = _seed_pr_task(s)
        task_id = task.id

    wt = WorktreeManager(tmp_path / "wt")
    with (
        patch(
            "agent_kanban.scheduler.gh_pr_view",
            return_value={"state": "MERGED", "mergedAt": "2026-05-09T01:00:00Z"},
        ),
        patch.object(WorktreeManager, "remove") as remove_mock,
    ):
        poll_prs(session_factory, wt)

    with session_factory() as s:
        t = s.query(Task).filter(Task.id == task_id).one()
        assert t.state == "COMPLETED"
        remove_mock.assert_called_once()


def test_closed_pr_sets_needs_attention(session_factory, engine, tmp_path):
    Base.metadata.drop_all(engine)
    init_db(engine)

    with session_factory() as s:
        task = _seed_pr_task(s)
        task_id = task.id
    wt = WorktreeManager(tmp_path / "wt")
    with patch(
        "agent_kanban.scheduler.gh_pr_view", return_value={"state": "CLOSED", "mergedAt": None}
    ):
        poll_prs(session_factory, wt)
    with session_factory() as s:
        t = s.query(Task).filter(Task.id == task_id).one()
        assert t.needs_attention is True
        assert "closed without merge" in t.attention_reason


def test_open_pr_unchanged(session_factory, engine, tmp_path):
    Base.metadata.drop_all(engine)
    init_db(engine)

    with session_factory() as s:
        task = _seed_pr_task(s)
        task_id = task.id
    wt = WorktreeManager(tmp_path / "wt")
    with patch(
        "agent_kanban.scheduler.gh_pr_view", return_value={"state": "OPEN", "mergedAt": None}
    ):
        poll_prs(session_factory, wt)
    with session_factory() as s:
        t = s.query(Task).filter(Task.id == task_id).one()
        assert t.state == "READY_TO_SHIP"
        assert t.needs_attention is False
