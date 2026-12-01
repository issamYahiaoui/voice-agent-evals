"""Loopback transport: the scripted fake agent in-process, no network.

On the default virtual clock a call is exact and takes milliseconds of wall time. With
`realtime=True` the agent runs as its own task on the monotonic clock, frames are stamped when
they arrive, and the caller measures latency the same way it does over a network transport;
the benchmark uses that mode to measure the caller's own measurement error.
"""

from __future__ import annotations

import asyncio
import contextlib

from voice_agent_evals.adapters.clock import MonotonicClock, VirtualClock
from voice_agent_evals.adapters.fake_agent import ScriptedAgentCore
from voice_agent_evals.application.ports import CallSession, Clock, Transport, TransportError
from voice_agent_evals.domain.audio import FRAME_MS, AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import AgentScript, Scenario


class _VirtualSession(CallSession):
    def __init__(self, agent: ScriptedAgentCore, clock: Clock) -> None:
        self._agent = agent
        self._clock = clock
        self._rendered_until = clock.now_ms()
        agent.start(clock.now_ms())

    async def send(self, frame: AudioClip) -> None:
        self._agent.on_caller_frame(self._clock.now_ms() - frame.duration_ms, frame)

    def drain_audio(self) -> list[TimedFrame]:
        frames: list[TimedFrame] = []
        while self._rendered_until + FRAME_MS <= self._clock.now_ms():
            frames.append(
                TimedFrame(self._rendered_until, self._agent.render(self._rendered_until))
            )
            self._rendered_until += FRAME_MS
        return frames

    def drain_tool_calls(self) -> list[ToolCall]:
        return self._agent.take_tool_calls(self._clock.now_ms())

    async def close(self) -> None:
        return None


class _RealtimeSession(CallSession):
    """The agent plays out on its own task; the caller stamps each frame on arrival."""

    def __init__(self, agent: ScriptedAgentCore, clock: Clock) -> None:
        self._agent = agent
        self._clock = clock
        self._audio: list[TimedFrame] = []
        self._tools: list[ToolCall] = []
        agent.start(clock.now_ms())
        self._task = asyncio.create_task(self._play())

    async def _play(self) -> None:
        t = self._clock.now_ms()
        while True:
            frame = self._agent.render(t)
            t += FRAME_MS
            await self._clock.sleep_until(t)
            arrived = self._clock.now_ms()
            self._audio.append(TimedFrame(arrived - FRAME_MS, frame))
            self._tools.extend(
                ToolCall(c.name, c.arguments, arrived) for c in self._agent.take_tool_calls(arrived)
            )

    async def send(self, frame: AudioClip) -> None:
        self._agent.on_caller_frame(self._clock.now_ms() - frame.duration_ms, frame)

    def drain_audio(self) -> list[TimedFrame]:
        frames, self._audio = self._audio, []
        return frames

    def drain_tool_calls(self) -> list[ToolCall]:
        calls, self._tools = self._tools, []
        return calls

    async def close(self) -> None:
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task


class LoopbackTransport(Transport):
    name = "loopback"

    def __init__(self, realtime: bool = False, default_script: AgentScript | None = None) -> None:
        self._realtime = realtime
        self._default_script = default_script

    def clock(self) -> Clock:
        return MonotonicClock() if self._realtime else VirtualClock()

    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession:
        script = scenario.fake_agent or self._default_script
        if script is None:
            raise TransportError(
                f"scenario {scenario.name!r} has no fake_agent script for loopback"
            )
        agent = ScriptedAgentCore(script)
        if self._realtime:
            return _RealtimeSession(agent, clock)
        return _VirtualSession(agent, clock)
