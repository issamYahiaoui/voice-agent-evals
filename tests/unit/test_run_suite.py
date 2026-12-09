"""RunSuite: several calls at once, same results, input order kept."""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from tests.helpers import ROOT, scenario
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.loopback import LoopbackTransport
from voice_agent_evals.adapters.scenario_yaml import find_scenarios, load_scenario
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import RunScenario, ScenarioResult
from voice_agent_evals.application.run_suite import RunSuite
from voice_agent_evals.domain.call import CallLog
from voice_agent_evals.domain.scenario import Scenario


def bundled() -> list[Scenario]:
    return [load_scenario(p) for p in find_scenarios(ROOT / "scenarios")]


def loopback() -> RunScenario:
    return RunScenario(LoopbackTransport(), ToneSpeechToText(), KeywordJudge())


async def test_four_at_once_gives_the_same_results_as_one_at_a_time() -> None:
    scenarios = bundled()
    sequential = await RunSuite(loopback(), jobs=1)(scenarios)
    concurrent = await RunSuite(loopback(), jobs=4)(scenarios)
    assert [r.scenario.name for r in concurrent] == [s.name for s in scenarios]
    for one, four in zip(sequential, concurrent, strict=True):
        assert four.log == one.log
        assert four.outcomes == one.outcomes
        assert four.assertions == one.assertions


class SlowFake:
    """Takes longer for earlier scenarios, so they finish out of order; counts calls in flight."""

    def __init__(self, delays_s: list[float]) -> None:
        self.delays = delays_s
        self.in_flight = 0
        self.most_in_flight = 0
        self.started: list[int] = []

    async def __call__(self, s: Scenario) -> ScenarioResult:
        index = int(s.name)
        self.started.append(index)
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            await asyncio.sleep(self.delays[index])
        finally:
            self.in_flight -= 1
        if self.delays[index] < 0.001:
            raise TransportError(f"call {index} dropped")
        return ScenarioResult(s, CallLog((), (), (), (), 0.0, "fake"), (), ())


def numbered(count: int) -> list[Scenario]:
    base = scenario("order_status")
    return [replace(base, name=str(i)) for i in range(count)]


@pytest.mark.parametrize("jobs", [1, 2, 4])
async def test_at_most_jobs_calls_run_at_once_and_results_keep_input_order(jobs: int) -> None:
    fake = SlowFake([0.04, 0.03, 0.02, 0.01, 0.04, 0.03, 0.02, 0.01])
    seen: list[str] = []
    results = await RunSuite(fake, jobs)(
        numbered(8), on_result=lambda r: seen.append(r.scenario.name)
    )
    assert fake.most_in_flight == jobs
    assert [r.scenario.name for r in results] == [str(i) for i in range(8)]
    assert sorted(seen) == sorted(r.scenario.name for r in results)
    assert all(r.wall_time_ms > 0 for r in results)


async def test_a_failed_call_raises_its_own_error_and_cancels_the_others() -> None:
    fake = SlowFake([0.5, 0.0, 0.5, 0.5])
    with pytest.raises(TransportError, match="call 1 dropped"):
        await RunSuite(fake, jobs=2)(numbered(4))
    assert fake.in_flight == 0
    assert 3 not in fake.started  # never placed once the suite failed


def test_jobs_must_be_at_least_one() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        RunSuite(loopback(), jobs=0)
