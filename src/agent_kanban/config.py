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
