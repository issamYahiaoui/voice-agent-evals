"""Place a scenario's call, transcribe the agent, and check every expectation."""

from __future__ import annotations

from dataclasses import dataclass

from voice_agent_evals.application.place_call import PlaceCall
from voice_agent_evals.application.ports import Judge, SpeechToText, Transport
from voice_agent_evals.domain.assertions import (
    AssertionResult,
    check_barge_in,
    check_never_said,
    check_respond_within,
    check_said,
    check_tool_called,
    check_tool_not_called,
)
from voice_agent_evals.domain.baseline import ScenarioRecord, TurnRecord
from voice_agent_evals.domain.call import CallLog, TurnOutcome
from voice_agent_evals.domain.scenario import (
    Expectation,
    NeverSaid,
    RespondWithin,
    Said,
    Scenario,
    ToolCalled,
    ToolNotCalled,
)
from voice_agent_evals.domain.timeline import analyse


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    scenario: Scenario
    log: CallLog
    outcomes: tuple[TurnOutcome, ...]
    assertions: tuple[AssertionResult, ...]
    wall_time_ms: float = 0.0

    @property
    def passed(self) -> bool:
        return all(a.passed for a in self.assertions)

    @property
    def failures(self) -> list[AssertionResult]:
        return [a for a in self.assertions if not a.passed]

    def kept_talking(self, outcome: TurnOutcome) -> bool:
        """A backchannel turn (`keeps_talking`) in which the agent did talk through the cut-in."""
        if outcome.index < 0:
            return False
        barge = self.scenario.turns[outcome.index].barge_in
        past = outcome.talked_past_caller_ms
        return barge is not None and barge.keeps_talking and past is not None and past > 0

    def wer(self, outcome: TurnOutcome) -> float | None:
        """The worst word error rate of the turn's `said` checks that have `max_wer`."""
        rates = [a.wer for a in self.assertions if a.turn == outcome.index and a.wer is not None]
        return max(rates, default=None)

    def stopped_in_ms(self, outcome: TurnOutcome) -> float | None:
        """How fast the agent went quiet after a cut-in, or None if it never had to stop."""
        return None if self.kept_talking(outcome) else outcome.barge_in_reaction_ms

    def record(self) -> ScenarioRecord:
        """The turns a later run is compared with: those the caller spoke in or the agent
        answered, as the reports show them."""
        turns = tuple(
            TurnRecord(o.index, o.latency_ms, o.transcript)
            for o in self.outcomes
            if o.caller is not None or o.transcript
        )
        return ScenarioRecord(self.scenario.name, self.passed, turns)


class RunScenario:
    def __init__(self, transport: Transport, stt: SpeechToText, judge: Judge) -> None:
        self._transport = transport
        self._place_call = PlaceCall(transport)
        self._stt = stt
        self._judge = judge

    async def __call__(self, scenario: Scenario) -> ScenarioResult:
        log = await self._place_call(scenario)
        outcomes = analyse(log, scenario.timing.merge_gap_ms)
        for outcome in outcomes:
            speech = outcome.agent_audio.trimmed()
            if speech.sample_count:
                outcome.transcript = await self._stt.transcribe(speech, scenario.language)
        assertions = await self._evaluate(scenario, outcomes)
        return ScenarioResult(scenario, log, tuple(outcomes), tuple(assertions))

    async def aclose(self) -> None:
        """Release what the transport keeps between calls (for example a span receiver)."""
        await self._transport.aclose()

    async def _evaluate(
        self, scenario: Scenario, outcomes: list[TurnOutcome]
    ) -> list[AssertionResult]:
        results: list[AssertionResult] = []
        for outcome in outcomes:
            if outcome.caller is not None:
                turn = scenario.turns[outcome.index]
                if turn.barge_in is not None:
                    results.append(check_barge_in(turn.barge_in, outcome))
                for expectation in turn.expectations:
                    results.append(await self._check(expectation, outcome, scenario.language))
            for banned in scenario.never_say:
                if outcome.transcript:
                    results.append(check_never_said(banned, outcome))
        return results

    async def _check(
        self, expectation: Expectation, outcome: TurnOutcome, language: str
    ) -> AssertionResult:
        match expectation:
            case Said(meaning=str(meaning)):
                verdict = await self._judge.judge(outcome.transcript, meaning, language)
                return AssertionResult(outcome.index, "said", verdict.passed, verdict.reason)
            case Said():
                return check_said(expectation, outcome)
            case NeverSaid():
                return check_never_said(expectation, outcome)
            case ToolCalled():
                return check_tool_called(expectation, outcome)
            case ToolNotCalled():
                return check_tool_not_called(expectation, outcome)
            case RespondWithin():
                return check_respond_within(expectation, outcome)
