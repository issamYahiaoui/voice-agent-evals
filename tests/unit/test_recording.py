"""Splitting a recorded call into caller turns: boundaries, latency, barge-in, limits."""

import pytest

from tests.helpers import tone
from voice_agent_evals.domain.audio import FRAME_MS, AudioClip
from voice_agent_evals.domain.call import TimedFrame
from voice_agent_evals.domain.recording import (
    RecordedAudio,
    SplitOptions,
    split_call,
    suggested_limit_ms,
)

TOTAL_MS = 10_000


def stream(*spans: tuple[int, int]) -> tuple[TimedFrame, ...]:
    """20 ms frames over the whole call: a tone inside each (start, end) span, silence elsewhere."""
    loud = tone(FRAME_MS)
    quiet = AudioClip.silence(FRAME_MS)
    return tuple(
        TimedFrame(t, loud if any(a <= t < b for a, b in spans) else quiet)
        for t in range(0, TOTAL_MS, FRAME_MS)
    )


def call(caller: list[tuple[int, int]], agent: list[tuple[int, int]]) -> RecordedAudio:
    return RecordedAudio(stream(*caller), stream(*agent), TOTAL_MS)


def test_one_turn_per_caller_utterance_with_the_reply_after_it() -> None:
    split = split_call(call([(2000, 3000), (6000, 7000)], [(0, 1500), (3400, 5000), (7300, 8000)]))
    assert split.agent_speaks_first
    assert split.greeting.duration_ms == pytest.approx(2000, abs=FRAME_MS)
    first, second = split.turns
    assert (first.speech.start_ms, first.speech.end_ms) == pytest.approx((2000, 3000), abs=2)
    assert first.latency_ms == pytest.approx(400, abs=2)
    assert second.latency_ms == pytest.approx(300, abs=2)
    # From the caller starting to the next caller starting: the agent audio of this turn.
    assert first.reply.duration_ms == pytest.approx(4000, abs=FRAME_MS)
    assert first.interrupted is None
    assert first.barge_in_after_ms is None


def test_a_caller_utterance_keeps_its_short_pauses_and_gets_padding() -> None:
    (turn,) = split_call(call([(2000, 2600), (3000, 3600)], [(4000, 4500)])).turns
    assert (turn.speech.start_ms, turn.speech.end_ms) == pytest.approx((2000, 3600), abs=2)
    assert turn.audio.duration_ms == pytest.approx(1600 + 2 * 100, abs=FRAME_MS)
    assert turn.audio.speech_bounds_ms() is not None


def test_clicks_shorter_than_the_minimum_are_not_turns() -> None:
    split = split_call(call([(1000, 1060), (3000, 3800)], [(4200, 5000)]))
    assert len(split.turns) == 1
    assert not split.agent_speaks_first


def test_a_caller_cutting_in_is_a_barge_in_and_the_agent_stopping_is_measured() -> None:
    (_, cut_in) = split_call(call([(1000, 1500), (3000, 3800)], [(1900, 3300), (4300, 5000)])).turns
    assert cut_in.barge_in_after_ms == pytest.approx(1100, abs=2)
    assert not cut_in.agent_kept_talking
    assert cut_in.agent_stopped_in_ms == pytest.approx(300, abs=2)
    assert cut_in.latency_ms == pytest.approx(500, abs=2)


def test_an_agent_talking_through_a_backchannel_kept_talking() -> None:
    (_, mm_hm) = split_call(call([(1000, 1500), (3000, 3300)], [(1900, 5000)])).turns
    assert mm_hm.barge_in_after_ms == pytest.approx(1100, abs=2)
    assert mm_hm.agent_kept_talking
    assert mm_hm.agent_stopped_in_ms is None
    assert mm_hm.latency_ms is None


def test_a_call_with_no_caller_speech_has_no_turns() -> None:
    split = split_call(call([], [(0, 2000)]))
    assert split.turns == ()
    assert split.greeting.duration_ms == pytest.approx(TOTAL_MS, abs=FRAME_MS)


def test_a_longer_utterance_gap_merges_two_utterances() -> None:
    audio = call([(1000, 1500), (2400, 3000)], [(3500, 4000)])
    assert len(split_call(audio).turns) == 2
    assert len(split_call(audio, SplitOptions(utterance_gap_ms=1000)).turns) == 1


@pytest.mark.parametrize(
    ("observed", "limit"),
    [(0.0, 500.0), (400.0, 600.0), (1000.0, 1500.0), (1010.0, 1600.0), (120.0, 500.0)],
)
def test_suggested_limits_leave_headroom_and_round_up(observed: float, limit: float) -> None:
    assert suggested_limit_ms(observed) == limit


def test_suggested_limit_floor_can_be_lowered() -> None:
    assert suggested_limit_ms(50.0, floor_ms=300.0) == 300.0
