"""Pure checks of one expectation against one turn outcome.

`Said(meaning=...)` needs a judge and is handled in the application layer; everything else is
decided here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from voice_agent_evals.domain.call import TurnOutcome
from voice_agent_evals.domain.scenario import (
    BargeIn,
    NeverSaid,
    RespondWithin,
    Said,
    ToolCalled,
    ToolNotCalled,
)
from voice_agent_evals.domain.text import normalise
from voice_agent_evals.domain.wer import closest_match


@dataclass(frozen=True, slots=True)
class AssertionResult:
    turn: int
    kind: str
    passed: bool
    message: str
    wer: float | None = None
    """Word error rate of the closest match, for a `said` check with `max_wer`."""


def _contains(transcript: str, text: str) -> bool:
    return f" {normalise(text)} " in f" {normalise(transcript)} "


def check_said(expect: Said, outcome: TurnOutcome) -> AssertionResult:
    heard = outcome.transcript
    if expect.text is not None and expect.max_wer is not None:
        return _check_said_within_wer(expect.text, expect.max_wer, outcome)
    if expect.text is not None:
        ok = _contains(heard, expect.text)
        return AssertionResult(outcome.index, "said", ok, f"expected {expect.text!r} in {heard!r}")
    if expect.pattern is not None:
        ok = re.search(expect.pattern, heard, re.IGNORECASE) is not None
        return AssertionResult(
            outcome.index, "said", ok, f"expected /{expect.pattern}/ to match {heard!r}"
        )
    raise ValueError("Said needs text or pattern here; meaning is judged elsewhere")


def _check_said_within_wer(text: str, limit: float, outcome: TurnOutcome) -> AssertionResult:
    match = closest_match(text, outcome.transcript)
    closest = repr(match.heard) if match.heard else "nothing"
    message = (
        f"expected {text!r} within WER {limit:.2f}; closest was {closest}, "
        f"WER {match.wer:.2f} ({match.errors} of {match.reference_words} words wrong)"
    )
    return AssertionResult(outcome.index, "said", match.wer <= limit, message, match.wer)


def check_never_said(expect: NeverSaid, outcome: TurnOutcome) -> AssertionResult:
    heard = outcome.transcript
    if expect.text is not None:
        hit = _contains(heard, expect.text)
        what = repr(expect.text)
    else:
        hit = re.search(expect.pattern or "", heard, re.IGNORECASE) is not None
        what = f"/{expect.pattern}/"
    return AssertionResult(
        outcome.index, "never_said", not hit, f"{what} must not appear in {heard!r}"
    )


def _arguments_match(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return all(key in actual and actual[key] == value for key, value in expected.items())


def check_tool_called(expect: ToolCalled, outcome: TurnOutcome) -> AssertionResult:
    calls = [c for c in outcome.tool_calls if c.name == expect.name]
    ok = any(_arguments_match(expect.arguments, c.arguments) for c in calls)
    seen = [f"{c.name}({c.arguments})" for c in outcome.tool_calls] or ["no tool calls"]
    return AssertionResult(
        outcome.index,
        "tool_called",
        ok,
        f"expected {expect.name}({expect.arguments}); saw {', '.join(seen)}",
    )


def check_tool_not_called(expect: ToolNotCalled, outcome: TurnOutcome) -> AssertionResult:
    ok = all(c.name != expect.name for c in outcome.tool_calls)
    return AssertionResult(
        outcome.index, "tool_not_called", ok, f"{expect.name} must not be called"
    )


def check_respond_within(expect: RespondWithin, outcome: TurnOutcome) -> AssertionResult:
    latency = outcome.latency_ms
    if latency is None:
        return AssertionResult(outcome.index, "respond_within_ms", False, "the agent never replied")
    return AssertionResult(
        outcome.index,
        "respond_within_ms",
        latency <= expect.ms,
        f"replied after {latency:.0f} ms (limit {expect.ms:.0f} ms)",
    )


def check_barge_in(expect: BargeIn, outcome: TurnOutcome) -> AssertionResult:
    if not outcome.agent_was_speaking_at_barge_in:
        return AssertionResult(
            outcome.index, "barge_in", False, "the agent was not speaking when the caller cut in"
        )
    if expect.keeps_talking:
        return _check_kept_talking(outcome)
    reaction = outcome.barge_in_reaction_ms
    limit = expect.stop_within_ms
    if reaction is None or limit is None:
        return AssertionResult(outcome.index, "barge_in", False, "the agent never stopped talking")
    return AssertionResult(
        outcome.index,
        "barge_in",
        reaction <= limit,
        f"stopped {reaction:.0f} ms after the caller cut in (limit {limit:.0f} ms)",
    )


def _check_kept_talking(outcome: TurnOutcome) -> AssertionResult:
    """Passes when the interrupted utterance outlasts the caller's speech."""
    past = outcome.talked_past_caller_ms
    reaction = outcome.barge_in_reaction_ms
    if past is None or reaction is None:
        return AssertionResult(outcome.index, "barge_in", False, "no agent speech at the cut-in")
    if past > 0:
        message = f"kept talking through the cut-in, {past:.0f} ms past the end of it"
        return AssertionResult(outcome.index, "barge_in", True, message)
    message = (
        f"stopped {reaction:.0f} ms after the caller cut in, before the caller finished; "
        "expected it to keep talking"
    )
    return AssertionResult(outcome.index, "barge_in", False, message)
