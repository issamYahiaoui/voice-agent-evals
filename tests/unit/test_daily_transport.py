"""The Daily transport against a fake Daily call: no SDK, no network, virtual time."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from tests.helpers import run_loopback, scenario
from voice_agent_evals.adapters.agent_events import ToolCallMessage
from voice_agent_evals.adapters.clock import VirtualClock
from voice_agent_evals.adapters.daily_transport import (
    DailyCall,
    DailyCallEvents,
    DailyError,
    DailyRoom,
    DailyTransport,
    FixedRoom,
    PipecatRunnerRooms,
)
from voice_agent_evals.adapters.fake_agent import ScriptedAgentCore
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.config import Settings
from voice_agent_evals.domain.audio import FRAME_MS, AudioClip
from voice_agent_evals.domain.scenario import AgentScript
from voice_agent_evals.wiring import ConfigError, build_transport

ROOM = DailyRoom("https://caller.daily.co/test-room", "token-1")


class FakeDailyCall(DailyCall):
    """A Daily room holding the scripted agent, on the caller's virtual clock. Each caller frame
    is answered with the agent's audio for the same 20 ms, delivered once it has fully arrived,
    the way Daily's audio renderer delivers it. Tool calls arrive as app messages."""

    def __init__(
        self,
        clock: VirtualClock,
        script: AgentScript | None,
        join_error: str | None = None,
        extra_messages: tuple[Any, ...] = (),
    ) -> None:
        self._clock = clock
        self._agent = ScriptedAgentCore(script) if script is not None else None
        self._join_error = join_error
        self._extra = extra_messages
        self._events: DailyCallEvents | None = None
        self.joined: DailyRoom | None = None
        self.sent: list[AudioClip] = []
        self.left = False

    async def join(self, room: DailyRoom, events: DailyCallEvents) -> None:
        if self._join_error:
            raise DailyError(self._join_error)
        self.joined = room
        self._events = events
        if self._agent is not None:
            self._agent.start(self._clock.now_ms())
            events.on_agent_joined()

    async def send_audio(self, clip: AudioClip) -> None:
        self.sent.append(clip)
        if self._agent is None or self._events is None:
            return
        start = self._clock.now_ms() - clip.duration_ms
        self._agent.on_caller_frame(start, clip)
        self._events.on_agent_audio(self._agent.render(start, FRAME_MS))
        for message in self._extra:
            self._events.on_app_message(message)
        self._extra = ()
        for call in self._agent.take_tool_calls(self._clock.now_ms()):
            report = ToolCallMessage(name=call.name, arguments=call.arguments)
            self._events.on_app_message(report.model_dump())

    async def leave(self) -> None:
        self.left = True


def transport_with(
    script: AgentScript | None, **fake: Any
) -> tuple[DailyTransport, list[FakeDailyCall]]:
    calls: list[FakeDailyCall] = []
    clock = VirtualClock()

    def new_call() -> FakeDailyCall:
        calls.append(FakeDailyCall(clock, script, **fake))
        return calls[-1]

    transport = DailyTransport(FixedRoom(ROOM.url, ROOM.token), new_call, 0.05, lambda: clock)
    return transport, calls


def runner(transport: DailyTransport) -> RunScenario:
    return RunScenario(transport, ToneSpeechToText(), KeywordJudge())


async def test_a_scenario_over_daily_matches_the_same_call_on_loopback() -> None:
    s = scenario("order_status")
    transport, calls = transport_with(s.fake_agent)

    result = await runner(transport)(s)
    expected = await run_loopback(s)

    assert result.passed, result.failures
    assert result.log.transport == "daily"
    assert [o.latency_ms for o in result.outcomes] == [o.latency_ms for o in expected.outcomes]
    assert [c.name for c in result.log.tool_calls] == [c.name for c in expected.log.tool_calls]
    (call,) = calls
    assert call.joined == ROOM
    assert call.left
    assert len(call.sent) == len(result.log.caller_frames)


