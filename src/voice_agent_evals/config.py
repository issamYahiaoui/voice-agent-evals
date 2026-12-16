"""Settings from the environment (and `.env`), validated with pydantic-settings."""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

TransportName = Literal["loopback", "livekit", "pipecat", "daily"]
ToolCallsFrom = Literal["hook", "otel"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CALLER_", env_file=".env", extra="ignore")

    transport: TransportName = "loopback"
    stt: Literal["tone", "openai"] = "tone"
    judge: Literal["keyword", "openai"] = "keyword"

    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: SecretStr | None = None
    stt_model: str = "gpt-4o-transcribe"
    judge_model: str = "gpt-4.1-mini"

    livekit_url: str = Field(
        default="ws://localhost:7880",
        validation_alias=AliasChoices("LIVEKIT_URL", "CALLER_LIVEKIT_URL"),
    )
    livekit_api_key: str = Field(
        default="devkey", validation_alias=AliasChoices("LIVEKIT_API_KEY", "CALLER_LIVEKIT_API_KEY")
    )
    livekit_api_secret: SecretStr = Field(
        default=SecretStr("secret"),
        validation_alias=AliasChoices("LIVEKIT_API_SECRET", "CALLER_LIVEKIT_API_SECRET"),
    )
    livekit_agent_timeout_s: float = 20.0

    pipecat_url: str = "ws://localhost:8765"

    # Daily: a Pipecat runner's `/start` endpoint gives every call a fresh room and bot; a fixed
    # room URL joins a bot that is already waiting there. The start URL wins when both are set.
    daily_start_url: str | None = None
    daily_room_url: str | None = Field(
        default=None, validation_alias=AliasChoices("CALLER_DAILY_ROOM_URL", "DAILY_ROOM_URL")
    )
    daily_token: SecretStr | None = None
    daily_agent_name: str | None = None
    daily_agent_timeout_s: float = Field(default=20.0, gt=0, le=300)

    report_path: str | None = None

    # Where tool calls come from: "hook" (the agent reports them on `caller.tool_calls`) or
    # "otel" (its `execute_tool` spans, exported over OTLP/HTTP to the caller's receiver).
    tool_calls: ToolCallsFrom = "hook"
    otlp_receiver: str = "127.0.0.1:4319"
    otlp_grace_ms: float = Field(default=2000.0, ge=0, le=60_000)

    # Telemetry: off by default. "auto" sends only when the OTLP endpoint answers, which is
    # what `docker compose --profile obs up` provides.
    otel: Literal["off", "on", "auto"] = "off"
    otel_endpoint: str = Field(
        default="http://localhost:4318",
        validation_alias=AliasChoices("OTEL_EXPORTER_OTLP_ENDPOINT", "CALLER_OTEL_ENDPOINT"),
    )
    otel_capture_content: bool = False
    commit: str = Field(default="", validation_alias=AliasChoices("CALLER_COMMIT", "GITHUB_SHA"))
