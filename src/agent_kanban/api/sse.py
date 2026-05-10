"""SSE endpoint streaming live log lines for an in-flight stage run."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from agent_kanban.api.deps import get_session
from agent_kanban.log_broker import LogBroker
from agent_kanban.models import StageRun

router = APIRouter(tags=["sse"])


def _broker(request: Request) -> LogBroker:
    return request.app.state.log_broker


@router.get("/sse/stage-runs/{run_id}/log")
async def stream_log(
    run_id: int,
    request: Request,
    session: Session = Depends(get_session),
):
    if not session.get(StageRun, run_id):
        raise HTTPException(404, "stage run not found")
    broker = _broker(request)

    async def _gen():
        q = await broker.subscribe(run_id)
        while True:
            if await request.is_disconnected():
                break
            item = await q.get()
            if LogBroker.is_sentinel(item):
                yield {"event": "end", "data": ""}
                break
            yield {"event": "line", "data": item}

    return EventSourceResponse(_gen())
