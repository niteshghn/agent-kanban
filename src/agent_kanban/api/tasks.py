"""Tasks API.

Creating a task transitions it directly to IN_PROGRESS (per spec § 5) and
enqueues the code stage with the runner.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_config, get_runner, get_session
from agent_kanban.config import AgentKanbanConfig
from agent_kanban.events import emit_event
from agent_kanban.git_ops.worktree import WorktreeManager
from agent_kanban.models import Repo, Task
from agent_kanban.schemas import TaskCreate, TaskOut, TaskRetry
from agent_kanban.ulid import new_ulid

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskCreate,
    session: Session = Depends(get_session),
    runner=Depends(get_runner),
    config: AgentKanbanConfig = Depends(get_config),
) -> Task:
    repo = session.get(Repo, payload.repo_id)
    if not repo:
        raise HTTPException(400, f"repo {payload.repo_id} not registered")

    task_id = new_ulid()
    code_agent = payload.code_agent or repo.default_code_agent or config.agents.default_code_agent
    review_agent = (
        payload.review_agent or repo.default_review_agent or config.agents.default_review_agent
    )
    test_agent = payload.test_agent or repo.default_test_agent or config.agents.default_test_agent

    mgr = WorktreeManager(worktree_root=Path(config.runtime.worktree_root))
    worktree_path = mgr.path_for(repo.name, task_id)

    task = Task(
        id=task_id,
        title=payload.title,
        description=payload.description,
        repo_id=repo.id,
        base_branch=payload.base_branch or repo.default_base_branch,
        branch_name=mgr.branch_for(task_id),
        worktree_path=str(worktree_path),
        code_agent=code_agent,
        review_agent=review_agent,
        test_agent=test_agent,
        state="IN_PROGRESS",
    )
    session.add(task)
    session.flush()
    emit_event(
        session,
        kind="task.created",
        task_id=task.id,
        payload={
            "title": task.title,
            "repo_id": repo.id,
        },
    )
    session.commit()

    await runner.enqueue(task.id, "code")
    return task


@router.get("", response_model=list[TaskOut])
def list_tasks(
    state: str | None = None,
    needs_attention: bool | None = None,
    session: Session = Depends(get_session),
) -> list[Task]:
    q = session.query(Task)
    if state:
        q = q.filter(Task.state == state)
    if needs_attention is not None:
        q = q.filter(Task.needs_attention == needs_attention)
    return q.order_by(Task.created_at.desc()).all()


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: str, session: Session = Depends(get_session)) -> Task:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    return task


@router.post("/{task_id}/retry", response_model=TaskOut)
async def retry_task(
    task_id: str,
    payload: TaskRetry,
    session: Session = Depends(get_session),
    runner=Depends(get_runner),
) -> Task:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if not task.needs_attention:
        raise HTTPException(409, "task does not need attention")

    from agent_kanban.state_machine import stage_for_state

    stage = stage_for_state(task.state)
    if stage is None:
        raise HTTPException(409, f"cannot retry from state {task.state}")

    task.needs_attention = False
    task.attention_reason = None
    emit_event(
        session,
        kind="task.retried",
        task_id=task.id,
        payload={
            "stage": stage,
            "notes": payload.notes,
        },
    )
    session.commit()

    await runner.enqueue(task.id, stage, retry_notes=payload.notes or None)
    return task


@router.post("/{task_id}/discard", response_model=TaskOut)
def discard_task(
    task_id: str,
    session: Session = Depends(get_session),
    config: AgentKanbanConfig = Depends(get_config),
) -> Task:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    if task.state in ("COMPLETED", "ARCHIVED"):
        raise HTTPException(409, f"task already {task.state}")
    repo = task.repo
    mgr = WorktreeManager(worktree_root=Path(config.runtime.worktree_root))
    mgr.remove(repo_path=Path(repo.path), repo_name=repo.name, task_id=task.id)
    task.state = "ARCHIVED"
    emit_event(session, kind="task.discarded", task_id=task.id)
    return task
