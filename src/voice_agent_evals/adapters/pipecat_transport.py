"""Pipecat transport: the synthetic caller connects to a Pipecat bot's websocket transport
(`SingleClientWebsocketServerTransport` or the FastAPI websocket transport) that uses
`ProtobufFrameSerializer`, and exchanges Pipecat's own protobuf frames.

Caller audio goes in as audio frames; the bot's output audio comes back as audio frames; tool
calls come back as transport messages (`OutputTransportMessageFrame`) carrying a
`caller.tool_call` payload. Needs the `pipecat` extra.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

import pipecat.frames.protobufs.frames_pb2 as frame_protos
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from voice_agent_evals.adapters.agent_events import parse_tool_call
from voice_agent_evals.adapters.clock import MonotonicClock
from voice_agent_evals.application.ports import CallSession, Clock, Transport, TransportError
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import Scenario

# Pipecat's generated protobuf module ships without type stubs, so its message class is Any.
_Frame: Any = getattr(frame_protos, "Frame")  # noqa: B009


def encode_audio(clip: AudioClip) -> bytes:
    frame = _Frame()
    frame.audio.audio = clip.pcm
    frame.audio.sample_rate = clip.sample_rate
    frame.audio.num_channels = 1
    return bytes(frame.SerializeToString())


class _PipecatSession(CallSession):
    def __init__(self, ws: ClientConnection, clock: Clock) -> None:
        self._ws = ws
        self._clock = clock
        self._audio: list[TimedFrame] = []
        self._tools: list[ToolCall] = []
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            async for data in self._ws:
                if isinstance(data, bytes):
                    self._handle(data)
        except ConnectionClosed:
            return

    def _handle(self, data: bytes) -> None:
        now = self._clock.now_ms()
        frame = _Frame.FromString(data)
        which: str | None = frame.WhichOneof("frame")
        if which == "audio":
            audio = frame.audio
            clip = AudioClip(bytes(audio.audio), int(audio.sample_rate))
            if int(audio.num_channels) == 2:
                clip = AudioClip.from_samples(clip.samples()[::2], clip.sample_rate)
            # Pipecat's output transport paces audio at the sender (write, then sleep one
            # chunk), so a chunk arrives when it starts playing.
            self._audio.append(TimedFrame(now, clip))
        elif which == "message":
            message = parse_tool_call(str(frame.message.data))
            if message is not None:
                self._tools.append(
                    ToolCall(message.name, message.arguments, now, message.result, message.error)
                )

    async def send(self, frame: AudioClip) -> None:
        await self._ws.send(encode_audio(frame))

    def drain_audio(self) -> list[TimedFrame]:
        frames, self._audio = self._audio, []
        return frames

    def drain_tool_calls(self) -> list[ToolCall]:
        calls, self._tools = self._tools, []
        return calls

    async def close(self) -> None:
        await self._ws.close()
        self._reader.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._reader


class PipecatTransport(Transport):
    name = "pipecat"

    def __init__(self, url: str, connect_timeout_s: float = 10.0) -> None:
        self._url = url
        self._timeout = connect_timeout_s

    def clock(self) -> Clock:
        return MonotonicClock()

    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession:
        try:
            ws = await asyncio.wait_for(connect(self._url, max_size=None), self._timeout)
        except (OSError, TimeoutError) as error:
            raise TransportError(f"cannot reach the Pipecat bot at {self._url}: {error}") from error
        return _PipecatSession(ws, clock)
