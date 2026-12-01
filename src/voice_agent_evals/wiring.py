"""Composition root: builds adapters from settings. The only module that knows them all."""

from __future__ import annotations

from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.loopback import LoopbackTransport
from voice_agent_evals.adapters.openai_compatible import (
    OpenAICompatibleJudge,
    OpenAICompatibleSpeechToText,
)
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import Judge, SpeechToText, Transport
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.config import Settings, TransportName


class ConfigError(ValueError):
    pass


def _openai_key(settings: Settings) -> str:
    if settings.openai_api_key is None:
        raise ConfigError("CALLER_OPENAI_API_KEY is required for the openai STT or judge")
    return settings.openai_api_key.get_secret_value()


def build_transport(settings: Settings, name: TransportName | None = None) -> Transport:
    match name or settings.transport:
        case "loopback":
            return LoopbackTransport()
        case "livekit":
            from voice_agent_evals.adapters.livekit_transport import LiveKitTransport

            return LiveKitTransport(
                url=settings.livekit_url,
                api_key=settings.livekit_api_key,
                api_secret=settings.livekit_api_secret.get_secret_value(),
                agent_timeout_s=settings.livekit_agent_timeout_s,
            )
        case "pipecat":
            from voice_agent_evals.adapters.pipecat_transport import PipecatTransport

            return PipecatTransport(settings.pipecat_url)


def build_stt(settings: Settings) -> SpeechToText:
    if settings.stt == "openai":
        return OpenAICompatibleSpeechToText(
            settings.openai_base_url, _openai_key(settings), settings.stt_model
        )
    return ToneSpeechToText()


def build_judge(settings: Settings) -> Judge:
    if settings.judge == "openai":
        return OpenAICompatibleJudge(
            settings.openai_base_url, _openai_key(settings), settings.judge_model
        )
    return KeywordJudge()


def build_runner(settings: Settings, transport: TransportName | None = None) -> RunScenario:
    return RunScenario(
        build_transport(settings, transport), build_stt(settings), build_judge(settings)
    )
