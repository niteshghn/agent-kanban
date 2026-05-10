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
