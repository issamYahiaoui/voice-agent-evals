# 10. Tool calls read from OpenTelemetry spans

Date: 2026-12-04 · Status: accepted

## Context

ADR 4 has agents report each tool call to the caller with a small JSON message. That is a
Caller-specific hook in the agent's code. Agents built on LiveKit Agents (and others following
the OpenTelemetry GenAI conventions) already record each tool run as a span with
`gen_ai.operation.name = execute_tool`, `gen_ai.tool.name` and the call's arguments.

## Decision

- `--tool-calls otel` wraps the transport in `SpanToolCalls`. Audio still goes through the
  transport; tool calls come from a `SpanSource` port. The adapter is a small OTLP/HTTP receiver
  (`POST /v1/traces`, protobuf or JSON, gzip) on `127.0.0.1:4319` by default, built on aiohttp
  and the `opentelemetry-proto` messages. It keeps spans in memory, never forwards them, caps a
  request at 8 MiB and the buffer at 50,000 spans.
- A span is a tool call when `gen_ai.operation.name` is `execute_tool` or its name starts with
  `execute_tool `. LiveKit names the span `function_tool` but sets the operation, so both rules
  are needed.
- Spans are matched to a call by trace: a transport session exposes the ids the agent's
  telemetry can name the call by (for LiveKit, the room name and room id), and every trace in
  which some span carries one of them as an attribute value belongs to the call. LiveKit Agents
  stamps the room id on every span of a job; the sample agent also sets
  `gen_ai.conversation.id` to the room name, as the LiveKit tracing docs suggest.
- A tool call is stamped with its span's start time on the call clock, not with its arrival.
  Exporters batch, so arrival can be seconds late; start time puts the call in the turn where
  it happened. After the last turn the caller waits a grace period (2 s) for late spans.
- In this mode reports from the hook are ignored, so a call is never counted twice.
- The scripted sample agent has no LLM, so LiveKit never runs its tools. It opens the same
  `function_tool` span with LiveKit's own tracer and attribute helper, which keeps the scripted
  path in CI on the attributes a real tool run produces.

## Consequences

- No Caller code in the agent: an OTLP exporter pointed at the caller is enough.
- The agent and the caller must share a wall clock (same host, or NTP-synced); skew moves tool
  calls between turns.
- Arguments are content. If the agent does not record content, `tool_called` can only check the
  tool name.
- Transports without call ids (loopback, Pipecat today) refuse this mode with a clear error. A
  Pipecat bot could be matched by a conversation id later.
- CI runs the LiveKit scenario twice: once with the hook, once with the hook off and tool calls
  read from spans.
