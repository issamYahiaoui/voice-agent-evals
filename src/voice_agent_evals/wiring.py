"""Composition root: builds adapters from settings. The only module that knows them all."""

from __future__ import annotations

import socket
from urllib.parse import urlsplit

from voice_agent_evals.adapters.fake_judge import KeywordJudge
from voice_agent_evals.adapters.loopback import LoopbackTransport
from voice_agent_evals.adapters.openai_compatible import (
    OpenAICompatibleJudge,
    OpenAICompatibleSpeechToText,
)
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText
from voice_agent_evals.application.ports import CallListener, Judge, SpeechToText, Transport
from voice_agent_evals.application.run_scenario import RunScenario
from voice_agent_evals.application.telemetry import NoTelemetry, Telemetry
from voice_agent_evals.config import Settings, ToolCallsFrom, TransportName
from voice_agent_evals.domain.scenario import Scenario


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
        case "daily":
            return build_daily_transport(settings)


def build_daily_transport(settings: Settings) -> Transport:
    from voice_agent_evals.adapters.daily_transport import (
        DailyTransport,
        FixedRoom,
        PipecatRunnerRooms,
        RoomSource,
    )

    rooms: RoomSource
    if settings.daily_start_url:
        rooms = PipecatRunnerRooms(settings.daily_start_url, settings.daily_agent_timeout_s)
    elif settings.daily_room_url:
        token = settings.daily_token.get_secret_value() if settings.daily_token else ""
        rooms = FixedRoom(settings.daily_room_url, token or None)
    else:
        raise ConfigError(
            "the daily transport needs CALLER_DAILY_START_URL (a Pipecat runner's /start "
            "endpoint) or CALLER_DAILY_ROOM_URL (a room with the bot in it)"
        )
    try:
        from voice_agent_evals.adapters.daily_sdk import SdkDailyCall
    except ImportError as error:
        raise ConfigError(
            "the daily transport needs the daily extra: pip install 'voice-agent-evals[daily]'"
        ) from error
    agent_name = settings.daily_agent_name or None  # an empty value from .env means "any"
    return DailyTransport(
        rooms, lambda: SdkDailyCall(agent_name), agent_timeout_s=settings.daily_agent_timeout_s
    )


def build_span_tool_calls(settings: Settings, inner: Transport) -> Transport:
    try:
        from voice_agent_evals.adapters.otlp_receiver import OtlpReceiver
    except ImportError as error:
        raise ConfigError(
            "tool calls from spans need the otel extra: pip install 'voice-agent-evals[otel]'"
        ) from error
    from voice_agent_evals.application.span_tool_calls import SpanToolCalls

    try:
        receiver = OtlpReceiver(settings.otlp_receiver)
    except ValueError as error:
        raise ConfigError(f"CALLER_OTLP_RECEIVER: {error}") from error
    return SpanToolCalls(inner, receiver, grace_ms=settings.otlp_grace_ms)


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


def build_runner(
    settings: Settings,
    transport: TransportName | None = None,
    tool_calls: ToolCallsFrom | None = None,
) -> RunScenario:
    built = build_transport(settings, transport)
    if (tool_calls or settings.tool_calls) == "otel":
        built = build_span_tool_calls(settings, built)
    return RunScenario(built, build_stt(settings), build_judge(settings))


def build_listener(
    settings: Settings,
    *,
    room: str | None = None,
    caller_identity: str | None = None,
    scenario: Scenario | None = None,
    max_duration_s: float = 600.0,
) -> CallListener:
    """A LiveKit room to listen in on, or, with a scenario, a loopback call placed in-process."""
    if scenario is not None:
        from voice_agent_evals.adapters.placed_call_listener import PlacedCallListener

        return PlacedCallListener(LoopbackTransport(), scenario)
    if not room:
        raise ConfigError("recording over LiveKit needs --room")
    try:
        from voice_agent_evals.adapters.livekit_listener import LiveKitListener
    except ImportError as error:
        raise ConfigError(
            "recording over LiveKit needs the livekit extra: "
            "pip install 'voice-agent-evals[livekit]'"
        ) from error
    return LiveKitListener(
        settings.livekit_url,
        settings.livekit_api_key,
        settings.livekit_api_secret.get_secret_value(),
        room,
        caller_identity=caller_identity,
        max_duration_s=max_duration_s,
    )


def collector_reachable(endpoint: str, timeout_s: float = 0.3) -> bool:
    """True when something accepts TCP connections at the OTLP endpoint."""
    parts = urlsplit(endpoint)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        with socket.create_connection((parts.hostname or "localhost", port), timeout_s):
            return True
    except OSError:
        return False


def build_telemetry(settings: Settings, *, commit: str, agent: str) -> Telemetry:
    if settings.otel == "off" or (
        settings.otel == "auto" and not collector_reachable(settings.otel_endpoint)
    ):
        return NoTelemetry()
    try:
        from voice_agent_evals.adapters.otel_telemetry import OtelTelemetry
    except ImportError as error:
        raise ConfigError(
            "CALLER_OTEL needs the otel extra: pip install 'voice-agent-evals[otel]'"
        ) from error
    return OtelTelemetry.otlp_http(
        settings.otel_endpoint,
        commit=commit,
        agent=agent,
        capture_content=settings.otel_capture_content,
    )
