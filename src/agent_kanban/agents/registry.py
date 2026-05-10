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
