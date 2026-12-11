"""A recorded call split into caller turns: what the caller said, how the agent answered.

`caller record` listens to a real call and needs to turn two audio streams (caller and agent)
into scenario turns. Everything here is pure: no files, no clocks, no SDKs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from voice_agent_evals.domain.audio import SAMPLE_RATE, AudioClip
from voice_agent_evals.domain.call import Segment, TimedFrame
from voice_agent_evals.domain.timeline import audio_between, speech_segments


@dataclass(frozen=True, slots=True)
class RecordedAudio:
    """Both sides of a call, each frame stamped with when it was heard on one clock."""

    caller_frames: tuple[TimedFrame, ...]
    agent_frames: tuple[TimedFrame, ...]
    duration_ms: float


@dataclass(frozen=True, slots=True)
class SplitOptions:
    utterance_gap_ms: float = 700.0
    """Caller silence that ends an utterance. Shorter pauses stay inside one turn."""
    merge_gap_ms: float = 250.0
    """Gaps in agent audio shorter than this belong to the same utterance."""
    min_utterance_ms: float = 200.0
    """Caller sounds shorter than this (a click, a cough) are not a turn."""
    pad_ms: float = 100.0
    """Silence kept around each caller utterance in its fixture."""


@dataclass(frozen=True, slots=True)
class RecordedTurn:
    """One caller utterance and the agent audio up to the next one."""

    speech: Segment
    audio: AudioClip
    reply: AudioClip
    reply_onset_ms: float | None = None
    interrupted: Segment | None = None
    """The agent utterance the caller cut into, if the agent was talking when the caller began."""

    @property
    def latency_ms(self) -> float | None:
        if self.reply_onset_ms is None:
            return None
        return self.reply_onset_ms - self.speech.end_ms

    @property
    def barge_in_after_ms(self) -> float | None:
        """How far into the agent's utterance the caller started speaking."""
        if self.interrupted is None:
            return None
        return self.speech.start_ms - self.interrupted.start_ms

    @property
    def agent_kept_talking(self) -> bool:
        """The agent talked on past the end of the caller's cut-in (a backchannel)."""
        return self.interrupted is not None and self.interrupted.end_ms > self.speech.end_ms

    @property
    def agent_stopped_in_ms(self) -> float | None:
        """How long the agent took to go quiet after the caller cut in."""
        if self.interrupted is None or self.agent_kept_talking:
            return None
        return self.interrupted.end_ms - self.speech.start_ms


@dataclass(frozen=True, slots=True)
class SplitCall:
    greeting: AudioClip
    """Agent audio before the caller first spoke."""
    turns: tuple[RecordedTurn, ...]

    @property
    def agent_speaks_first(self) -> bool:
        return self.greeting.trimmed().sample_count > 0


DEFAULT_SPLIT = SplitOptions()


def split_call(audio: RecordedAudio, options: SplitOptions = DEFAULT_SPLIT) -> SplitCall:
    """Split a recorded call into caller turns, each with the agent audio that follows it."""
    caller = [
        s
        for s in speech_segments(audio.caller_frames, options.utterance_gap_ms)
        if s.end_ms - s.start_ms >= options.min_utterance_ms
    ]
    agent = speech_segments(audio.agent_frames, options.merge_gap_ms)
    bounds = [_boundary(s, agent) for s in caller] + [audio.duration_ms]
    turns = tuple(
        RecordedTurn(
            speech=speech,
            audio=_padded(audio.caller_frames, speech, options.pad_ms),
            reply=audio_between(audio.agent_frames, bounds[i], bounds[i + 1]),
            reply_onset_ms=_first_onset(agent, speech.end_ms, bounds[i + 1]),
            interrupted=_segment_at(agent, speech.start_ms),
        )
        for i, speech in enumerate(caller)
    )
    greeting_end = bounds[0] if caller else audio.duration_ms
    return SplitCall(audio_between(audio.agent_frames, 0.0, greeting_end), turns)


def suggested_limit_ms(observed_ms: float, floor_ms: float = 500.0) -> float:
    """A limit with headroom over one observed value: half again, at least 200 ms more, rounded
    up to 100 ms. One recording is a single sample; the limit should not fail on the next run."""
    limit = max(observed_ms * 1.5, observed_ms + 200.0, floor_ms)
    return 100.0 * math.ceil(limit / 100.0)


def _padded(frames: Sequence[TimedFrame], speech: Segment, pad_ms: float) -> AudioClip:
    clip = audio_between(frames, speech.start_ms - pad_ms, speech.end_ms + pad_ms)
    return clip if clip.sample_count else AudioClip(b"", SAMPLE_RATE)


def _boundary(speech: Segment, agent: Sequence[Segment]) -> float:
    """Where the agent audio before this utterance ends: when the caller starts, or, if the
    caller cut in, when the interrupted agent utterance stops."""
    active = _segment_at(agent, speech.start_ms)
    return max(speech.start_ms, active.end_ms) if active else speech.start_ms


def _first_onset(segments: Sequence[Segment], after_ms: float, before_ms: float) -> float | None:
    return next((s.start_ms for s in segments if after_ms <= s.start_ms < before_ms), None)


def _segment_at(segments: Sequence[Segment], t_ms: float) -> Segment | None:
    return next((s for s in segments if s.start_ms <= t_ms < s.end_ms), None)
