# 4. Tool calls reported by the agent, exported as C1 trajectories

Date: 2026-12-01 · Status: accepted

## Context

"Tool called" cannot be heard. The agent under test has to report it, and the series contract
C1 (owned by `agent-trajectory-evals`) is the shared format for what an agent did.

## Decision

- The agent sends a small JSON message per tool call, `{"type": "caller.tool_call", "name",
  "arguments", "result", "error"}`: a LiveKit text stream on topic `caller.tool_calls`, or a
  Pipecat transport message. The caller validates it with Pydantic and stamps it on arrival.
  The sample agents show the few lines needed (`function_tools_executed` in LiveKit Agents).
- Tool assertions live in Caller (`tool_called`, `tool_not_called`, argument subset).
- `caller run --trajectories DIR` and `--caller-trajectories` write one C1 trajectory per
  scenario, so `agent-trajectory-evals` can assert on the same calls. Nothing imports it.

## Consequences

Agents need an opt-in hook to be tested on tools; audio-only assertions work without it. A
later adapter could read tool calls from OpenTelemetry spans instead (see `BACKLOG.md`).
