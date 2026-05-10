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
