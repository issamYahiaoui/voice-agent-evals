"""LiveKit transport: the synthetic caller joins a room as a participant, publishes the
recorded audio as its microphone, and subscribes to the agent's audio.

A fresh room per call; the agent is dispatched to it by the LiveKit server (automatic dispatch,
or explicit dispatch when `agent_name` is set). Tool calls arrive as text streams on
`caller.tool_calls`, or from the agent's spans, which name the room. Needs the `livekit` extra.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from livekit import api, rtc

from voice_agent_evals.adapters.agent_events import TOOL_CALL_TOPIC, parse_tool_call
from voice_agent_evals.adapters.clock import MonotonicClock
from voice_agent_evals.application.ports import CallSession, Clock, Transport, TransportError
from voice_agent_evals.domain.audio import SAMPLE_RATE, AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import Scenario

CALLER_IDENTITY = "caller"


class _LiveKitSession(CallSession):
    def __init__(
        self, room: rtc.Room, source: rtc.AudioSource, clock: Clock, lkapi: api.LiveKitAPI
    ) -> None:
        self._room = room
        self._source = source
        self._clock = clock
        self._lkapi = lkapi
        self._audio: list[TimedFrame] = []
        self._tools: list[ToolCall] = []
        self._tasks: set[asyncio.Task[None]] = set()
        self._ids: frozenset[str] = frozenset()
        self.agent_ready = asyncio.Event()
        room.on("track_subscribed", self._on_track)  # pyright: ignore[reportUnknownMemberType]  # untyped callback
        room.register_text_stream_handler(TOOL_CALL_TOPIC, self._on_text)

    def _spawn(self, coro: Any) -> None:
        task: asyncio.Task[None] = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _on_track(
        self, track: rtc.Track, _pub: rtc.RemoteTrackPublication, _p: rtc.RemoteParticipant
    ) -> None:
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            self._spawn(self._listen(track))

    async def _listen(self, track: rtc.Track) -> None:
        stream = rtc.AudioStream.from_track(
            track=track, sample_rate=SAMPLE_RATE, num_channels=1, frame_size_ms=20
        )
        self.agent_ready.set()
        try:
            async for event in stream:
                frame = event.frame
                clip = AudioClip(bytes(frame.data), frame.sample_rate)
                self._audio.append(TimedFrame(self._clock.now_ms() - clip.duration_ms, clip))
        finally:
            await stream.aclose()

    def _on_text(self, reader: rtc.TextStreamReader, _identity: str) -> None:
        self._spawn(self._read_tool_call(reader))

    async def _read_tool_call(self, reader: rtc.TextStreamReader) -> None:
        message = parse_tool_call(await reader.read_all())
        if message is not None:
            self._tools.append(
                ToolCall(
                    message.name,
                    message.arguments,
                    self._clock.now_ms(),
                    message.result,
                    message.error,
                )
            )

    async def send(self, frame: AudioClip) -> None:
        await self._source.capture_frame(
            rtc.AudioFrame(frame.pcm, frame.sample_rate, 1, frame.sample_count)
        )

    def drain_audio(self) -> list[TimedFrame]:
        frames, self._audio = self._audio, []
        return frames

    def drain_tool_calls(self) -> list[ToolCall]:
        calls, self._tools = self._tools, []
        return calls

    def call_ids(self) -> frozenset[str]:
        return self._ids

    async def learn_room_id(self) -> None:
        """LiveKit Agents stamps the room id on every span of a job; add it once known."""
        sid = await self._room.sid
        self._ids = frozenset({self._room.name, sid} - {""})

    async def close(self) -> None:
        name = self._room.name
        for task in list(self._tasks):
            task.cancel()
        await self._room.disconnect()
        await self._source.aclose()
        try:
            await self._lkapi.room.delete_room(api.DeleteRoomRequest(room=name))
        finally:
            await self._lkapi.aclose()


class LiveKitTransport(Transport):
    name = "livekit"

    def __init__(
        self,
        url: str,
        api_key: str,
        api_secret: str,
        agent_timeout_s: float = 20.0,
        agent_name: str | None = None,
    ) -> None:
        self._url = url
        self._key = api_key
        self._secret = api_secret
        self._timeout = agent_timeout_s
        self._agent_name = agent_name

    def clock(self) -> Clock:
        return MonotonicClock()

    def _token(self, room: str) -> str:
        grants = api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True)
        return (
            api.AccessToken(self._key, self._secret)
            .with_identity(CALLER_IDENTITY)
            .with_name("Caller")
            .with_grants(grants)
            .to_jwt()
        )

    def room_name(self, scenario: Scenario) -> str:
        """A fresh room per call, named after the scenario so it is easy to find on the server."""
        return f"caller-{scenario.name}-{uuid.uuid4().hex[:8]}"

    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession:
        room_name = self.room_name(scenario)
        lkapi = api.LiveKitAPI(self._url.replace("ws", "http", 1), self._key, self._secret)
        if self._agent_name:
            await lkapi.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(agent_name=self._agent_name, room=room_name)
            )
        room = rtc.Room()
        source = rtc.AudioSource(SAMPLE_RATE, 1, queue_size_ms=100)
        session = _LiveKitSession(room, source, clock, lkapi)
        try:
            await room.connect(self._url, self._token(room_name))
            track = rtc.LocalAudioTrack.create_audio_track("caller-mic", source)
            options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
            await room.local_participant.publish_track(track, options)
            await asyncio.wait_for(session.agent_ready.wait(), self._timeout)
            await asyncio.wait_for(session.learn_room_id(), self._timeout)
        except (TimeoutError, rtc.ConnectError) as error:
            await session.close()
            raise TransportError(
                f"no agent joined {room_name} within {self._timeout:.0f} s"
            ) from error
        return session
