"""Scenario files: YAML validated with Pydantic, mapped onto the domain model.

Audio paths are relative to the scenario file. Fixtures are recorded once and committed; nothing
is synthesised at test time.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from voice_agent_evals.adapters.wav import read_wav
from voice_agent_evals.domain import scenario as d
from voice_agent_evals.domain.audio import SAMPLE_RATE, AudioClip
from voice_agent_evals.domain.text import words


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SaidSpec(_Model):
    text: str | None = None
    pattern: str | None = None
    meaning: str | None = None
    max_wer: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _exactly_one(self) -> SaidSpec:
        if sum(v is not None for v in (self.text, self.pattern, self.meaning)) != 1:
            raise ValueError("give exactly one of text, pattern, meaning")
        if self.max_wer is not None and not words(self.text or ""):
            raise ValueError("max_wer needs a text with at least one word")
        return self


class NeverSaidSpec(_Model):
    text: str | None = None
    pattern: str | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> NeverSaidSpec:
        if (self.text is None) == (self.pattern is None):
            raise ValueError("give exactly one of text, pattern")
        return self


class ToolSpec(_Model):
    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict[str, Any])


class ExpectSaid(_Model):
    said: str | SaidSpec


class ExpectNeverSaid(_Model):
    never_said: str | NeverSaidSpec


class ExpectToolCalled(_Model):
    tool_called: str | ToolSpec


class ExpectToolNotCalled(_Model):
    tool_not_called: str


class ExpectRespondWithin(_Model):
    respond_within_ms: float = Field(gt=0)


ExpectationSpec = (
    ExpectSaid | ExpectNeverSaid | ExpectToolCalled | ExpectToolNotCalled | ExpectRespondWithin
)


class BargeInSpec(_Model):
    after_ms: float = Field(ge=0)
    stop_within_ms: float | None = Field(default=None, gt=0)
    keeps_talking: bool = False

    @model_validator(mode="after")
    def _stop_or_keep_talking(self) -> BargeInSpec:
        if (self.stop_within_ms is None) != self.keeps_talking:
            raise ValueError("give exactly one of stop_within_ms, keeps_talking: true")
        return self


class TurnSpec(_Model):
    audio: str | None = None
    silence_ms: float | None = Field(default=None, gt=0)
    transcript: str = ""
    barge_in: BargeInSpec | None = None
    expect: list[ExpectationSpec] = Field(default_factory=list[ExpectationSpec])

    @model_validator(mode="after")
    def _audio_or_silence(self) -> TurnSpec:
        if (self.audio is None) == (self.silence_ms is None):
            raise ValueError("give exactly one of audio, silence_ms")
        if self.silence_ms is not None and self.barge_in is not None:
            raise ValueError("a silence_ms turn cannot barge in")
        return self


class ReplySpec(_Model):
    say: str
    delay_ms: float = Field(default=300.0, ge=0)
    tool_calls: list[ToolSpec] = Field(default_factory=list[ToolSpec])
    stops_on_barge_in: bool = True


class NoInputSpec(_Model):
    say: str = Field(min_length=1)
    after_ms: float = Field(default=8000.0, gt=0)


class FakeAgentSpec(_Model):
    greeting: str | None = None
    replies: list[ReplySpec] = Field(default_factory=list[ReplySpec])
    stop_after_ms: float = Field(default=120.0, ge=0)
    no_input: NoInputSpec | None = None


class TimingSpec(_Model):
    end_silence_ms: float = Field(default=700.0, gt=0)
    response_timeout_ms: float = Field(default=8000.0, gt=0)
    pause_before_ms: float = Field(default=300.0, ge=0)
    merge_gap_ms: float = Field(default=250.0, gt=0)


class ScenarioSpec(_Model):
    version: Literal[1] = 1
    name: str = Field(min_length=1)
    description: str = ""
    language: str = "en"
    agent_speaks_first: bool = False
    never_say: list[str | NeverSaidSpec] = Field(default_factory=list[str | NeverSaidSpec])
    timing: TimingSpec = TimingSpec()
    fake_agent: FakeAgentSpec | None = None
    turns: list[TurnSpec] = Field(min_length=1)


class ScenarioFileError(ValueError):
    """A scenario file is malformed or points at missing audio."""


def _never_said(spec: str | NeverSaidSpec) -> d.NeverSaid:
    if isinstance(spec, str):
        return d.NeverSaid(text=spec)
    return d.NeverSaid(text=spec.text, pattern=spec.pattern)


def _said(spec: str | SaidSpec) -> d.Said:
    if isinstance(spec, str):
        return d.Said(text=spec)
    return d.Said(spec.text, spec.pattern, spec.meaning, spec.max_wer)


def _tool_called(spec: str | ToolSpec) -> d.ToolCalled:
    if isinstance(spec, str):
        return d.ToolCalled(spec)
    return d.ToolCalled(spec.name, dict(spec.arguments))


def _expectation(spec: ExpectationSpec) -> d.Expectation:
    match spec:
        case ExpectSaid():
            return _said(spec.said)
        case ExpectNeverSaid():
            return _never_said(spec.never_said)
        case ExpectToolCalled():
            return _tool_called(spec.tool_called)
        case ExpectToolNotCalled():
            return d.ToolNotCalled(spec.tool_not_called)
        case ExpectRespondWithin():
            return d.RespondWithin(spec.respond_within_ms)


def _script(spec: FakeAgentSpec) -> d.AgentScript:
    replies = tuple(
        d.ScriptedReply(
            say=r.say,
            delay_ms=r.delay_ms,
            tool_calls=tuple((t.name, dict(t.arguments)) for t in r.tool_calls),
            stops_on_barge_in=r.stops_on_barge_in,
        )
        for r in spec.replies
    )
    no_input = d.NoInputPrompt(spec.no_input.say, spec.no_input.after_ms) if spec.no_input else None
    return d.AgentScript(spec.greeting, replies, spec.stop_after_ms, no_input)


def _turn(spec: TurnSpec, base: Path) -> d.CallerTurn:
    expectations = tuple(_expectation(e) for e in spec.expect)
    if spec.audio is None:
        return d.CallerTurn(
            audio=AudioClip(b"", SAMPLE_RATE),
            audio_path="",
            transcript=spec.transcript,
            expectations=expectations,
            silence_ms=spec.silence_ms,
        )
    path = (base / spec.audio).resolve()
    if not path.is_file():
        raise ScenarioFileError(f"audio fixture not found: {path}")
    barge = spec.barge_in
    return d.CallerTurn(
        audio=read_wav(path),
        audio_path=str(path),
        transcript=spec.transcript,
        expectations=expectations,
        barge_in=(
            d.BargeIn(barge.after_ms, barge.stop_within_ms, barge.keeps_talking) if barge else None
        ),
    )


def to_domain(spec: ScenarioSpec, base: Path, source: str = "") -> d.Scenario:
    t = spec.timing
    return d.Scenario(
        name=spec.name,
        description=spec.description,
        language=spec.language,
        agent_speaks_first=spec.agent_speaks_first,
        never_say=tuple(_never_said(n) for n in spec.never_say),
        timing=d.Timing(t.end_silence_ms, t.response_timeout_ms, t.pause_before_ms, t.merge_gap_ms),
        fake_agent=_script(spec.fake_agent) if spec.fake_agent else None,
        turns=tuple(_turn(turn, base) for turn in spec.turns),
        source_path=source,
    )


def load_scenario(path: Path) -> d.Scenario:
    try:
        raw: object = yaml.safe_load(path.read_text(encoding="utf-8"))
        spec = ScenarioSpec.model_validate(raw)
    except (yaml.YAMLError, ValidationError) as error:
        raise ScenarioFileError(f"{path}: {error}") from error
    return to_domain(spec, path.parent, str(path))


def is_scenario_file(path: Path) -> bool:
    return path.name.endswith((".call.yaml", ".call.yml"))


def find_scenarios(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    return sorted(p for p in root.rglob("*") if is_scenario_file(p))
