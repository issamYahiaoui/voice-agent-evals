"""Record a call in a LiveKit room: join as a hidden participant that publishes nothing,
subscribe to the caller's and the agent's microphones, and stamp every frame on one clock.

The agent is the participant LiveKit marks as an agent. The caller is the participant named by
`caller_identity`, or else the first other participant that publishes audio. Recording ends when
the caller leaves, the room closes, `stop` is set, or `max_duration_s` passes. Needs the
`livekit` extra.
"""

from __future__ import annotations

import asyncio
from typing import Any

from livekit import api, rtc

from voice_agent_evals.adapters.clock import MonotonicClock
from voice_agent_evals.application.ports import CallListener, TransportError
from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip
from voice_agent_evals.domain.call import TimedFrame
from voice_agent_evals.domain.recording import RecordedAudio

RECORDER_IDENTITY = "caller-recorder"


class _Recording:
    """State of one recording: who is who, and the frames heard from each side."""

    def __init__(self, caller_identity: str | None) -> None:
        self.clock = MonotonicClock()
        self.caller_identity = caller_identity
        self.agent_identity: str | None = None
        self.caller: list[TimedFrame] = []
        self.agent: list[TimedFrame] = []
        self.ended = asyncio.Event()
        self.tasks: set[asyncio.Task[None]] = set()

    def frames_for(self, participant: rtc.RemoteParticipant) -> list[TimedFrame] | None:
        if participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT:
            self.agent_identity = self.agent_identity or participant.identity
            return self.agent if participant.identity == self.agent_identity else None
        self.caller_identity = self.caller_identity or participant.identity
        return self.caller if participant.identity == self.caller_identity else None

    def spawn(self, coro: Any) -> None:
        task: asyncio.Task[None] = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def listen(self, track: rtc.Track, frames: list[TimedFrame]) -> None:
        stream = rtc.AudioStream.from_track(
            track=track, sample_rate=SAMPLE_RATE, num_channels=1, frame_size_ms=FRAME_MS
        )
        try:
            async for event in stream:
                clip = AudioClip(bytes(event.frame.data), event.frame.sample_rate)
                frames.append(TimedFrame(self.clock.now_ms() - clip.duration_ms, clip))
        finally:
            await stream.aclose()


class LiveKitListener(CallListener):
    def __init__(
        self,
        url: str,
        api_key: str,
        api_secret: str,
        room: str,
        *,
        caller_identity: str | None = None,
        max_duration_s: float = 600.0,
    ) -> None:
        self._url = url
        self._key = api_key
        self._secret = api_secret
        self._room = room
        self._caller_identity = caller_identity
        self._max_duration_s = max_duration_s

    def _token(self) -> str:
        grants = api.VideoGrants(
            room_join=True,
            room=self._room,
            can_publish=False,
            can_publish_data=False,
            can_subscribe=True,
            hidden=True,
        )
        return (
            api.AccessToken(self._key, self._secret)
            .with_identity(RECORDER_IDENTITY)
            .with_name("Caller recorder")
            .with_grants(grants)
            .to_jwt()
        )

    async def record(self, stop: asyncio.Event) -> RecordedAudio:
        state = _Recording(self._caller_identity)
        room = rtc.Room()

        def on_track(
            track: rtc.Track, _pub: rtc.RemoteTrackPublication, who: rtc.RemoteParticipant
        ) -> None:
            frames = state.frames_for(who) if track.kind == rtc.TrackKind.KIND_AUDIO else None
            if frames is not None:
                state.spawn(state.listen(track, frames))

        def on_left(who: rtc.RemoteParticipant) -> None:
            if who.identity == state.caller_identity:
                state.ended.set()

        room.on("track_subscribed", on_track)  # pyright: ignore[reportUnknownMemberType]  # untyped callback
        room.on("participant_disconnected", on_left)  # pyright: ignore[reportUnknownMemberType]  # untyped callback
        room.on("disconnected", lambda *_: state.ended.set())  # pyright: ignore[reportUnknownMemberType, reportUnknownLambdaType]  # untyped callback
        try:
            await room.connect(self._url, self._token())
        except rtc.ConnectError as error:
            raise TransportError(f"could not join LiveKit room {self._room}: {error}") from error
        try:
            await _first_of(stop, state.ended, timeout_s=self._max_duration_s)
            duration = state.clock.now_ms()
        finally:
            for task in list(state.tasks):
                task.cancel()
            await room.disconnect()
        return RecordedAudio(tuple(state.caller), tuple(state.agent), duration)


async def _first_of(*events: asyncio.Event, timeout_s: float) -> None:
    waits = [asyncio.create_task(e.wait()) for e in events]
    try:
        await asyncio.wait(waits, timeout=timeout_s, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for wait in waits:
            wait.cancel()
