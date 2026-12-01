from tests.helpers import tone
from voice_agent_evals.adapters.fake_agent import ENDPOINT_SILENCE_MS, ScriptedAgentCore
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.scenario import AgentScript, ScriptedReply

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


def test_render_is_silent_without_utterances() -> None:
    assert not ScriptedAgentCore(AgentScript()).render(0).is_speech()


def test_greeting_plays_first() -> None:
    core = ScriptedAgentCore(AgentScript(greeting="hi"))
    core.start(0)
    assert core.render(200).is_speech()
