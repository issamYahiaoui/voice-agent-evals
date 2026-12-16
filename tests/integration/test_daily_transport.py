"""The Daily transport against the sample Pipecat bot on Pipecat's `DailyTransport`, in a real
Daily room. Needs `DAILY_API_KEY`: the test creates a short-lived room and deletes it after."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import AsyncGenerator

import httpx
import pytest

pytest.importorskip("daily")
pytest.importorskip("pipecat")

from examples.pipecat_bot.daily_bot import running_in_room

from tests.helpers import scenario
from voice_agent_evals.adapters.daily_sdk import SdkDailyCall
from voice_agent_evals.adapters.daily_transport import DailyTransport, FixedRoom
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import RunScenario

pytestmark = [
    pytest.mark.daily,
    pytest.mark.skipif(not os.environ.get("DAILY_API_KEY"), reason="DAILY_API_KEY is not set"),
]

DAILY_API = os.environ.get("DAILY_API_URL", "https://api.daily.co/v1")


@pytest.fixture
async def room_url() -> AsyncGenerator[str]:
    headers = {"Authorization": f"Bearer {os.environ['DAILY_API_KEY']}"}
    name = f"caller-test-{uuid.uuid4().hex[:8]}"
    properties = {"exp": int(time.time()) + 600, "eject_at_room_exp": True}
    async with httpx.AsyncClient(base_url=DAILY_API, headers=headers, timeout=20) as api:
        created = await api.post("/rooms", json={"name": name, "properties": properties})
        created.raise_for_status()
        try:
            yield str(created.json()["url"])
        finally:
            await api.delete(f"/rooms/{name}")


def runner(url: str, timeout_s: float = 30.0) -> RunScenario:
    transport = DailyTransport(FixedRoom(url), SdkDailyCall, agent_timeout_s=timeout_s)
    return RunScenario(transport, ToneSpeechToText(), KeywordJudge())


async def test_scenario_passes_against_a_pipecat_bot_on_daily(room_url: str) -> None:
    s = scenario("order_status")
    assert s.fake_agent is not None
    async with running_in_room(s.fake_agent, room_url):
        result = await runner(room_url)(s)
    assert result.passed, result.failures
    assert result.log.transport == "daily"
    assert [c.name for c in result.log.tool_calls] == ["lookup_order"]


async def test_an_empty_room_is_a_transport_error(room_url: str) -> None:
    with pytest.raises(TransportError, match="no agent joined"):
        await runner(room_url, timeout_s=3.0)(scenario("order_status"))
