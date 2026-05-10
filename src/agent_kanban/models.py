"""SQLAlchemy 2.0 ORM models for agent-kanban P1.

Schema is locked for P1; we use create_all() rather than Alembic. P2/P3 tables
are not modelled here — they are added when their phase ships.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import REAL, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.utcnow()


class Repo(Base):
    __tablename__ = "repos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    path: Mapped[str] = mapped_column(String)
    default_base_branch: Mapped[str] = mapped_column(String)
    github_remote: Mapped[str] = mapped_column(String)
    default_code_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    default_review_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    default_test_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_validated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    tasks: Mapped[list[Task]] = relationship(back_populates="repo")


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text, default="")
    repo_id: Mapped[int] = mapped_column(ForeignKey("repos.id"))
    base_branch: Mapped[str] = mapped_column(String)
    branch_name: Mapped[str] = mapped_column(String)
    worktree_path: Mapped[str] = mapped_column(String)
    code_agent: Mapped[str] = mapped_column(String)
    review_agent: Mapped[str] = mapped_column(String)
    test_agent: Mapped[str] = mapped_column(String)
    state: Mapped[str] = mapped_column(String)
    needs_attention: Mapped[bool] = mapped_column(Boolean, default=False)
    attention_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    pr_url: Mapped[str | None] = mapped_column(String, nullable=True)
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    repo: Mapped[Repo] = relationship(back_populates="tasks")
    stage_runs: Mapped[list[StageRun]] = relationship(back_populates="task", order_by="StageRun.id")
    events: Mapped[list[Event]] = relationship(back_populates="task", order_by="Event.id")


class StageRun(Base):
    __tablename__ = "stage_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"))
    stage: Mapped[str] = mapped_column(String)  # code | review | test
    agent: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(
        String
    )  # running | passed | failed | inconclusive | cancelled
    prompt: Mapped[str] = mapped_column(Text)
    log_path: Mapped[str] = mapped_column(String)
    verdict_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tokens_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(REAL, nullable=True)
    commit_sha: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    task: Mapped[Task] = relationship(back_populates="stage_runs")


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    task: Mapped[Task | None] = relationship(back_populates="events")
