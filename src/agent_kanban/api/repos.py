"""Repos API: register, list, validate."""

from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_session
from agent_kanban.events import emit_event
from agent_kanban.git_ops.github import gh_auth_status, parse_github_remote
from agent_kanban.models import Repo
from agent_kanban.schemas import RepoCreate, RepoOut

router = APIRouter(prefix="/repos", tags=["repos"])


def _validate_repo(path: Path) -> tuple[str, str]:
    """Return (default_base_branch, github_remote) or raise HTTPException."""
    if not path.exists():
        raise HTTPException(400, f"path does not exist: {path}")
    if not (path / ".git").exists():
        raise HTTPException(400, f"not a git repo: {path}")
    proc = subprocess.run(
        ["git", "-C", str(path), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise HTTPException(400, "no `origin` remote configured")
    try:
        slug = parse_github_remote(proc.stdout.strip())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    head = subprocess.run(
        ["git", "-C", str(path), "symbolic-ref", "refs/remotes/origin/HEAD"],
        capture_output=True,
        text=True,
    )
    if head.returncode != 0:
        raise HTTPException(
            400, "could not detect origin/HEAD — run `git remote set-head origin -a` in the repo"
        )
    base_branch = head.stdout.strip().rsplit("/", 1)[-1]
    if not gh_auth_status():
        raise HTTPException(400, "gh is not authenticated; run `gh auth login`")
    return base_branch, slug


@router.post("", response_model=RepoOut, status_code=status.HTTP_201_CREATED)
def create_repo(payload: RepoCreate, session: Session = Depends(get_session)) -> Repo:
    path = Path(payload.path).expanduser().resolve()
    base_branch, slug = _validate_repo(path)
    if session.query(Repo).filter(Repo.name == payload.name).first():
        raise HTTPException(409, f"repo with name {payload.name!r} already registered")
    repo = Repo(
        name=payload.name,
        path=str(path),
        default_base_branch=base_branch,
        github_remote=slug,
        default_code_agent=payload.default_code_agent,
        default_review_agent=payload.default_review_agent,
        default_test_agent=payload.default_test_agent,
    )
    session.add(repo)
    session.flush()
    emit_event(session, kind="repo.registered", payload={"repo_id": repo.id, "name": repo.name})
    return repo


@router.get("", response_model=list[RepoOut])
def list_repos(session: Session = Depends(get_session)) -> list[Repo]:
    return session.query(Repo).order_by(Repo.created_at.desc()).all()


@router.get("/{repo_id}", response_model=RepoOut)
def get_repo(repo_id: int, session: Session = Depends(get_session)) -> Repo:
    repo = session.get(Repo, repo_id)
    if not repo:
        raise HTTPException(404, "repo not found")
    return repo
