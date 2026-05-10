"""Thin wrapper around the `gh` CLI.

We never import a Python GitHub client; gh handles auth via the user's
existing `gh auth login` and is the single source of truth.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

_REMOTE_HTTPS = re.compile(r"^https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$")
_REMOTE_SSH = re.compile(r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?$")


class GhError(RuntimeError):
    """Non-zero exit from the gh CLI."""


def _run(argv: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout, proc.stderr


def parse_github_remote(remote_url: str) -> str:
    """Return 'owner/repo' for any github.com remote, raising for non-github."""
    for rx in (_REMOTE_HTTPS, _REMOTE_SSH):
        m = rx.match(remote_url.strip())
        if m:
            return f"{m.group(1)}/{m.group(2)}"
    raise ValueError(f"not a github.com remote: {remote_url!r}")


def gh_auth_status() -> bool:
    code, _, _ = _run(["gh", "auth", "status"])
    return code == 0


def gh_pr_view(pr_url: str) -> dict[str, Any]:
    code, out, err = _run(
        [
            "gh",
            "pr",
            "view",
            pr_url,
            "--json",
            "state,mergedAt,closedAt,reviewDecision,number,url",
        ]
    )
    if code != 0:
        raise GhError(f"gh pr view failed: {err.strip()}")
    return json.loads(out)


def gh_pr_create(*, cwd: Path, base: str, head: str, title: str, body: str) -> str:
    code, out, err = _run(
        ["gh", "pr", "create", "--base", base, "--head", head, "--title", title, "--body", body],
        cwd=cwd,
    )
    if code != 0:
        raise GhError(f"gh pr create failed: {err.strip()}")
    return out.strip().splitlines()[-1]
