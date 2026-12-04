"""The LiveKit transport against the sample agent on a LiveKit server.

Runs when LIVEKIT_URL points at a server with the sample agent worker connected
(`docker compose up livekit agent`); CI does exactly that. Skipped otherwise.

With CALLER_AGENT_TOOL_HOOK=off the agent sends no tool-call reports and exports its spans to
the caller instead (OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4319); CI runs it both ways.
"""

import os
import socket
from urllib.parse import urlparse

import pytest

pytest.importorskip("livekit.rtc")

from tests.helpers import scenario
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.livekit_transport import LiveKitTransport
from voice_agent_evals.adapters.otlp_receiver import OtlpReceiver
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.application.span_tool_calls import SpanToolCalls

pytestmark = pytest.mark.livekit
URL = os.environ.get("LIVEKIT_URL", "")
HOOK_OFF = os.environ.get("CALLER_AGENT_TOOL_HOOK") == "off"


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


def livekit() -> LiveKitTransport:
    return LiveKitTransport(
        URL,
        os.environ.get("LIVEKIT_API_KEY", "devkey"),
        os.environ.get("LIVEKIT_API_SECRET", "secret"),
        agent_timeout_s=60,
    )


needs_server = pytest.mark.skipif(
    not server_up(), reason="needs a LiveKit server with the sample agent (LIVEKIT_URL)"
)


@needs_server
@pytest.mark.skipif(HOOK_OFF, reason="the agent runs without its tool-call hook")
async def test_scenario_passes_against_the_sample_livekit_agent() -> None:
    result = await RunScenario(livekit(), ToneSpeechToText(), KeywordJudge())(
        scenario("livekit_order_status")
    )
    assert result.passed, result.failures


@needs_server
@pytest.mark.skipif(not HOOK_OFF, reason="needs the agent with CALLER_AGENT_TOOL_HOOK=off")
async def test_tool_calls_come_from_the_agents_spans_without_the_hook() -> None:
    runner = RunScenario(
        SpanToolCalls(livekit(), OtlpReceiver("127.0.0.1:4319")), ToneSpeechToText(), KeywordJudge()
    )
    try:
        result = await runner(scenario("livekit_order_status"))
    finally:
        await runner.aclose()
    assert result.passed, result.failures
    (call,) = result.log.tool_calls
    assert (call.name, call.arguments) == ("lookup_order", {"order_id": "42"})
    assert result.outcomes[1].tool_calls == [call]
