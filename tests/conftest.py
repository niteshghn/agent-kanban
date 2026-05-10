"""Pytest fixtures shared across the test tree."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.api.app import create_app
from agent_kanban.config import AgentKanbanConfig
from agent_kanban.db import init_db, make_engine, make_session_factory
from tests.fakes.fake_runner import FakeRunner


@pytest.fixture
def engine():
    eng = make_engine("sqlite:///:memory:")
    init_db(eng)
    return eng


@pytest.fixture
def session_factory(engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def session(session_factory, engine) -> Iterator[Session]:
    from agent_kanban.models import Base

    # Reset database for test isolation
    Base.metadata.drop_all(engine)
    init_db(engine)

    s = session_factory()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def tmp_log_dir(tmp_path: Path) -> Path:
    d = tmp_path / "logs"
    d.mkdir()
    return d


@pytest.fixture
def tmp_repo(tmp_path: Path) -> Path:
    """Create a real git repo with one commit on main, return its path."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    (repo / "README.md").write_text("# r\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


@pytest.fixture
def fake_runner():
    return FakeRunner()


@pytest.fixture
def app(engine, tmp_path, fake_runner):
    from agent_kanban.models import Base

    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    cfg.runtime.log_dir.mkdir(parents=True, exist_ok=True)
    cfg.runtime.worktree_root = tmp_path / "wt-root"
    # Clean and initialize for each test (shared in-memory DB needs this)
    Base.metadata.drop_all(engine)
    init_db(engine)
    application = create_app(config=cfg, engine=engine)
    application.state.runner = fake_runner
    return application


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
