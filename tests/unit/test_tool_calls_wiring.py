"""`--tool-calls otel` wraps the transport; loopback cannot name its calls, so it is refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from voice_agent_evals.application.span_tool_calls import SpanToolCalls
from voice_agent_evals.cli import main
from voice_agent_evals.config import Settings
from voice_agent_evals.wiring import ConfigError, build_runner


def test_hook_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CALLER_TOOL_CALLS", raising=False)
    assert Settings().tool_calls == "hook"
    runner = build_runner(Settings(), "loopback")
    assert not isinstance(getattr(runner, "_transport"), SpanToolCalls)  # noqa: B009


def test_otel_wraps_the_transport() -> None:
    runner = build_runner(Settings(), "loopback", "otel")
    assert isinstance(getattr(runner, "_transport"), SpanToolCalls)  # noqa: B009


def test_a_bad_receiver_address_is_a_config_error() -> None:
    settings = Settings.model_validate({"otlp_receiver": "nope"})
    with pytest.raises(ConfigError, match="CALLER_OTLP_RECEIVER"):
        build_runner(settings, "loopback", "otel")


def test_cli_refuses_spans_on_a_transport_without_call_ids(
    scenarios_dir: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLER_OTLP_RECEIVER", "127.0.0.1:0")
    path = scenarios_dir / "order_status.call.yaml"
    assert main(["run", str(path), "--transport", "loopback", "--tool-calls", "otel"]) == 2
    assert "cannot match spans" in capsys.readouterr().err