async def test_app_messages_that_are_not_tool_calls_are_ignored() -> None:
    s = scenario("order_status")
    tool = {"type": "caller.tool_call", "name": "from_json_text", "arguments": {"a": 1}}
    others = ({"label": "rtvi-ai", "type": "bot-ready"}, 42, None, "not json", json.dumps(tool))
    transport, _ = transport_with(s.fake_agent, extra_messages=others)

    result = await runner(transport)(s)

    names = [c.name for c in result.log.tool_calls]
    assert names[0] == "from_json_text"
    assert result.log.tool_calls[0].arguments == {"a": 1}
    assert names[1:] == [c.name for c in (await run_loopback(s)).log.tool_calls]


async def test_no_agent_in_the_room_is_a_transport_error_and_the_caller_leaves() -> None:
    transport, calls = transport_with(None)

    with pytest.raises(TransportError, match=r"no agent joined the Daily room .*test-room"):
        await runner(transport)(scenario("order_status"))
    assert calls[0].left


async def test_a_refused_join_is_a_transport_error() -> None:
    transport, calls = transport_with(None, join_error="room not found")

    with pytest.raises(TransportError, match="room not found"):
        await runner(transport)(scenario("order_status"))
    assert calls[0].left


def runner_rooms(handler: Callable[[httpx.Request], httpx.Response]) -> PipecatRunnerRooms:
    return PipecatRunnerRooms(
        "http://bots.local/start", http_transport=httpx.MockTransport(handler)
    )


async def test_the_pipecat_runner_gives_each_call_a_fresh_room() -> None:
    requests: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        n = len(requests)
        body = {"dailyRoom": f"https://x.daily.co/r{n}", "dailyToken": f"t{n}", "sessionId": "s"}
        return httpx.Response(200, json=body)

    rooms = runner_rooms(handler)
    s = scenario("order_status")

    assert await rooms.room(s) == DailyRoom("https://x.daily.co/r1", "t1")
    assert await rooms.room(s) == DailyRoom("https://x.daily.co/r2", "t2")
    assert requests[0] == {
        "transport": "daily",
        "createDailyRoom": True,
        "body": {"caller_scenario": s.name},
    }


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(500, text="boom"), "failed"),
        (httpx.Response(200, json={"sessionId": "s"}), "returned no Daily room"),
        (httpx.Response(200, text="<html>"), "returned no Daily room"),
    ],
)
async def test_a_failing_pipecat_runner_is_a_transport_error(
    response: httpx.Response, message: str
) -> None:
    rooms = runner_rooms(lambda _request: response)

    with pytest.raises(TransportError, match=message):
        await rooms.room(scenario("order_status"))


def test_wiring_needs_a_start_url_or_a_room(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CALLER_DAILY_START_URL", "CALLER_DAILY_ROOM_URL", "DAILY_ROOM_URL"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ConfigError, match="CALLER_DAILY_START_URL"):
        build_transport(Settings(_env_file=None), "daily")  # pyright: ignore[reportCallIssue]  # pydantic-settings init kwarg


def test_wiring_builds_the_daily_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("daily")
    monkeypatch.setenv("DAILY_ROOM_URL", "https://x.daily.co/room")

    transport = build_transport(Settings(_env_file=None), "daily")  # pyright: ignore[reportCallIssue]  # pydantic-settings init kwarg

    assert isinstance(transport, DailyTransport)
    assert transport.name == "daily"


async def test_empty_daily_settings_from_a_copied_env_file_mean_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("daily")
    from voice_agent_evals.adapters.daily_sdk import SdkDailyCall

    for name in ("CALLER_DAILY_START_URL", "CALLER_DAILY_TOKEN", "CALLER_DAILY_AGENT_NAME"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("CALLER_DAILY_ROOM_URL", "https://x.daily.co/room")

    transport = build_transport(Settings(_env_file=None), "daily")  # pyright: ignore[reportCallIssue]  # pydantic-settings init kwarg

    assert isinstance(transport, DailyTransport)
    room = await transport._rooms.room(scenario("order_status"))  # pyright: ignore[reportPrivateUsage]
    assert room == DailyRoom("https://x.daily.co/room", None)
    call = transport._new_call()  # pyright: ignore[reportPrivateUsage]
    assert isinstance(call, SdkDailyCall)
    assert call._agent_name is None  # pyright: ignore[reportPrivateUsage]
    await call.leave()
