# P1a — Agent Kanban Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the headless backend spine of agent-kanban — data model, REST API, agent runner with three CLI adapters, worktree manager, and GitHub poller — drivable end-to-end via curl/httpie before any UI exists.

**Architecture:** Single FastAPI process. SQLAlchemy 2.0 + SQLite via `create_all()` (no Alembic in P1). Async endpoints with sync SQLAlchemy sessions inline. Long-running agent stage runs execute on a background asyncio task fed by an `asyncio.Queue` with an `asyncio.Semaphore` concurrency cap. APScheduler (`AsyncIOScheduler`) drives the hourly GitHub poll. Worktree management and GitHub interaction shell out to `git` and `gh`.

**Tech Stack:** Python 3.12, FastAPI 0.110+, SQLAlchemy 2.0, Pydantic v2, APScheduler 3.x, `python-ulid`, `keyring`, `tomllib` (stdlib), pytest + pytest-asyncio, ruff. External CLIs: `git`, `gh`, `claude`, `codex`, `opencode`.

**Companion docs:**
- Spec: `docs/superpowers/specs/2026-05-08-agent-kanban-design.md`
- Handoff: `docs/HANDOFF.md`

**Out of scope (P1b or later):** React frontend, Tauri packaging, ingestion scrapers, PR-review agent, Alembic migrations, multi-user.

**Per-commit lint discipline:** Every commit step ends with `ruff format src/ tests/ && ruff check src/ tests/ --fix && pytest -q`. No commit goes in red. No AI/Claude attribution in commit messages — author trailer only.

---

## File structure

```
agent-kanban/
├── pyproject.toml                       # deps, ruff, pytest config
├── Makefile                             # dev, test, lint, run
├── .gitignore                           # __pycache__, .venv, db.sqlite, etc.
├── src/
│   └── agent_kanban/
│       ├── __init__.py                  # __version__
│       ├── main.py                      # uvicorn entry
│       ├── config.py                    # AgentKanbanConfig (Pydantic) + load_config()
│       ├── db.py                        # engine, SessionLocal, Base, init_db()
│       ├── models.py                    # Repo, Task, StageRun, Event ORM
│       ├── schemas.py                   # Pydantic request/response models
│       ├── ulid.py                      # new_ulid()
│       ├── state_machine.py             # STATES, TRANSITIONS, transition()
│       ├── verdict.py                   # parse_verdict()
│       ├── prompts.py                   # CODE_TEMPLATE, REVIEW_TEMPLATE, TEST_TEMPLATE, build_prompt()
│       ├── events.py                    # emit_event()
│       ├── git_ops/
│       │   ├── __init__.py
│       │   ├── worktree.py              # WorktreeManager
│       │   └── github.py                # gh_pr_view, gh_pr_create, validate_repo
│       ├── agents/
│       │   ├── __init__.py
│       │   ├── protocol.py              # AgentAdapter Protocol, StageVerdict dataclass
│       │   ├── claude.py                # ClaudeAdapter
│       │   ├── codex.py                 # CodexAdapter
│       │   ├── opencode.py              # OpencodeAdapter
│       │   └── registry.py              # get_adapter()
│       ├── runner.py                    # RunnerService (queue, semaphore, exec loop)
│       ├── scheduler.py                 # build_scheduler(), pr_poll_job
│       └── api/
│           ├── __init__.py
│           ├── app.py                   # create_app(), lifespan
│           ├── deps.py                  # get_session, get_runner, get_config
│           ├── repos.py                 # repos router
│           ├── tasks.py                 # tasks router
│           ├── stage_runs.py            # stage_runs router
│           ├── events.py                # events router
│           └── sse.py                   # /sse/stage-runs/{id}/log
├── tests/
│   ├── __init__.py
│   ├── conftest.py                      # client, db, tmp_repo, fake_adapter fixtures
│   ├── unit/
│   │   ├── test_ulid.py
│   │   ├── test_config.py
│   │   ├── test_state_machine.py
│   │   ├── test_verdict.py
│   │   ├── test_prompts.py
│   │   ├── test_models.py
│   │   ├── test_adapters.py
│   │   ├── test_events.py
│   │   └── test_runner_unit.py
│   ├── integration/
│   │   ├── test_worktree.py
│   │   ├── test_github.py
│   │   ├── test_repos_api.py
│   │   ├── test_tasks_api.py
│   │   ├── test_stage_runs_api.py
│   │   ├── test_runner_integration.py
│   │   ├── test_sse.py
│   │   ├── test_scheduler.py
│   │   └── test_e2e.py
│   └── fakes/
│       ├── __init__.py
│       └── fake_adapter.py              # adapter that runs `bash -c 'echo RESULT: PASS — ok'`
└── docs/
    ├── HANDOFF.md                       (existing)
    └── superpowers/
        ├── specs/...
        └── plans/2026-05-09-p1a-agent-kanban-backend.md  (this file)
```

**Module rules:**
- `agent_kanban.api.*` may import from anywhere in the package.
- `agent_kanban.runner`, `agent_kanban.scheduler` may import from `agents`, `git_ops`, `models`, `db`, `state_machine`, `verdict`, `prompts`, `events`.
- `agent_kanban.models`, `agent_kanban.schemas`, `agent_kanban.config` import only stdlib + 3rd-party.
- No module imports from `tests/`.

---

## Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `Makefile`
- Create: `.gitignore`
- Create: `src/agent_kanban/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/conftest.py` (skeleton)

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "agent-kanban"
version = "0.1.0"
description = "Local multi-agent kanban orchestrator"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.110",
    "uvicorn[standard]>=0.27",
    "sqlalchemy>=2.0",
    "pydantic>=2.6",
    "pydantic-settings>=2.2",
    "apscheduler>=3.10,<4.0",
    "python-ulid>=2.2",
    "keyring>=25.0",
    "httpx>=0.27",
    "sse-starlette>=2.1",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "ruff>=0.4",
]

[project.scripts]
agent-kanban = "agent_kanban.main:main"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
addopts = "-ra"

[tool.ruff]
line-length = 100
target-version = "py312"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM"]
ignore = ["E501"]
```

- [ ] **Step 2: Create `Makefile`**

```makefile
.PHONY: dev test lint format run install

install:
	python -m venv .venv
	.venv/bin/pip install -e ".[dev]"

run:
	.venv/bin/uvicorn agent_kanban.api.app:create_app --factory --host 127.0.0.1 --port 8765 --reload

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src tests

format:
	.venv/bin/ruff format src tests

dev: format lint test
```

- [ ] **Step 3: Create `.gitignore`**

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/
.coverage
*.sqlite
*.sqlite-journal
.DS_Store
.idea/
.vscode/
dist/
build/
*.egg-info/
```

- [ ] **Step 4: Create empty package files**

```python
# src/agent_kanban/__init__.py
__version__ = "0.1.0"
```

```python
# tests/__init__.py
```

```python
# tests/conftest.py
"""Pytest fixtures shared across the test tree.

Concrete fixtures are added incrementally as later tasks need them.
"""
```

- [ ] **Step 5: Bootstrap the venv and verify install**

```bash
make install
.venv/bin/pytest --collect-only
```

Expected: `0 tests collected` (no errors).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml Makefile .gitignore src tests
git commit -m "chore: scaffold Python package, ruff, pytest, Makefile"
```

---

## Task 2: Config loader

**Files:**
- Create: `src/agent_kanban/config.py`
- Create: `tests/unit/test_config.py`

The config loader reads `~/.agent-kanban/config.toml` (overridable by env `AGENT_KANBAN_CONFIG`), validates with Pydantic, and exposes a typed `AgentKanbanConfig` object. Secrets (e.g. Slack tokens for P2) are fetched from `keyring` lazily, not eagerly loaded.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_config.py
from pathlib import Path
from textwrap import dedent

import pytest

from agent_kanban.config import AgentKanbanConfig, load_config


def test_load_config_reads_toml(tmp_path: Path):
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(dedent("""
        [runtime]
        db_path = "~/x/db.sqlite"
        log_dir = "~/x/logs"
        worktree_root = "~/x/wt"

        [concurrency]
        max_parallel_stage_runs = 4

        [agents]
        default_code_agent   = "claude"
        default_review_agent = "codex"
        default_test_agent   = "claude"

        [agents.claude]
        binary = "claude"
        extra_args = ["--permission-mode", "bypassPermissions"]

        [agents.codex]
        binary = "codex"
        extra_args = []

        [agents.opencode]
        binary = "opencode"
        extra_args = []

        [github]
        poll_interval_seconds = 3600

        [editor]
        open_command = "code"
    """))
    cfg = load_config(cfg_path)
    assert isinstance(cfg, AgentKanbanConfig)
    assert cfg.concurrency.max_parallel_stage_runs == 4
    assert cfg.agents.default_code_agent == "claude"
    assert cfg.agents.claude.binary == "claude"
    assert cfg.github.poll_interval_seconds == 3600


def test_load_config_uses_defaults_for_missing_file(tmp_path: Path):
    cfg = load_config(tmp_path / "missing.toml")
    assert cfg.concurrency.max_parallel_stage_runs == 2
    assert cfg.agents.default_code_agent == "claude"


def test_paths_expand_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = load_config(tmp_path / "missing.toml")
    assert "~" not in str(cfg.runtime.db_path)
    assert str(cfg.runtime.db_path).startswith(str(tmp_path))
```

- [ ] **Step 2: Run test to verify it fails**

```bash
.venv/bin/pytest tests/unit/test_config.py -q
```

Expected: ImportError / ModuleNotFoundError on `agent_kanban.config`.

- [ ] **Step 3: Implement `src/agent_kanban/config.py`**

```python
"""Configuration loading for agent-kanban.

Reads a TOML file (default: ~/.agent-kanban/config.toml) and merges it over
hard-coded defaults. Paths in the [runtime] section are expanded with
os.path.expanduser. Missing files fall back fully to defaults.
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_CONFIG_PATH = Path("~/.agent-kanban/config.toml").expanduser()


class RuntimeConfig(BaseModel):
    db_path: Path = Path("~/.agent-kanban/db.sqlite")
    log_dir: Path = Path("~/.agent-kanban/logs")
    worktree_root: Path = Path("~/agent-workspaces")


class ConcurrencyConfig(BaseModel):
    max_parallel_stage_runs: int = 2


class AgentBinaryConfig(BaseModel):
    binary: str
    extra_args: list[str] = Field(default_factory=list)


class AgentsConfig(BaseModel):
    default_code_agent: str = "claude"
    default_review_agent: str = "codex"
    default_test_agent: str = "claude"
    claude: AgentBinaryConfig = AgentBinaryConfig(
        binary="claude",
        extra_args=["--permission-mode", "bypassPermissions"],
    )
    codex: AgentBinaryConfig = AgentBinaryConfig(binary="codex")
    opencode: AgentBinaryConfig = AgentBinaryConfig(binary="opencode")


class GithubConfig(BaseModel):
    poll_interval_seconds: int = 3600


class EditorConfig(BaseModel):
    open_command: str = "code"


class AgentKanbanConfig(BaseModel):
    runtime: RuntimeConfig = RuntimeConfig()
    concurrency: ConcurrencyConfig = ConcurrencyConfig()
    agents: AgentsConfig = AgentsConfig()
    github: GithubConfig = GithubConfig()
    editor: EditorConfig = EditorConfig()


def _expand_paths(cfg: AgentKanbanConfig) -> AgentKanbanConfig:
    cfg.runtime.db_path = Path(cfg.runtime.db_path).expanduser()
    cfg.runtime.log_dir = Path(cfg.runtime.log_dir).expanduser()
    cfg.runtime.worktree_root = Path(cfg.runtime.worktree_root).expanduser()
    return cfg


def load_config(path: Path | None = None) -> AgentKanbanConfig:
    """Load config from TOML file, falling back to defaults if absent."""
    target = path or DEFAULT_CONFIG_PATH
    raw: dict[str, Any] = {}
    if target.exists():
        with target.open("rb") as fh:
            raw = tomllib.load(fh)
    return _expand_paths(AgentKanbanConfig.model_validate(raw))
```

- [ ] **Step 4: Run tests**

```bash
.venv/bin/pytest tests/unit/test_config.py -v
```

Expected: 3 passed.

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/config.py tests/unit/test_config.py
git commit -m "feat(config): TOML loader with typed defaults"
```

---

## Task 3: ULID utility

**Files:**
- Create: `src/agent_kanban/ulid.py`
- Create: `tests/unit/test_ulid.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_ulid.py
import re

