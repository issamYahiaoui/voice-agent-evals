"""The Pipecat transport against a real Pipecat pipeline behind the FastAPI websocket transport."""

import socket
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import pytest

pytest.importorskip("pipecat")
pytest.importorskip("uvicorn")

from examples.pipecat_bot.bot import running

from tests.helpers import ROOT, scenario
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.pipecat_transport import PipecatTransport
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.application.run_suite import RunSuite
from voice_agent_evals.domain.scenario import Scenario

pytestmark = pytest.mark.pipecat


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return int(s.getsockname()[1])


@asynccontextmanager
async def running_bot(s: Scenario) -> AsyncGenerator[str]:
    """The sample bot on a free port, scripted with the scenario's fake agent; yields its URL."""
    assert s.fake_agent is not None
    async with running(s.fake_agent, free_port()) as url:
        yield url


def runner(url: str) -> RunScenario:
    return RunScenario(PipecatTransport(url), ToneSpeechToText(), KeywordJudge())


async def test_scenario_passes_against_a_pipecat_bot() -> None:
    s = scenario("order_status")
    async with running_bot(s) as url:
        result = await runner(url)(s)
    assert result.passed, result.failures
    assert result.log.transport == "pipecat"
    latency = result.outcomes[1].latency_ms
    assert latency is not None
    assert 800 < latency < 1300


async def test_four_calls_at_once_each_get_their_own_pipeline() -> None:
    s = load_scenario(ROOT / "bench" / "known_delay.call.yaml")
    async with running_bot(s) as url:
        started = time.perf_counter()
        (alone,) = await RunSuite(runner(url), jobs=1)([s])
        one_call_s = time.perf_counter() - started
        started = time.perf_counter()
        together = await RunSuite(runner(url), jobs=4)([s] * 4)
        four_calls_s = time.perf_counter() - started
    assert alone.passed, alone.failures
    known = alone.outcomes[1].latency_ms
    assert known is not None
    for result in together:
        assert result.passed, result.failures
        assert [o.transcript for o in result.outcomes] == [o.transcript for o in alone.outcomes]
        latency = result.outcomes[1].latency_ms
        assert latency is not None
        assert abs(latency - known) < 100
    assert four_calls_s < 2 * one_call_s  # side by side, not one after another


async def test_unreachable_bot_is_a_transport_error() -> None:
    with pytest.raises(TransportError, match="cannot reach"):
        await PipecatTransport(f"ws://localhost:{free_port()}", connect_timeout_s=2).connect(
            scenario("order_status"), PipecatTransport("ws://x").clock()
        )
