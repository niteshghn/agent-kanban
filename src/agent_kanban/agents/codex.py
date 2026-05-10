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
