"""Fan-out of live MQTT results to WebSocket clients (/ws/live/{session_id})."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any


class LiveHub:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, session_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=256)
        self._subs[session_id].add(q)
        return q

    def unsubscribe(self, session_id: str, q: asyncio.Queue) -> None:
        self._subs[session_id].discard(q)
        if not self._subs[session_id]:
            self._subs.pop(session_id, None)

    def _put(self, session_id: str, msg: dict[str, Any]) -> None:
        for q in list(self._subs.get(session_id, ())):
            if q.full():  # slow client: drop the oldest, never block the MQTT thread
                q.get_nowait()
            q.put_nowait(msg)

    def publish(self, session_id: str, msg: dict[str, Any]) -> None:
        """Thread-safe: may be called from the MQTT network thread."""
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._put, session_id, msg)
        else:
            self._put(session_id, msg)
