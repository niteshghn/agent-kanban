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
        return ["bash", "-c", self.script]

    def parse_verdict(self, stdout: str, exit_code: int) -> StageVerdict:
        return parse_verdict(stdout, exit_code)


def fake_factory(script: str):
    def _factory(name: str, agents_config) -> FakeAdapter:
        return FakeAdapter(script=script, name=name)

    return _factory
