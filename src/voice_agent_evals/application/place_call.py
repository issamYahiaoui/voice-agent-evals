"""The synthetic caller: plays each turn's recorded audio at real pace and listens to the agent.

The loop works in 20 ms ticks. Every tick it sends exactly one caller frame (speech or silence),
waits for the tick to end on the transport's clock, and drains whatever the agent sent. Turn
boundaries are decided from what has been heard so far, the same way a person would: wait for
the agent to finish, pause, speak; or, for a barge-in turn, speak once the agent has been
talking for a while. A silence turn sends nothing: the caller keeps quiet and listens for up to
`silence_ms` after the agent last spoke, to see whether the agent prompts again.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from voice_agent_evals.application.ports import CallSession, Clock, Transport
from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip
from voice_agent_evals.domain.call import CallLog, TimedFrame, ToolCall, TurnWindow
from voice_agent_evals.domain.scenario import CallerTurn, Scenario, Timing

SILENT_FRAME = AudioClip.silence(FRAME_MS, SAMPLE_RATE)


@dataclass(slots=True)
class _Listener:
    """Online view of the agent's speech: is it talking, since when, when did it stop."""

    timing: Timing
    frames: list[TimedFrame] = field(default_factory=list[TimedFrame])
    tool_calls: list[ToolCall] = field(default_factory=list[ToolCall])
    speech_started_ms: float | None = None
    last_speech_ms: float | None = None

    def hear(self, session: CallSession) -> None:
        for frame in session.drain_audio():
            clip = (
                frame.clip
                if frame.clip.sample_rate == SAMPLE_RATE
                else frame.clip.resample(SAMPLE_RATE)
            )
            frame = TimedFrame(frame.t_ms, clip)
            self.frames.append(frame)
            if clip.is_speech():
                if (
                    self.last_speech_ms is None
                    or frame.t_ms - self.last_speech_ms > self.timing.merge_gap_ms
                ):
                    self.speech_started_ms = frame.t_ms
                self.last_speech_ms = frame.end_ms
        self.tool_calls.extend(session.drain_tool_calls())

    def talking_for_ms(self, now_ms: float) -> float:
        if self.speech_started_ms is None or self.last_speech_ms is None:
            return 0.0
        if now_ms - self.last_speech_ms > self.timing.merge_gap_ms:
            return 0.0
        return now_ms - self.speech_started_ms

    def finished_since(self, t_ms: float, now_ms: float) -> bool:
        """The agent spoke after `t_ms` and has been quiet for `end_silence_ms`."""
        return (
            self.last_speech_ms is not None
            and self.speech_started_ms is not None
            and self.last_speech_ms > t_ms
            and now_ms - self.last_speech_ms >= self.timing.end_silence_ms
        )


class PlaceCall:
    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    async def __call__(self, scenario: Scenario) -> CallLog:
        clock = self._transport.clock()
        session = await self._transport.connect(scenario, clock)
        try:
            return await _Call(scenario, session, clock, self._transport.name).run()
        finally:
            await session.close()


class _Call:
    def __init__(
        self, scenario: Scenario, session: CallSession, clock: Clock, transport: str
    ) -> None:
        self.scenario = scenario
        self.session = session
        self.clock = clock
        self.transport = transport
        self.timing = scenario.timing
        self.listener = _Listener(scenario.timing)
        self.caller_frames: list[TimedFrame] = []
        self.tick_ms = clock.now_ms()

    async def run(self) -> CallLog:
        start = self.tick_ms
        if self.scenario.agent_speaks_first:
            await self._listen_for_reply(since_ms=start, next_turn=self._turn(0))
        windows: list[TurnWindow] = []
        for index, turn in enumerate(self.scenario.turns):
            next_turn = self._turn(index + 1)
            if turn.silence_ms is not None:
                windows.append(self._stay_silent(index))
                await self._listen_for_reply(
                    windows[-1].speech_end_ms, next_turn, wait_ms=turn.silence_ms
                )
                continue
            if turn.barge_in is None:
                await self._idle(self.timing.pause_before_ms)
            windows.append(await self._speak(index, turn))
            await self._listen_for_reply(windows[-1].speech_end_ms, next_turn)
        await self._idle(self.timing.merge_gap_ms)
        await self.session.settle()
        self.listener.tool_calls.extend(self.session.drain_tool_calls())
        return CallLog(
            turns=tuple(windows),
            caller_frames=tuple(self.caller_frames),
            agent_frames=tuple(self.listener.frames),
            tool_calls=tuple(self.listener.tool_calls),
            duration_ms=self.tick_ms - start,
            transport=self.transport,
        )

    def _turn(self, index: int) -> CallerTurn | None:
        return self.scenario.turns[index] if index < len(self.scenario.turns) else None

    async def _tick(self, frame: AudioClip) -> None:
        """Send the frame covering [tick, tick + 20 ms) once that time has passed, like a
        microphone that can only send audio after capturing it."""
        start = self.tick_ms
        self.tick_ms += FRAME_MS
        await self.clock.sleep_until(self.tick_ms)
        self.caller_frames.append(TimedFrame(start, frame))
        await self.session.send(frame)
        self.listener.hear(self.session)

    async def _idle(self, duration_ms: float) -> None:
        end = self.tick_ms + duration_ms
        while self.tick_ms < end:
            await self._tick(SILENT_FRAME)

    async def _speak(self, index: int, turn: CallerTurn) -> TurnWindow:
        audio = (
            turn.audio
            if turn.audio.sample_rate == SAMPLE_RATE
            else turn.audio.resample(SAMPLE_RATE)
        )
        start = self.tick_ms
        bounds = audio.speech_bounds_ms(window_ms=2) or (0.0, audio.duration_ms)
        for frame in audio.frames(FRAME_MS):
            await self._tick(frame)
        return TurnWindow(
            index=index,
            start_ms=start,
            speech_start_ms=start + bounds[0],
            speech_end_ms=start + bounds[1],
            end_ms=self.tick_ms,
            barge_in=turn.barge_in is not None,
        )

    def _stay_silent(self, index: int) -> TurnWindow:
        """A no-input turn. The floor passed to the caller when the agent last went quiet, or now
        if the agent has not spoken; silence and response latency count from there."""
        now = self.tick_ms
        last = self.listener.last_speech_ms
        floor = last if last is not None and last <= now else now
        return TurnWindow(
            index=index,
            start_ms=floor,
            speech_start_ms=floor,
            speech_end_ms=floor,
            end_ms=floor,
            silent=True,
        )

    async def _listen_for_reply(
        self, since_ms: float, next_turn: CallerTurn | None, wait_ms: float | None = None
    ) -> None:
        """Listen until the agent has replied and gone quiet, or until it is time to cut in.

        If no reply has started `wait_ms` after `since_ms` (the response timeout by default),
        the turn has no reply."""
        deadline = since_ms + (self.timing.response_timeout_ms if wait_ms is None else wait_ms)
        cut_in_after = next_turn.barge_in.after_ms if next_turn and next_turn.barge_in else None
        while True:
            now = self.tick_ms
            if cut_in_after is not None and self.listener.talking_for_ms(now) >= cut_in_after:
                return
            if self.listener.finished_since(since_ms, now):
                return
            replying = (
                self.listener.last_speech_ms is not None and self.listener.last_speech_ms > since_ms
            )
            if now >= deadline and not replying:
                return
            if now >= deadline + self.timing.response_timeout_ms:
                return
            await self._tick(SILENT_FRAME)
