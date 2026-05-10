from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FakeRunner:
    enqueued: list[tuple[str, str]] = field(default_factory=list)
    queue_depth: int = 0
    in_flight: int = 0

    async def enqueue(self, task_id: str, stage: str, retry_notes: str | None = None) -> None:
        self.enqueued.append((task_id, stage))
