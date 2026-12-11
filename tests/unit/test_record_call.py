"""Recording a call into a draft scenario, on loopback: no server, no keys."""

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from tests.helpers import run_loopback, scenario
from voice_agent_evals.adapters.loopback import LoopbackTransport
from voice_agent_evals.adapters.placed_call_listener import PlacedCallListener
from voice_agent_evals.adapters.scenario_draft import (
    DraftExistsError,
    check_name,
    draft_spec,
    write_draft,
)
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.adapters.wav import read_wav
from voice_agent_evals.application.ports import CallListener, SpeechToText
from voice_agent_evals.application.record_call import RecordCall, Recording
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.recording import RecordedAudio


async def record(name: str, language: str = "en") -> Recording:
    listener = PlacedCallListener(LoopbackTransport(), scenario(name))
    return await RecordCall(listener, ToneSpeechToText())(asyncio.Event(), language)


async def test_a_recording_has_one_turn_per_caller_turn_with_the_agents_replies() -> None:
    recording = await record("order_status")
    assert recording.agent_speaks_first
    assert recording.greeting_transcript == "thanks for calling acme. how can i help?"
    assert [t.reply_transcript for t in recording.turns] == [
        "order 42 ships today and arrives friday.",
        "you are welcome. goodbye!",
    ]
    for turn, source in zip(recording.turns, scenario("order_status").turns, strict=True):
        assert turn.turn.audio.trimmed().duration_ms == pytest.approx(
            source.audio.trimmed().duration_ms, abs=40
        )


async def test_barge_in_and_backchannel_turns_are_drafted_as_such() -> None:
    cut_in = (await record("livekit_order_status")).turns[1].turn
    assert cut_in.barge_in_after_ms == pytest.approx(2400, abs=40)
    assert cut_in.agent_stopped_in_ms is not None
    mm_hm = (await record("backchannel")).turns[1].turn
    assert mm_hm.barge_in_after_ms == pytest.approx(1200, abs=40)
    assert mm_hm.agent_kept_talking


async def test_the_draft_is_a_valid_scenario_with_headroom_on_its_limits() -> None:
    recording = await record("livekit_order_status")
    spec = draft_spec(recording, "recorded", "recorded")
    first, cut_in, _ = spec["turns"]
    assert first["audio"] == "recorded/turn_01.wav"
    said, respond = first["expect"]
    assert said == {"said": {"text": recording.turns[0].reply_transcript, "max_wer": 0.3}}
    latency = recording.turns[0].turn.latency_ms
    assert latency is not None
    assert respond["respond_within_ms"] >= latency + 200
    assert cut_in["barge_in"]["after_ms"] == pytest.approx(2400, abs=40)
    assert cut_in["barge_in"]["stop_within_ms"] >= 300


async def test_a_written_draft_replays_against_the_same_agent_and_passes(tmp_path: Path) -> None:
    source = scenario("livekit_order_status")
    path = write_draft(await record("livekit_order_status"), tmp_path, "replay", source="test")
    assert sorted(p.name for p in (tmp_path / "replay").iterdir()) == [
        "turn_01.wav",
        "turn_02.wav",
        "turn_03.wav",
    ]
    assert path.read_text(encoding="utf-8").startswith("# Drafted by `caller record` from test")
    draft = load_scenario(path)
    assert read_wav(tmp_path / "replay" / "turn_01.wav").sample_count > 0
    result = await run_loopback(replace(draft, fake_agent=source.fake_agent))
    assert result.passed, result.failures


async def test_arabic_replies_are_written_as_text_not_escapes(tmp_path: Path) -> None:
    path = write_draft(await record("arabic_order_status", "ar"), tmp_path, "ar", source="test")
    text = path.read_text(encoding="utf-8")
    assert "language: ar" in text
    assert "مع السلامة" in text
    assert yaml.safe_load(text)["turns"][1]["expect"][0]["said"]["text"] == "عفوا، مع السلامة."


async def test_an_existing_draft_is_not_replaced_without_force(tmp_path: Path) -> None:
    recording = await record("order_status")
    write_draft(recording, tmp_path, "once", source="test")
    with pytest.raises(DraftExistsError):
        write_draft(recording, tmp_path, "once", source="test")
    write_draft(recording, tmp_path, "once", source="test", overwrite=True)


@pytest.mark.parametrize("name", ["", "Upper", "../escape", "a b", "x" * 65, "-lead"])
def test_draft_names_are_safe_file_names(name: str) -> None:
    with pytest.raises(ValueError, match="scenario name"):
        check_name(name)


class _Silent(CallListener):
    async def record(self, stop: asyncio.Event) -> RecordedAudio:
        return RecordedAudio((), (), 1000.0)


class _CountingStt(SpeechToText):
    def __init__(self) -> None:
        self.calls = 0

    async def transcribe(self, clip: AudioClip, language: str) -> str:
        self.calls += 1
        return ""


async def test_a_silent_call_has_no_turns_and_costs_no_transcription() -> None:
    stt = _CountingStt()
    recording = await RecordCall(_Silent(), stt)(asyncio.Event())
    assert recording.turns == ()
    assert not recording.agent_speaks_first
    assert stt.calls == 0
