"""OpenTelemetry adapter for the telemetry port (needs the `otel` extra).

Per scenario it exports one `invoke_agent {agent}` client span, one `caller.turn` event per
caller turn (reply latency, barge-in reaction) and one `gen_ai.evaluation.result` event per
assertion, all parented to that span. Attribute names follow the GenAI semantic conventions
pinned to `open-telemetry/semantic-conventions-genai` v0.1.0 (ADR 0006). Transcripts and
assertion messages are agent output, so they are only recorded with `capture_content`.
"""

from __future__ import annotations

import time
from importlib.metadata import version

from opentelemetry import trace
from opentelemetry._logs import SeverityNumber
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor, LogRecordExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.util.types import AttributeValue

from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.application.telemetry import Telemetry
from voice_agent_evals.domain.assertions import AssertionResult
from voice_agent_evals.domain.call import TurnOutcome

SEMCONV_GENAI_VERSION = "0.1.0"
SCHEMA_URL = (
    f"https://github.com/open-telemetry/semantic-conventions-genai/tree/v{SEMCONV_GENAI_VERSION}"
)
EVALUATION_EVENT = "gen_ai.evaluation.result"
TURN_EVENT = "caller.turn"
SERVICE_NAME = "caller"


def _package_version() -> str:
    return version("voice-agent-evals")


class OtelTelemetry(Telemetry):
    """Exports through its own providers; never touches the global OpenTelemetry state."""

    def __init__(
        self,
        span_exporter: SpanExporter,
        log_exporter: LogRecordExporter,
        *,
        commit: str,
        agent: str,
        capture_content: bool = False,
    ) -> None:
        resource = Resource.create(
            {
                "service.name": SERVICE_NAME,
                "service.version": _package_version(),
                "vcs.ref.head.revision": commit,
            }
        )
        self._tracer_provider = TracerProvider(resource=resource)
        self._tracer_provider.add_span_processor(BatchSpanProcessor(span_exporter))
        self._logger_provider = LoggerProvider(resource=resource)
        self._logger_provider.add_log_record_processor(BatchLogRecordProcessor(log_exporter))
        self._tracer = self._tracer_provider.get_tracer(
            "voice_agent_evals", _package_version(), schema_url=SCHEMA_URL
        )
        self._logger = self._logger_provider.get_logger(
            "voice_agent_evals", _package_version(), schema_url=SCHEMA_URL
        )
        self._commit = commit
        self._agent = agent
        self._capture_content = capture_content

    @classmethod
    def otlp_http(
        cls, endpoint: str, *, commit: str, agent: str, capture_content: bool = False
    ) -> OtelTelemetry:
        base = endpoint.rstrip("/")
        return cls(
            OTLPSpanExporter(endpoint=f"{base}/v1/traces"),
            OTLPLogExporter(endpoint=f"{base}/v1/logs"),
            commit=commit,
            agent=agent,
            capture_content=capture_content,
        )

    def record(self, result: ScenarioResult) -> None:
        end_ns = time.time_ns()
        start_ns = end_ns - int(result.wall_time_ms * 1_000_000)
        span = self._tracer.start_span(
            f"invoke_agent {self._agent}",
            kind=trace.SpanKind.CLIENT,
            start_time=start_ns,
            attributes={
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.provider.name": result.log.transport,
                "gen_ai.agent.name": self._agent,
                **self._common(result),
                "caller.scenario.passed": result.passed,
            },
        )
        if not result.passed:
            span.set_status(trace.StatusCode.ERROR, f"{len(result.failures)} assertion(s) failed")
        context = trace.set_span_in_context(span)
        for outcome in result.outcomes:
            if outcome.caller is not None:
                self._emit(TURN_EVENT, self._turn(result, outcome), context, end_ns)
        for assertion in result.assertions:
            self._emit(EVALUATION_EVENT, self._evaluation(result, assertion), context, end_ns)
        span.end(end_time=end_ns)

    def shutdown(self) -> None:
        self._tracer_provider.shutdown()
        self._logger_provider.shutdown()

    def _emit(
        self,
        name: str,
        attributes: dict[str, AttributeValue],
        context: Context,
        timestamp: int,
    ) -> None:
        self._logger.emit(
            timestamp=timestamp,
            context=context,
            severity_number=SeverityNumber.INFO,
            event_name=name,
            attributes=attributes,
        )

    def _common(self, result: ScenarioResult) -> dict[str, AttributeValue]:
        return {
            "caller.scenario.name": result.scenario.name,
            "caller.scenario.language": result.scenario.language,
            "caller.transport": result.log.transport,
            "vcs.ref.head.revision": self._commit,
        }

    def _turn(self, result: ScenarioResult, outcome: TurnOutcome) -> dict[str, AttributeValue]:
        attributes = {**self._common(result), "caller.turn.index": outcome.index}
        if outcome.latency_ms is not None:
            attributes["caller.turn.reply_latency_ms"] = outcome.latency_ms
        stopped_in = result.stopped_in_ms(outcome)
        if stopped_in is not None:
            attributes["caller.turn.barge_in_reaction_ms"] = stopped_in
        wer = result.wer(outcome)
        if wer is not None:
            attributes["caller.turn.word_error_rate"] = wer
        if self._capture_content and outcome.transcript:
            attributes["caller.turn.transcript"] = outcome.transcript
        return attributes

    def _evaluation(
        self, result: ScenarioResult, assertion: AssertionResult
    ) -> dict[str, AttributeValue]:
        attributes = {
            **self._common(result),
            "caller.turn.index": assertion.turn,
            "gen_ai.evaluation.name": f"caller.{assertion.kind}",
            "gen_ai.evaluation.score.value": 1.0 if assertion.passed else 0.0,
            "gen_ai.evaluation.score.label": "pass" if assertion.passed else "fail",
        }
        if self._capture_content:
            attributes["gen_ai.evaluation.explanation"] = assertion.message
        return attributes
