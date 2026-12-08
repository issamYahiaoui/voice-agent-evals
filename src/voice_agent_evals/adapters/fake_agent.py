"""A scripted voice agent with no models: it hears caller speech by energy, replies from a
script with tone speech, reports tool calls, stops when interrupted, and, if the script says so,
prompts again when nobody has spoken for a while. Caller speech that starts while it is saying
something it does not stop for is a backchannel: it keeps talking and does not reply to it.

The same core runs in-process behind the loopback transport and inside the sample LiveKit and
Pipecat bots, so every transport can be tested without keys. Time is whatever the host passes
in, which is what lets the loopback run on a virtual clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from voice_agent_evals.adapters.tone_speech import synthesize
from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip, samples_for
from voice_agent_evals.domain.call import ToolCall
from voice_agent_evals.domain.scenario import AgentScript, ScriptedReply

ENDPOINT_SILENCE_MS = 600.0
"""How long the caller must be quiet before the fake agent treats the utterance as finished."""
BARGE_IN_SPEECH_MS = 60.0
"""How much caller speech, while the agent talks, counts as an interruption."""


@dataclass(slots=True)
class _Utterance:
    start_ms: float
    clip: AudioClip
    stop_ms: float | None = None
    interruptible: bool = True

    @property
    def end_ms(self) -> float:
        natural = self.start_ms + self.clip.duration_ms
        return natural if self.stop_ms is None else min(natural, self.stop_ms)


@dataclass(slots=True)
class ScriptedAgentCore:
    script: AgentScript
    sample_rate: int = SAMPLE_RATE
    utterances: list[_Utterance] = field(default_factory=list[_Utterance])
    pending_tools: list[ToolCall] = field(default_factory=list[ToolCall])
    _next_reply: int = 0
    _speech_started_ms: float | None = None
    _speech_end_ms: float | None = None
    _caller_talking_ms: float = 0.0
    _caller_spoke_until_ms: float = 0.0
    _backchannel: bool = False

    def start(self, t_ms: float) -> None:
        self._caller_spoke_until_ms = t_ms
        if self.script.greeting:
            self._say(t_ms + 200.0, self.script.greeting, interruptible=True)

    def on_caller_frame(self, t_ms: float, clip: AudioClip) -> None:
        bounds = clip.speech_bounds_ms(window_ms=2)
        if bounds is not None:
            if self._speech_started_ms is None:
                self._speech_started_ms = t_ms + bounds[0]
                self._backchannel = self._talking_uninterruptibly(self._speech_started_ms)
            self._speech_end_ms = t_ms + bounds[1]
            self._caller_spoke_until_ms = self._speech_end_ms
            self._caller_talking_ms += clip.duration_ms
            self._maybe_stop_for_barge_in(t_ms + clip.duration_ms)
            return
        self._caller_talking_ms = 0.0
        end = self._speech_end_ms
        if end is not None and t_ms + clip.duration_ms - end >= ENDPOINT_SILENCE_MS:
            self._speech_started_ms = self._speech_end_ms = None
            if not self._backchannel:
                self._reply(end + ENDPOINT_SILENCE_MS)
        elif end is None:
            self._maybe_prompt_on_no_input(t_ms + clip.duration_ms)

    def _maybe_prompt_on_no_input(self, now_ms: float) -> None:
        """Speak the no-input prompt once nobody has spoken for `after_ms`. Each prompt counts as
        speech, so a caller who stays silent is prompted again after another `after_ms`."""
        prompt = self.script.no_input
        if prompt is None:
            return
        quiet_since = max(
            [self._caller_spoke_until_ms, *(u.end_ms for u in self.utterances)], default=0.0
        )
        if quiet_since <= now_ms and now_ms - quiet_since >= prompt.after_ms:
            self._say(now_ms, prompt.say, interruptible=True)

    def _talking_uninterruptibly(self, t_ms: float) -> bool:
        return any(u.start_ms <= t_ms < u.end_ms and not u.interruptible for u in self.utterances)

    def _maybe_stop_for_barge_in(self, now_ms: float) -> None:
        if self._caller_talking_ms < BARGE_IN_SPEECH_MS:
            return
        for utterance in self.utterances:
            speaking = utterance.start_ms <= now_ms < utterance.end_ms
            if speaking and utterance.interruptible and utterance.stop_ms is None:
                utterance.stop_ms = now_ms + self.script.stop_after_ms

    def _reply(self, endpoint_ms: float) -> None:
        if self._next_reply >= len(self.script.replies):
            return
        reply: ScriptedReply = self.script.replies[self._next_reply]
        self._next_reply += 1
        for name, arguments in reply.tool_calls:
            self.pending_tools.append(
                ToolCall(name, dict(arguments), endpoint_ms + reply.delay_ms / 2)
            )
        self._say(endpoint_ms + reply.delay_ms, reply.say, interruptible=reply.stops_on_barge_in)

    def _say(self, start_ms: float, text: str, interruptible: bool) -> None:
        clip = synthesize(text, self.sample_rate)
        self.utterances.append(_Utterance(start_ms, clip, interruptible=interruptible))

    def render(self, t_ms: float, duration_ms: float = FRAME_MS) -> AudioClip:
        """The agent's output audio for [t_ms, t_ms + duration_ms)."""
        count = samples_for(duration_ms, self.sample_rate)
        out = bytearray(2 * count)
        for u in self.utterances:
            if u.end_ms <= t_ms or u.start_ms >= t_ms + duration_ms:
                continue
            first = samples_for(t_ms - u.start_ms, self.sample_rate)
            last = samples_for(u.end_ms - u.start_ms, self.sample_rate)
            for i in range(count):
                k = first + i
                if 0 <= k < last:
                    out[2 * i : 2 * i + 2] = u.clip.pcm[2 * k : 2 * k + 2]
        return AudioClip(bytes(out), self.sample_rate)

    def take_tool_calls(self, until_ms: float) -> list[ToolCall]:
        due = [c for c in self.pending_tools if c.t_ms <= until_ms]
        self.pending_tools = [c for c in self.pending_tools if c.t_ms > until_ms]
        return due
