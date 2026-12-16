"""Daily transport: the synthetic caller joins a Daily room as a participant, sends the recorded
audio as its microphone, and listens to the agent's microphone. This is how Pipecat bots that
use `DailyTransport` take calls.

Each call needs a room with a bot in it. `PipecatRunnerRooms` asks a Pipecat runner's `/start`
endpoint for a fresh room per call, which starts a fresh bot; `FixedRoom` joins one room whose
bot is already waiting. Tool calls arrive as Daily app messages carrying a `caller.tool_call`
payload, which is what a Pipecat bot's `OutputTransportMessageFrame` becomes on Daily.

This module holds no SDK code: the room is reached through `DailyCall`, implemented with the
Daily Python SDK in `daily_sdk` (the `daily` extra) and with a fake in the tests.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from voice_agent_evals.adapters.agent_events import parse_tool_call
from voice_agent_evals.adapters.clock import MonotonicClock
from voice_agent_evals.application.ports import CallSession, Clock, Transport, TransportError
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import Scenario


@dataclass(frozen=True, slots=True)
class DailyRoom:
    url: str
    token: str | None = None


class DailyError(RuntimeError):
    """Daily refused or dropped the call."""


class DailyCallEvents(Protocol):
    """What a `DailyCall` reports. Always called on the event loop that joined."""

    def on_agent_joined(self) -> None: ...

    def on_agent_audio(self, clip: AudioClip) -> None:
        """One chunk of the agent's audio that has just finished arriving."""
        ...

    def on_app_message(self, message: Any) -> None: ...


class DailyCall(ABC):
    """The caller's side of one call in a Daily room."""

    @abstractmethod
    async def join(self, room: DailyRoom, events: DailyCallEvents) -> None:
        """Join the room; raise `DailyError` if Daily refuses."""

    @abstractmethod
    async def send_audio(self, clip: AudioClip) -> None:
        """Send one caller frame and return once Daily has taken it."""

    @abstractmethod
    async def leave(self) -> None: ...


class RoomSource(ABC):
    """Where each call's room comes from."""

    @abstractmethod
    async def room(self, scenario: Scenario) -> DailyRoom: ...


class FixedRoom(RoomSource):
    """One room whose bot is already in it. One call at a time, and only while the bot stays."""

    def __init__(self, url: str, token: str | None = None) -> None:
        self._room = DailyRoom(url, token)

    async def room(self, scenario: Scenario) -> DailyRoom:
        return self._room


class _StartResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    daily_room: str = Field(alias="dailyRoom", min_length=1)
    daily_token: str | None = Field(default=None, alias="dailyToken")


class PipecatRunnerRooms(RoomSource):
    """A fresh room and a fresh bot per call, from a Pipecat runner's `POST /start`."""

    def __init__(
        self,
        start_url: str,
        timeout_s: float = 20.0,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = start_url
        self._timeout = timeout_s
        self._http_transport = http_transport

    async def room(self, scenario: Scenario) -> DailyRoom:
        body = {
            "transport": "daily",
            "createDailyRoom": True,
            "body": {"caller_scenario": scenario.name},
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._http_transport
            ) as http:
                response = await http.post(self._url, json=body)
                response.raise_for_status()
            started = _StartResponse.model_validate_json(response.content)
        except httpx.HTTPError as error:
            raise TransportError(f"the Pipecat runner at {self._url} failed: {error}") from error
        except ValidationError as error:
            raise TransportError(
                f"the Pipecat runner at {self._url} returned no Daily room: {error}"
            ) from error
        return DailyRoom(started.daily_room, started.daily_token)


class _DailySession(CallSession):
    def __init__(self, call: DailyCall, clock: Clock) -> None:
        self._call = call
        self._clock = clock
        self._audio: list[TimedFrame] = []
        self._tools: list[ToolCall] = []
        self.agent_ready = asyncio.Event()

    def on_agent_joined(self) -> None:
        self.agent_ready.set()

    def on_agent_audio(self, clip: AudioClip) -> None:
        # Daily's audio renderer hands over a chunk once it has fully arrived, so the chunk
        # started playing one chunk earlier.
        self._audio.append(TimedFrame(self._clock.now_ms() - clip.duration_ms, clip))

    def on_app_message(self, message: Any) -> None:
        if not isinstance(message, str | bytes | dict):
            return
        parsed = parse_tool_call(message)  # pyright: ignore[reportUnknownArgumentType]  # JSON from the room
        if parsed is not None:
            self._tools.append(
                ToolCall(
                    parsed.name,
                    parsed.arguments,
                    self._clock.now_ms(),
                    parsed.result,
                    parsed.error,
                )
            )

    async def send(self, frame: AudioClip) -> None:
        await self._call.send_audio(frame)

    def drain_audio(self) -> list[TimedFrame]:
        frames, self._audio = self._audio, []
        return frames

    def drain_tool_calls(self) -> list[ToolCall]:
        calls, self._tools = self._tools, []
        return calls

    async def close(self) -> None:
        await self._call.leave()


class DailyTransport(Transport):
    name = "daily"

    def __init__(
        self,
        rooms: RoomSource,
        new_call: Callable[[], DailyCall],
        agent_timeout_s: float = 20.0,
        clock: Callable[[], Clock] = MonotonicClock,
    ) -> None:
        self._rooms = rooms
        self._new_call = new_call
        self._timeout = agent_timeout_s
        self._clock = clock

    def clock(self) -> Clock:
        return self._clock()

    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession:
        room = await self._rooms.room(scenario)
        call = self._new_call()
        session = _DailySession(call, clock)
        try:
            await asyncio.wait_for(call.join(room, session), self._timeout)
            await asyncio.wait_for(session.agent_ready.wait(), self._timeout)
        except DailyError as error:
            await session.close()
            raise TransportError(f"cannot join the Daily room {room.url}: {error}") from error
        except TimeoutError as error:
            await session.close()
            raise TransportError(
                f"no agent joined the Daily room {room.url} within {self._timeout:.0f} s"
            ) from error
        return session
