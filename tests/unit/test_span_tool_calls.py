"""SpanToolCalls: tool calls from spans, wrapped around any transport."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

import pytest

from tests.helpers import scenario
from voice_agent_evals.adapters.clock import VirtualClock
from voice_agent_evals.application.ports import (
    CallSession,
    Clock,
    SpanSource,
    Transport,
    TransportError,
)
from voice_agent_evals.application.span_tool_calls import SpanToolCalls
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import Scenario
from voice_agent_evals.domain.spans import Span

ROOM = "caller-room-1"
WALL_AT_START_NS = 1_700_000_000_000_000_000
MS = 1_000_000


class FakeSession(CallSession):
    def __init__(self, ids: frozenset[str]) -> None:
        self.ids = ids
        self.closed = False

    async def send(self, frame: AudioClip) -> None:
        return None

    def drain_audio(self) -> list[TimedFrame]:
        return []

    def drain_tool_calls(self) -> list[ToolCall]:
        return [ToolCall("reported_by_hook")]

    def call_ids(self) -> frozenset[str]:
        return self.ids

    async def close(self) -> None:
        self.closed = True


class FakeTransport(Transport):
    name = "fake"

    def __init__(self, ids: frozenset[str]) -> None:
        self.session = FakeSession(ids)
        self.closed = False

    def clock(self) -> Clock:
        return VirtualClock()

    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession:
        return self.session

    async def aclose(self) -> None:
        self.closed = True


class FakeSpans(SpanSource):
    def __init__(self) -> None:
        self.received: list[Span] = []
        self.running = False
        self.starts = 0

    def spans(self) -> Sequence[Span]:
        return self.received

    async def start(self) -> None:
        self.starts += 1
        await asyncio.sleep(0)  # a real receiver binds a socket here; let others run meanwhile
        self.running = True

    async def stop(self) -> None:
        self.running = False


def tool_span(span_id: str, start_ms: int, room: str = ROOM) -> Span:
    return Span(
        f"trace-of-{room}",
        span_id,
        "execute_tool lookup_order",
        WALL_AT_START_NS + start_ms * MS,
        {"gen_ai.tool.name": "lookup_order", "gen_ai.conversation.id": room},
    )


async def test_tool_calls_come_from_spans_once_each_and_hook_reports_are_ignored() -> None:
    spans = FakeSpans()
    transport = SpanToolCalls(
        FakeTransport(frozenset({ROOM})), spans, wall_clock_ns=lambda: WALL_AT_START_NS
    )
    clock = transport.clock()
    session = await transport.connect(scenario("order_status"), clock)
    assert spans.running
    assert session.drain_tool_calls() == []
    spans.received.append(tool_span("a", 1200))
    first = session.drain_tool_calls()
    assert [(c.name, c.t_ms) for c in first] == [("lookup_order", 1200.0)]
    spans.received.append(tool_span("b", 3000, room="another-call"))
    assert session.drain_tool_calls() == []


async def test_settle_waits_the_grace_period_on_the_call_clock() -> None:
    transport = SpanToolCalls(FakeTransport(frozenset({ROOM})), FakeSpans(), grace_ms=1500)
    clock = transport.clock()
    session = await transport.connect(scenario("order_status"), clock)
    await session.settle()
    assert clock.now_ms() == 1500


async def test_a_transport_without_call_ids_is_refused() -> None:
    inner = FakeTransport(frozenset())
    transport = SpanToolCalls(inner, FakeSpans())
    with pytest.raises(TransportError, match="cannot match spans"):
        await transport.connect(scenario("order_status"), transport.clock())
    assert inner.session.closed


async def test_aclose_stops_the_receiver_and_the_inner_transport() -> None:
    spans, inner = FakeSpans(), FakeTransport(frozenset({ROOM}))
    transport = SpanToolCalls(inner, spans)
    await transport.connect(scenario("order_status"), transport.clock())
    await transport.aclose()
    assert not spans.running
    assert inner.closed


async def test_calls_connecting_at_once_start_the_receiver_once() -> None:
    spans = FakeSpans()
    transport = SpanToolCalls(FakeTransport(frozenset({ROOM})), spans)
    await asyncio.gather(
        *(transport.connect(scenario("order_status"), transport.clock()) for _ in range(4))
    )
    assert spans.starts == 1
    assert spans.running
