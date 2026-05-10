import asyncio
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agent_kanban.api.app import create_app
from agent_kanban.config import AgentKanbanConfig
from agent_kanban.db import init_db, make_engine, make_session_factory
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.log_broker import LogBroker
from agent_kanban.models import Task
from agent_kanban.runner import RunnerService
from agent_kanban.scheduler import poll_prs
from tests.fakes.fake_adapter import fake_factory


@pytest.fixture
def real_runner_app(tmp_path, tmp_repo):
    cfg = AgentKanbanConfig()
    cfg.runtime.db_path = tmp_path / "db.sqlite"
    cfg.runtime.log_dir = tmp_path / "logs"
    cfg.runtime.worktree_root = tmp_path / "wt-root"

    engine = make_engine(cfg.runtime.db_path)
    init_db(engine)
    sf = make_session_factory(engine)
    wt = WorktreeManager(cfg.runtime.worktree_root)
    runner = RunnerService(
        session_factory=sf,
        config=cfg,
        worktree_manager=wt,
        log_broker=LogBroker(),
        adapter_factory=fake_factory("echo 'RESULT: PASS — done'"),
    )

    app = create_app(config=cfg, engine=engine)
    app.state.session_factory = sf
    app.state.runner = runner
    # disable scheduler in test (we drive poll_prs manually)
    app.state.scheduler = type("NullSched", (), {"shutdown": lambda *a, **k: None})()
    app.state.log_broker = runner._broker
    app.state.worktree_manager = wt
    return app, runner, sf, tmp_repo, wt, cfg


def test_full_happy_path(real_runner_app):
    app, runner, sf, tmp_repo, wt, cfg = real_runner_app
    with (
        patch("agent_kanban.api.repos._validate_repo", return_value=("main", "o/r")),
        TestClient(app) as client,
    ):
        repo = client.post(
            "/repos",
            json={
                "name": "myrepo",
                "path": str(tmp_repo),
            },
        ).json()
        # Override repo path to point at the real tmp_repo so worktree create works
        with sf() as s:
            from agent_kanban.models import Repo

            s.query(Repo).filter(Repo.id == repo["id"]).update({"path": str(tmp_repo)})
            s.commit()

        task = client.post(
            "/tasks",
            json={
                "title": "do thing",
                "repo_id": repo["id"],
            },
        ).json()
        task_id = task["id"]

        async def drive():
            with (
                patch(
                    "agent_kanban.runner.gh_pr_create",
                    return_value="https://github.com/o/myrepo/pull/9",
                ),
                patch.object(WorktreeManager, "push_branch"),
            ):
                # Manually drain the queue 3x (code, review, test)
                for _ in range(3):
                    item = await runner._queue.get()
                    await runner._run_one(item)

        asyncio.run(drive())

        with sf() as s:
            t = s.get(Task, task_id)
            assert t.state == "READY_TO_SHIP"
            assert t.pr_url == "https://github.com/o/myrepo/pull/9"
            assert t.pr_number == 9
            assert t.needs_attention is False
            stages = [r.stage for r in t.stage_runs]
            assert stages == ["code", "review", "test"]

        # Now simulate the poller catching a merge
        with (
            patch(
                "agent_kanban.scheduler.gh_pr_view",
                return_value={"state": "MERGED", "mergedAt": "2026-05-09T02:00:00Z"},
            ),
            patch.object(WorktreeManager, "remove"),
        ):
            poll_prs(sf, wt)

        with sf() as s:
            t = s.get(Task, task_id)
            assert t.state == "COMPLETED"
