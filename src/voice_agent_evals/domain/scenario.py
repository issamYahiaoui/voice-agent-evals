"""What a call should look like: caller turns, and what is expected after each one."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from voice_agent_evals.domain.audio import AudioClip


@dataclass(frozen=True, slots=True)
class Said:
    """The agent's reply contains `text`, matches `pattern`, or means `meaning` (judge).

    With `max_wer`, `text` need not appear word for word: the closest stretch of the reply
    may differ from it by up to that word error rate (0.2 allows one word in five wrong)."""

    text: str | None = None
    pattern: str | None = None
    meaning: str | None = None
    max_wer: float | None = None

    def __post_init__(self) -> None:
        if self.max_wer is None:
            return
        if self.text is None:
            raise ValueError("max_wer applies only to a said text")
        if not 0 <= self.max_wer <= 1:
            raise ValueError("max_wer must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class NeverSaid:
    """The agent's reply contains neither `text` nor anything matching `pattern`."""

    text: str | None = None
    pattern: str | None = None


@dataclass(frozen=True, slots=True)
class ToolCalled:
    """The agent called `name` during the turn, with at least these arguments."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True, slots=True)
class ToolNotCalled:
    name: str


@dataclass(frozen=True, slots=True)
class RespondWithin:
    """The agent starts speaking within `ms` of the caller going quiet."""

    ms: float


@dataclass(frozen=True, slots=True)
class BargeIn:
    """The caller starts speaking `after_ms` into the agent's reply. Either the agent must stop
    within `stop_within_ms` of the caller starting, or, with `keeps_talking`, the cut-in is a
    backchannel ("mm-hm") and the agent must keep talking through it."""

    after_ms: float
    stop_within_ms: float | None = None
    keeps_talking: bool = False

    def __post_init__(self) -> None:
        if (self.stop_within_ms is None) != self.keeps_talking:
            raise ValueError("a barge-in needs exactly one of stop_within_ms, keeps_talking")


Expectation = Said | NeverSaid | ToolCalled | ToolNotCalled | RespondWithin


@dataclass(frozen=True, slots=True)
class CallerTurn:
    """One caller turn: recorded audio to play, or, when `silence_ms` is set, a no-input turn in
    which the caller says nothing for up to `silence_ms` after the agent goes quiet."""

    audio: AudioClip
    audio_path: str
    transcript: str = ""
    expectations: tuple[Expectation, ...] = ()
    barge_in: BargeIn | None = None
    silence_ms: float | None = None

    @property
    def is_silent(self) -> bool:
        return self.silence_ms is not None


@dataclass(frozen=True, slots=True)
class ScriptedReply:
    """One reply of the scripted fake agent: what it says, which tools it calls, how long it
    thinks first."""

    say: str
    delay_ms: float = 300.0
    tool_calls: tuple[tuple[str, dict[str, Any]], ...] = ()
    stops_on_barge_in: bool = True


@dataclass(frozen=True, slots=True)
class NoInputPrompt:
    """What the scripted fake agent says after `after_ms` with nobody speaking on the line."""

    say: str
    after_ms: float = 8000.0


@dataclass(frozen=True, slots=True)
class AgentScript:
    greeting: str | None = None
    replies: tuple[ScriptedReply, ...] = ()
    stop_after_ms: float = 120.0
    """How long the fake agent takes to stop talking when interrupted."""
    no_input: NoInputPrompt | None = None


@dataclass(frozen=True, slots=True)
class Timing:
    end_silence_ms: float = 700.0
    """Silence after agent speech that ends the agent's reply."""
    response_timeout_ms: float = 8000.0
    """How long to wait for a reply to start before giving up on the turn."""
    pause_before_ms: float = 300.0
    """Silence the caller leaves after the agent finishes before speaking."""
    merge_gap_ms: float = 250.0
    """Gaps in agent audio shorter than this belong to the same utterance."""


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    turns: tuple[CallerTurn, ...]
    description: str = ""
    language: str = "en"
    agent_speaks_first: bool = False
    never_say: tuple[NeverSaid, ...] = ()
    timing: Timing = Timing()
    fake_agent: AgentScript | None = None
    source_path: str = ""
