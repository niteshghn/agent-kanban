"""Pydantic schemas for API I/O."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class _ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Repos ---


class RepoCreate(BaseModel):
    name: str
    path: str
    default_code_agent: str | None = None
    default_review_agent: str | None = None
    default_test_agent: str | None = None


class RepoOut(_ORMBase):
    id: int
    name: str
    path: str
    default_base_branch: str
    github_remote: str
    default_code_agent: str | None
    default_review_agent: str | None
    default_test_agent: str | None
    created_at: datetime
    last_used_at: datetime | None
    last_validated_at: datetime | None


# --- Tasks ---


class TaskCreate(BaseModel):
    title: str
    description: str = ""
    repo_id: int
    base_branch: str | None = None  # falls back to repo default
    code_agent: str | None = None
    review_agent: str | None = None
    test_agent: str | None = None


class TaskOut(_ORMBase):
    id: str
    title: str
    description: str
    repo_id: int
    base_branch: str
    branch_name: str
    worktree_path: str
    code_agent: str
    review_agent: str
    test_agent: str
    state: str
    needs_attention: bool
    attention_reason: str | None
    pr_url: str | None
    pr_number: int | None
    created_at: datetime
    updated_at: datetime


class TaskRetry(BaseModel):
    notes: str = Field(default="", description="Appended to the next prompt")


# --- Stage runs ---


class StageRunOut(_ORMBase):
    id: int
    task_id: str
    stage: str
    agent: str
    status: str
    verdict_summary: str | None
    exit_code: int | None
    tokens_in: int | None
    tokens_out: int | None
    cost_usd: float | None
    commit_sha: str | None
    started_at: datetime
    finished_at: datetime | None
    log_path: str


# --- Events ---


class EventOut(_ORMBase):
    id: int
    task_id: str | None
    kind: str
    payload_json: str
    created_at: datetime


class HealthOut(BaseModel):
    status: str
    runner_queue_depth: int
    in_flight: int
