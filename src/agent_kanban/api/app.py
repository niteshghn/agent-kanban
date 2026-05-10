"""FastAPI app factory + lifespan that wires up runner + scheduler."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from agent_kanban.api import events as events_router
from agent_kanban.api import repos as repos_router
from agent_kanban.api import sse as sse_router
from agent_kanban.api import stage_runs as stage_runs_router
from agent_kanban.api import tasks as tasks_router
from agent_kanban.config import AgentKanbanConfig, load_config
from agent_kanban.db import init_db, make_engine, make_session_factory
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.log_broker import LogBroker
from agent_kanban.runner import RunnerService
from agent_kanban.scheduler import build_scheduler
from agent_kanban.schemas import HealthOut

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg: AgentKanbanConfig = app.state.config or load_config()
    app.state.config = cfg

    engine = app.state.engine or make_engine(cfg.runtime.db_path)
    init_db(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)

    if not hasattr(app.state, "log_broker") or app.state.log_broker is None:
        app.state.log_broker = LogBroker()
    wt = WorktreeManager(cfg.runtime.worktree_root)
    app.state.worktree_manager = wt

    if not hasattr(app.state, "runner") or app.state.runner is None:
        runner = RunnerService(
            session_factory=app.state.session_factory,
            config=cfg,
            worktree_manager=wt,
            log_broker=app.state.log_broker,
        )
        app.state.runner = runner
        runner_task = asyncio.create_task(runner.run_forever())
    else:
        runner_task = None

    if not hasattr(app.state, "scheduler") or app.state.scheduler is None:
        scheduler = build_scheduler(
            config=cfg,
            session_factory=app.state.session_factory,
            worktree_manager=wt,
        )
        scheduler.start()
        app.state.scheduler = scheduler
    else:
        scheduler = None

    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)
        if runner_task is not None:
            runner_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await runner_task


def create_app(*, config: AgentKanbanConfig | None = None, engine=None) -> FastAPI:
    app = FastAPI(title="agent-kanban", lifespan=lifespan)
    app.state.config = config
    app.state.engine = engine
    app.state.runner = None
    app.state.scheduler = None
    app.state.log_broker = None

    app.include_router(repos_router.router)
    app.include_router(tasks_router.router)
    app.include_router(stage_runs_router.router)
    app.include_router(events_router.router)
    app.include_router(sse_router.router)

    @app.get("/health", response_model=HealthOut)
    def health():
        runner = app.state.runner
        return HealthOut(
            status="ok",
            runner_queue_depth=runner.queue_depth if runner else 0,
            in_flight=runner.in_flight if runner else 0,
        )

    return app
