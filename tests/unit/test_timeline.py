from tests.helpers import tone
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.call import CallLog, TimedFrame, ToolCall, TurnWindow
from voice_agent_evals.domain.timeline import analyse, speech_segments


def frames(pattern: str, start_ms: float = 0.0) -> list[TimedFrame]:
    """'#' is a loud 20 ms frame, '.' a silent one."""
    loud, quiet = tone(20), AudioClip.silence(20)
    return [
        TimedFrame(start_ms + 20 * i, loud if c == "#" else quiet) for i, c in enumerate(pattern)
    ]


def test_short_gaps_merge_into_one_segment() -> None:
    segments = speech_segments(frames("##..##..........##"), merge_gap_ms=100)
    assert [(s.start_ms, s.end_ms) for s in segments] == [(0, 120), (320, 360)]


def log(
    turns: list[TurnWindow], agent: str, duration: float, tools: tuple[ToolCall, ...] = ()
) -> CallLog:
    return CallLog(tuple(turns), (), tuple(frames(agent)), tools, duration, "test")


def test_latency_is_from_caller_speech_end_to_agent_onset() -> None:
    turn = TurnWindow(0, start_ms=0, speech_start_ms=0, speech_end_ms=100, end_ms=120)
    outcomes = analyse(log([turn], "..........####....", 360), merge_gap_ms=100)
    assert outcomes[1].latency_ms == 100.0
    assert outcomes[0].index == -1


def test_no_reply_gives_no_latency() -> None:
    turn = TurnWindow(0, 0, 0, 100, 120)
    assert analyse(log([turn], "..........", 200), 100)[1].latency_ms is None


def test_barge_in_reaction_is_measured_to_the_end_of_the_interrupted_segment() -> None:
    first = TurnWindow(0, 0, 0, 40, 40)
    cut_in = TurnWindow(1, 200, 200, 300, 300, barge_in=True)
    outcomes = analyse(log([first, cut_in], "...##############.......", 480), 100)
    assert outcomes[2].agent_was_speaking_at_barge_in
    assert outcomes[2].barge_in_reaction_ms == 140.0


def test_barge_in_when_the_agent_was_quiet() -> None:
    first = TurnWindow(0, 0, 0, 40, 40)
    cut_in = TurnWindow(1, 400, 400, 500, 500, barge_in=True)
    outcomes = analyse(log([first, cut_in], "...####.................", 480), 100)
    assert not outcomes[2].agent_was_speaking_at_barge_in
    assert outcomes[2].barge_in_reaction_ms is None


def test_tool_calls_land_in_the_turn_they_happened_in() -> None:
    turns = [TurnWindow(0, 0, 0, 40, 40), TurnWindow(1, 200, 200, 240, 240)]
    calls = (ToolCall("a", t_ms=100), ToolCall("b", t_ms=300))
    outcomes = analyse(log(turns, "." * 20, 400, calls), 100)
    assert [c.name for c in outcomes[1].tool_calls] == ["a"]
    assert [c.name for c in outcomes[2].tool_calls] == ["b"]


def test_silent_turn_latency_counts_from_where_the_agent_went_quiet() -> None:
    # the caller placed the floor at 80 ms; the agent's audio ended at 60 ms
    turn = TurnWindow(0, 80, 80, 80, 80, silent=True)
    agent = "###" + "." * 20 + "##"
    outcomes = analyse(log([turn], agent, 600), merge_gap_ms=100)
    assert outcomes[1].caller is not None
    assert outcomes[1].caller.speech_end_ms == 60
    assert outcomes[1].latency_ms == 400.0
