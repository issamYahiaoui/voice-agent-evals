"""The LiveKit transport against the sample agent on a LiveKit server.

Runs when LIVEKIT_URL points at a server with the sample agent worker connected
(`docker compose up livekit agent`); CI does exactly that. Skipped otherwise.
"""

import os
import socket
from urllib.parse import urlparse

import pytest

pytest.importorskip("livekit.rtc")

from tests.helpers import scenario
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.livekit_transport import LiveKitTransport
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.run_scenario import RunScenario

pytestmark = pytest.mark.livekit
URL = os.environ.get("LIVEKIT_URL", "")


def server_up() -> bool:
    if not URL:
        return False
    parsed = urlparse(URL)
    try:
        with socket.create_connection(
            (parsed.hostname or "localhost", parsed.port or 7880), timeout=1
        ):
            return True
    except OSError:
        return False


@pytest.mark.skipif(
    not server_up(), reason="needs a LiveKit server with the sample agent (LIVEKIT_URL)"
)
async def test_scenario_passes_against_the_sample_livekit_agent() -> None:
    transport = LiveKitTransport(
        URL,
        os.environ.get("LIVEKIT_API_KEY", "devkey"),
        os.environ.get("LIVEKIT_API_SECRET", "secret"),
        agent_timeout_s=60,
    )
    result = await RunScenario(transport, ToneSpeechToText(), KeywordJudge())(
        scenario("livekit_order_status")
    )
    assert result.passed, result.failures
