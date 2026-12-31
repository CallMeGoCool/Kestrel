"""Track interactive chat activity for deferred background model work."""

from __future__ import annotations

import asyncio
import time
from typing import Callable


class ChatActivityTracker:
    """Track active chat streams and the last time a chat finished."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._active_chats = 0
        self._last_activity = self._clock()

    @property
    def active_count(self) -> int:
        return self._active_chats

    def begin(self) -> None:
        self._active_chats += 1
        self._last_activity = self._clock()

    def end(self) -> None:
        self._active_chats = max(0, self._active_chats - 1)
        self._last_activity = self._clock()

    def idle_for(self) -> float:
        if self._active_chats:
            return 0.0
        return max(0.0, self._clock() - self._last_activity)

    async def wait_until_idle(
        self,
        *,
        idle_seconds: float,
        poll_interval: float = 1.0,
    ) -> None:
        """Wait until no chat is active and the quiet period has elapsed."""
        if idle_seconds < 0 or poll_interval <= 0:
            raise ValueError("Idle and polling intervals must be valid.")

        while self.idle_for() < idle_seconds:
            remaining = idle_seconds - self.idle_for()
            await asyncio.sleep(min(poll_interval, max(0.01, remaining)))


chat_activity = ChatActivityTracker()
