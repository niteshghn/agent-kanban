from pathlib import Path
from textwrap import dedent

import pytest

from agent_kanban.config import AgentKanbanConfig, load_config


def test_load_config_reads_toml(tmp_path: Path):
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        dedent(
            """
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
    """
        )
    )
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
