"""Comparing a run with a baseline: latency beyond a threshold, changed transcripts."""

from dataclasses import replace

import pytest

from tests.helpers import run_loopback, scenario, with_script
from voice_agent_evals.adapters.report_html import render_report
from voice_agent_evals.adapters.terminal_report import render
from voice_agent_evals.domain.baseline import ScenarioRecord, TurnRecord, compare


def _run(name: str, *turns: tuple[int, float | None, str]) -> ScenarioRecord:
    return ScenarioRecord(name, True, tuple(TurnRecord(i, ms, text) for i, ms, text in turns))


def test_identical_runs_have_no_changes() -> None:
    run = _run("a", (-1, None, "hello"), (0, 800.0, "ships today"))
    diff = compare([run], [run])
    assert diff.changes == ()
    assert diff.summary() == "no turn changed by 100 ms or more"


def test_latency_change_counts_at_the_threshold_and_not_below() -> None:
    before = _run("a", (0, 800.0, "x"), (1, 800.0, "y"), (2, 800.0, "z"))
    now = _run("a", (0, 1100.0, "x"), (1, 899.0, "y"), (2, 700.0, "z"))
    diff = compare([now], [before], threshold_ms=100)
    assert [(c.turn, c.latency_delta_ms) for c in diff.changes] == [(0, 300.0), (2, -100.0)]
    assert (diff.slower, diff.faster) == (1, 1)
    change = diff.change("a", 0)
    assert change is not None
    assert change.describe_latency() == "+300 ms"
    assert diff.change("a", 1) is None
    assert diff.summary() == "changed turns: 1 slower, 1 faster"


def test_a_reply_gained_or_lost_is_a_latency_change() -> None:
    before = _run("a", (0, 800.0, "x"), (1, None, ""))
    now = _run("a", (0, None, ""), (1, 500.0, "y"))
    diff = compare([now], [before])
    lost, gained = diff.changes
    assert lost.describe_latency() == "no reply (was 800 ms)"
    assert gained.describe_latency() == "reply (none before)"
    assert "2 with a reply gained or lost" in diff.summary()


def test_transcripts_compare_after_normalising_case_and_punctuation() -> None:
    before = _run("a", (0, 800.0, "Order 42 ships today."), (1, 800.0, "Goodbye"))
    now = _run("a", (0, 800.0, "order 42, ships today"), (1, 800.0, "Bye now"))
    diff = compare([now], [before])
    assert [(c.turn, c.transcript_changed, c.latency_changed) for c in diff.changes] == [
        (1, True, False)
    ]
    assert diff.changes[0].baseline_transcript == "Goodbye"


def test_new_and_missing_scenarios_and_turns_are_listed() -> None:
    before = [_run("kept", (0, 800.0, "x")), _run("gone", (0, 800.0, "x"))]
    now = [_run("kept", (0, 800.0, "x"), (1, 900.0, "y")), _run("added", (0, 1.0, "z"))]
    diff = compare(now, before)
    assert diff.new_scenarios == ("added",)
    assert diff.missing_scenarios == ("gone",)
    assert diff.new_turns == (("kept", 1),)
    assert diff.summary().endswith("; new: added; not run: gone")


def test_negative_threshold_is_rejected() -> None:
    with pytest.raises(ValueError, match="threshold"):
        compare([], [], threshold_ms=-1)


async def test_reports_mark_a_slower_turn_and_a_changed_reply() -> None:
    base = scenario("order_status")
    baseline = await run_loopback(base)
    assert base.fake_agent is not None
    first, *rest = base.fake_agent.replies
    slower = replace(first, delay_ms=first.delay_ms + 300, say=first.say + " Anything else?")
    current = await run_loopback(
        with_script(base, replace(base.fake_agent, replies=(slower, *rest)))
    )
    diff = compare([current.record()], [baseline.record()], threshold_ms=100)
    change = diff.change("order-status", 0)
    assert change is not None
    assert change.latency_delta_ms == pytest.approx(300, abs=25)
    assert change.transcript_changed

    text = render([current], diff=diff)
    assert "~ latency +3" in text
    assert "ms vs baseline" in text
    assert f"~ was: {baseline.outcomes[1].transcript[:70]}" in text
    assert "baseline: changed turns: 1 slower, 1 with a changed transcript" in text

    html = render_report([current], diff=diff, baseline_commit="abc1234")
    assert '<span class="state warn">changed</span>' in html
    assert "ms vs baseline</span>" in html
    assert "was: " in html
    assert "Compared with the baseline at commit <code>abc1234</code>" in html


async def test_reports_without_a_baseline_say_nothing_about_one() -> None:
    result = await run_loopback(scenario("order_status"))
    assert "baseline" not in render([result])
    assert "vs baseline" not in render_report([result])
