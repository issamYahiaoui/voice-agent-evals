"""OpenTelemetry adapter: spans and events through in-memory exporters, and OTLP/HTTP to a
local stand-in collector."""

from __future__ import annotations

from dataclasses import replace

import pytest
from opentelemetry.sdk._logs import ReadableLogRecord
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode

from tests.helpers import run_loopback, scenario
from voice_agent_evals.adapters.otel_telemetry import (
    EVALUATION_EVENT,
    TURN_EVENT,
    OtelTelemetry,
)
from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.domain.scenario import RespondWithin, Scenario


def _export(
    result: ScenarioResult, capture_content: bool = False
) -> tuple[InMemorySpanExporter, list[ReadableLogRecord]]:
    spans, logs = InMemorySpanExporter(), InMemoryLogRecordExporter()
    telemetry = OtelTelemetry(
        spans, logs, commit="abc1234", agent="order-bot", capture_content=capture_content
    )
    telemetry.record(result)
    telemetry.shutdown()
    return spans, list(logs.get_finished_logs())


def _named(records: list[ReadableLogRecord], name: str) -> list[ReadableLogRecord]:
    return [r for r in records if r.log_record.event_name == name]


def _strict(base: Scenario) -> Scenario:
    """The same call with a reply limit no agent can meet."""
    turn = base.turns[0]
    strict = replace(turn, expectations=(*turn.expectations, RespondWithin(ms=1)))
    return replace(base, turns=(strict, *base.turns[1:]))


async def test_one_span_one_event_per_assertion_and_per_turn() -> None:
    result = await run_loopback(scenario("order_status"))
    spans, records = _export(result)

    (span,) = spans.get_finished_spans()
    assert span.name == "invoke_agent order-bot"
    assert span.kind == SpanKind.CLIENT
    attributes = dict(span.attributes or {})
    assert attributes["gen_ai.operation.name"] == "invoke_agent"
    assert attributes["gen_ai.provider.name"] == "loopback"
    assert attributes["caller.scenario.name"] == "order-status"
    assert attributes["caller.scenario.passed"] is True
    assert span.resource.attributes["vcs.ref.head.revision"] == "abc1234"
    assert span.resource.attributes["service.name"] == "caller"

    assert span.context is not None
    evaluations = _named(records, EVALUATION_EVENT)
    assert len(evaluations) == len(result.assertions)
    for record, assertion in zip(evaluations, result.assertions, strict=True):
        log = record.log_record
        assert log.trace_id == span.context.trace_id
        assert log.span_id == span.context.span_id
        event = dict(log.attributes or {})
        assert event["gen_ai.evaluation.name"] == f"caller.{assertion.kind}"
        assert event["gen_ai.evaluation.score.value"] == 1.0
        assert event["gen_ai.evaluation.score.label"] == "pass"
        assert event["caller.turn.index"] == assertion.turn
        assert event["caller.scenario.name"] == "order-status"
        assert event["vcs.ref.head.revision"] == "abc1234"
        assert "gen_ai.evaluation.explanation" not in event

    turns = _named(records, TURN_EVENT)
    assert len(turns) == len(result.scenario.turns)
    for record, outcome in zip(turns, [o for o in result.outcomes if o.caller], strict=True):
        event = dict(record.log_record.attributes or {})
        assert event["caller.turn.index"] == outcome.index
        assert event["caller.turn.reply_latency_ms"] == outcome.latency_ms
        assert "caller.turn.transcript" not in event
    first, second = (dict(r.log_record.attributes or {}) for r in turns)
    assert first["caller.turn.word_error_rate"] == pytest.approx(0.4)
    assert "caller.turn.word_error_rate" not in second


async def test_failed_assertion_is_labelled_fail_and_marks_the_span() -> None:
    result = await run_loopback(_strict(scenario("order_status")))
    assert not result.passed
    spans, records = _export(result)

    (span,) = spans.get_finished_spans()
    assert span.status.status_code == StatusCode.ERROR
    failed = [
        dict(r.log_record.attributes or {})
        for r in _named(records, EVALUATION_EVENT)
        if (r.log_record.attributes or {})["gen_ai.evaluation.score.label"] == "fail"
    ]
    assert len(failed) == 1
    assert failed[0]["gen_ai.evaluation.name"] == "caller.respond_within_ms"
    assert failed[0]["gen_ai.evaluation.score.value"] == 0.0


async def test_content_is_recorded_only_when_asked() -> None:
    result = await run_loopback(scenario("order_status"))
    _, records = _export(result, capture_content=True)
    evaluation = dict(_named(records, EVALUATION_EVENT)[0].log_record.attributes or {})
    assert evaluation["gen_ai.evaluation.explanation"] == result.assertions[0].message
    turn = dict(_named(records, TURN_EVENT)[0].log_record.attributes or {})
    assert turn["caller.turn.transcript"]
