"""Stage runs API: per-task list, single-row fetch, log file download."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_session
from agent_kanban.models import StageRun, Task
from agent_kanban.schemas import StageRunOut

router = APIRouter(tags=["stage_runs"])


@router.get("/tasks/{task_id}/stage-runs", response_model=list[StageRunOut])
def list_for_task(task_id: str, session: Session = Depends(get_session)) -> list[StageRun]:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    return list(task.stage_runs)


@router.get("/stage-runs/{run_id}", response_model=StageRunOut)
def get_run(run_id: int, session: Session = Depends(get_session)) -> StageRun:
    run = session.get(StageRun, run_id)
    if not run:
        raise HTTPException(404, "stage run not found")
    return run


@router.get("/stage-runs/{run_id}/log", response_class=PlainTextResponse)
def get_log(run_id: int, session: Session = Depends(get_session)) -> str:
    run = session.get(StageRun, run_id)
    if not run:
        raise HTTPException(404, "stage run not found")
    p = Path(run.log_path)
    if not p.exists():
        return ""
    return p.read_text()
