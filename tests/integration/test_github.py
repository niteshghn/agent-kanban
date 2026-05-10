import json
from unittest.mock import patch

import pytest

from agent_kanban.git_ops.github import (
    GhError,
    gh_pr_create,
    gh_pr_view,
    parse_github_remote,
)


def test_parse_github_remote_https():
    assert parse_github_remote("https://github.com/foo/bar.git") == "foo/bar"


def test_parse_github_remote_ssh():
    assert parse_github_remote("git@github.com:foo/bar.git") == "foo/bar"


def test_parse_github_remote_no_dotgit():
    assert parse_github_remote("https://github.com/foo/bar") == "foo/bar"


def test_parse_github_remote_invalid():
    with pytest.raises(ValueError):
        parse_github_remote("https://gitlab.com/foo/bar")


def test_gh_pr_view_parses_json():
    fake = {"state": "MERGED", "mergedAt": "2026-05-09T01:00:00Z", "url": "x"}
    with patch("agent_kanban.git_ops.github._run") as run:
        run.return_value = (0, json.dumps(fake), "")
        result = gh_pr_view("https://github.com/foo/bar/pull/1")
    assert result["state"] == "MERGED"


def test_gh_pr_view_raises_on_nonzero():
    with patch("agent_kanban.git_ops.github._run") as run:
        run.return_value = (1, "", "boom")
        with pytest.raises(GhError):
            gh_pr_view("https://github.com/foo/bar/pull/1")


def test_gh_pr_create_returns_url(tmp_path):
    with patch("agent_kanban.git_ops.github._run") as run:
        run.return_value = (0, "https://github.com/foo/bar/pull/42\n", "")
        url = gh_pr_create(
            cwd=tmp_path,
            base="main",
            head="agent/01H",
            title="t",
            body="b",
        )
    assert url == "https://github.com/foo/bar/pull/42"
