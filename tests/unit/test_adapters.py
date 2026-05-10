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
