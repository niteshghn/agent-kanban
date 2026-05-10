"""APScheduler setup + GitHub PR poll job."""

from __future__ import annotations

import logging
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session, sessionmaker

from agent_kanban.config import AgentKanbanConfig
from agent_kanban.events import emit_event
from agent_kanban.git_ops.github import GhError, gh_pr_view
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.models import Task

log = logging.getLogger(__name__)

_WATCHED_STATES = ("TESTING", "READY_TO_SHIP", "IN_PROGRESS")


def poll_prs(
    session_factory: sessionmaker[Session],
    worktree_manager: WorktreeManager,
) -> None:
    with session_factory() as s:
        tasks = (
            s.query(Task)
            .filter(Task.pr_url.isnot(None))
            .filter(Task.state.in_(_WATCHED_STATES))
            .all()
        )
        for task in tasks:
            try:
                info = gh_pr_view(task.pr_url)
            except GhError as e:
                log.warning("gh pr view failed for %s: %s", task.pr_url, e)
                continue
            state = info.get("state")
            if state == "MERGED":
                task.state = "COMPLETED"
                emit_event(
                    s,
                    kind="pr.merged",
                    task_id=task.id,
                    payload={"merged_at": info.get("mergedAt")},
                )
                try:
                    worktree_manager.remove(
                        repo_path=Path(task.repo.path),
                        repo_name=task.repo.name,
                        task_id=task.id,
                    )
                except Exception:
                    log.exception("worktree cleanup failed for %s", task.id)
            elif state == "CLOSED":
                task.needs_attention = True
                task.attention_reason = "PR closed without merge"
                emit_event(
                    s,
                    kind="task.needs_attention",
                    task_id=task.id,
                    payload={"reason": task.attention_reason},
                )
        s.commit()


def build_scheduler(
    *,
    config: AgentKanbanConfig,
    session_factory: sessionmaker[Session],
    worktree_manager: WorktreeManager,
) -> AsyncIOScheduler:
    sched = AsyncIOScheduler()
    sched.add_job(
        poll_prs,
        trigger=IntervalTrigger(seconds=config.github.poll_interval_seconds),
        kwargs={
            "session_factory": session_factory,
            "worktree_manager": worktree_manager,
        },
        id="github_pr_poll",
    )
    return sched
