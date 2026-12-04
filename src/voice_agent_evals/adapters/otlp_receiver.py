"""A small OTLP/HTTP trace receiver: agents export spans to it, the caller reads tool calls.

Accepts `POST /v1/traces` with OTLP protobuf or JSON, gzip or not, as the OpenTelemetry
exporters send it. It keeps spans in memory only, never forwards them, and binds to localhost
by default. Needs the `otel` extra.
"""

from __future__ import annotations

import base64
import json
from collections import deque
from collections.abc import Sequence
from typing import Any, cast

from aiohttp import web
from aiohttp.web_protocol import RequestPayloadError
from google.protobuf.json_format import ParseDict, ParseError
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.trace.v1 import trace_service_pb2
from opentelemetry.proto.common.v1 import common_pb2
from opentelemetry.proto.trace.v1 import trace_pb2

from voice_agent_evals.application.ports import SpanSource
from voice_agent_evals.domain.spans import Span

MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_SPANS = 50_000

# The generated protobuf classes ship without usable stubs, so they are Any here.
_ExportRequest: Any = getattr(trace_service_pb2, "ExportTraceServiceRequest")  # noqa: B009
_ExportResponse: Any = getattr(trace_service_pb2, "ExportTraceServiceResponse")  # noqa: B009
_STATUS_ERROR: int = getattr(trace_pb2, "Status").STATUS_CODE_ERROR  # noqa: B009
_AnyValue: Any = getattr(common_pb2, "AnyValue")  # noqa: B009


class OtlpDecodeError(ValueError):
    pass


def _value(value: Any) -> Any:
    kind: str | None = value.WhichOneof("value")
    match kind:
        case "array_value":
            return [_value(v) for v in value.array_value.values]
        case "kvlist_value":
            return {kv.key: _value(kv.value) for kv in value.kvlist_value.values}
        case "bytes_value":
            return bytes(value.bytes_value).hex()
        case None:
            return None
        case _:
            return getattr(value, kind)


def _attributes(pairs: Any) -> dict[str, Any]:
    return {kv.key: _value(kv.value) for kv in pairs}


def _hex_ids_to_base64(document: Any) -> dict[str, Any]:
    """OTLP/JSON writes trace and span ids as hex; protobuf's JSON parser expects base64."""
    if not isinstance(document, dict):
        raise OtlpDecodeError("an OTLP JSON export is an object")
    root = cast(dict[str, Any], document)
    resource_spans: list[Any] = root.get("resourceSpans") or []
    for resource in resource_spans:
        scope_spans: list[Any] = resource.get("scopeSpans") or []
        for scope in scope_spans:
            spans: list[dict[str, Any]] = scope.get("spans") or []
            for span in spans:
                for key in ("traceId", "spanId", "parentSpanId"):
                    if span.get(key):
                        span[key] = base64.b64encode(bytes.fromhex(str(span[key]))).decode()
    return root


def decode_traces(body: bytes, content_type: str) -> list[Span]:
    """Spans from one OTLP/HTTP export request body (already decompressed)."""
    request = _ExportRequest()
    try:
        if content_type.startswith("application/x-protobuf"):
            request.ParseFromString(body)
        elif content_type.startswith("application/json"):
            document = _hex_ids_to_base64(json.loads(body))
            ParseDict(document, request, ignore_unknown_fields=True)
        else:
            raise OtlpDecodeError(f"unsupported content type {content_type!r}")
    except (DecodeError, ParseError, ValueError, AttributeError, TypeError) as error:
        if isinstance(error, OtlpDecodeError):
            raise
        raise OtlpDecodeError(f"not an OTLP trace export: {error}") from error
    spans: list[Span] = []
    for resource_spans in request.resource_spans:
        resource = _attributes(resource_spans.resource.attributes)
        for scope_spans in resource_spans.scope_spans:
            for span in scope_spans.spans:
                spans.append(
                    Span(
                        trace_id=bytes(span.trace_id).hex(),
                        span_id=bytes(span.span_id).hex(),
                        name=str(span.name),
                        start_unix_ns=int(span.start_time_unix_nano),
                        attributes={**resource, **_attributes(span.attributes)},
                        failed=int(span.status.code) == _STATUS_ERROR,
                    )
                )
    return spans


def _host_port(address: str) -> tuple[str, int]:
    host, _, port = address.rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"expected host:port, got {address!r}")
    return host.strip("[]"), int(port)


class OtlpReceiver(SpanSource):
    """Listens on `host:port` (port 0 picks a free one) while started."""

    def __init__(self, address: str = "127.0.0.1:4319", max_spans: int = MAX_SPANS) -> None:
        self._host, self._port = _host_port(address)
        self._spans: deque[Span] = deque(maxlen=max_spans)
        self._runner: web.AppRunner | None = None

    @property
    def port(self) -> int:
        return self._port

    def spans(self) -> Sequence[Span]:
        return tuple(self._spans)

    async def _export(self, request: web.Request) -> web.Response:
        try:
            # aiohttp undoes gzip and deflate itself, within the body size limit.
            spans = decode_traces(await request.read(), request.content_type)
        except RequestPayloadError as error:
            return web.Response(status=400, text=f"unreadable body: {error}")
        except OtlpDecodeError as error:
            return web.Response(status=400, text=str(error))
        self._spans.extend(spans)
        return web.Response(
            body=_ExportResponse().SerializeToString(), content_type="application/x-protobuf"
        )

    async def start(self) -> None:
        if self._runner is not None:
            return
        app = web.Application(client_max_size=MAX_BODY_BYTES)
        app.router.add_post("/v1/traces", self._export)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, self._host, self._port)
        try:
            await site.start()
        except OSError as error:
            await runner.cleanup()
            raise OSError(
                f"cannot listen for OTLP on {self._host}:{self._port}: {error}"
            ) from error
        self._runner = runner
        self._port = int(runner.addresses[0][1])  # the bound port, when 0 was asked for

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
