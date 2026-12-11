"""The LiveKit transport against the sample agent on a LiveKit server.

Runs when LIVEKIT_URL points at a server with the sample agent worker connected
(`docker compose up livekit agent`); CI does exactly that. Skipped otherwise.

With CALLER_AGENT_TOOL_HOOK=off the agent sends no tool-call reports and exports its spans to
the caller instead (OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4319); CI runs it both ways.
"""

import asyncio
import os
import socket
import uuid
from pathlib import Path
from urllib.parse import urlparse

import pytest

pytest.importorskip("livekit.rtc")

from tests.helpers import scenario
from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.livekit_listener import LiveKitListener
from voice_agent_evals.adapters.livekit_transport import LiveKitTransport
from voice_agent_evals.adapters.otlp_receiver import OtlpReceiver
from voice_agent_evals.adapters.scenario_draft import write_draft
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.record_call import RecordCall
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.application.span_tool_calls import SpanToolCalls

pytestmark = pytest.mark.livekit
URL = os.environ.get("LIVEKIT_URL", "")
KEY = os.environ.get("LIVEKIT_API_KEY", "devkey")
SECRET = os.environ.get("LIVEKIT_API_SECRET", "secret")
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
    return LiveKitTransport(URL, KEY, SECRET, agent_timeout_s=60)


class _KnownRoom(LiveKitTransport):
    """Places its call in a room named up front, so a recorder can be listening there."""

    def __init__(self, room: str) -> None:
        super().__init__(URL, KEY, SECRET, agent_timeout_s=60)
        self._room = room

    def room_name(self, scenario: object) -> str:
        return self._room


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


@needs_server
@pytest.mark.skipif(HOOK_OFF, reason="recording does not depend on how tool calls arrive")
async def test_recording_a_livekit_call_drafts_one_turn_per_caller_turn(tmp_path: Path) -> None:
    room = f"caller-record-{uuid.uuid4().hex[:8]}"
    listener = LiveKitListener(URL, KEY, SECRET, room, max_duration_s=120)
    recording = asyncio.create_task(RecordCall(listener, ToneSpeechToText())(asyncio.Event()))
    await asyncio.sleep(1.0)  # the recorder is in the room before the call starts
    played = await RunScenario(_KnownRoom(room), ToneSpeechToText(), KeywordJudge())(
        scenario("livekit_order_status")
    )
    assert played.passed, played.failures
    recorded = await asyncio.wait_for(recording, 30)

    assert recorded.agent_speaks_first
    assert len(recorded.turns) == len(played.log.turns) == 3
    for turn, sent in zip(recorded.turns, played.log.turns, strict=True):
        sent_ms = sent.speech_end_ms - sent.speech_start_ms
        heard_ms = turn.turn.speech.end_ms - turn.turn.speech.start_ms
        assert heard_ms == pytest.approx(sent_ms, abs=200)
    assert "ships today" in recorded.turns[0].reply_transcript
    assert recorded.turns[1].turn.barge_in_after_ms is not None
    assert "goodbye" in recorded.turns[2].reply_transcript
    path = write_draft(recorded, tmp_path, "recorded", source=f"LiveKit room {room}")
    assert len(load_scenario(path).turns) == 3
