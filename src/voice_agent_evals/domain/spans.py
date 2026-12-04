"""Tool calls read from OpenTelemetry spans instead of reported by the agent.

An agent instrumented with the GenAI semantic conventions opens one span per tool call, with
`gen_ai.operation.name = execute_tool` (and usually the name `execute_tool {tool}`). A call is
matched to those spans by trace: every trace in which some span carries one of the call's
ids (a room name, a room id, a conversation id) belongs to that call.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

from voice_agent_evals.domain.call import ToolCall

EXECUTE_TOOL = "execute_tool"

# Where the arguments and result are, in order of preference. The `gen_ai.*` names are the
# convention; the `lk.pii.*` ones are what LiveKit Agents records when GenAI content capture is
# off but PII is allowed.
ARGUMENT_KEYS = ("gen_ai.tool.call.arguments", "lk.pii.function_tool.arguments")
RESULT_KEYS = ("gen_ai.tool.call.result", "lk.pii.function_tool.output")


@dataclass(frozen=True, slots=True)
class Span:
    trace_id: str
    span_id: str
    name: str
    start_unix_ns: int
    attributes: Mapping[str, Any] = field(default_factory=dict[str, Any])
    failed: bool = False

    def tool_name(self) -> str | None:
        """The tool this span executed, or None when it is not a tool span."""
        is_tool = self.attributes.get(
            "gen_ai.operation.name"
        ) == EXECUTE_TOOL or self.name.startswith(f"{EXECUTE_TOOL} ")
        if not is_tool:
            return None
        name = self.attributes.get("gen_ai.tool.name")
        return str(name) if name else _name_suffix(self.name)

    def mentions(self, ids: frozenset[str]) -> bool:
        return any(isinstance(v, str) and v and v in ids for v in self.attributes.values())


def _name_suffix(name: str) -> str | None:
    _, _, tool = name.partition(" ")
    return tool or None


def _decode_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _first(attributes: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for key in keys:
        if key in attributes:
            return attributes[key]
    return None


def tool_spans_for_call(spans: Iterable[Span], ids: frozenset[str]) -> list[Span]:
    """Tool spans in every trace that mentions one of `ids`, oldest first."""
    spans = list(spans)
    traces = {span.trace_id for span in spans if span.mentions(ids)}
    picked = [s for s in spans if s.trace_id in traces and s.tool_name() is not None]
    return sorted(picked, key=lambda s: s.start_unix_ns)


def to_tool_call(span: Span, origin_unix_ns: int) -> ToolCall:
    """The tool call a span records, stamped on the call clock (ms since `origin_unix_ns`)."""
    arguments = _decode_json(_first(span.attributes, ARGUMENT_KEYS))
    error = span.attributes.get("error.type")
    return ToolCall(
        name=span.tool_name() or "",
        arguments=cast(dict[str, Any], arguments) if isinstance(arguments, dict) else {},
        t_ms=max(0.0, (span.start_unix_ns - origin_unix_ns) / 1e6),
        result=_decode_json(_first(span.attributes, RESULT_KEYS)),
        error=str(error) if error else ("span status error" if span.failed else None),
    )
