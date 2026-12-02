# 6. Evaluation results as OpenTelemetry events, off by default

Date: 2026-12-02 · Status: accepted

## Context

A report shows one run. Quality over time (did turn 2 get slower after this commit, which
assertion started failing) needs every run's results in one place, beside the latency and cost
the agent itself exports. STANDARDS 4.7 asks for `gen_ai.evaluation.result` events with the
commit attached, a Grafana dashboard as code, and telemetry that stays off unless the `obs`
profile is up.

## Decision

- **Pinned conventions.** Attribute and event names follow
  `open-telemetry/semantic-conventions-genai` **v0.1.0** (tag `d0e74ba`), where the GenAI
  conventions are still in development status. The adapter records the pin in
  `SEMCONV_GENAI_VERSION` and as the instrumentation scope's schema URL. Moving to a newer
  release is a deliberate change to this ADR, the adapter and the dashboard queries.
- **What is emitted.** Per scenario, one `invoke_agent {agent}` client span
  (`gen_ai.operation.name=invoke_agent`, `gen_ai.provider.name` = the transport). Parented to
  it: one `gen_ai.evaluation.result` event per assertion with `gen_ai.evaluation.name`
  (`caller.<kind>`, e.g. `caller.respond_within_ms`), `gen_ai.evaluation.score.value` (1.0 or
  0.0) and `gen_ai.evaluation.score.label` (`pass` or `fail`, the only two labels); and one
  `caller.turn` event per caller turn with `caller.turn.reply_latency_ms` and
  `caller.turn.barge_in_reaction_ms`. Every event carries `caller.scenario.name`,
  `caller.turn.index`, `caller.transport` and `vcs.ref.head.revision` (the commit).
- **Port and adapter.** `application/telemetry.py` defines the `Telemetry` port with a
  `NoTelemetry` default; `adapters/otel_telemetry.py` implements it with the OpenTelemetry SDK
  and OTLP/HTTP behind the optional `otel` extra. The adapter uses its own providers, never the
  global ones, so it cannot interfere with an agent instrumented in the same process.
- **Off unless asked.** `CALLER_OTEL=off` is the default. `auto` (set by the compose file)
  sends only when the OTLP endpoint accepts a TCP connection, so `docker compose up` sends
  nothing and `docker compose --profile obs up` fills the dashboard. Transcripts and assertion
  messages are agent output and are recorded only with `CALLER_OTEL_CAPTURE_CONTENT=true`.
- **Dashboard on Loki, not metrics.** `caller run` is a short process. A Prometheus counter or
  histogram from a process that exports once per run has a single sample per series, so
  `increase()` and `histogram_quantile()` over it read zero. The dashboard
  (`ops/grafana/caller-quality.json`) therefore computes pass rate and p95 reply latency with
  LogQL over the events, which `grafana/otel-lgtm` stores in Loki with attributes as
  structured metadata.

## Consequences

Pass rate, p95 reply latency and failures per scenario and per commit are visible in Grafana
next to whatever the agent exports, and each failed assertion links to its trace. Loki 3 does
not index the OTLP `EventName` field, so the dashboard selects events by their attributes
(`gen_ai_evaluation_name`, `caller_turn_reply_latency_ms`) rather than adding the deprecated
`event.name` attribute. Queries over months of runs are slower on Loki than on metrics; that is
acceptable for a test suite that runs a few times a day.
