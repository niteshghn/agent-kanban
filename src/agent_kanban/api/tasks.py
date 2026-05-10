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
from agent_kanban.schemas import TaskCreate, TaskOut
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
