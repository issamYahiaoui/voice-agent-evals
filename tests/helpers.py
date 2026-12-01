"""Small builders shared by tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.loopback import LoopbackTransport
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.run_scenario import RunScenario, ScenarioResult
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.scenario import AgentScript, Scenario

ROOT = Path(__file__).resolve().parent.parent


def scenario(name: str) -> Scenario:
    return load_scenario(ROOT / "scenarios" / f"{name}.call.yaml")


def with_script(base: Scenario, script: AgentScript) -> Scenario:
    return replace(base, fake_agent=script)


async def run_loopback(s: Scenario, realtime: bool = False) -> ScenarioResult:
    return await RunScenario(
        LoopbackTransport(realtime=realtime), ToneSpeechToText(), KeywordJudge()
    )(s)


def tone(ms: int, amplitude: int = 8000, freq: float = 440.0, rate: int = 16_000) -> AudioClip:
    import math
    from array import array

    samples = array(
        "h",
        (
            int(amplitude * math.sin(2 * math.pi * freq * i / rate))
            for i in range(rate * ms // 1000)
        ),
    )
    return AudioClip.from_samples(samples, rate)
