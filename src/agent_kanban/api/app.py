"""FastAPI app factory.

Full lifespan wiring (runner, scheduler) lives in Task 24. For now the app
exposes the routers we have and an in-memory session factory for tests.
"""

from __future__ import annotations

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
from agent_kanban.log_broker import LogBroker


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg: AgentKanbanConfig = app.state.config or load_config()
    app.state.config = cfg
    engine = app.state.engine or make_engine(cfg.runtime.db_path)
    init_db(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.log_broker = LogBroker()
    yield


def create_app(*, config: AgentKanbanConfig | None = None, engine=None) -> FastAPI:
    app = FastAPI(title="agent-kanban", lifespan=lifespan)
    app.state.config = config
    app.state.engine = engine
    app.include_router(events_router.router)
    app.include_router(repos_router.router)
    app.include_router(tasks_router.router)
    app.include_router(stage_runs_router.router)
    app.include_router(sse_router.router)
    return app
