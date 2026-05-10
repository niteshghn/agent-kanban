import pytest

from agent_kanban.prompts import build_prompt


@pytest.fixture
def task_dict():
    return {
        "title": "Add dark mode",
        "description": "User wants a toggle in settings.",
        "worktree_path": "/tmp/wt/01HZ",
        "base_branch": "main",
    }


def test_code_prompt_has_no_prior_context(task_dict):
    p = build_prompt(stage="code", task=task_dict, prior_runs={}, retry_notes=None)
    assert "Add dark mode" in p
    assert "Code agent's report" not in p
    assert "RESULT: PASS" in p


def test_review_prompt_has_code_summary_and_files(task_dict):
    prior = {
        "code": {
            "verdict_summary": "implemented + committed",
            "commit_sha": "abc1234",
            "files_changed": ["src/ui/Settings.tsx", "src/theme.ts"],
        }
    }
    p = build_prompt(stage="review", task=task_dict, prior_runs=prior, retry_notes=None)
    assert "implemented + committed" in p
    assert "abc1234" in p
    assert "src/ui/Settings.tsx" in p


def test_test_prompt_has_both_summaries(task_dict):
    prior = {
        "code": {"verdict_summary": "code summary", "commit_sha": "abc", "files_changed": []},
        "review": {"verdict_summary": "review summary"},
    }
    p = build_prompt(stage="test", task=task_dict, prior_runs=prior, retry_notes=None)
    assert "code summary" in p
    assert "review summary" in p


def test_retry_notes_appended(task_dict):
    p = build_prompt(stage="code", task=task_dict, prior_runs={}, retry_notes="please add tests")
    assert "Reviewer notes from human" in p
    assert "please add tests" in p
