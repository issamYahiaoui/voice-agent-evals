# 13. Several calls at once

Date: 2026-12-09 · Status: accepted

## Context

A call over a real transport takes as long as the conversation: 4 s for the shortest bundled
scenario, 25 s for the LiveKit one. Suites ran one call after another, so their wall time grew
with the sum of every call. Most of that time the caller only waits for 20 ms ticks.

## Decision

- `caller run -j N` (`--jobs`, default 1) places up to N calls at once in one event loop. The
  `RunSuite` use case holds a semaphore of N slots and returns results in the order the
  scenarios were given, so the terminal report, HTML report and trajectories do not depend on
  which call finished first. Telemetry sees each result as its call ends.
- Calls share nothing that changes during a call. Every call already gets its own session and
  its own clock from the transport; loopback calls on virtual time stay exact. The one shared
  start-up, the OTLP span receiver for `--tool-calls otel`, now starts behind a lock, since
  two calls connecting at the same moment would each try to bind the port.
- If one call fails to connect, the calls in flight are cancelled and that call's error is
  raised, with its own type and message, as before.
- The sample Pipecat bot serves every websocket connection with its own pipeline, through
  Pipecat's FastAPI websocket transport under uvicorn. The single-client server transport
  turns a second connection away while one call is up. The sample LiveKit agent declares
  itself full only at eight calls in progress, instead of LiveKit's default threshold of 0.7.
  Eight, not four: a job from the previous call can still be shutting down when the next
  suite starts, and the worker counts it. With room for exactly four, CI's fourth call was
  never dispatched.
- The benchmark places the same suite of four short calls with `-j 1` and `-j 4`, on loopback
  on the monotonic clock and against the Pipecat bot, and reports the wall time of both.

## Consequences

- Concurrency is bounded by the agent under test, not by Caller. A bot that accepts one
  connection at a time, or a LiveKit worker that is full, makes `-j` calls wait or fail to
  connect; `-j 1` stays the default.
- Calls share one CPU. A heavily loaded host delays the caller's ticks and the agent alike, so
  latency checks with tight limits should stay at `-j 1` on small CI runners. Against the
  sample Pipecat bot on one machine, four calls at once measure reply latency within 100 ms
  of a call alone; an integration test checks that.
- The pytest plugin is unchanged: it places one call per test item, one after another.
