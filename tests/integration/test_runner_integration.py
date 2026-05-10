from pathlib import Path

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
