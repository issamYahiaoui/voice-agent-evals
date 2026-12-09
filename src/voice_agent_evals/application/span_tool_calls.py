"""Tool calls from the agent's OpenTelemetry spans instead of its own reports.

`SpanToolCalls` wraps any transport. Audio still goes through the wrapped transport; tool
calls come from the `execute_tool` spans in the traces that name the call (see
`domain.spans`). The agent needs no Caller-specific hook, only an OTLP exporter pointed at the
caller.

Spans are stamped with the time they started on the agent's wall clock, so a tool call lands in
the right turn even when the exporter delivers it seconds later. Both sides must share a clock
(same host, or NTP-synced hosts).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from voice_agent_evals.application.ports import (
    CallSession,
    Clock,
    SpanSource,
    Transport,
    TransportError,
)
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import Scenario
from voice_agent_evals.domain.spans import to_tool_call, tool_spans_for_call


class _SpanSession(CallSession):
    def __init__(
        self,
        inner: CallSession,
        source: SpanSource,
        clock: Clock,
        origin_unix_ns: int,
        grace_ms: float,
    ) -> None:
        self._inner = inner
        self._source = source
        self._clock = clock
        self._origin = origin_unix_ns
        self._grace_ms = grace_ms
        self._ids = inner.call_ids()
        self._seen: set[tuple[str, str]] = set()

    async def send(self, frame: AudioClip) -> None:
        await self._inner.send(frame)

    def drain_audio(self) -> list[TimedFrame]:
        return self._inner.drain_audio()

    def drain_tool_calls(self) -> list[ToolCall]:
        self._inner.drain_tool_calls()  # reports from an agent hook are ignored in this mode
        calls: list[ToolCall] = []
        for span in tool_spans_for_call(self._source.spans(), self._ids):
            key = (span.trace_id, span.span_id)
            if key not in self._seen:
                self._seen.add(key)
                calls.append(to_tool_call(span, self._origin))
        return calls

    def call_ids(self) -> frozenset[str]:
        return self._ids

    async def settle(self) -> None:
        await self._inner.settle()
        await self._clock.sleep_until(self._clock.now_ms() + self._grace_ms)

    async def close(self) -> None:
        await self._inner.close()


class SpanToolCalls(Transport):
    def __init__(
        self,
        inner: Transport,
        source: SpanSource,
        grace_ms: float = 2000.0,
        wall_clock_ns: Callable[[], int] = time.time_ns,
    ) -> None:
        self.name = inner.name
        self._inner = inner
        self._source = source
        self._grace_ms = grace_ms
        self._wall_clock_ns = wall_clock_ns
        self._started = False
        self._starting = asyncio.Lock()

    def clock(self) -> Clock:
        return self._inner.clock()

    async def _ensure_started(self) -> None:
        """Start the span source once, even when several calls connect at the same moment."""
        async with self._starting:
            if self._started:
                return
            try:
                await self._source.start()
            except OSError as error:
                raise TransportError(str(error)) from error
            self._started = True

    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession:
        await self._ensure_started()
        # The call clock's zero on the wall clock, so span start times map onto the call.
        origin = self._wall_clock_ns() - int(clock.now_ms() * 1e6)
        session = await self._inner.connect(scenario, clock)
        if not session.call_ids():
            await session.close()
            raise TransportError(
                f"the {self.name} transport cannot match spans to a call; "
                "use tool calls reported by the agent instead"
            )
        return _SpanSession(session, self._source, clock, origin, self._grace_ms)

    async def aclose(self) -> None:
        if self._started:
            await self._source.stop()
            self._started = False
        await self._inner.aclose()
