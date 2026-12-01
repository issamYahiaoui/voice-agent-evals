"""The Pipecat transport against a real Pipecat pipeline with the websocket server transport."""

import asyncio
import socket
from collections.abc import AsyncIterator

import pytest

pytest.importorskip("pipecat")

import contextlib

from examples.pipecat_bot.bot import build_worker
from pipecat.workers.runner import WorkerRunner

from tests.helpers import scenario
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.pipecat_transport import PipecatTransport
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.domain.scenario import Scenario

pytestmark = pytest.mark.pipecat


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return int(s.getsockname()[1])


@pytest.fixture
async def bot() -> AsyncIterator[tuple[Scenario, int]]:
    s = scenario("order_status")
    assert s.fake_agent is not None
    port = free_port()
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(build_worker(s.fake_agent, port=port))
    task = asyncio.create_task(runner.run())
    for _ in range(100):
        try:
            _, writer = await asyncio.open_connection("localhost", port)
            writer.close()
            break
        except OSError:
            await asyncio.sleep(0.05)
    yield s, port
    await runner.cancel()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, TimeoutError):
        await asyncio.wait_for(task, 5)


async def test_scenario_passes_against_a_pipecat_bot(bot: tuple[Scenario, int]) -> None:
    s, port = bot
    result = await RunScenario(
        PipecatTransport(f"ws://localhost:{port}"), ToneSpeechToText(), KeywordJudge()
    )(s)
    assert result.passed, result.failures
    assert result.log.transport == "pipecat"
    latency = result.outcomes[1].latency_ms
    assert latency is not None
    assert 800 < latency < 1300


async def test_unreachable_bot_is_a_transport_error() -> None:
    with pytest.raises(TransportError, match="cannot reach"):
        await PipecatTransport(f"ws://localhost:{free_port()}", connect_timeout_s=2).connect(
            scenario("order_status"), PipecatTransport("ws://x").clock()
        )