from agent_kanban.ulid import new_ulid

ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def test_new_ulid_is_26_char_crockford():
    value = new_ulid()
    assert ULID_RE.match(value), value


def test_new_ulids_are_unique_and_monotonic():
    a = new_ulid()
    b = new_ulid()
    assert a != b
    assert a < b  # Monotonic per python-ulid default factory
```

- [ ] **Step 2: Implement `src/agent_kanban/ulid.py`**

```python
"""Generate ULIDs for task IDs.

Wraps `python-ulid` so the rest of the codebase doesn't depend on its API.
"""
from __future__ import annotations

from ulid import ULID


def new_ulid() -> str:
    """Return a fresh ULID as a 26-char Crockford Base32 string."""
    return str(ULID())
```

- [ ] **Step 3: Run tests, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_ulid.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/ulid.py tests/unit/test_ulid.py
git commit -m "feat(ulid): wrapper for task ID generation"
```

---

## Task 4: SQLAlchemy ORM models

**Files:**
- Create: `src/agent_kanban/models.py`
- Create: `tests/unit/test_models.py`

P1 tables: `repos`, `tasks`, `stage_runs`, `events`. P2/P3 tables (`inbox_items`, `style_examples`, `review_drafts`, `review_draft_comments`) are explicitly omitted; they get added in their phase's plan.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_models.py
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from agent_kanban.models import Base, Event, Repo, StageRun, Task


def test_create_all_and_insert_round_trip():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        repo = Repo(
            name="mightybot",
            path="/tmp/mightybot",
            default_base_branch="main",
            github_remote="acme/mightybot",
        )
        session.add(repo)
        session.flush()

        task = Task(
            id="01HZ",
            title="hello",
            description="",
            repo_id=repo.id,
            base_branch="main",
            branch_name="agent/01HZ",
            worktree_path="/tmp/wt/01HZ",
            code_agent="claude",
            review_agent="codex",
            test_agent="claude",
            state="IN_PROGRESS",
        )
        session.add(task)

        run = StageRun(
            task_id="01HZ",
            stage="code",
            agent="claude",
            status="running",
            prompt="...",
            log_path="/tmp/log.log",
        )
        session.add(run)

        evt = Event(task_id="01HZ", kind="task.created", payload_json="{}")
        session.add(evt)
        session.commit()

    with Session(engine) as session:
        assert session.query(Task).count() == 1
        loaded = session.query(Task).one()
        assert loaded.repo.name == "mightybot"
        assert loaded.needs_attention is False
        assert isinstance(loaded.created_at, datetime)
```

- [ ] **Step 2: Implement `src/agent_kanban/models.py`**

```python
"""SQLAlchemy 2.0 ORM models for agent-kanban P1.

Schema is locked for P1; we use create_all() rather than Alembic. P2/P3 tables
are not modelled here — they are added when their phase ships.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import REAL, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.utcnow()


class Repo(Base):
    __tablename__ = "repos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    path: Mapped[str] = mapped_column(String)
    default_base_branch: Mapped[str] = mapped_column(String)
    github_remote: Mapped[str] = mapped_column(String)
    default_code_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    default_review_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    default_test_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_validated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    tasks: Mapped[list[Task]] = relationship(back_populates="repo")


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text, default="")
    repo_id: Mapped[int] = mapped_column(ForeignKey("repos.id"))
    base_branch: Mapped[str] = mapped_column(String)
    branch_name: Mapped[str] = mapped_column(String)
    worktree_path: Mapped[str] = mapped_column(String)
    code_agent: Mapped[str] = mapped_column(String)
    review_agent: Mapped[str] = mapped_column(String)
    test_agent: Mapped[str] = mapped_column(String)
    state: Mapped[str] = mapped_column(String)
    needs_attention: Mapped[bool] = mapped_column(Boolean, default=False)
    attention_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    pr_url: Mapped[str | None] = mapped_column(String, nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    repo: Mapped[Repo] = relationship(back_populates="tasks")
    stage_runs: Mapped[list[StageRun]] = relationship(
        back_populates="task", order_by="StageRun.id"
    )
    events: Mapped[list[Event]] = relationship(
        back_populates="task", order_by="Event.id"
    )


class StageRun(Base):
    __tablename__ = "stage_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    stage: Mapped[str] = mapped_column(String)  # code | review | test
    agent: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)  # running | passed | failed | inconclusive | cancelled
    prompt: Mapped[str] = mapped_column(Text)
    log_path: Mapped[str] = mapped_column(String)
    verdict_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(REAL, nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    task: Mapped[Task] = relationship(back_populates="stage_runs")


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    task: Mapped[Task | None] = relationship(back_populates="events")
```

- [ ] **Step 3: Run tests, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_models.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/models.py tests/unit/test_models.py
git commit -m "feat(models): SQLAlchemy ORM for repos, tasks, stage_runs, events"
```

---

## Task 5: Database setup

**Files:**
- Create: `src/agent_kanban/db.py`
- Modify: `tests/conftest.py`

- [ ] **Step 1: Implement `src/agent_kanban/db.py`**

```python
"""Engine + session factory.

Single-process SQLite. `init_db()` creates all P1 tables idempotently;
no Alembic in P1 (schema is fixed). Tests pass an in-memory URL.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.models import Base


