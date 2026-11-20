"""Conversations kept in memory, one per browser session, dropped after a while idle.
Few users: a dict with a TTL is enough. Swap for a database table if that stops being true."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager

from phonefinder.agent import Conversation

TTL_S = 2 * 3600
MAX_SESSIONS = 500


class Sessions:
    def __init__(self) -> None:
        self._items: dict[str, tuple[Conversation, asyncio.Lock, list[float]]] = {}

    def _sweep(self) -> None:
        now = time.monotonic()
        for k in [k for k, (_, lock, t) in self._items.items() if now - t[0] > TTL_S and not lock.locked()]:
            del self._items[k]
        while len(self._items) > MAX_SESSIONS:
            oldest = min(
                (k for k, v in self._items.items() if not v[1].locked()),
                key=lambda k: self._items[k][2][0],
                default=None,
            )
            if oldest is None:
                break
            del self._items[oldest]

    @asynccontextmanager
    async def lock(self, sid: str | None):
        """The session's conversation, held for one turn at a time. `sid` None: a throwaway one."""
        if sid is None:
            yield Conversation()
            return
        self._sweep()
        conv, lock, stamp = self._items.setdefault(sid, (Conversation(), asyncio.Lock(), [time.monotonic()]))
        async with lock:
            stamp[0] = time.monotonic()
            yield conv
            stamp[0] = time.monotonic()
