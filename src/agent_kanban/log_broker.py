"""In-memory pub/sub for live stage-run log streaming.

Multiple subscribers may attach to one stage run; each gets its own queue
that receives lines in order. The runner calls publish() once per line and
finalize() when the stage finishes.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict


class LogBroker:
    _SENTINEL = object()

    def __init__(self) -> None:
        self._subs: dict[int, list[asyncio.Queue]] = defaultdict(list)
        self._closed: set[int] = set()

    async def subscribe(self, run_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subs[run_id].append(q)
        if run_id in self._closed:
            await q.put(self._SENTINEL)
        return q

    def publish(self, run_id: int, line: str) -> None:
        for q in self._subs.get(run_id, []):
            q.put_nowait(line)

    def finalize(self, run_id: int) -> None:
        self._closed.add(run_id)
        for q in self._subs.get(run_id, []):
            q.put_nowait(self._SENTINEL)

    @classmethod
    def is_sentinel(cls, item: object) -> bool:
        return item is cls._SENTINEL
