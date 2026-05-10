"""Append events to the audit log.

Callers must commit the session themselves; this is a fire-and-forget helper
that adds a row.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from agent_kanban.models import Event


def emit_event(
    session: Session,
    *,
    kind: str,
    task_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> Event:
    evt = Event(
        task_id=task_id,
        kind=kind,
        payload_json=json.dumps(payload or {}, default=str),
    )
    session.add(evt)
    return evt