def make_engine(db_path: Path | str) -> Engine:
    if isinstance(db_path, Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{db_path}"
    else:
        url = db_path
    engine = create_engine(url, future=True)

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return engine


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
```

- [ ] **Step 2: Add fixtures to `tests/conftest.py`**

```python
# tests/conftest.py
"""Pytest fixtures shared across the test tree."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.db import init_db, make_engine, make_session_factory


@pytest.fixture
def engine():
    eng = make_engine("sqlite:///:memory:")
    init_db(eng)
    return eng


@pytest.fixture
def session_factory(engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def session(session_factory) -> Iterator[Session]:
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
```

- [ ] **Step 3: Smoke-test the fixtures**

```python
# tests/unit/test_models.py — append
def test_session_fixture_works(session):
    assert session.query.__name__ == "query"  # cheap smoke
```

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest tests/unit -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/db.py tests/conftest.py tests/unit/test_models.py
git commit -m "feat(db): engine + session factory with foreign-keys pragma"
```

---

## Task 6: State machine

**Files:**
- Create: `src/agent_kanban/state_machine.py`
- Create: `tests/unit/test_state_machine.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_state_machine.py
import pytest

from agent_kanban.state_machine import (
    STATES,
    InvalidTransition,
    advance,
    next_stage_for,
    stage_for_state,
)


def test_states_match_spec():
    assert STATES == (
        "TODO",
        "IN_PROGRESS",
        "CODE_REVIEW",
        "TESTING",
        "READY_TO_SHIP",
        "COMPLETED",
        "ARCHIVED",
    )


def test_happy_path():
    assert advance("TODO", "passed") == "IN_PROGRESS"
    assert advance("IN_PROGRESS", "passed") == "CODE_REVIEW"
    assert advance("CODE_REVIEW", "passed") == "TESTING"
    assert advance("TESTING", "passed") == "READY_TO_SHIP"
    assert advance("READY_TO_SHIP", "merged") == "COMPLETED"


def test_failure_keeps_state():
    # The runner sets needs_attention; state itself does not move on fail.
    assert advance("CODE_REVIEW", "failed") == "CODE_REVIEW"
    assert advance("TESTING", "inconclusive") == "TESTING"


def test_invalid_transition_raises():
    with pytest.raises(InvalidTransition):
        advance("COMPLETED", "passed")
    with pytest.raises(InvalidTransition):
        advance("TODO", "merged")


def test_stage_for_state():
    assert stage_for_state("IN_PROGRESS") == "code"
    assert stage_for_state("CODE_REVIEW") == "review"
    assert stage_for_state("TESTING") == "test"
    assert stage_for_state("TODO") is None
    assert stage_for_state("READY_TO_SHIP") is None


def test_next_stage_for():
    assert next_stage_for("code") == "review"
    assert next_stage_for("review") == "test"
    assert next_stage_for("test") is None
```

- [ ] **Step 2: Implement `src/agent_kanban/state_machine.py`**

```python
"""Task state machine.

States are stored as TEXT on tasks.state. needs_attention is orthogonal —
managed by the runner, not by this module. ARCHIVED is reached only via
explicit user discard, never by automatic transition.
"""
from __future__ import annotations

from typing import Literal

STATES: tuple[str, ...] = (
    "TODO",
    "IN_PROGRESS",
    "CODE_REVIEW",
    "TESTING",
    "READY_TO_SHIP",
    "COMPLETED",
    "ARCHIVED",
)

Verdict = Literal["passed", "failed", "inconclusive", "merged", "closed_unmerged"]
Stage = Literal["code", "review", "test"]

_PASS_FORWARD: dict[str, str] = {
    "TODO": "IN_PROGRESS",
    "IN_PROGRESS": "CODE_REVIEW",
    "CODE_REVIEW": "TESTING",
    "TESTING": "READY_TO_SHIP",
}

_STATE_TO_STAGE: dict[str, Stage | None] = {
    "TODO": None,
    "IN_PROGRESS": "code",
    "CODE_REVIEW": "review",
    "TESTING": "test",
    "READY_TO_SHIP": None,
    "COMPLETED": None,
    "ARCHIVED": None,
}

_NEXT_STAGE: dict[Stage, Stage | None] = {
    "code": "review",
    "review": "test",
    "test": None,
}


class InvalidTransition(Exception):
    """Raised when a state+verdict pair has no defined transition."""


def advance(state: str, verdict: Verdict) -> str:
    """Compute the next state. failed/inconclusive keep the state."""
    if verdict in ("failed", "inconclusive"):
        if state in _PASS_FORWARD or state == "TODO":
            return state
        raise InvalidTransition(f"cannot fail from {state}")
    if verdict == "passed":
        try:
            return _PASS_FORWARD[state]
        except KeyError as e:
            raise InvalidTransition(f"cannot pass from {state}") from e
    if verdict == "merged":
        if state == "READY_TO_SHIP":
            return "COMPLETED"
        raise InvalidTransition(f"merged only valid from READY_TO_SHIP, got {state}")
    if verdict == "closed_unmerged":
        # Caller sets needs_attention; state stays.
        return state
    raise InvalidTransition(f"unknown verdict {verdict!r}")


def stage_for_state(state: str) -> Stage | None:
    return _STATE_TO_STAGE.get(state)


def next_stage_for(stage: Stage) -> Stage | None:
    return _NEXT_STAGE[stage]
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_state_machine.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/state_machine.py tests/unit/test_state_machine.py
git commit -m "feat(state): task state machine with explicit verdict mapping"
```

---

## Task 7: Verdict parser

**Files:**
- Create: `src/agent_kanban/verdict.py`
- Create: `tests/unit/test_verdict.py`

The runner regex-matches the agent's `RESULT: PASS — <summary>` line in the last 50 lines of stdout. Permissive on dash style (em-dash, en-dash, double-hyphen, single-hyphen) since agents are inconsistent.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_verdict.py
from agent_kanban.verdict import parse_verdict


def test_pass_em_dash():
    v = parse_verdict("noise\nRESULT: PASS — implemented and committed", exit_code=0)
    assert v.status == "passed"
    assert v.summary == "implemented and committed"


def test_fail_double_hyphen():
    v = parse_verdict("ohno\nRESULT: FAIL -- tests broken", exit_code=1)
    assert v.status == "failed"
    assert v.summary == "tests broken"


def test_fail_en_dash():
    v = parse_verdict("RESULT: FAIL – flaky", exit_code=2)
    assert v.status == "failed"


def test_inconclusive_when_no_marker():
    v = parse_verdict("just a wall of logs\nno marker\n", exit_code=0)
    assert v.status == "inconclusive"
    assert "no RESULT line" in v.summary.lower()


def test_inconclusive_when_marker_too_far_back():
    earlier = "RESULT: PASS — ok\n"
    noise = "\n".join([f"line {i}" for i in range(80)])
    v = parse_verdict(earlier + noise, exit_code=0)
    assert v.status == "inconclusive"  # Only last 50 lines are scanned


def test_uses_last_marker_when_multiple():
    text = "RESULT: PASS — first\n" + "x\n" * 5 + "RESULT: FAIL — second"
    v = parse_verdict(text, exit_code=1)
    assert v.status == "failed"
    assert v.summary == "second"
```

- [ ] **Step 2: Implement `src/agent_kanban/verdict.py`**

```python
"""Parse the agent's RESULT line out of stdout.

Convention is enforced by the prompt template (see prompts.py); the runner is
defensive and treats malformed/missing markers as 'inconclusive', which the
runner then routes to needs_attention=true.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_RESULT_RE = re.compile(r"^RESULT:\s+(PASS|FAIL)\s*[—–\-]+\s*(.+?)\s*$")
_TAIL_LINES = 50


@dataclass(frozen=True)
class StageVerdict:
    status: Literal["passed", "failed", "inconclusive"]
    summary: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    commit_sha: str | None = None


def parse_verdict(stdout: str, exit_code: int) -> StageVerdict:
    lines = stdout.splitlines()
    tail = lines[-_TAIL_LINES:]
    last_match: re.Match[str] | None = None
    for line in tail:
        m = _RESULT_RE.match(line)
        if m:
            last_match = m
    if last_match is None:
        return StageVerdict(
            status="inconclusive",
            summary=f"no RESULT line found in last {_TAIL_LINES} lines (exit={exit_code})",
        )
    verb, summary = last_match.group(1), last_match.group(2)
    return StageVerdict(
        status="passed" if verb == "PASS" else "failed",
        summary=summary,
    )
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_verdict.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/verdict.py tests/unit/test_verdict.py
git commit -m "feat(verdict): parse agent RESULT line with permissive dash forms"
```

---

## Task 8: Stage prompt templates

**Files:**
- Create: `src/agent_kanban/prompts.py`
- Create: `tests/unit/test_prompts.py`

`build_prompt(stage, task, prior_runs, retry_notes)` produces the full prompt text. Prior-stage context is selected per the spec table:

| Stage | Includes |
|---|---|
| code   | (none) |
| review | code's verdict_summary, commit_sha, files-changed list |
| test   | code's verdict_summary + files changed; review's verdict_summary |

When `retry_notes` is non-empty (set on retry from `needs_attention`), they are appended as a "Reviewer notes from human" block.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_prompts.py
import pytest

from agent_kanban.prompts import build_prompt


@pytest.fixture
def task_dict():
    return {
        "title": "Add dark mode",
        "description": "User wants a toggle in settings.",
        "worktree_path": "/tmp/wt/01HZ",
        "base_branch": "main",
    }


def test_code_prompt_has_no_prior_context(task_dict):
    p = build_prompt(stage="code", task=task_dict, prior_runs={}, retry_notes=None)
    assert "Add dark mode" in p
    assert "Code agent's report" not in p
    assert "RESULT: PASS" in p


def test_review_prompt_has_code_summary_and_files(task_dict):
    prior = {
        "code": {
            "verdict_summary": "implemented + committed",
            "commit_sha": "abc1234",
            "files_changed": ["src/ui/Settings.tsx", "src/theme.ts"],
        }
    }
    p = build_prompt(stage="review", task=task_dict, prior_runs=prior, retry_notes=None)
    assert "implemented + committed" in p
    assert "abc1234" in p
    assert "src/ui/Settings.tsx" in p


def test_test_prompt_has_both_summaries(task_dict):
    prior = {
        "code": {"verdict_summary": "code summary", "commit_sha": "abc", "files_changed": []},
        "review": {"verdict_summary": "review summary"},
    }
    p = build_prompt(stage="test", task=task_dict, prior_runs=prior, retry_notes=None)
    assert "code summary" in p
    assert "review summary" in p


def test_retry_notes_appended(task_dict):
    p = build_prompt(stage="code", task=task_dict, prior_runs={}, retry_notes="please add tests")
    assert "Reviewer notes from human" in p
    assert "please add tests" in p
```

- [ ] **Step 2: Implement `src/agent_kanban/prompts.py`**

```python
"""Stage prompt templates and prior-context assembly."""
from __future__ import annotations

from typing import Any, Literal

Stage = Literal["code", "review", "test"]

_RESULT_INSTRUCTION = (
    "Conclude with EXACTLY one final line: "
    "`RESULT: PASS — <one-line summary>` or `RESULT: FAIL — <reason>`. "
    "Anything else will be treated as failure."
)

_CODE = """\
You are implementing a feature in the current git worktree.

Task: {title}
Description: {description}

The current directory is a fresh git worktree at {worktree_path}, branched
from {base_branch}. Implement the feature, run any local lints, and commit
your work to the current branch.

{result_instruction}
"""

_REVIEW = """\
You are reviewing the diff produced by another agent for the same task.

Task: {title}
Description: {description}

Code agent's report: {code_summary}
Code commit: {code_sha}
Files changed:
{files_changed}

Review `git diff {base_branch}..HEAD`. Look for correctness, security,
clarity, missing tests, missing edge cases, and adherence to the project's
existing patterns.

{result_instruction}
"""

_TEST = """\
You are validating the change made for this task.

Task: {title}
Description: {description}

Code agent's report: {code_summary}
Review agent's report: {review_summary}

Step 1 — write tests for the change and run them.
Step 2 — exercise the feature end-to-end (CLI / HTTP / browser as appropriate).

{result_instruction}
"""


def _format_files(files: list[str]) -> str:
    return "\n".join(f"  - {f}" for f in files) if files else "  (none reported)"


def build_prompt(
    *,
    stage: Stage,
    task: dict[str, Any],
    prior_runs: dict[str, dict[str, Any]],
    retry_notes: str | None,
) -> str:
    common = {
        "title": task["title"],
        "description": task.get("description", "") or "(no description)",
        "worktree_path": task["worktree_path"],
        "base_branch": task["base_branch"],
        "result_instruction": _RESULT_INSTRUCTION,
    }
    if stage == "code":
        body = _CODE.format(**common)
    elif stage == "review":
        code = prior_runs["code"]
        body = _REVIEW.format(
            **common,
            code_summary=code["verdict_summary"],
            code_sha=code["commit_sha"],
            files_changed=_format_files(code.get("files_changed", [])),
        )
    elif stage == "test":
        code = prior_runs["code"]
        review = prior_runs["review"]
        body = _TEST.format(
            **common,
            code_summary=code["verdict_summary"],
            review_summary=review["verdict_summary"],
        )
    else:  # pragma: no cover - exhaustiveness guard
        raise ValueError(f"unknown stage {stage!r}")

    if retry_notes:
        body += "\n\n=== Reviewer notes from human ===\n" + retry_notes.strip() + "\n"
    return body
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_prompts.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/prompts.py tests/unit/test_prompts.py
git commit -m "feat(prompts): stage templates with prior-context assembly"
```

---

## Task 9: Event emitter

**Files:**
- Create: `src/agent_kanban/events.py`
- Create: `tests/unit/test_events.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_events.py
import json

from agent_kanban.events import emit_event
from agent_kanban.models import Event, Repo, Task


def _seed_task(session) -> Task:
    repo = Repo(name="r", path="/", default_base_branch="main", github_remote="o/r")
    session.add(repo)
    session.flush()
    task = Task(
        id="01H",
        title="t",
        description="",
        repo_id=repo.id,
        base_branch="main",
        branch_name="agent/01H",
        worktree_path="/tmp/01H",
        code_agent="claude",
        review_agent="codex",
        test_agent="claude",
        state="TODO",
    )
    session.add(task)
    session.flush()
    return task


def test_emit_writes_event_with_json_payload(session):
    task = _seed_task(session)
    emit_event(session, kind="task.created", task_id=task.id, payload={"who": "user"})
    session.flush()
    rows = session.query(Event).all()
    assert len(rows) == 1
    assert rows[0].kind == "task.created"
    assert json.loads(rows[0].payload_json) == {"who": "user"}


def test_emit_without_task(session):
    emit_event(session, kind="system.startup", payload={"version": "0.1.0"})
    session.flush()
    rows = session.query(Event).all()
    assert rows[0].task_id is None
```

- [ ] **Step 2: Implement `src/agent_kanban/events.py`**

```python
"""Append events to the audit log.

Callers must commit the session themselves; this is a fire-and-forget helper
that adds a row.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from agent_kanban.models import Event


def emit_event(
    session: Session,
    *,
    kind: str,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> Event:
    evt = Event(
        task_id=task_id,
        kind=kind,
        payload_json=json.dumps(payload or {}, default=str),
    )
    session.add(evt)
    return evt
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_events.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/events.py tests/unit/test_events.py
git commit -m "feat(events): JSON-payload emit_event helper"
```

---

## Task 10: GitHub CLI wrapper

**Files:**
- Create: `src/agent_kanban/git_ops/__init__.py` (empty)
- Create: `src/agent_kanban/git_ops/github.py`
- Create: `tests/integration/test_github.py`

We shell out to `gh` rather than depending on PyGithub — the user already authenticates via `gh auth login`, so reusing it avoids a second token path.

- [ ] **Step 1: Write the failing test**

```python
# tests/integration/test_github.py
import json
from unittest.mock import patch

import pytest

from agent_kanban.git_ops.github import (
    GhError,
    gh_pr_create,
    gh_pr_view,
    parse_github_remote,
)


def test_parse_github_remote_https():
    assert parse_github_remote("https://github.com/foo/bar.git") == "foo/bar"


def test_parse_github_remote_ssh():
    assert parse_github_remote("git@github.com:foo/bar.git") == "foo/bar"


def test_parse_github_remote_no_dotgit():
    assert parse_github_remote("https://github.com/foo/bar") == "foo/bar"


def test_parse_github_remote_invalid():
    with pytest.raises(ValueError):
        parse_github_remote("https://gitlab.com/foo/bar")


def test_gh_pr_view_parses_json():
    fake = {"state": "MERGED", "mergedAt": "2026-05-09T01:00:00Z", "url": "x"}
    with patch("agent_kanban.git_ops.github._run") as run:
        run.return_value = (0, json.dumps(fake), "")
        result = gh_pr_view("https://github.com/foo/bar/pull/1")
    assert result["state"] == "MERGED"


def test_gh_pr_view_raises_on_nonzero():
    with patch("agent_kanban.git_ops.github._run") as run:
        run.return_value = (1, "", "boom")
        with pytest.raises(GhError):
            gh_pr_view("https://github.com/foo/bar/pull/1")


def test_gh_pr_create_returns_url(tmp_path):
    with patch("agent_kanban.git_ops.github._run") as run:
        run.return_value = (0, "https://github.com/foo/bar/pull/42\n", "")
        url = gh_pr_create(
            cwd=tmp_path,
            base="main",
            head="agent/01H",
            title="t",
            body="b",
        )
    assert url == "https://github.com/foo/bar/pull/42"
```

- [ ] **Step 2: Implement `src/agent_kanban/git_ops/github.py`**

```python
"""Thin wrapper around the `gh` CLI.

We never import a Python GitHub client; gh handles auth via the user's
existing `gh auth login` and is the single source of truth.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

_REMOTE_HTTPS = re.compile(r"^https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$")
_REMOTE_SSH = re.compile(r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?$")


class GhError(RuntimeError):
    """Non-zero exit from the gh CLI."""


def _run(argv: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    proc = subprocess.run(
        argv, cwd=cwd, capture_output=True, text=True, check=False
    )
    return proc.returncode, proc.stdout, proc.stderr


def parse_github_remote(remote_url: str) -> str:
    """Return 'owner/repo' for any github.com remote, raising for non-github."""
    for rx in (_REMOTE_HTTPS, _REMOTE_SSH):
        m = rx.match(remote_url.strip())
        if m:
            return f"{m.group(1)}/{m.group(2)}"
    raise ValueError(f"not a github.com remote: {remote_url!r}")


def gh_auth_status() -> bool:
    code, _, _ = _run(["gh", "auth", "status"])
    return code == 0


def gh_pr_view(pr_url: str) -> dict[str, Any]:
    code, out, err = _run([
        "gh", "pr", "view", pr_url,
        "--json", "state,mergedAt,closedAt,reviewDecision,number,url",
    ])
    if code != 0:
        raise GhError(f"gh pr view failed: {err.strip()}")
    return json.loads(out)


def gh_pr_create(
    *, cwd: Path, base: str, head: str, title: str, body: str
) -> str:
    code, out, err = _run(
        ["gh", "pr", "create", "--base", base, "--head", head,
         "--title", title, "--body", body],
        cwd=cwd,
    )
    if code != 0:
        raise GhError(f"gh pr create failed: {err.strip()}")
    return out.strip().splitlines()[-1]
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_github.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/git_ops tests/integration/test_github.py
git commit -m "feat(github): gh CLI wrapper with remote URL parsing"
```

---

## Task 11: Worktree manager

**Files:**
- Create: `src/agent_kanban/git_ops/worktree.py`
- Create: `tests/integration/test_worktree.py`
- Modify: `tests/conftest.py` (add `tmp_repo` fixture)

The worktree manager wraps `git worktree add/remove` and computes paths. Tests use a real `git` binary against a temp repo.

- [ ] **Step 1: Add `tmp_repo` fixture to `tests/conftest.py`**

```python
# tests/conftest.py — append
import subprocess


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
```

- [ ] **Step 2: Write the failing test**

```python
# tests/integration/test_worktree.py
import subprocess
from pathlib import Path

import pytest

from agent_kanban.git_ops.worktree import WorktreeManager


def test_create_worktree_at_expected_path(tmp_repo: Path, tmp_path: Path):
    root = tmp_path / "wt-root"
    mgr = WorktreeManager(worktree_root=root)
    wt = mgr.create(repo_path=tmp_repo, repo_name="myrepo", task_id="01H", base_branch="main")
    assert wt == root / "myrepo" / "01H"
    assert (wt / ".git").exists()
    assert (wt / "README.md").exists()
    branches = subprocess.check_output(
        ["git", "branch", "--list", "agent/01H"], cwd=wt, text=True
    )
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
```

- [ ] **Step 3: Implement `src/agent_kanban/git_ops/worktree.py`**

```python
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

    def create(
        self, *, repo_path: Path, repo_name: str, task_id: str, base_branch: str
    ) -> Path:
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
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise WorktreeError(f"rev-parse failed: {proc.stderr}")
        return proc.stdout.strip()

    def files_changed(self, *, worktree_path: Path, base_branch: str) -> list[str]:
        proc = subprocess.run(
            ["git", "-C", str(worktree_path), "diff", "--name-only", f"{base_branch}..HEAD"],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise WorktreeError(f"diff failed: {proc.stderr}")
        return [line for line in proc.stdout.splitlines() if line.strip()]

    def push_branch(self, *, worktree_path: Path) -> None:
        proc = subprocess.run(
            ["git", "-C", str(worktree_path), "push", "-u", "origin", "HEAD"],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise WorktreeError(f"push failed: {proc.stderr.strip()}")
```

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_worktree.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/git_ops/worktree.py tests/integration/test_worktree.py tests/conftest.py
git commit -m "feat(worktree): WorktreeManager with create/remove/diff helpers"
```

---

## Task 12: Agent adapter protocol

**Files:**
- Create: `src/agent_kanban/agents/__init__.py` (empty)
- Create: `src/agent_kanban/agents/protocol.py`

- [ ] **Step 1: Implement protocol module**

```python
"""Agent adapter protocol.

Each adapter knows how to spawn its CLI and parse its output. The runner
treats them generically.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from agent_kanban.verdict import StageVerdict


class AgentAdapter(Protocol):
    name: str

    def build_command(self, prompt: str, cwd: Path) -> list[str]:
        """Return argv to spawn. cwd is the worktree path."""
        ...

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        """Extract status/summary/tokens/cost/sha from CLI output."""
        ...
```

- [ ] **Step 2: Commit**

```bash
git add src/agent_kanban/agents
git commit -m "feat(agents): AgentAdapter protocol"
```

---

## Task 13: Three concrete adapters + registry

**Files:**
- Create: `src/agent_kanban/agents/claude.py`
- Create: `src/agent_kanban/agents/codex.py`
- Create: `src/agent_kanban/agents/opencode.py`
- Create: `src/agent_kanban/agents/registry.py`
- Create: `tests/unit/test_adapters.py`

For P1, every adapter delegates to `agent_kanban.verdict.parse_verdict()` for the status/summary fields and leaves tokens/cost as `None`. Per spec section 14 open question #1, structured token/cost extraction is a follow-up.

The exact CLI invocation for each agent's headless mode comes from `AgentBinaryConfig.binary` + `extra_args` plus a known per-agent flag for headless prompt input. **These flags are based on each CLI's documented non-interactive mode as of the spec date; if a CLI's flags shift, the adapter is the single place that updates.**

- [ ] **Step 1: Implement `src/agent_kanban/agents/claude.py`**

```python
"""Claude Code CLI adapter.

Headless invocation: `claude --permission-mode bypassPermissions -p <prompt>`.
The -p / --print flag puts Claude Code into headless print mode.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agent_kanban.config import AgentBinaryConfig
from agent_kanban.verdict import StageVerdict, parse_verdict


@dataclass
class ClaudeAdapter:
    config: AgentBinaryConfig
    name: str = "claude"

    def build_command(self, prompt: str, cwd: Path) -> list[str]:
        return [self.config.binary, *self.config.extra_args, "-p", prompt]

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        return parse_verdict(stdout, exit_code)
```

- [ ] **Step 2: Implement `src/agent_kanban/agents/codex.py`**

```python
"""Codex CLI adapter.

Headless invocation: `codex exec <prompt>`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agent_kanban.config import AgentBinaryConfig
from agent_kanban.verdict import StageVerdict, parse_verdict


@dataclass
class CodexAdapter:
    config: AgentBinaryConfig
    name: str = "codex"

    def build_command(self, prompt: str, cwd: Path) -> list[str]:
        return [self.config.binary, *self.config.extra_args, "exec", prompt]

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        return parse_verdict(stdout, exit_code)
```

- [ ] **Step 3: Implement `src/agent_kanban/agents/opencode.py`**

```python
"""OpenCode CLI adapter.

Headless invocation: `opencode run <prompt>`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agent_kanban.config import AgentBinaryConfig
from agent_kanban.verdict import StageVerdict, parse_verdict


@dataclass
class OpencodeAdapter:
    config: AgentBinaryConfig
    name: str = "opencode"

    def build_command(self, prompt: str, cwd: Path) -> list[str]:
        return [self.config.binary, *self.config.extra_args, "run", prompt]

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        return parse_verdict(stdout, exit_code)
```

- [ ] **Step 4: Implement `src/agent_kanban/agents/registry.py`**

```python
"""Adapter registry — single place that knows the name → class mapping."""
from __future__ import annotations

from agent_kanban.agents.claude import ClaudeAdapter
from agent_kanban.agents.codex import CodexAdapter
from agent_kanban.agents.opencode import OpencodeAdapter
from agent_kanban.agents.protocol import AgentAdapter
from agent_kanban.config import AgentsConfig


class UnknownAgent(KeyError):
    pass


def get_adapter(name: str, agents_config: AgentsConfig) -> AgentAdapter:
    if name == "claude":
        return ClaudeAdapter(config=agents_config.claude)
    if name == "codex":
        return CodexAdapter(config=agents_config.codex)
    if name == "opencode":
        return OpencodeAdapter(config=agents_config.opencode)
    raise UnknownAgent(name)
```

- [ ] **Step 5: Write tests**

```python
# tests/unit/test_adapters.py
from pathlib import Path

import pytest

from agent_kanban.agents.registry import UnknownAgent, get_adapter
from agent_kanban.config import AgentsConfig


def test_claude_command_includes_extra_args_and_prompt():
    cfg = AgentsConfig()
    a = get_adapter("claude", cfg)
    cmd = a.build_command("hi", Path("/tmp"))
    assert cmd[0] == "claude"
    assert "--permission-mode" in cmd
    assert "bypassPermissions" in cmd
    assert cmd[-2:] == ["-p", "hi"]


def test_codex_uses_exec_subcommand():
    cmd = get_adapter("codex", AgentsConfig()).build_command("hi", Path("/tmp"))
    assert cmd[0] == "codex"
    assert "exec" in cmd
    assert cmd[-1] == "hi"


def test_opencode_uses_run_subcommand():
    cmd = get_adapter("opencode", AgentsConfig()).build_command("hi", Path("/tmp"))
    assert cmd[0] == "opencode"
    assert "run" in cmd
    assert cmd[-1] == "hi"


def test_unknown_agent():
    with pytest.raises(UnknownAgent):
        get_adapter("nope", AgentsConfig())


def test_parse_verdict_delegates_correctly():
    a = get_adapter("claude", AgentsConfig())
    v = a.parse_verdict("RESULT: PASS — done", 0)
    assert v.status == "passed"
    assert v.summary == "done"
```

- [ ] **Step 6: Run, lint, commit**

```bash
.venv/bin/pytest tests/unit/test_adapters.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/agents tests/unit/test_adapters.py
git commit -m "feat(agents): claude/codex/opencode adapters + registry"
```

---

## Task 14: Pydantic API schemas

**Files:**
- Create: `src/agent_kanban/schemas.py`

These are the request/response shapes used by every API router. Keeping them in one module makes it easy to keep them in sync with the ORM and the frontend types.

- [ ] **Step 1: Implement `src/agent_kanban/schemas.py`**

```python
"""Pydantic schemas for API I/O."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Repos ---

class RepoCreate(BaseModel):
    name: str
    path: str
    default_code_agent: str | None = None
    default_review_agent: str | None = None
    default_test_agent: str | None = None


class RepoOut(_ORMBase):
    id: int
    name: str
    path: str
    default_base_branch: str
    github_remote: str
    default_code_agent: str | None
    default_review_agent: str | None
    default_test_agent: str | None
    created_at: datetime
    last_used_at: datetime | None
    last_validated_at: datetime | None


# --- Tasks ---

class TaskCreate(BaseModel):
    title: str
    description: str = ""
    repo_id: int
    base_branch: str | None = None  # falls back to repo default
    code_agent: str | None = None
    review_agent: str | None = None
    test_agent: str | None = None


class TaskOut(_ORMBase):
    id: str
    title: str
    description: str
    repo_id: int
    base_branch: str
    branch_name: str
    worktree_path: str
    code_agent: str
    review_agent: str
    test_agent: str
    state: str
    needs_attention: bool
    attention_reason: str | None
    pr_url: str | None
    pr_number: int | None
    created_at: datetime
    updated_at: datetime


class TaskRetry(BaseModel):
    notes: str = Field(default="", description="Appended to the next prompt")


# --- Stage runs ---

class StageRunOut(_ORMBase):
    id: int
    task_id: str
    stage: str
    agent: str
    status: str
    verdict_summary: str | None
    exit_code: int | None
    tokens_in: int | None
    tokens_out: int | None
    cost_usd: float | None
    commit_sha: str | None
    started_at: datetime
    finished_at: datetime | None
    log_path: str


# --- Events ---

class EventOut(_ORMBase):
    id: int
    task_id: str | None
    kind: str
    payload_json: str
    created_at: datetime


class HealthOut(BaseModel):
    status: str
    runner_queue_depth: int
    in_flight: int
```

- [ ] **Step 2: Commit (no tests yet — schemas are exercised by API tests in later tasks)**

```bash
.venv/bin/ruff format src/agent_kanban/schemas.py
git add src/agent_kanban/schemas.py
git commit -m "feat(schemas): Pydantic request/response models"
```

---

## Task 15: Repos API + repo validation

**Files:**
- Create: `src/agent_kanban/api/__init__.py` (empty)
- Create: `src/agent_kanban/api/deps.py`
- Create: `src/agent_kanban/api/repos.py`
- Create: `tests/integration/test_repos_api.py`
- Create: `src/agent_kanban/api/app.py` (skeleton — full lifespan added in Task 24)

- [ ] **Step 1: Implement `src/agent_kanban/api/deps.py`**

```python
"""FastAPI dependency providers."""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker


def get_session_factory(request: Request) -> sessionmaker[Session]:
    return request.app.state.session_factory


def get_session(
    factory: sessionmaker[Session] = Depends(get_session_factory),
) -> Iterator[Session]:
    s = factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def get_runner(request: Request):
    return request.app.state.runner


def get_config(request: Request):
    return request.app.state.config
```

- [ ] **Step 2: Implement `src/agent_kanban/api/repos.py`**

```python
"""Repos API: register, list, validate."""
from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_session
from agent_kanban.events import emit_event
from agent_kanban.git_ops.github import gh_auth_status, parse_github_remote
from agent_kanban.models import Repo
from agent_kanban.schemas import RepoCreate, RepoOut

router = APIRouter(prefix="/repos", tags=["repos"])


def _validate_repo(path: Path) -> tuple[str, str]:
    """Return (default_base_branch, github_remote) or raise HTTPException."""
    if not path.exists():
        raise HTTPException(400, f"path does not exist: {path}")
    if not (path / ".git").exists():
        raise HTTPException(400, f"not a git repo: {path}")
    proc = subprocess.run(
        ["git", "-C", str(path), "remote", "get-url", "origin"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise HTTPException(400, "no `origin` remote configured")
    try:
        slug = parse_github_remote(proc.stdout.strip())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    head = subprocess.run(
        ["git", "-C", str(path), "symbolic-ref", "refs/remotes/origin/HEAD"],
        capture_output=True, text=True,
    )
    if head.returncode != 0:
        raise HTTPException(
            400, "could not detect origin/HEAD — run `git remote set-head origin -a` in the repo"
        )
    base_branch = head.stdout.strip().rsplit("/", 1)[-1]
    if not gh_auth_status():
        raise HTTPException(400, "gh is not authenticated; run `gh auth login`")
    return base_branch, slug


@router.post("", response_model=RepoOut, status_code=status.HTTP_201_CREATED)
def create_repo(
    payload: RepoCreate, session: Session = Depends(get_session)
) -> Repo:
    path = Path(payload.path).expanduser().resolve()
    base_branch, slug = _validate_repo(path)
    if session.query(Repo).filter(Repo.name == payload.name).first():
        raise HTTPException(409, f"repo with name {payload.name!r} already registered")
    repo = Repo(
        name=payload.name,
        path=str(path),
        default_base_branch=base_branch,
        github_remote=slug,
        default_code_agent=payload.default_code_agent,
        default_review_agent=payload.default_review_agent,
        default_test_agent=payload.default_test_agent,
    )
    session.add(repo)
    session.flush()
    emit_event(session, kind="repo.registered", payload={"repo_id": repo.id, "name": repo.name})
    return repo


@router.get("", response_model=list[RepoOut])
def list_repos(session: Session = Depends(get_session)) -> list[Repo]:
    return session.query(Repo).order_by(Repo.created_at.desc()).all()


@router.get("/{repo_id}", response_model=RepoOut)
def get_repo(repo_id: int, session: Session = Depends(get_session)) -> Repo:
    repo = session.get(Repo, repo_id)
    if not repo:
        raise HTTPException(404, "repo not found")
    return repo
```

- [ ] **Step 3: Implement minimal `src/agent_kanban/api/app.py`** (will be expanded in Task 24)

```python
"""FastAPI app factory.

Full lifespan wiring (runner, scheduler) lives in Task 24. For now the app
exposes the routers we have and an in-memory session factory for tests.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from agent_kanban.api import repos as repos_router
from agent_kanban.config import AgentKanbanConfig, load_config
from agent_kanban.db import init_db, make_engine, make_session_factory


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cfg: AgentKanbanConfig = app.state.config or load_config()
    app.state.config = cfg
    engine = app.state.engine or make_engine(cfg.runtime.db_path)
    init_db(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    yield


def create_app(*, config: AgentKanbanConfig | None = None, engine=None) -> FastAPI:
    app = FastAPI(title="agent-kanban", lifespan=lifespan)
    app.state.config = config
    app.state.engine = engine
    app.include_router(repos_router.router)
    return app
```

- [ ] **Step 4: Add `client` fixture to `tests/conftest.py`**

```python
# tests/conftest.py — append
from fastapi.testclient import TestClient

from agent_kanban.api.app import create_app
from agent_kanban.config import AgentKanbanConfig


@pytest.fixture
def app(engine, tmp_path):
    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    cfg.runtime.log_dir.mkdir(parents=True, exist_ok=True)
    cfg.runtime.worktree_root = tmp_path / "wt-root"
    return create_app(config=cfg, engine=engine)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
```

- [ ] **Step 5: Write API tests** (use mocks for `_validate_repo` so tests don't require real git/gh)

```python
# tests/integration/test_repos_api.py
from unittest.mock import patch


def _patch_validate(base_branch="main", slug="o/r"):
    return patch(
        "agent_kanban.api.repos._validate_repo",
        return_value=(base_branch, slug),
    )


def test_create_repo_happy_path(client):
    with _patch_validate():
        r = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "mb"
    assert body["default_base_branch"] == "main"
    assert body["github_remote"] == "o/r"


def test_create_repo_duplicate_name_409(client):
    with _patch_validate():
        client.post("/repos", json={"name": "mb", "path": "/tmp/mb"})
        r = client.post("/repos", json={"name": "mb", "path": "/tmp/mb2"})
    assert r.status_code == 409


def test_list_and_get_repo(client):
    with _patch_validate():
        created = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"}).json()
    listing = client.get("/repos").json()
    assert len(listing) == 1
    fetched = client.get(f"/repos/{created['id']}").json()
    assert fetched["name"] == "mb"


def test_get_missing_404(client):
    assert client.get("/repos/999").status_code == 404
```

- [ ] **Step 6: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_repos_api.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/api tests/integration/test_repos_api.py tests/conftest.py
git commit -m "feat(api): repos router with path/git/gh validation"
```

---

## Task 16: Tasks API — create

**Files:**
- Create: `src/agent_kanban/api/tasks.py`
- Modify: `src/agent_kanban/api/app.py` (include tasks router)
- Create: `tests/fakes/__init__.py`, `tests/fakes/fake_runner.py`
- Modify: `tests/conftest.py` (use fake runner)
- Create: `tests/integration/test_tasks_api.py`

Task creation transitions to `IN_PROGRESS` and enqueues the code stage. To test the API in isolation, we inject a fake runner that captures `enqueue` calls.

- [ ] **Step 1: Implement fake runner for tests**

```python
# tests/fakes/__init__.py
```

```python
# tests/fakes/fake_runner.py
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FakeRunner:
    enqueued: list[tuple[str, str]] = field(default_factory=list)
    queue_depth: int = 0
    in_flight: int = 0

    async def enqueue(self, task_id: str, stage: str, retry_notes: str | None = None) -> None:
        self.enqueued.append((task_id, stage))
```

- [ ] **Step 2: Wire fake runner into the `app` fixture**

```python
# tests/conftest.py — modify the `app` fixture
from tests.fakes.fake_runner import FakeRunner


@pytest.fixture
def fake_runner():
    return FakeRunner()


@pytest.fixture
def app(engine, tmp_path, fake_runner):
    cfg = AgentKanbanConfig()
    cfg.runtime.log_dir = tmp_path / "logs"
    cfg.runtime.log_dir.mkdir(parents=True, exist_ok=True)
    cfg.runtime.worktree_root = tmp_path / "wt-root"
    app = create_app(config=cfg, engine=engine)
    app.state.runner = fake_runner
    return app
```

- [ ] **Step 3: Implement `src/agent_kanban/api/tasks.py`** (create endpoint only for now)

```python
"""Tasks API.

Creating a task transitions it directly to IN_PROGRESS (per spec § 5) and
enqueues the code stage with the runner.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_config, get_runner, get_session
from agent_kanban.config import AgentKanbanConfig
from agent_kanban.events import emit_event
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.models import Repo, Task
from agent_kanban.schemas import TaskCreate, TaskOut
from agent_kanban.ulid import new_ulid

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    session: Session = Depends(get_session),
    runner=Depends(get_runner),
    config: AgentKanbanConfig = Depends(get_config),
) -> Task:
    repo = session.get(Repo, payload.repo_id)
    if not repo:
        raise HTTPException(400, f"repo {payload.repo_id} not registered")

    task_id = new_ulid()
    code_agent = payload.code_agent or repo.default_code_agent or config.agents.default_code_agent
    review_agent = payload.review_agent or repo.default_review_agent or config.agents.default_review_agent
    test_agent = payload.test_agent or repo.default_test_agent or config.agents.default_test_agent

    mgr = WorktreeManager(worktree_root=Path(config.runtime.worktree_root))
    worktree_path = mgr.path_for(repo.name, task_id)

    task = Task(
        id=task_id,
        title=payload.title,
        description=payload.description,
        repo_id=repo.id,
        base_branch=payload.base_branch or repo.default_base_branch,
        branch_name=mgr.branch_for(task_id),
        worktree_path=str(worktree_path),
        code_agent=code_agent,
        review_agent=review_agent,
        test_agent=test_agent,
        state="IN_PROGRESS",
    )
    session.add(task)
    session.flush()
    emit_event(session, kind="task.created", task_id=task.id, payload={
        "title": task.title, "repo_id": repo.id,
    })
    session.commit()

    await runner.enqueue(task.id, "code")
    return task
```

- [ ] **Step 4: Wire router into `create_app`**

Edit `src/agent_kanban/api/app.py`:

```python
from agent_kanban.api import tasks as tasks_router  # add import

# inside create_app:
app.include_router(tasks_router.router)
```

- [ ] **Step 5: Write tests**

```python
# tests/integration/test_tasks_api.py
from unittest.mock import patch


def _make_repo(client) -> int:
    with patch("agent_kanban.api.repos._validate_repo", return_value=("main", "o/r")):
        r = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"})
    return r.json()["id"]


def test_create_task_starts_in_progress_and_enqueues(client, fake_runner):
    repo_id = _make_repo(client)
    r = client.post("/tasks", json={"title": "do thing", "repo_id": repo_id})
    assert r.status_code == 201
    body = r.json()
    assert body["state"] == "IN_PROGRESS"
    assert body["base_branch"] == "main"
    assert body["branch_name"].startswith("agent/")
    assert body["code_agent"] == "claude"
    assert fake_runner.enqueued == [(body["id"], "code")]


def test_create_task_unknown_repo_400(client):
    r = client.post("/tasks", json={"title": "x", "repo_id": 999})
    assert r.status_code == 400


def test_create_task_with_per_task_agent_overrides(client, fake_runner):
    repo_id = _make_repo(client)
    r = client.post("/tasks", json={
        "title": "x", "repo_id": repo_id,
        "code_agent": "codex", "review_agent": "claude", "test_agent": "opencode",
    })
    body = r.json()
    assert body["code_agent"] == "codex"
    assert body["review_agent"] == "claude"
    assert body["test_agent"] == "opencode"
```

- [ ] **Step 6: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_tasks_api.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/api tests/fakes tests/integration/test_tasks_api.py tests/conftest.py
git commit -m "feat(api): create task → IN_PROGRESS + enqueue code stage"
```

---

## Task 17: Tasks API — list, get, retry, discard

**Files:**
- Modify: `src/agent_kanban/api/tasks.py`
- Modify: `tests/integration/test_tasks_api.py`

- [ ] **Step 1: Add endpoints to tasks router**

Add to `src/agent_kanban/api/tasks.py`:

```python
from agent_kanban.schemas import TaskRetry


@router.get("", response_model=list[TaskOut])
def list_tasks(
    state: str | None = None,
    needs_attention: bool | None = None,
    session: Session = Depends(get_session),
) -> list[Task]:
    q = session.query(Task)
    if state:
        q = q.filter(Task.state == state)
    if needs_attention is not None:
        q = q.filter(Task.needs_attention == needs_attention)
    return q.order_by(Task.created_at.desc()).all()


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: str, session: Session = Depends(get_session)) -> Task:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    return task


@router.post("/{task_id}/retry", response_model=TaskOut)
async def retry_task(
    task_id: str,
    payload: TaskRetry,
    session: Session = Depends(get_session),
    runner=Depends(get_runner),
) -> Task:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if not task.needs_attention:
        raise HTTPException(409, "task does not need attention")

    # The stage to re-run is the one implied by the current state.
    from agent_kanban.state_machine import stage_for_state
    stage = stage_for_state(task.state)
    if stage is None:
        raise HTTPException(409, f"cannot retry from state {task.state}")

    task.needs_attention = False
    task.attention_reason = None
    emit_event(session, kind="task.retried", task_id=task.id, payload={
        "stage": stage, "notes": payload.notes,
    })
    session.commit()

    await runner.enqueue(task.id, stage, retry_notes=payload.notes or None)
    return task


@router.post("/{task_id}/discard", response_model=TaskOut)
def discard_task(
    task_id: str,
    session: Session = Depends(get_session),
    config: AgentKanbanConfig = Depends(get_config),
) -> Task:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if task.state in ("COMPLETED", "ARCHIVED"):
        raise HTTPException(409, f"task already {task.state}")
    repo = task.repo
    mgr = WorktreeManager(worktree_root=Path(config.runtime.worktree_root))
    mgr.remove(repo_path=Path(repo.path), repo_name=repo.name, task_id=task.id)
    task.state = "ARCHIVED"
    emit_event(session, kind="task.discarded", task_id=task.id)
    return task
```

- [ ] **Step 2: Update fake runner to accept `retry_notes`**

(Already accepted in fake — confirmed in Task 16 step 1.)

- [ ] **Step 3: Add tests**

```python
# tests/integration/test_tasks_api.py — append
from agent_kanban.models import Task


def test_list_tasks_filters(client, session):
    repo_id = _make_repo(client)
    a = client.post("/tasks", json={"title": "a", "repo_id": repo_id}).json()
    b = client.post("/tasks", json={"title": "b", "repo_id": repo_id}).json()
    # Mark b as needs_attention via the session (simulating runner)
    t = session.get(Task, b["id"])
    t.needs_attention = True
    session.commit()
    flagged = client.get("/tasks?needs_attention=true").json()
    assert len(flagged) == 1
    assert flagged[0]["id"] == b["id"]


def test_retry_clears_attention_and_enqueues(client, session, fake_runner):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()
    t = session.get(Task, task["id"])
    t.needs_attention = True
    t.attention_reason = "oops"
    session.commit()
    fake_runner.enqueued.clear()

    r = client.post(f"/tasks/{task['id']}/retry", json={"notes": "fix the bug"})
    assert r.status_code == 200
    assert r.json()["needs_attention"] is False
    assert fake_runner.enqueued == [(task["id"], "code")]


def test_retry_without_attention_409(client, session):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()
    r = client.post(f"/tasks/{task['id']}/retry", json={"notes": ""})
    assert r.status_code == 409


def test_discard_archives_and_removes_worktree(client, session, monkeypatch):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()

    called = {}
    from agent_kanban.git_ops import worktree as wt_mod

    def fake_remove(self, *, repo_path, repo_name, task_id):
        called["task_id"] = task_id

    monkeypatch.setattr(wt_mod.WorktreeManager, "remove", fake_remove)
    r = client.post(f"/tasks/{task['id']}/discard")
    assert r.status_code == 200
    assert r.json()["state"] == "ARCHIVED"
    assert called["task_id"] == task["id"]
```

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_tasks_api.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/api/tasks.py tests/integration/test_tasks_api.py
git commit -m "feat(api): tasks list/get/retry/discard endpoints"
```

---

## Task 18: Stage runs API + log file endpoint

**Files:**
- Create: `src/agent_kanban/api/stage_runs.py`
- Modify: `src/agent_kanban/api/app.py`
- Create: `tests/integration/test_stage_runs_api.py`

- [ ] **Step 1: Implement router**

```python
# src/agent_kanban/api/stage_runs.py
"""Stage runs API: per-task list, single-row fetch, log file download."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_session
from agent_kanban.models import StageRun, Task
from agent_kanban.schemas import StageRunOut

router = APIRouter(tags=["stage_runs"])


@router.get("/tasks/{task_id}/stage-runs", response_model=list[StageRunOut])
def list_for_task(task_id: str, session: Session = Depends(get_session)) -> list[StageRun]:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    return list(task.stage_runs)


@router.get("/stage-runs/{run_id}", response_model=StageRunOut)
def get_run(run_id: int, session: Session = Depends(get_session)) -> StageRun:
    run = session.get(StageRun, run_id)
    if not run:
        raise HTTPException(404, "stage run not found")
    return run


@router.get("/stage-runs/{run_id}/log", response_class=PlainTextResponse)
def get_log(run_id: int, session: Session = Depends(get_session)) -> str:
    run = session.get(StageRun, run_id)
    if not run:
        raise HTTPException(404, "stage run not found")
    p = Path(run.log_path)
    if not p.exists():
        return ""
    return p.read_text()
```

- [ ] **Step 2: Wire router** — add to `create_app`:

```python
from agent_kanban.api import stage_runs as stage_runs_router
# ...
app.include_router(stage_runs_router.router)
```

- [ ] **Step 3: Tests**

```python
# tests/integration/test_stage_runs_api.py
from agent_kanban.models import StageRun


def _make_task(client, session, **extras):
    from unittest.mock import patch
    with patch("agent_kanban.api.repos._validate_repo", return_value=("main", "o/r")):
        repo_id = client.post("/repos", json={"name": "mb", "path": "/tmp/mb"}).json()["id"]
    return client.post("/tasks", json={"title": "x", "repo_id": repo_id, **extras}).json()


def test_list_runs_for_task(client, session, tmp_path):
    task = _make_task(client, session)
    log = tmp_path / "r1.log"
    log.write_text("hello logs")
    run = StageRun(
        task_id=task["id"], stage="code", agent="claude", status="passed",
        prompt="p", log_path=str(log), verdict_summary="ok",
    )
    session.add(run)
    session.commit()

    r = client.get(f"/tasks/{task['id']}/stage-runs")
    assert r.status_code == 200
    assert r.json()[0]["status"] == "passed"

    r = client.get(f"/stage-runs/{run.id}/log")
    assert r.text == "hello logs"
```

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_stage_runs_api.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/api/stage_runs.py src/agent_kanban/api/app.py tests/integration/test_stage_runs_api.py
git commit -m "feat(api): stage runs endpoints + log file download"
```

---

## Task 19: Events API

**Files:**
- Create: `src/agent_kanban/api/events.py`
- Modify: `src/agent_kanban/api/app.py`

- [ ] **Step 1: Implement router**

```python
# src/agent_kanban/api/events.py
"""Per-task event timeline."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_session
from agent_kanban.models import Event, Task
from agent_kanban.schemas import EventOut

router = APIRouter(tags=["events"])


@router.get("/tasks/{task_id}/events", response_model=list[EventOut])
def list_events(task_id: str, session: Session = Depends(get_session)) -> list[Event]:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    return (
        session.query(Event)
        .filter(Event.task_id == task_id)
        .order_by(Event.id.asc())
        .all()
    )
```

- [ ] **Step 2: Wire router** — add to `create_app`:

```python
from agent_kanban.api import events as events_router
app.include_router(events_router.router)
```

- [ ] **Step 3: Quick test**

Add to `tests/integration/test_tasks_api.py`:

```python
def test_events_includes_task_created(client):
    repo_id = _make_repo(client)
    task = client.post("/tasks", json={"title": "x", "repo_id": repo_id}).json()
    r = client.get(f"/tasks/{task['id']}/events")
    kinds = [e["kind"] for e in r.json()]
    assert "task.created" in kinds
```

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/api/events.py src/agent_kanban/api/app.py tests/integration/test_tasks_api.py
git commit -m "feat(api): per-task events timeline"
```

---

## Task 20: SSE log stream endpoint

**Files:**
- Create: `src/agent_kanban/api/sse.py`
- Modify: `src/agent_kanban/runner.py` will publish to a shared in-memory broker (Task 21 will create the runner; for now we sketch a `LogBroker` here so the route compiles)
- Create: `src/agent_kanban/log_broker.py`
- Modify: `src/agent_kanban/api/app.py`

The broker holds per-stage-run async queues. Subscribers iterate a queue; the runner publishes each stdout/stderr line as it streams. On stage finish, the broker publishes a sentinel and closes.

- [ ] **Step 1: Implement `src/agent_kanban/log_broker.py`**

```python
"""In-memory pub/sub for live stage-run log streaming.

Multiple subscribers may attach to one stage run; each gets its own queue
that receives lines in order. The runner calls publish() once per line and
finalize() when the stage finishes.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict


class LogBroker:
    _SENTINEL = object()

    def __init__(self) -> None:
        self._subs: dict[int, list[asyncio.Queue]] = defaultdict(list)
        self._closed: set[int] = set()

    async def subscribe(self, run_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subs[run_id].append(q)
        if run_id in self._closed:
            await q.put(self._SENTINEL)
        return q

    def publish(self, run_id: int, line: str) -> None:
        for q in self._subs.get(run_id, []):
            q.put_nowait(line)

    def finalize(self, run_id: int) -> None:
        self._closed.add(run_id)
        for q in self._subs.get(run_id, []):
            q.put_nowait(self._SENTINEL)

    @classmethod
    def is_sentinel(cls, item: object) -> bool:
        return item is cls._SENTINEL
```

- [ ] **Step 2: Implement `src/agent_kanban/api/sse.py`**

```python
"""SSE endpoint streaming live log lines for an in-flight stage run."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from agent_kanban.api.deps import get_session
from agent_kanban.log_broker import LogBroker
from agent_kanban.models import StageRun

router = APIRouter(tags=["sse"])


def _broker(request: Request) -> LogBroker:
    return request.app.state.log_broker


@router.get("/sse/stage-runs/{run_id}/log")
async def stream_log(
    run_id: int,
    request: Request,
    session: Session = Depends(get_session),
):
    if not session.get(StageRun, run_id):
        raise HTTPException(404, "stage run not found")
    broker = _broker(request)

    async def _gen():
        q = await broker.subscribe(run_id)
        while True:
            if await request.is_disconnected():
                break
            item = await q.get()
            if LogBroker.is_sentinel(item):
                yield {"event": "end", "data": ""}
                break
            yield {"event": "line", "data": item}

    return EventSourceResponse(_gen())
```

- [ ] **Step 3: Wire broker + router into `create_app`**

```python
from agent_kanban.api import sse as sse_router
from agent_kanban.log_broker import LogBroker

# inside create_app, after include_router calls:
app.include_router(sse_router.router)

# inside lifespan, before yield:
app.state.log_broker = LogBroker()
```

- [ ] **Step 4: Test (basic — full integration in Task 25's e2e test)**

```python
# tests/integration/test_sse.py
import asyncio


def test_sse_404_for_unknown_run(client):
    r = client.get("/sse/stage-runs/9999/log")
    assert r.status_code == 404


def test_sse_streams_lines(app, client, session):
    from agent_kanban.models import Repo, StageRun, Task
    repo = Repo(name="r", path="/", default_base_branch="main", github_remote="o/r")
    session.add(repo); session.flush()
    task = Task(
        id="01H", title="t", description="", repo_id=repo.id,
        base_branch="main", branch_name="agent/01H", worktree_path="/tmp",
        code_agent="claude", review_agent="codex", test_agent="claude",
        state="IN_PROGRESS",
    )
    session.add(task); session.flush()
    run = StageRun(task_id=task.id, stage="code", agent="claude",
                   status="running", prompt="", log_path="/tmp/x")
    session.add(run); session.commit()

    broker = app.state.log_broker

    async def producer():
        await asyncio.sleep(0.05)
        broker.publish(run.id, "first line")
        broker.publish(run.id, "second line")
        broker.finalize(run.id)

    # TestClient is sync; use httpx ASGI directly via stream_lines for SSE.
    # Simpler: run the producer in a thread and consume with .stream().
    import threading
    threading.Thread(target=lambda: asyncio.run(producer()), daemon=True).start()

    with client.stream("GET", f"/sse/stage-runs/{run.id}/log") as r:
        body = ""
        for chunk in r.iter_text():
            body += chunk
            if "end" in body:
                break
    assert "first line" in body
    assert "second line" in body
```

- [ ] **Step 5: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_sse.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/log_broker.py src/agent_kanban/api/sse.py src/agent_kanban/api/app.py tests/integration/test_sse.py
git commit -m "feat(sse): live log streaming via in-memory broker"
```

---

## Task 21: Runner service — core

**Files:**
- Create: `src/agent_kanban/runner.py`
- Create: `tests/fakes/fake_adapter.py`
- Create: `tests/integration/test_runner_integration.py`

The runner has:
- `enqueue(task_id, stage, retry_notes=None)` — `await`able from API handlers; pushes onto an asyncio queue.
- `run_forever()` — long-lived coroutine started in lifespan; pulls from queue, acquires semaphore, executes one stage in a child task.
- Each stage execution creates a `stage_runs` row, builds prompt from `prior_runs`, spawns subprocess via `asyncio.create_subprocess_exec`, streams stdout to a log file *and* the `LogBroker`, parses verdict, fills the row, then runs post-stage actions (Task 22).

This task implements the queue + subprocess plumbing + verdict persistence. Post-stage state transitions and PR-opening are split into Task 22 to keep this one bite-sized.

- [ ] **Step 1: Implement `src/agent_kanban/runner.py`** (core, post-stage stub)

```python
"""Background agent runner.

Single asyncio task drives a queue. Concurrency is bounded by a semaphore.
Stage execution is split into _execute_stage() (this task) and the post-stage
hook (Task 22).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.agents.protocol import AgentAdapter
from agent_kanban.agents.registry import get_adapter
from agent_kanban.config import AgentKanbanConfig
from agent_kanban.events import emit_event
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.log_broker import LogBroker
from agent_kanban.models import StageRun, Task
from agent_kanban.prompts import build_prompt
from agent_kanban.verdict import StageVerdict

log = logging.getLogger(__name__)


@dataclass
class _QueuedStage:
    task_id: str
    stage: str
    retry_notes: str | None


class RunnerService:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        config: AgentKanbanConfig,
        worktree_manager: WorktreeManager,
        log_broker: LogBroker,
        adapter_factory=get_adapter,
    ) -> None:
        self._sf = session_factory
        self._config = config
        self._wt = worktree_manager
        self._broker = log_broker
        self._adapter_factory = adapter_factory
        self._queue: asyncio.Queue[_QueuedStage] = asyncio.Queue()
        self._sem = asyncio.Semaphore(config.concurrency.max_parallel_stage_runs)
        self._in_flight = 0
        self._loop_task: asyncio.Task | None = None
        self._post_stage_hook = None  # Wired in Task 22

    @property
    def queue_depth(self) -> int:
        return self._queue.qsize()

    @property
    def in_flight(self) -> int:
        return self._in_flight

    async def enqueue(
        self, task_id: str, stage: str, retry_notes: str | None = None
    ) -> None:
        await self._queue.put(_QueuedStage(task_id, stage, retry_notes))

    async def run_forever(self) -> None:
        while True:
            item = await self._queue.get()
            asyncio.create_task(self._run_one(item))

    async def _run_one(self, item: _QueuedStage) -> None:
        async with self._sem:
            self._in_flight += 1
            try:
                await self._execute_stage(item)
            except Exception:
                log.exception("stage execution crashed for %s", item)
            finally:
                self._in_flight -= 1

    async def _execute_stage(self, item: _QueuedStage) -> None:
        # 1. Load task and ensure worktree
        with self._sf() as s:
            task = s.get(Task, item.task_id)
            if not task:
                log.warning("task %s missing", item.task_id)
                return
            agent_name = self._agent_for(task, item.stage)
            adapter = self._adapter_factory(agent_name, self._config.agents)
            await self._ensure_worktree(s, task)

            prior = self._gather_prior(s, task, item.stage)
            prompt = build_prompt(
                stage=item.stage,
                task={
                    "title": task.title,
                    "description": task.description,
                    "worktree_path": task.worktree_path,
                    "base_branch": task.base_branch,
                },
                prior_runs=prior,
                retry_notes=item.retry_notes,
            )

            log_path = self._log_path()
            run = StageRun(
                task_id=task.id, stage=item.stage, agent=agent_name,
                status="running", prompt=prompt, log_path=str(log_path),
                started_at=datetime.utcnow(),
            )
            s.add(run); s.flush()
            run_id = run.id
            emit_event(s, kind="stage.started", task_id=task.id, payload={
                "stage": item.stage, "agent": agent_name, "run_id": run_id,
            })
            s.commit()
            wt_path = Path(task.worktree_path)

        # 2. Spawn subprocess and stream output
        verdict, exit_code, stdout = await self._spawn(adapter, prompt, wt_path, run_id, log_path)

        # 3. Persist verdict + commit_sha + finalize broker
        with self._sf() as s:
            run = s.get(StageRun, run_id)
            run.status = verdict.status
            run.verdict_summary = verdict.summary
            run.exit_code = exit_code
            run.tokens_in = verdict.tokens_in
            run.tokens_out = verdict.tokens_out
            run.cost_usd = verdict.cost_usd
            run.finished_at = datetime.utcnow()
            try:
                run.commit_sha = self._wt.head_sha(wt_path)
            except Exception:
                run.commit_sha = None
            emit_event(s, kind=f"stage.{verdict.status}", task_id=run.task_id, payload={
                "stage": run.stage, "summary": verdict.summary, "run_id": run.id,
            })
            s.commit()
        self._broker.finalize(run_id)

        # 4. Post-stage actions (state transition, PR open) — wired in Task 22
        if self._post_stage_hook is not None:
            await self._post_stage_hook(run_id)

    # ---- helpers ----

    def _agent_for(self, task: Task, stage: str) -> str:
        return {"code": task.code_agent, "review": task.review_agent, "test": task.test_agent}[stage]

    async def _ensure_worktree(self, session: Session, task: Task) -> None:
        wt = Path(task.worktree_path)
        if wt.exists():
            return
        repo = task.repo
        await asyncio.to_thread(
            self._wt.create,
            repo_path=Path(repo.path),
            repo_name=repo.name,
            task_id=task.id,
            base_branch=task.base_branch,
        )

    def _gather_prior(
        self, session: Session, task: Task, stage: str
    ) -> dict[str, dict[str, Any]]:
        if stage == "code":
            return {}
        runs = sorted(task.stage_runs, key=lambda r: r.id)
        latest_passed = {}
        for r in runs:
            if r.status == "passed":
                latest_passed[r.stage] = r
        out: dict[str, dict[str, Any]] = {}
        if "code" in latest_passed:
            c = latest_passed["code"]
            out["code"] = {
                "verdict_summary": c.verdict_summary or "",
                "commit_sha": c.commit_sha or "",
                "files_changed": self._wt.files_changed(
                    worktree_path=Path(task.worktree_path),
                    base_branch=task.base_branch,
                ) if c.commit_sha else [],
            }
        if stage == "test" and "review" in latest_passed:
            r = latest_passed["review"]
            out["review"] = {"verdict_summary": r.verdict_summary or ""}
        return out

    def _log_path(self) -> Path:
        ts = datetime.utcnow().strftime("%Y%m%dT%H%M%S%f")
        d = Path(self._config.runtime.log_dir)
        d.mkdir(parents=True, exist_ok=True)
        return d / f"run-{ts}.log"

    async def _spawn(
        self,
        adapter: AgentAdapter,
        prompt: str,
        cwd: Path,
        run_id: int,
        log_path: Path,
    ) -> tuple[StageVerdict, int, str]:
        argv = adapter.build_command(prompt, cwd)
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        chunks: list[str] = []
        with log_path.open("w") as logfile:
            assert proc.stdout is not None
            async for raw in proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                logfile.write(line + "\n")
                logfile.flush()
                chunks.append(line)
                self._broker.publish(run_id, line)
        exit_code = await proc.wait()
        stdout = "\n".join(chunks)
        verdict = adapter.parse_verdict(stdout, exit_code)
        return verdict, exit_code, stdout

    async def shutdown(self) -> None:
        if self._loop_task is not None:
            self._loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loop_task
```

- [ ] **Step 2: Implement fake adapter** for runner tests

```python
# tests/fakes/fake_adapter.py
"""Adapter that runs `bash -c <script>` instead of a real CLI."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agent_kanban.verdict import StageVerdict, parse_verdict


@dataclass
class FakeAdapter:
    script: str
    name: str = "fake"

    def build_command(self, prompt: str, cwd: Path) -> list[str]:
        # prompt goes to stdin via env var so test scripts can inspect if needed
        return ["bash", "-c", self.script]

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        return parse_verdict(stdout, exit_code)


def fake_factory(script: str):
    def _factory(name: str, agents_config) -> FakeAdapter:
        return FakeAdapter(script=script, name=name)
    return _factory
```

- [ ] **Step 3: Integration test for runner core**

```python
# tests/integration/test_runner_integration.py
import asyncio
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
    session.add(repo); session.flush()
    task = Task(
        id="01H", title="t", description="", repo_id=repo.id,
        base_branch="main", branch_name="agent/01H",
        worktree_path=str(tmp_repo.parent / "wt" / "r" / "01H"),
        code_agent="fake", review_agent="fake", test_agent="fake",
        state="IN_PROGRESS",
    )
    session.add(task); session.commit()
    return task


async def test_execute_stage_creates_passed_run(runner, session, tmp_repo):
    task = _seed(session, tmp_repo)
    runner._wt.worktree_root = tmp_repo.parent / "wt"
    await runner._execute_stage(
        type(runner)._QueuedStage if False else __import__(  # noqa - dummy
            "agent_kanban.runner", fromlist=["_QueuedStage"]
        )._QueuedStage(task.id, "code", None)
    )
    runs = session.query(StageRun).all()
    assert len(runs) == 1
    assert runs[0].status == "passed"
    assert runs[0].verdict_summary == "done"
    assert Path(runs[0].log_path).read_text().count("hello world") == 1
```

(Note to engineer: the `_QueuedStage` import is awkward because it's an internal dataclass. Acceptable for one test; clean it up by exposing it if test count grows.)

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_runner_integration.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/runner.py tests/fakes/fake_adapter.py tests/integration/test_runner_integration.py
git commit -m "feat(runner): async queue + subprocess streaming to log + broker"
```

---

## Task 22: Runner service — post-stage actions

**Files:**
- Modify: `src/agent_kanban/runner.py`
- Modify: `tests/integration/test_runner_integration.py`

After a stage finishes, the runner must:
1. On `passed` for `code`/`review`: advance state via `state_machine.advance()` and enqueue the next stage.
2. On `passed` for `test`: push branch, `gh pr create`, advance to `READY_TO_SHIP`, store `pr_url`+`pr_number`. If push or PR open fails, stay in `TESTING` and set `needs_attention=true` with the failure as `attention_reason`.
3. On `failed` or `inconclusive`: keep state, set `needs_attention=true` with summary as reason.

- [ ] **Step 1: Add post-stage method to `RunnerService`**

In `src/agent_kanban/runner.py`:

```python
# At top:
from agent_kanban.git_ops.github import GhError, gh_pr_create
from agent_kanban.state_machine import advance, next_stage_for
```

Replace the `self._post_stage_hook = None` line and add a new method:

```python
def __init__(self, ...):
    ...  # unchanged
    self._post_stage_hook = self._post_stage  # always wired

async def _post_stage(self, run_id: int) -> None:
    next_enqueue: tuple[str, str] | None = None
    with self._sf() as s:
        run = s.get(StageRun, run_id)
        task = run.task
        if run.status == "passed":
            if run.stage in ("code", "review"):
                task.state = advance(task.state, "passed")
                emit_event(s, kind="task.advanced", task_id=task.id,
                           payload={"to": task.state})
                next_enqueue = (task.id, next_stage_for(run.stage))
            elif run.stage == "test":
                # Push branch + open PR
                try:
                    await asyncio.to_thread(
                        self._wt.push_branch, worktree_path=Path(task.worktree_path),
                    )
                    pr_url = await asyncio.to_thread(
                        gh_pr_create,
                        cwd=Path(task.worktree_path),
                        base=task.base_branch,
                        head=task.branch_name,
                        title=task.title,
                        body=self._build_pr_body(task),
                    )
                    task.pr_url = pr_url
                    task.pr_number = self._extract_pr_number(pr_url)
                    task.state = advance(task.state, "passed")  # → READY_TO_SHIP
                    emit_event(s, kind="pr.opened", task_id=task.id, payload={"url": pr_url})
                except (GhError, Exception) as e:
                    task.needs_attention = True
                    task.attention_reason = f"PR open failed: {e}"
                    emit_event(s, kind="task.needs_attention", task_id=task.id,
                               payload={"reason": task.attention_reason})
        else:  # failed | inconclusive
            task.needs_attention = True
            task.attention_reason = f"{run.stage} {run.status}: {run.verdict_summary}"
            emit_event(s, kind="task.needs_attention", task_id=task.id,
                       payload={"reason": task.attention_reason})
        s.commit()
    if next_enqueue is not None:
        await self.enqueue(*next_enqueue)


def _build_pr_body(self, task: Task) -> str:
    lines = [task.description or "", "", "Stage runs:"]
    for r in task.stage_runs:
        lines.append(f"- {r.stage} [{r.status}] {r.verdict_summary or ''}")
    return "\n".join(lines)


@staticmethod
def _extract_pr_number(pr_url: str) -> int | None:
    try:
        return int(pr_url.rstrip("/").rsplit("/", 1)[-1])
    except ValueError:
        return None
```

- [ ] **Step 2: Add tests**

```python
# tests/integration/test_runner_integration.py — append
from unittest.mock import patch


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
        __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(task.id, "code", None)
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
        __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(task.id, "code", None)
    )
    session.expire_all()
    refreshed = session.get(Task, task.id)
    assert refreshed.needs_attention is True
    assert "broke" in refreshed.attention_reason
    assert refreshed.state == "IN_PROGRESS"  # state did not advance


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
    task.state = "TESTING"
    session.commit()

    with patch("agent_kanban.runner.gh_pr_create",
               return_value="https://github.com/o/r/pull/7"), \
         patch.object(WorktreeManager, "push_branch"):
        await runner._execute_stage(
            __import__("agent_kanban.runner", fromlist=["_QueuedStage"])._QueuedStage(task.id, "test", None)
        )
    session.expire_all()
    refreshed = session.get(Task, task.id)
    assert refreshed.state == "READY_TO_SHIP"
    assert refreshed.pr_url == "https://github.com/o/r/pull/7"
    assert refreshed.pr_number == 7
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_runner_integration.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/runner.py tests/integration/test_runner_integration.py
git commit -m "feat(runner): post-stage transitions, PR opening, needs_attention"
```

---

## Task 23: APScheduler + GitHub poller

**Files:**
- Create: `src/agent_kanban/scheduler.py`
- Create: `tests/integration/test_scheduler.py`

The poller fires hourly. For each task with `pr_url is not null` and `state in (TESTING, READY_TO_SHIP, IN_PROGRESS)`, call `gh pr view`. On `state == "MERGED"`: transition to `COMPLETED`, remove worktree. On `state == "CLOSED"` (without merge): set `needs_attention`.

- [ ] **Step 1: Implement `src/agent_kanban/scheduler.py`**

```python
"""APScheduler setup + GitHub PR poll job."""
from __future__ import annotations

import logging
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.config import AgentKanbanConfig
from agent_kanban.events import emit_event
from agent_kanban.git_ops.github import GhError, gh_pr_view
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.models import Task

log = logging.getLogger(__name__)

_WATCHED_STATES = ("TESTING", "READY_TO_SHIP", "IN_PROGRESS")


def poll_prs(
    session_factory: sessionmaker[Session],
    worktree_manager: WorktreeManager,
) -> None:
    with session_factory() as s:
        tasks = (
            s.query(Task)
            .filter(Task.pr_url.isnot(None))
            .filter(Task.state.in_(_WATCHED_STATES))
            .all()
        )
        for task in tasks:
            try:
                info = gh_pr_view(task.pr_url)
            except GhError as e:
                log.warning("gh pr view failed for %s: %s", task.pr_url, e)
                continue
            state = info.get("state")
            if state == "MERGED":
                task.state = "COMPLETED"
                emit_event(s, kind="pr.merged", task_id=task.id,
                           payload={"merged_at": info.get("mergedAt")})
                try:
                    worktree_manager.remove(
                        repo_path=Path(task.repo.path),
                        repo_name=task.repo.name,
                        task_id=task.id,
                    )
                except Exception:
                    log.exception("worktree cleanup failed for %s", task.id)
            elif state == "CLOSED":
                task.needs_attention = True
                task.attention_reason = "PR closed without merge"
                emit_event(s, kind="task.needs_attention", task_id=task.id,
                           payload={"reason": task.attention_reason})
        s.commit()


def build_scheduler(
    *,
    config: AgentKanbanConfig,
    session_factory: sessionmaker[Session],
    worktree_manager: WorktreeManager,
) -> AsyncIOScheduler:
    sched = AsyncIOScheduler()
    sched.add_job(
        poll_prs,
        trigger=IntervalTrigger(seconds=config.github.poll_interval_seconds),
        kwargs={
            "session_factory": session_factory,
            "worktree_manager": worktree_manager,
        },
        id="github_pr_poll",
    )
    return sched
```

- [ ] **Step 2: Write tests**

```python
# tests/integration/test_scheduler.py
from unittest.mock import patch

from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.models import Repo, Task
from agent_kanban.scheduler import poll_prs


def _seed_pr_task(session, state="READY_TO_SHIP", pr_url="https://github.com/o/r/pull/1"):
    repo = Repo(name="r", path="/tmp/r", default_base_branch="main", github_remote="o/r")
    session.add(repo); session.flush()
    task = Task(
        id="01H", title="t", description="", repo_id=repo.id,
        base_branch="main", branch_name="agent/01H", worktree_path="/tmp/wt/01H",
        code_agent="claude", review_agent="codex", test_agent="claude",
        state=state, pr_url=pr_url, pr_number=1,
    )
    session.add(task); session.commit()
    return task


def test_merged_pr_transitions_to_completed(session_factory, tmp_path):
    with session_factory() as s:
        _seed_pr_task(s)

    wt = WorktreeManager(tmp_path / "wt")
    with patch("agent_kanban.scheduler.gh_pr_view",
               return_value={"state": "MERGED", "mergedAt": "2026-05-09T01:00:00Z"}), \
         patch.object(WorktreeManager, "remove") as remove_mock:
        poll_prs(session_factory, wt)

    with session_factory() as s:
        t = s.query(Task).one()
        assert t.state == "COMPLETED"
        remove_mock.assert_called_once()


def test_closed_pr_sets_needs_attention(session_factory, tmp_path):
    with session_factory() as s:
        _seed_pr_task(s)
    wt = WorktreeManager(tmp_path / "wt")
    with patch("agent_kanban.scheduler.gh_pr_view",
               return_value={"state": "CLOSED", "mergedAt": None}):
        poll_prs(session_factory, wt)
    with session_factory() as s:
        t = s.query(Task).one()
        assert t.needs_attention is True
        assert "closed without merge" in t.attention_reason


def test_open_pr_unchanged(session_factory, tmp_path):
    with session_factory() as s:
        _seed_pr_task(s)
    wt = WorktreeManager(tmp_path / "wt")
    with patch("agent_kanban.scheduler.gh_pr_view",
               return_value={"state": "OPEN", "mergedAt": None}):
        poll_prs(session_factory, wt)
    with session_factory() as s:
        t = s.query(Task).one()
        assert t.state == "READY_TO_SHIP"
        assert t.needs_attention is False
```

- [ ] **Step 3: Run, lint, commit**

```bash
.venv/bin/pytest tests/integration/test_scheduler.py -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/scheduler.py tests/integration/test_scheduler.py
git commit -m "feat(scheduler): hourly PR poll → COMPLETED or needs_attention"
```

---

## Task 24: Application wiring + entry point

**Files:**
- Modify: `src/agent_kanban/api/app.py` (full lifespan with runner + scheduler)
- Create: `src/agent_kanban/main.py`

- [ ] **Step 1: Replace `src/agent_kanban/api/app.py` with full lifespan**

```python
"""FastAPI app factory + lifespan that wires up runner + scheduler."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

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
```

- [ ] **Step 2: Implement `src/agent_kanban/main.py`**

```python
"""Production entry point: `agent-kanban` script."""
from __future__ import annotations

import logging

import uvicorn


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    uvicorn.run(
        "agent_kanban.api.app:create_app",
        factory=True,
        host="127.0.0.1",
        port=8765,
    )


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Add a smoke test that boots the full app**

```python
# tests/integration/test_app_boot.py
def test_health_endpoint(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "runner_queue_depth" in body
```

- [ ] **Step 4: Run, lint, commit**

```bash
.venv/bin/pytest -v
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add src/agent_kanban/api/app.py src/agent_kanban/main.py tests/integration/test_app_boot.py
git commit -m "feat(app): full lifespan wiring with runner + scheduler + health"
```

---

## Task 25: End-to-end integration test

**Files:**
- Create: `tests/integration/test_e2e.py`

Boots the app with a fake runner adapter that PASSes every stage, creates a repo + task via the API, advances all three stages by directly calling the runner, mocks `gh pr create`, and asserts the task ends in `READY_TO_SHIP` with a PR URL. Then simulates the GitHub poller with a `MERGED` response and asserts the task moves to `COMPLETED`.

- [ ] **Step 1: Write the e2e test**

```python
# tests/integration/test_e2e.py
import asyncio
from pathlib import Path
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
    with patch("agent_kanban.api.repos._validate_repo", return_value=("main", "o/r")), \
         TestClient(app) as client:
        repo = client.post("/repos", json={
            "name": "myrepo", "path": str(tmp_repo),
        }).json()
        # Override repo path to point at the real tmp_repo so worktree create works
        with sf() as s:
            from agent_kanban.models import Repo
            s.query(Repo).filter(Repo.id == repo["id"]).update({"path": str(tmp_repo)})
            s.commit()

        task = client.post("/tasks", json={
            "title": "do thing", "repo_id": repo["id"],
        }).json()
        task_id = task["id"]

        async def drive():
            with patch("agent_kanban.runner.gh_pr_create",
                       return_value="https://github.com/o/myrepo/pull/9"), \
                 patch.object(WorktreeManager, "push_branch"):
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
        with patch("agent_kanban.scheduler.gh_pr_view",
                   return_value={"state": "MERGED", "mergedAt": "2026-05-09T02:00:00Z"}), \
             patch.object(WorktreeManager, "remove"):
            poll_prs(sf, wt)

        with sf() as s:
            t = s.get(Task, task_id)
            assert t.state == "COMPLETED"
```

- [ ] **Step 2: Run the full test suite**

```bash
.venv/bin/pytest -v
```

Expected: every test passes. Total runtime should be a few seconds (no real agent CLI invoked).

- [ ] **Step 3: Lint + final commit**

```bash
.venv/bin/ruff format src tests && .venv/bin/ruff check src tests --fix
git add tests/integration/test_e2e.py
git commit -m "test(e2e): full happy-path flow with fake adapter"
```

- [ ] **Step 4: Manual smoke (optional but recommended before declaring P1a done)**

In a second terminal, register a real local repo and create a real task. Skip this if no real agent CLI is available — the e2e test is the contract.

```bash
make run                                              # terminal 1
curl -s http://127.0.0.1:8765/health                  # terminal 2
curl -s -X POST http://127.0.0.1:8765/repos \
  -H 'content-type: application/json' \
  -d '{"name":"agent-kanban","path":"~/projects/agent-kanban"}'
curl -s -X POST http://127.0.0.1:8765/tasks \
  -H 'content-type: application/json' \
  -d '{"title":"hello world","repo_id":1}'
curl -s http://127.0.0.1:8765/tasks | jq
```

(Don't commit anything — this is operational verification.)

---

## Self-review checklist (run by the author of this plan, not by an executing engineer)

**1. Spec coverage:** Every P1-relevant section of the spec maps to one or more tasks above:

| Spec section | Implemented in |
|---|---|
| § 3 Architecture (single FastAPI process) | Tasks 5, 24 |
| § 4 `repos` table | Task 4 |
| § 4 `tasks` table | Task 4 |
| § 4 `stage_runs` table | Task 4 |
| § 4 `events` table | Task 4 |
| § 5 State machine + auto-start + PR-as-post-stage | Tasks 6, 16, 22 |
| § 5 `needs_attention` flag (orthogonal) | Tasks 4, 22 |
| § 6 AgentAdapter protocol | Tasks 12–13 |
| § 6 Stage runner end-to-end flow | Tasks 21–22 |
| § 6 `prior_stage_context` mapping | Task 8 (build_prompt), Task 21 (_gather_prior) |
| § 6 Verdict regex (RESULT: PASS/FAIL) | Task 7 |
| § 6 Concurrency cap | Task 21 (semaphore) |
| § 7 Worktree lifecycle (create / remove / push / open in editor) | Task 11 (open-in-editor is a UI concern → P1b) |
| § 8 Target-repo registration + validation | Task 15 |
| § 12 Hourly GitHub poller | Task 23 |
| § 13 Configuration (TOML + defaults; keyring stub) | Task 2 |

**2. Placeholder scan:** No "TBD", no "implement later". Every step has runnable code or a runnable command.

**3. Type consistency:** `StageVerdict` defined in Task 7, used in Tasks 12, 13, 21. `AgentAdapter` defined in Task 12, consumed in Tasks 13, 21. `WorktreeManager.{create,remove,head_sha,files_changed,branch_for,path_for,push_branch}` defined in Task 11, consumed in Tasks 16, 17, 21–23. `RunnerService.enqueue/queue_depth/in_flight/run_forever/shutdown` defined in Task 21, consumed in Tasks 16, 17, 24. `LogBroker.{subscribe,publish,finalize,is_sentinel}` defined in Task 20, consumed in Tasks 21, 24.

**4. Known carve-outs (P1a → P1b/P3):**
- "Open in editor" button (§ 7) — UI feature; deferred to P1b.
- Token / cost extraction from agent CLI output (§ 14 open Q1) — adapters return None; revisit when CLIs ship structured output.
- Bind hardening / auth on the FastAPI port (§ open Q) — bind 127.0.0.1 only; P1 ships without auth as agreed.

---

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-05-09-p1a-agent-kanban-backend.md`. Two execution options:

1. **Subagent-Driven (recommended)** — I dispatch a fresh subagent per task with a focused prompt + the relevant slice of this plan, review the diff between tasks, and iterate fast. Best for a 25-task plan because each subagent gets a clean context window.

2. **Inline Execution** — Execute tasks in this session using `superpowers:executing-plans`, batch execution with checkpoints for review. Slower per-task but everything stays in one transcript.

Which approach?
