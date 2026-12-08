from tests.helpers import tone
from voice_agent_evals.adapters.fake_agent import ENDPOINT_SILENCE_MS, ScriptedAgentCore
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.scenario import AgentScript, NoInputPrompt, ScriptedReply

SCRIPT = AgentScript(
    greeting=None,
    replies=(ScriptedReply("hello there", delay_ms=200, tool_calls=(("greet", {"x": 1}),)),),
    stop_after_ms=100,
)


def feed(core: ScriptedAgentCore, start: float, clip: AudioClip) -> float:
    t = start
    for frame in clip.frames():
        core.on_caller_frame(t, frame)
        t += 20
    return t


def test_replies_after_endpoint_and_delay() -> None:
    core = ScriptedAgentCore(SCRIPT)
    end = feed(core, 0, tone(200).concat(AudioClip.silence(1000)))
    assert end == 1200
    assert len(core.utterances) == 1
    assert core.utterances[0].start_ms == 200 + ENDPOINT_SILENCE_MS + 200
    assert [c.name for c in core.take_tool_calls(10_000)] == ["greet"]
    assert core.take_tool_calls(10_000) == []


def test_stops_talking_when_interrupted() -> None:
    core = ScriptedAgentCore(SCRIPT)
    feed(core, 0, tone(200).concat(AudioClip.silence(1000)))
    start = core.utterances[0].start_ms
    feed(core, start + 300, tone(200))
    assert core.utterances[0].stop_ms is not None
    assert core.utterances[0].end_ms <= start + 300 + 60 + 20 + 100
    assert not core.render(core.utterances[0].end_ms + 20).is_speech()


def test_talks_through_and_ignores_a_backchannel() -> None:
    stubborn = AgentScript(
        replies=(
            ScriptedReply("a long answer that goes on", delay_ms=200, stops_on_barge_in=False),
            ScriptedReply("a second reply"),
        )
    )
    core = ScriptedAgentCore(stubborn)
    feed(core, 0, tone(200).concat(AudioClip.silence(1000)))
    start = core.utterances[0].start_ms
    feed(core, start + 300, tone(300).concat(AudioClip.silence(2000)))
    assert core.utterances[0].stop_ms is None
    assert len(core.utterances) == 1


def test_render_is_silent_without_utterances() -> None:
    assert not ScriptedAgentCore(AgentScript()).render(0).is_speech()


def test_greeting_plays_first() -> None:
    core = ScriptedAgentCore(AgentScript(greeting="hi"))
    core.start(0)
    assert core.render(200).is_speech()


PROMPTING = AgentScript(no_input=NoInputPrompt("are you still there?", after_ms=1000))


def test_prompts_again_after_no_input() -> None:
    core = ScriptedAgentCore(PROMPTING)
    core.start(0)
    feed(core, 0, AudioClip.silence(980))
    assert core.utterances == []
    feed(core, 980, AudioClip.silence(20))
    assert [u.start_ms for u in core.utterances] == [1000]


def test_prompts_again_each_time_the_silence_lasts() -> None:
    core = ScriptedAgentCore(PROMPTING)
    core.start(0)
    feed(core, 0, AudioClip.silence(6000))
    first_end = core.utterances[0].end_ms
    assert len(core.utterances) == 2
    assert core.utterances[1].start_ms >= first_end + 1000


def test_no_input_counts_from_the_end_of_caller_speech() -> None:
    core = ScriptedAgentCore(PROMPTING)
    core.start(0)
    end = feed(core, 0, AudioClip.silence(800).concat(tone(400)))
    assert end == 1200
    feed(core, end, AudioClip.silence(980))
    assert core.utterances == []
    feed(core, end + 980, AudioClip.silence(20))
    assert [u.start_ms for u in core.utterances] == [2200]


def test_never_prompts_without_a_no_input_script() -> None:
    core = ScriptedAgentCore(AgentScript())
    core.start(0)
    feed(core, 0, AudioClip.silence(20_000))
    assert core.utterances == []
