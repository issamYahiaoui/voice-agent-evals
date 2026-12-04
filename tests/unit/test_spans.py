"""Mapping OpenTelemetry tool spans to the tool calls of one call."""

from __future__ import annotations

from typing import Any

from voice_agent_evals.domain.spans import Span, to_tool_call, tool_spans_for_call

ROOM = "caller-order-1a2b3c4d"
MS = 1_000_000


def span(trace: str, name: str, start_ms: int = 0, attrs: dict[str, Any] | None = None) -> Span:
    return Span(trace, f"{trace}-{name}-{start_ms}", name, start_ms * MS, attrs or {})


def tool(
    trace: str, tool_name: str, start_ms: int = 0, attrs: dict[str, Any] | None = None
) -> Span:
    base = {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": tool_name}
    return span(trace, "function_tool", start_ms, {**base, **(attrs or {})})


def test_tool_spans_are_found_by_operation_name_or_span_name() -> None:
    by_operation = tool("t1", "lookup_order", attrs={"room_id": ROOM})
    by_name = span("t1", "execute_tool cancel_order", 5, {"room_id": ROOM})
    other = span("t1", "llm_node", 1, {"room_id": ROOM})
    found = tool_spans_for_call([other, by_name, by_operation], frozenset({ROOM}))
    assert [s.tool_name() for s in found] == ["lookup_order", "cancel_order"]


def test_a_trace_belongs_to_the_call_when_any_of_its_spans_names_it() -> None:
    root = span("t1", "agent_session", attrs={"lk.pii.room_name": ROOM})
    ours = tool("t1", "lookup_order", 10)
    theirs = tool("t2", "lookup_order", 10, {"room_id": "caller-other-9f9f9f9f"})
    unnamed = tool("t3", "lookup_order", 10)
    found = tool_spans_for_call([root, ours, theirs, unnamed], frozenset({ROOM}))
    assert found == [ours]


def test_no_ids_or_empty_attributes_match_nothing() -> None:
    spans = [
        tool("t1", "lookup_order", attrs={"room_id": ""}),
        tool("t2", "x", attrs={"room_id": ROOM}),
    ]
    assert tool_spans_for_call(spans, frozenset()) == []
    assert tool_spans_for_call(spans[:1], frozenset({""})) == []


def test_arguments_and_result_are_decoded_from_json() -> None:
    s = tool(
        "t1",
        "lookup_order",
        1250,
        {
            "gen_ai.tool.call.arguments": '{"order_id": "42"}',
            "gen_ai.tool.call.result": '"ships today"',
        },
    )
    call = to_tool_call(s, origin_unix_ns=1000 * MS)
    assert call.name == "lookup_order"
    assert call.arguments == {"order_id": "42"}
    assert call.result == "ships today"
    assert call.t_ms == 250.0
    assert call.error is None


def test_livekit_arguments_are_used_when_genai_content_is_off() -> None:
    s = tool("t1", "lookup_order", attrs={"lk.pii.function_tool.arguments": '{"order_id": "7"}'})
    assert to_tool_call(s, 0).arguments == {"order_id": "7"}


def test_arguments_that_are_not_an_object_become_empty() -> None:
    s = tool("t1", "lookup_order", attrs={"gen_ai.tool.call.arguments": "not json"})
    assert to_tool_call(s, 0).arguments == {}


def test_errors_come_from_error_type_or_span_status() -> None:
    typed = tool("t1", "lookup_order", attrs={"error.type": "tool_error"})
    assert to_tool_call(typed, 0).error == "tool_error"
    status = Span("t1", "s", "execute_tool lookup_order", 0, {}, failed=True)
    assert to_tool_call(status, 0).error == "span status error"


def test_a_span_that_started_before_the_call_is_stamped_at_zero() -> None:
    assert to_tool_call(tool("t1", "lookup_order", 10), origin_unix_ns=50 * MS).t_ms == 0.0
