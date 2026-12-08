"""What happened on a call: the audio both sides sent, when, and what the agent did."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from voice_agent_evals.domain.audio import SAMPLE_RATE, AudioClip


@dataclass(frozen=True, slots=True)
class TimedFrame:
    """A frame of audio stamped with the call-clock time at which it started (sent or heard)."""

    t_ms: float
    clip: AudioClip

    @property
    def end_ms(self) -> float:
        return self.t_ms + self.clip.duration_ms


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])
    t_ms: float = 0.0
    result: Any = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class TurnWindow:
    """When the caller's turn was sent, and where its speech sits inside that."""

    index: int
    start_ms: float
    speech_start_ms: float
    speech_end_ms: float
    end_ms: float
    barge_in: bool = False
    silent: bool = False
    """A no-input turn: the caller said nothing, so its speech window is the moment the floor
    passed to it."""


@dataclass(frozen=True, slots=True)
class CallLog:
    """Raw output of placing a call, before any analysis."""

    turns: tuple[TurnWindow, ...]
    caller_frames: tuple[TimedFrame, ...]
    agent_frames: tuple[TimedFrame, ...]
    tool_calls: tuple[ToolCall, ...]
    duration_ms: float
    transport: str


@dataclass(frozen=True, slots=True)
class Segment:
    start_ms: float
    end_ms: float


@dataclass(slots=True)
class TurnOutcome:
    """Analysed result of one caller turn (index -1 is the agent's greeting)."""

    index: int
    window_start_ms: float
    window_end_ms: float
    caller: TurnWindow | None
    agent_audio: AudioClip = field(default_factory=lambda: AudioClip(b"", SAMPLE_RATE))
    response_onset_ms: float | None = None
    barge_in_stop_ms: float | None = None
    agent_was_speaking_at_barge_in: bool = False
    tool_calls: list[ToolCall] = field(default_factory=list[ToolCall])
    transcript: str = ""

    @property
    def latency_ms(self) -> float | None:
        if self.caller is None or self.response_onset_ms is None:
            return None
        return self.response_onset_ms - self.caller.speech_end_ms

    @property
    def barge_in_reaction_ms(self) -> float | None:
        if self.caller is None or self.barge_in_stop_ms is None:
            return None
        return self.barge_in_stop_ms - self.caller.speech_start_ms

    @property
    def talked_past_caller_ms(self) -> float | None:
        """How long the interrupted utterance went on after the caller stopped speaking;
        negative if the agent went quiet before the caller finished."""
        if self.caller is None or self.barge_in_stop_ms is None:
            return None
        return self.barge_in_stop_ms - self.caller.speech_end_ms
