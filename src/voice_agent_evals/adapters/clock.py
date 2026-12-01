"""Clocks: monotonic wall time for real transports, virtual time for the loopback fake."""

from __future__ import annotations

import asyncio
import time

from voice_agent_evals.application.ports import Clock


class MonotonicClock(Clock):
    """Milliseconds since the clock was created, from `time.perf_counter`."""

    def __init__(self) -> None:
        self._origin = time.perf_counter()

    def now_ms(self) -> float:
        return 1000.0 * (time.perf_counter() - self._origin)

    async def sleep_until(self, t_ms: float) -> None:
        delay = (t_ms - self.now_ms()) / 1000.0
        if delay > 0:
            await asyncio.sleep(delay)


class VirtualClock(Clock):
    """Time moves only when someone sleeps. Makes loopback calls exact and instant."""

    def __init__(self) -> None:
        self._now = 0.0

    def now_ms(self) -> float:
        return self._now

    async def sleep_until(self, t_ms: float) -> None:
        self._now = max(self._now, t_ms)
