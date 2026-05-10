"""Stage prompt templates and prior-context assembly."""

from __future__ import annotations

from typing import Any, Literal

Stage = Literal["code", "review", "test"]

_RESULT_INSTRUCTION = (
    "Conclude with EXACTLY one final line: "
    "`RESULT: PASS — <one-line summary>` or `RESULT: FAIL — <reason>`. "
    "Anything else will be treated as failure."
)

_CODE = """\
You are implementing a feature in the current git worktree.

Task: {title}
Description: {description}

The current directory is a fresh git worktree at {worktree_path}, branched
from {base_branch}. Implement the feature, run any local lints, and commit
your work to the current branch.

{result_instruction}
"""

_REVIEW = """\
You are reviewing the diff produced by another agent for the same task.

Task: {title}
Description: {description}

Code agent's report: {code_summary}
Code commit: {code_sha}
Files changed:
{files_changed}

Review `git diff {base_branch}..HEAD`. Look for correctness, security,
clarity, missing tests, missing edge cases, and adherence to the project's
existing patterns.

{result_instruction}
"""

_TEST = """\
You are validating the change made for this task.

Task: {title}
Description: {description}

Code agent's report: {code_summary}
Review agent's report: {review_summary}

Step 1 — write tests for the change and run them.
Step 2 — exercise the feature end-to-end (CLI / HTTP / browser as appropriate).

{result_instruction}
"""


def _format_files(files: list[str]) -> str:
    return "\n".join(f"  - {f}" for f in files) if files else "  (none reported)"


def build_prompt(
    *,
    stage: Stage,
    task: dict[str, Any],
    prior_runs: dict[str, dict[str, Any]],
    retry_notes: str | None,
) -> str:
    common = {
        "title": task["title"],
        "description": task.get("description", "") or "(no description)",
        "worktree_path": task["worktree_path"],
        "base_branch": task["base_branch"],
        "result_instruction": _RESULT_INSTRUCTION,
    }
    if stage == "code":
        body = _CODE.format(**common)
    elif stage == "review":
        code = prior_runs["code"]
        body = _REVIEW.format(
            **common,
            code_summary=code["verdict_summary"],
            code_sha=code["commit_sha"],
            files_changed=_format_files(code.get("files_changed", [])),
        )
    elif stage == "test":
        code = prior_runs["code"]
        review = prior_runs["review"]
        body = _TEST.format(
            **common,
            code_summary=code["verdict_summary"],
            review_summary=review["verdict_summary"],
        )
    else:  # pragma: no cover - exhaustiveness guard
        raise ValueError(f"unknown stage {stage!r}")

    if retry_notes:
        body += "\n\n=== Reviewer notes from human ===\n" + retry_notes.strip() + "\n"
    return body
