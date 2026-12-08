from dataclasses import replace

from tests.helpers import run_loopback, scenario, with_script
from voice_agent_evals.domain.scenario import AgentScript, NoInputPrompt, ScriptedReply


async def test_loopback_scenario_passes() -> None:
    result = await run_loopback(scenario("order_status"))
    assert result.passed, result.failures
    turn = result.outcomes[1]
    assert turn.transcript == "order 42 ships today and arrives friday."
    assert turn.latency_ms == 1000.0


async def test_loopback_is_deterministic() -> None:
    first = await run_loopback(scenario("barge_in"))
    second = await run_loopback(scenario("barge_in"))
    assert first.log == second.log
    assert first.assertions == second.assertions


async def test_wrong_reply_fails_with_a_readable_message() -> None:
    base = scenario("order_status")
    assert base.fake_agent is not None
    wrong = replace(
        base.fake_agent,
        replies=(
            ScriptedReply("let me check. it is delayed.", delay_ms=2000),
            *base.fake_agent.replies[1:],
        ),
    )
    result = await run_loopback(with_script(base, wrong))
    kinds = {f.kind for f in result.failures}
    assert kinds == {"said", "tool_called", "respond_within_ms"}
    assert any("2600 ms" in f.message for f in result.failures)


async def test_barge_in_passes_when_the_agent_stops() -> None:
    result = await run_loopback(scenario("barge_in"))
    barge = next(a for a in result.assertions if a.kind == "barge_in")
    assert barge.passed
    reaction = result.outcomes[2].barge_in_reaction_ms
    assert reaction is not None
    assert reaction < 400


async def test_barge_in_fails_when_the_agent_talks_over_the_caller() -> None:
    base = scenario("barge_in")
    assert base.fake_agent is not None
    stubborn = replace(base.fake_agent.replies[0], stops_on_barge_in=False)
    script = AgentScript(base.fake_agent.greeting, (stubborn, *base.fake_agent.replies[1:]))
    result = await run_loopback(with_script(base, script))
    barge = next(a for a in result.assertions if a.kind == "barge_in")
    assert not barge.passed
    assert "stopped" in barge.message


async def test_barge_in_fails_when_the_agent_is_slow_to_stop() -> None:
    base = scenario("barge_in")
    assert base.fake_agent is not None
    slow = replace(base.fake_agent, stop_after_ms=900)
    result = await run_loopback(with_script(base, slow))
    assert not next(a for a in result.assertions if a.kind == "barge_in").passed


async def test_backchannel_passes_when_the_agent_keeps_talking() -> None:
    result = await run_loopback(scenario("backchannel"))
    assert result.passed, result.failures
    barge = next(a for a in result.assertions if a.kind == "barge_in")
    assert "kept talking" in barge.message
    assert result.kept_talking(result.outcomes[2])
    assert result.stopped_in_ms(result.outcomes[2]) is None
    assert result.outcomes[3].transcript == "you are welcome. goodbye."


async def test_backchannel_fails_when_the_agent_stops_for_it() -> None:
    base = scenario("backchannel")
    assert base.fake_agent is not None
    yielding = replace(base.fake_agent.replies[0], stops_on_barge_in=True)
    script = replace(base.fake_agent, replies=(yielding, *base.fake_agent.replies[1:]))
    result = await run_loopback(with_script(base, script))
    barge = next(a for a in result.assertions if a.kind == "barge_in")
    assert not barge.passed
    assert "expected it to keep talking" in barge.message
    assert not result.kept_talking(result.outcomes[2])


async def test_arabic_scenario_passes() -> None:
    result = await run_loopback(scenario("arabic_order_status"))
    assert result.passed, result.failures
    assert "الجمعة" in result.outcomes[1].transcript


async def test_silent_agent_fails_every_reply_check() -> None:
    result = await run_loopback(with_script(scenario("order_status"), AgentScript()))
    assert not result.passed
    assert any(f.message == "the agent never replied" for f in result.failures)


async def test_silence_turn_passes_when_the_agent_prompts_again() -> None:
    result = await run_loopback(scenario("no_input"))
    assert result.passed, result.failures
    silent = result.outcomes[2]
    assert silent.transcript == "are you still there?"
    assert silent.latency_ms is not None
    assert 6000 <= silent.latency_ms < 6100
    assert result.outcomes[3].transcript == "you are welcome. goodbye!"


async def test_silence_turn_fails_when_the_agent_never_prompts() -> None:
    base = scenario("no_input")
    assert base.fake_agent is not None
    result = await run_loopback(with_script(base, replace(base.fake_agent, no_input=None)))
    failed = {(f.turn, f.kind) for f in result.failures}
    assert failed == {(1, "said"), (1, "respond_within_ms")}
    assert result.outcomes[2].transcript == ""


async def test_silence_turn_fails_when_the_prompt_comes_after_the_silence() -> None:
    base = scenario("no_input")
    assert base.fake_agent is not None
    late = NoInputPrompt("are you still there?", after_ms=9000)
    result = await run_loopback(with_script(base, replace(base.fake_agent, no_input=late)))
    assert {f.kind for f in result.failures if f.turn == 1} == {"said", "respond_within_ms"}


async def test_silence_turn_fails_when_the_prompt_is_too_slow() -> None:
    base = scenario("no_input")
    assert base.fake_agent is not None
    slow = NoInputPrompt("are you still there?", after_ms=7500)
    result = await run_loopback(with_script(base, replace(base.fake_agent, no_input=slow)))
    assert [(f.turn, f.kind) for f in result.failures] == [(1, "respond_within_ms")]
