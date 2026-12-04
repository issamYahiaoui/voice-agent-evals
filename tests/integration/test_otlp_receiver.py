"""The OTLP/HTTP receiver, fed by the real OpenTelemetry SDK exporter and by raw requests."""

from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import AsyncIterator

import httpx
import pytest
from opentelemetry.exporter.otlp.proto.http import Compression
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.trace import StatusCode

from voice_agent_evals.adapters.otlp_receiver import MAX_BODY_BYTES, OtlpReceiver
from voice_agent_evals.domain.spans import tool_spans_for_call


@pytest.fixture
async def receiver() -> AsyncIterator[OtlpReceiver]:
    r = OtlpReceiver("127.0.0.1:0")
    await r.start()
    yield r
    await r.stop()


def _url(receiver: OtlpReceiver) -> str:
    return f"http://127.0.0.1:{receiver.port}/v1/traces"


def _export_with_sdk(url: str, compression: Compression) -> None:
    provider = TracerProvider(resource=Resource.create({"service.name": "order-agent"}))
    provider.add_span_processor(
        SimpleSpanProcessor(OTLPSpanExporter(endpoint=url, compression=compression))
    )
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("agent_session") as root:
        root.set_attribute("gen_ai.conversation.id", "room-1")
        with tracer.start_as_current_span("execute_tool lookup_order") as span:
            span.set_attribute("gen_ai.operation.name", "execute_tool")
            span.set_attribute("gen_ai.tool.name", "lookup_order")
            span.set_attribute("gen_ai.tool.call.arguments", '{"order_id": "42"}')
            span.set_attribute("lk.tool_flags", ["a", "b"])
            span.set_status(StatusCode.ERROR)
    provider.shutdown()


@pytest.mark.parametrize("compression", [Compression.NoCompression, Compression.Gzip])
async def test_spans_from_the_sdk_exporter_arrive_with_attributes(
    receiver: OtlpReceiver, compression: Compression
) -> None:
    await asyncio.to_thread(_export_with_sdk, _url(receiver), compression)
    spans = receiver.spans()
    assert {s.name for s in spans} == {"agent_session", "execute_tool lookup_order"}
    assert len({s.trace_id for s in spans}) == 1
    (tool,) = tool_spans_for_call(spans, frozenset({"room-1"}))
    assert tool.attributes["gen_ai.tool.call.arguments"] == '{"order_id": "42"}'
    assert tool.attributes["service.name"] == "order-agent"
    assert tool.attributes["lk.tool_flags"] == ["a", "b"]
    assert tool.failed
    assert tool.start_unix_ns > 0


def _json_body() -> dict[str, object]:
    return {
        "resourceSpans": [
            {
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "5b8efff798038103d269b633813fc60c",
                                "spanId": "eee19b7ec3c1b174",
                                "name": "execute_tool lookup_order",
                                "startTimeUnixNano": "1700000000000000000",
                                "attributes": [
                                    {"key": "room_id", "value": {"stringValue": "RM_1"}},
                                    {"key": "retries", "value": {"intValue": "2"}},
                                ],
                            }
                        ]
                    }
                ]
            }
        ]
    }


async def test_otlp_json_is_accepted(receiver: OtlpReceiver) -> None:
    async with httpx.AsyncClient(trust_env=False) as client:
        response = await client.post(_url(receiver), json=_json_body())
    assert response.status_code == 200
    (span,) = receiver.spans()
    assert span.trace_id == "5b8efff798038103d269b633813fc60c"
    assert span.start_unix_ns == 1_700_000_000_000_000_000
    assert span.attributes == {"room_id": "RM_1", "retries": 2}


async def test_gzip_json_is_accepted(receiver: OtlpReceiver) -> None:
    body = gzip.compress(json.dumps(_json_body()).encode())
    headers = {"Content-Type": "application/json", "Content-Encoding": "gzip"}
    async with httpx.AsyncClient(trust_env=False) as client:
        response = await client.post(_url(receiver), content=body, headers=headers)
    assert response.status_code == 200
    assert len(receiver.spans()) == 1


@pytest.mark.parametrize(
    ("content", "headers", "status"),
    [
        (b"hello", {"Content-Type": "text/plain"}, 400),
        (b"{not json", {"Content-Type": "application/json"}, 400),
        (b"\xff\x00\x13", {"Content-Type": "application/x-protobuf"}, 400),
        (b"plain", {"Content-Type": "application/json", "Content-Encoding": "gzip"}, 400),
        (b"x" * (MAX_BODY_BYTES + 1), {"Content-Type": "application/x-protobuf"}, 413),
    ],
)
async def test_bad_requests_are_refused_and_nothing_is_kept(
    receiver: OtlpReceiver, content: bytes, headers: dict[str, str], status: int
) -> None:
    async with httpx.AsyncClient(trust_env=False) as client:
        response = await client.post(_url(receiver), content=content, headers=headers)
    assert response.status_code == status
    assert receiver.spans() == ()


async def test_only_the_latest_spans_are_kept() -> None:
    receiver = OtlpReceiver("127.0.0.1:0", max_spans=1)
    await receiver.start()
    try:
        async with httpx.AsyncClient(trust_env=False) as client:
            for _ in range(2):
                await client.post(_url(receiver), json=_json_body())
        assert len(receiver.spans()) == 1
    finally:
        await receiver.stop()


async def test_a_busy_port_is_reported() -> None:
    first = OtlpReceiver("127.0.0.1:0")
    await first.start()
    try:
        with pytest.raises(OSError, match="cannot listen for OTLP"):
            await OtlpReceiver(f"127.0.0.1:{first.port}").start()
    finally:
        await first.stop()


def test_the_address_must_be_host_and_port() -> None:
    with pytest.raises(ValueError, match="host:port"):
        OtlpReceiver("4319")
