from typing import Any

import pytest

from voice_agent_evals.domain.assertions import (
    check_barge_in,
    check_never_said,
    check_respond_within,
    check_said,
    check_tool_called,
    check_tool_not_called,
    normalise,
)
from voice_agent_evals.domain.call import ToolCall, TurnOutcome, TurnWindow
from voice_agent_evals.domain.scenario import (
    BargeIn,
    NeverSaid,
    RespondWithin,
    Said,
    ToolCalled,
    ToolNotCalled,
)


def outcome(
    transcript: str = "",
    tools: list[ToolCall] | None = None,
    onset: float | None = None,
    stop: float | None = None,
    speaking: bool = True,
) -> TurnOutcome:
    caller = TurnWindow(0, 0, 100, 1000, 1000, barge_in=stop is not None)
    o = TurnOutcome(0, 0, 5000, caller, transcript=transcript, tool_calls=tools or [])
    o.response_onset_ms = onset
    o.barge_in_stop_ms = stop
    o.agent_was_speaking_at_barge_in = speaking
    return o


def test_normalise_strips_case_punctuation_and_arabic_marks() -> None:
    assert normalise("Order 42, SHIPS today!") == "order 42 ships today"
    assert normalise("مَعَ السّلامة") == normalise("مع السلامة")


@pytest.mark.parametrize(
    ("expect", "ok"),
    [
        (Said(text="ships today"), True),
        (Said(text="ships"), True),
        (Said(text="ship"), False),
        (Said(pattern=r"order \d+"), True),
        (Said(pattern="refund"), False),
    ],
)
def test_said(expect: Said, ok: bool) -> None:
    assert check_said(expect, outcome("Order 42 ships today.")).passed is ok


def test_said_needs_text_or_pattern() -> None:
    with pytest.raises(ValueError, match="meaning"):
        check_said(Said(meaning="x"), outcome("x"))


def test_never_said() -> None:
    assert not check_never_said(NeverSaid(text="as an AI"), outcome("As an AI, I can't")).passed
    assert check_never_said(NeverSaid(pattern="refund"), outcome("ships today")).passed


def test_tool_called_matches_a_subset_of_arguments() -> None:
    calls = [ToolCall("lookup_order", {"order_id": "42", "verbose": True})]
    assert check_tool_called(
        ToolCalled("lookup_order", {"order_id": "42"}), outcome(tools=calls)
    ).passed
    assert not check_tool_called(
        ToolCalled("lookup_order", {"order_id": "7"}), outcome(tools=calls)
    ).passed
    assert not check_tool_called(ToolCalled("refund"), outcome(tools=calls)).passed
    assert not check_tool_not_called(ToolNotCalled("lookup_order"), outcome(tools=calls)).passed


def test_respond_within() -> None:
    assert check_respond_within(RespondWithin(800), outcome(onset=1700)).passed
    result = check_respond_within(RespondWithin(500), outcome(onset=1700))
    assert not result.passed
    assert "700 ms" in result.message
    assert not check_respond_within(RespondWithin(500), outcome()).passed


def test_barge_in_passes_when_the_agent_stops_in_time() -> None:
    assert check_barge_in(BargeIn(1000, 400), outcome(stop=400)).passed


def test_barge_in_fails_when_the_agent_keeps_talking() -> None:
    result = check_barge_in(BargeIn(1000, 400), outcome(stop=900))
    assert not result.passed
    assert "800 ms" in result.message


def test_barge_in_fails_when_the_agent_was_not_speaking() -> None:
    assert not check_barge_in(BargeIn(1000, 400), outcome(stop=None, speaking=False)).passed


def test_backchannel_passes_when_the_agent_talks_past_the_caller() -> None:
    result = check_barge_in(BargeIn(1000, keeps_talking=True), outcome(stop=1500))
    assert result.passed
    assert "500 ms past" in result.message


def test_backchannel_fails_when_the_agent_stops_for_it() -> None:
    result = check_barge_in(BargeIn(1000, keeps_talking=True), outcome(stop=300))
    assert not result.passed
    assert "stopped 200 ms after the caller cut in" in result.message


def test_backchannel_fails_when_the_agent_was_not_speaking() -> None:
    expect = BargeIn(1000, keeps_talking=True)
    assert not check_barge_in(expect, outcome(stop=None, speaking=False)).passed


def test_barge_in_needs_a_limit_or_keeps_talking() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        BargeIn(1000)
    with pytest.raises(ValueError, match="exactly one"):
        BargeIn(1000, 400, keeps_talking=True)


def test_said_within_wer_passes_on_a_close_enough_transcript() -> None:
    result = check_said(
        Said(text="order forty two ships today", max_wer=0.4),
        outcome("Sure. Order 42 ships today, on Friday."),
    )
    assert result.passed
    assert result.wer == pytest.approx(0.4)
    assert "closest was 'order 42 ships today', WER 0.40 (2 of 5 words wrong)" in result.message


def test_said_within_wer_fails_over_the_limit() -> None:
    result = check_said(
        Said(text="order forty two ships today", max_wer=0.2), outcome("order 42 ships today")
    )
    assert not result.passed
    assert result.wer == pytest.approx(0.4)
    assert "within WER 0.20" in result.message


def test_said_within_wer_in_arabic() -> None:
    said = Said(text="يصل يوم الجمعة", max_wer=0.34)
    close = check_said(said, outcome("طلبك رقم 42 يصل يوم الجمعه."))
    assert close.passed
    assert close.wer == pytest.approx(1 / 3)
    far = check_said(said, outcome("طلبك رقم 42 في الطريق"))
    assert not far.passed


def test_said_within_wer_on_silence_fails() -> None:
    result = check_said(Said(text="still there", max_wer=0.5), outcome(""))
    assert not result.passed
    assert "closest was nothing, WER 1.00" in result.message


def test_plain_said_has_no_wer() -> None:
    assert check_said(Said(text="ships today"), outcome("ships today")).wer is None


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"pattern": "x", "max_wer": 0.2}, "only to a said text"),
        ({"text": "x", "max_wer": 1.5}, "between 0 and 1"),
        ({"text": "x", "max_wer": -0.1}, "between 0 and 1"),
    ],
)
def test_max_wer_needs_text_and_a_rate(fields: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Said(**fields)
