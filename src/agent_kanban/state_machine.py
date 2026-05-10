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
