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
