# Backlog

Ranked. One item per session, top first, delivered with tests and docs, then ticked. New ideas
go at the bottom.

- [ ] **OpenTelemetry evaluation events and a Grafana dashboard.** Why: STANDARDS 4.7 asks for
  `gen_ai.evaluation.result` events with the commit so quality shows beside latency over time;
  Caller emits none yet. Check: with `docker compose --profile obs up`, a `caller run` sends one
  event per assertion (score, pass, scenario, turn, commit) to `grafana/otel-lgtm`, a
  provisioned dashboard in `ops/grafana/` shows pass rate and p95 reply latency per scenario,
  the semconv pin (v0.1.0) is recorded in an ADR, and telemetry is off without the profile.
- [ ] **Read tool calls from OpenTelemetry spans.** Why: agents should not need the
  `caller.tool_calls` hook when they already export `execute_tool {tool}` spans. Check: a
  `--tool-calls=otel` mode receives OTLP from the LiveKit sample agent, maps
  `execute_tool` spans to tool calls by trace, and the LiveKit scenario passes with the text
  stream hook removed.
- [ ] **Silence and no-input turns.** Why: "the agent re-prompts after 8 s of silence" is a
  common voice regression and cannot be written today. Check: a turn `silence_ms: 8000` with
  `said:` expectations works on loopback (fake agent gains a re-prompt script) and is covered
  by passing and failing tests.
- [ ] **Assert on interruptions the agent should ignore.** Why: backchannels ("mm-hm") should
  not stop the agent; today barge-in can only require stopping. Check: `barge_in:
  { after_ms, keeps_talking: true }` passes when the agent continues and fails when it stops,
  with tests both ways.
- [ ] **Run scenarios concurrently.** Why: real-transport suites are bound by call length (20 s
  per scenario). Check: `caller run -j 4` runs four calls at once on LiveKit and Pipecat with
  identical results to sequential runs on loopback, and the benchmark reports suite wall time
  for both.
- [ ] **Word error rate per turn for real STT.** Why: with a real agent the transcript is fuzzy;
  `said` text checks are brittle. Check: `said: { text: ..., max_wer: 0.2 }` uses a WER
  implementation with unit tests (English and Arabic), and the report shows WER per turn.
- [ ] **Record fixtures from a real call.** Why: writing scenarios by hand is slow; recording a
  real caller once is the point. Check: `caller record --transport livekit` joins a room,
  saves each caller utterance as a WAV and writes a draft `.call.yaml` with transcripts.
- [ ] **Report diff against a baseline.** Why: reviewers want "turn 2 got 300 ms slower", not
  two reports. Check: `caller run --baseline previous.json` marks latency changes beyond a
  threshold and changed transcripts in both reports, with tests.
- [ ] **Report audio as separate files for large suites.** Why: the single-file report grows by
  about 1 MB per 20 s of call. Check: `--report-dir` writes `index.html` plus one Opus or WAV
  file per scenario, and a 50-scenario report stays under 2 MB of HTML.
- [ ] **Daily transport for Pipecat bots.** Why: many Pipecat bots run on Daily rooms, not
  websockets. Check: a `daily` transport joins a room with the Daily Python SDK, with an
  integration test that skips without `DAILY_API_KEY` and a fake-backed unit test.
