from pathlib import Path
from unittest.mock import patch

import pytest

from agent_kanban.config import AgentKanbanConfig
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.log_broker import LogBroker
from agent_kanban.models import Repo, StageRun, Task
from agent_kanban.runner import RunnerService
from tests.fakes.fake_adapter import fake_factory


@pytest.fixture
def runner(session_factory, tmp_path):
    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    cfg.runtime.worktree_root = tmp_path / "wt-root"
    return RunnerService(
        session_factory=session_factory,
        config=cfg,
        worktree_manager=WorktreeManager(cfg.runtime.worktree_root),
        log_broker=LogBroker(),
        adapter_factory=fake_factory("echo 'hello world'; echo 'RESULT: PASS — done'"),
    )


def _seed(session, tmp_repo):
    repo = Repo(name="r", path=str(tmp_repo), default_base_branch="main", github_remote="o/r")
    session.add(repo)
    session.flush()
    task = Task(
        id="01H",
        title="t",
        description="",
        repo_id=repo.id,
        base_branch="main",
        branch_name="agent/01H",
        worktree_path=str(tmp_repo.parent / "wt" / "r" / "01H"),
        code_agent="fake",
        review_agent="fake",
        test_agent="fake",
        state="IN_PROGRESS",
    )
    session.add(task)
    session.commit()
    return task


async def test_execute_stage_creates_passed_run(runner, session, tmp_repo):
    task = _seed(session, tmp_repo)
    runner._wt.worktree_root = tmp_repo.parent / "wt"
    await runner._execute_stage(
        type(runner)._QueuedStage
        if False
        else __import__(  # noqa - dummy
            "agent_kanban.runner", fromlist=["_QueuedStage"]
        )._QueuedStage(task.id, "code", None)
    )
    runs = session.query(StageRun).all()
    assert len(runs) == 1
    assert runs[0].status == "passed"
    assert runs[0].verdict_summary == "done"
    assert Path(runs[0].log_path).read_text().count("hello world") == 1


async def test_passed_code_advances_and_enqueues_review(runner, session, tmp_repo):
    task = _seed(session, tmp_repo)
    runner._wt.worktree_root = tmp_repo.parent / "wt"
    enqueued = []

    original = runner.enqueue

    async def spy(task_id, stage, retry_notes=None):
        enqueued.append((task_id, stage))
        await original(task_id, stage, retry_notes)

    runner.enqueue = spy
    await runner._execute_stage(
        __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(
            task.id, "code", None
        )
    )
    session.expire_all()
    refreshed = session.get(Task, task.id)
    assert refreshed.state == "CODE_REVIEW"
    assert enqueued == [(task.id, "review")]


async def test_failed_sets_needs_attention(session, tmp_repo, tmp_path, session_factory):
    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    runner = RunnerService(
        session_factory=session_factory,
        config=cfg,
        worktree_manager=WorktreeManager(tmp_path / "wt-root"),
        log_broker=LogBroker(),
        adapter_factory=fake_factory("echo 'RESULT: FAIL — broke'"),
    )
    task = _seed(session, tmp_repo)
    runner._wt.worktree_root = tmp_repo.parent / "wt"
    await runner._execute_stage(
        __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(
            task.id, "code", None
        )
    )
    session.expire_all()
    refreshed = session.get(Task, task.id)
    assert refreshed.needs_attention is True
    assert "broke" in refreshed.attention_reason
    assert refreshed.state == "IN_PROGRESS"  # state did not advance


async def test_setup_failure_marks_task_needs_attention(
    session, tmp_repo, tmp_path, session_factory
):
    """Pre-row-creation failures (e.g. worktree create fails) must mark the task
    needs_attention with a reason — never silently abandon it."""
    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    runner = RunnerService(
        session_factory=session_factory,
        config=cfg,
        worktree_manager=WorktreeManager(tmp_path / "wt-root"),
        log_broker=LogBroker(),
        adapter_factory=fake_factory("echo unused"),
    )
    task = _seed(session, tmp_repo)
    repo = session.get(Repo, task.repo_id)
    repo.path = "/nonexistent/path/that/does/not/exist"
    session.commit()

    item = __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(
        task.id, "code", None
    )
    await runner._run_one(item)

    session.expire_all()
    refreshed = session.get(Task, task.id)
    assert refreshed.needs_attention is True
    assert "setup failed" in refreshed.attention_reason
    assert "code" in refreshed.attention_reason
    assert len(refreshed.stage_runs) == 0


async def test_test_pass_opens_pr(session, tmp_repo, tmp_path, session_factory):
    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    runner = RunnerService(
        session_factory=session_factory,
        config=cfg,
        worktree_manager=WorktreeManager(tmp_path / "wt-root"),
        log_broker=LogBroker(),
        adapter_factory=fake_factory("echo 'RESULT: PASS — green'"),
    )
    task = _seed(session, tmp_repo)
    runner._wt.worktree_root = tmp_repo.parent / "wt"
    task.state = "TESTING"
    session.add(
        StageRun(
            task_id=task.id,
            stage="code",
            agent="fake",
            status="passed",
            prompt="",
            log_path="",
            verdict_summary="ok",
        )
    )
    session.add(
        StageRun(
            task_id=task.id,
            stage="review",
            agent="fake",
            status="passed",
            prompt="",
            log_path="",
            verdict_summary="ok",
        )
    )
    session.commit()

    with (
        patch("agent_kanban.runner.gh_pr_create", return_value="https://github.com/o/r/pull/7"),
        patch.object(WorktreeManager, "push_branch"),
    ):
        await runner._execute_stage(
            __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(
                task.id, "test", None
            )
        )
    session.expire_all()
    refreshed = session.get(Task, task.id)
    assert refreshed.state == "READY_TO_SHIP"
    assert refreshed.pr_url == "https://github.com/o/r/pull/7"
    assert refreshed.pr_number == 7
