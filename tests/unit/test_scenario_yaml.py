from pathlib import Path

import pytest

from voice_agent_evals.adapters.scenario_yaml import (
    ScenarioFileError,
    find_scenarios,
    load_scenario,
)
from voice_agent_evals.domain.scenario import (
    NoInputPrompt,
    RespondWithin,
    Said,
    ToolCalled,
    ToolNotCalled,
)


def write(tmp_path: Path, body: str, fixtures_dir: Path) -> Path:
    path = tmp_path / "s.call.yaml"
    path.write_text(body.replace("AUDIO", str(fixtures_dir / "en_thanks.wav")), encoding="utf-8")
    return path


def test_loads_the_sample_scenario(scenarios_dir: Path) -> None:
    s = load_scenario(scenarios_dir / "order_status.call.yaml")
    assert s.name == "order-status"
    assert s.agent_speaks_first
    first = s.turns[0]
    assert first.audio.sample_rate == 16_000
    assert ToolCalled("lookup_order", {"order_id": "42"}) in first.expectations
    assert Said(text="ships today") in first.expectations
    assert Said(meaning="order 42 ships today") in first.expectations
    assert RespondWithin(1500) in first.expectations
    assert ToolNotCalled("lookup_order") in s.turns[1].expectations
    assert s.fake_agent is not None
    assert s.fake_agent.replies[0].tool_calls == (("lookup_order", {"order_id": "42"}),)


def test_barge_in_is_parsed(scenarios_dir: Path) -> None:
    turn = load_scenario(scenarios_dir / "barge_in.call.yaml").turns[1]
    assert turn.barge_in is not None
    assert turn.barge_in.stop_within_ms == 400
    assert not turn.barge_in.keeps_talking


def test_backchannel_barge_in_is_parsed(scenarios_dir: Path) -> None:
    turn = load_scenario(scenarios_dir / "backchannel.call.yaml").turns[1]
    assert turn.barge_in is not None
    assert turn.barge_in.keeps_talking
    assert turn.barge_in.stop_within_ms is None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            "name: x\nturns:\n  - audio: AUDIO\n    expect:\n      - said: {text: a, pattern: b}\n",
            "exactly one",
        ),
        ("name: x\nturns:\n  - audio: AUDIO\n    expect:\n      - sayd: hello\n", "sayd"),
        ("name: x\nturns: []\n", "turns"),
        (
            "name: x\nturns:\n  - audio: AUDIO\n    barge_in: {after_ms: -1, stop_within_ms: 1}\n",
            "after_ms",
        ),
        ("name: [unclosed\n", "s.call.yaml"),
        ("name: x\nturns:\n  - transcript: hi\n", "exactly one of audio, silence_ms"),
        (
            "name: x\nturns:\n  - audio: AUDIO\n    silence_ms: 100\n",
            "exactly one of audio, silence_ms",
        ),
        (
            "name: x\nturns:\n  - silence_ms: 100\n"
            "    barge_in: {after_ms: 1, stop_within_ms: 1}\n",
            "cannot barge in",
        ),
        ("name: x\nturns:\n  - silence_ms: 0\n", "silence_ms"),
        (
            "name: x\nturns:\n  - audio: AUDIO\n    expect:\n"
            "      - said: {pattern: x, max_wer: 0.2}\n",
            "max_wer needs a text with at least one word",
        ),
        (
            "name: x\nturns:\n  - audio: AUDIO\n    expect:\n"
            "      - said: {text: '?', max_wer: 0.2}\n",
            "max_wer needs a text with at least one word",
        ),
        (
            "name: x\nturns:\n  - audio: AUDIO\n    expect:\n      - said: {text: a, max_wer: 2}\n",
            "less than or equal to 1",
        ),
        (
            "name: x\nturns:\n  - audio: AUDIO\n    barge_in: {after_ms: 1}\n",
            "exactly one of stop_within_ms, keeps_talking",
        ),
        (
            "name: x\nturns:\n  - audio: AUDIO\n"
            "    barge_in: {after_ms: 1, stop_within_ms: 1, keeps_talking: true}\n",
            "exactly one of stop_within_ms, keeps_talking",
        ),
    ],
)
def test_rejects_malformed_files(
    tmp_path: Path, fixtures_dir: Path, body: str, message: str
) -> None:
    with pytest.raises(ScenarioFileError, match=message):
        load_scenario(write(tmp_path, body, fixtures_dir))


def test_silence_turn_and_no_input_prompt_are_parsed(scenarios_dir: Path) -> None:
    s = load_scenario(scenarios_dir / "no_input.call.yaml")
    silent = s.turns[1]
    assert silent.is_silent
    assert silent.silence_ms == 8000
    assert silent.audio.sample_count == 0
    assert Said(text="still there") in silent.expectations
    assert not s.turns[0].is_silent
    assert s.fake_agent is not None
    assert s.fake_agent.no_input == NoInputPrompt("are you still there?", 6000)


def test_missing_audio_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "s.call.yaml"
    path.write_text("name: x\nturns:\n  - audio: nope.wav\n", encoding="utf-8")
    with pytest.raises(ScenarioFileError, match="not found"):
        load_scenario(path)


def test_find_scenarios_only_picks_call_files(scenarios_dir: Path) -> None:
    names = [p.name for p in find_scenarios(scenarios_dir)]
    assert "order_status.call.yaml" in names
    assert all(n.endswith(".call.yaml") for n in names)


def test_said_with_max_wer_is_parsed(scenarios_dir: Path) -> None:
    s = load_scenario(scenarios_dir / "order_status.call.yaml")
    assert Said("order forty two ships today", max_wer=0.4) in s.turns[0].expectations
