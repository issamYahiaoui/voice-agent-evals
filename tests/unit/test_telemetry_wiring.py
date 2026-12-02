"""Telemetry is off unless asked for, and `auto` follows whether a collector answers."""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest

from voice_agent_evals.adapters.otel_telemetry import OtelTelemetry
from voice_agent_evals.application.telemetry import NoTelemetry
from voice_agent_evals.config import Settings
from voice_agent_evals.wiring import build_telemetry, collector_reachable


@pytest.fixture
def listening_port() -> Iterator[int]:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        yield server.getsockname()[1]


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _settings(**values: object) -> Settings:
    return Settings.model_validate(values)


def test_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CALLER_OTEL", raising=False)
    settings = Settings()
    assert settings.otel == "off"
    assert isinstance(build_telemetry(settings, commit="c", agent="a"), NoTelemetry)


def test_auto_stays_off_without_a_collector() -> None:
    endpoint = f"http://127.0.0.1:{_closed_port()}"
    assert not collector_reachable(endpoint)
    settings = _settings(otel="auto", CALLER_OTEL_ENDPOINT=endpoint)
    assert isinstance(build_telemetry(settings, commit="c", agent="a"), NoTelemetry)


def test_auto_turns_on_when_the_collector_answers(listening_port: int) -> None:
    endpoint = f"http://127.0.0.1:{listening_port}"
    assert collector_reachable(endpoint)
    telemetry = build_telemetry(
        _settings(otel="auto", CALLER_OTEL_ENDPOINT=endpoint), commit="c", agent="a"
    )
    assert isinstance(telemetry, OtelTelemetry)
    telemetry.shutdown()


def test_on_exports_even_before_the_collector_is_up() -> None:
    settings = _settings(otel="on", CALLER_OTEL_ENDPOINT=f"http://127.0.0.1:{_closed_port()}")
    telemetry = build_telemetry(settings, commit="c", agent="a")
    assert isinstance(telemetry, OtelTelemetry)
    telemetry.shutdown()


def test_settings_reject_an_unknown_mode() -> None:
    with pytest.raises(ValueError, match="otel"):
        _settings(otel="sometimes")
