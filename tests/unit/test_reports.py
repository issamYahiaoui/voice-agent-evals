import json
from dataclasses import replace

from tests.helpers import run_loopback, scenario, with_script
from voice_agent_evals.adapters.report_html import render_report
from voice_agent_evals.adapters.terminal_report import render
from voice_agent_evals.adapters.trajectory import Trajectory, to_trajectory
from voice_agent_evals.domain.scenario import AgentScript, ScriptedReply


async def test_html_report_embeds_audio_and_highlights_failures() -> None:
    passing = await run_loopback(scenario("order_status"))
    base = scenario("barge_in")
    assert base.fake_agent is not None
    script = replace(
        base.fake_agent,
        replies=(
            replace(base.fake_agent.replies[0], stops_on_barge_in=False),
            *base.fake_agent.replies[1:],
        ),
    )
    failing = await run_loopback(with_script(base, script))
    html = render_report([passing, failing], commit="abc123")
    assert html.count("data:audio/wav;base64,") == 2
    assert "1 of 2" in html
    assert '<span class="state fail">FAIL</span>' in html
    assert '<li class="failed">' in html
    assert "abc123" in html
    scripts = [part.split("</script>")[0] for part in html.split("<script")[1:]]
    assert scripts
    assert all("http" not in script for script in scripts)


async def test_html_report_inlines_the_design_stylesheet_and_has_a_theme_switch() -> None:
    html = render_report([await run_loopback(scenario("order_status"))])
    assert "--page: #0a0a0a" in html
    assert '<html lang="en">' in html  # dark unless the visitor switched
    assert '<button class="theme" type="button" aria-label="Light theme"></button>' in html
    assert "window.ink" in html  # the shared behaviour script is inlined, not linked
    assert "<link" not in html


async def test_html_report_escapes_transcripts() -> None:
    base = scenario("order_status")
    assert base.fake_agent is not None
    script = replace(base.fake_agent, replies=(ScriptedReply("<b>hi</b>"),))
    html = render_report([await run_loopback(with_script(base, script))])
    assert "<b>hi</b>" not in html


async def test_terminal_report_lists_turns_and_failures() -> None:
    result = await run_loopback(
        with_script(scenario("order_status"), AgentScript(greeting="hello"))
    )
    text = render([result])
    assert text.startswith("FAIL  order-status")
    assert "✗ turn 1" in text
    assert "0/1 scenarios passed" in text


async def test_trajectory_is_valid_c1() -> None:
    result = await run_loopback(scenario("order_status"))
    trajectory = to_trajectory(result)
    data = json.loads(trajectory.model_dump_json())
    assert data["schema_version"] == "1"
    assert Trajectory.model_validate(data) == trajectory
    tools = [s for s in data["steps"] if s["type"] == "tool_call"]
    assert tools == [
        {
            "index": 1,
            "type": "tool_call",
            "name": "lookup_order",
            "arguments": {"order_id": "42"},
            "result": None,
            "error": None,
            "duration_ms": 0.0,
        }
    ]
    assert data["final_answer"] == "you are welcome. goodbye!"


async def test_html_report_marks_silent_turns() -> None:
    html = render_report([await run_loopback(scenario("no_input"))])
    assert "(stays silent up to 8.0 s)" in html


async def test_reports_say_the_agent_kept_talking_through_a_backchannel() -> None:
    result = await run_loopback(scenario("backchannel"))
    text = render([result])
    assert "kept talking" in text
    assert "stopped in" not in text
    html = render_report([result])
    assert "(backchannel)" in html
    assert "kept talking" in html


async def test_reports_show_word_error_rate_per_turn() -> None:
    result = await run_loopback(scenario("order_status"))
    assert "WER 0.40" in render([result])
    html = render_report([result])
    assert '<th scope="col" class="num">WER</th>' in html
    assert '<td class="num" data-value="0.400">0.40</td>' in html
    no_wer = render_report([await run_loopback(scenario("barge_in"))])
    assert ">WER</th>" not in no_wer
