"""Per-task event timeline."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from agent_kanban.api.deps import get_session
from agent_kanban.models import Event, Task
from agent_kanban.schemas import EventOut

router = APIRouter(tags=["events"])


@router.get("/tasks/{task_id}/events", response_model=list[EventOut])
def list_events(task_id: str, session: Session = Depends(get_session)) -> list[Event]:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "task not found")
    return session.query(Event).filter(Event.task_id == task_id).order_by(Event.id.asc()).all()
