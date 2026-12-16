<p align="center">
  <img src="assets/banner-light.svg#gh-light-mode-only" alt="Caller: regression tests for voice agents with pre-recorded callers" width="100%">
  <img src="assets/banner-dark.svg#gh-dark-mode-only" alt="Caller: regression tests for voice agents with pre-recorded callers" width="100%">
</p>

**[▶ Try it in your browser](https://voice-agent-evals.mr-issam-yahiaoui.workers.dev/playground/)**: pick a recorded call, change its assertions and latency limits, and see pass or fail from Caller's own code. No install, no key.

# 📞 Caller

Regression tests for voice agents with pre-recorded callers, so the same call is placed the same way every time.

[![CI](https://github.com/issamYahiaoui/voice-agent-evals/actions/workflows/ci.yml/badge.svg)](https://github.com/issamYahiaoui/voice-agent-evals/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

<p align="center">
  <img src="assets/demo.gif" alt="Terminal: caller run executes four scenarios on the loopback fake agent and prints, per turn, the reply latency, what the agent said and which tools it called; pytest then runs the same scenario files." width="900">
</p>

[Still image](assets/demo-still.png) · [Walkthrough video (1.5 min)](docs/walkthrough.mp4) · Live site: [voice-agent-evals.mr-issam-yahiaoui.workers.dev](https://voice-agent-evals.mr-issam-yahiaoui.workers.dev) (see [Deploy](#deploy))

## Quickstart

```bash
git clone https://github.com/issamYahiaoui/voice-agent-evals && cd voice-agent-evals
uv sync --all-extras
uv run caller run scenarios --report out/report.html
```

That places four calls against the in-process fake agent, prints a terminal report and writes a
self-contained HTML report with the call audio. No keys, no servers. `uv run pytest scenarios`
runs the same files as tests.

## The headline number

<!-- HEADLINE:START -->
**Reply latency is measured to within 1.3 ms (p95)** of a known 1000 ms delay on loopback, and to within 3.3 ms through a real Pipecat websocket bot, where the difference includes the real transport delay.
A 19 s two-turn scenario runs in 150 ms (p50) on loopback, because the fake agent runs on virtual time. Against a Pipecat bot, `caller run -j 4` places 4 calls in 4.1 s instead of 16.2 s.

Reproduce: `make bench` (30 measured runs after 3 warm-up runs; Intel(R) Xeon(R) Processor @ 2.30GHz, commit `9fb50d16eab1`, 2026-12-09).
<!-- HEADLINE:END -->

## By the numbers

<!-- STATS:START -->
| | Number | How it was measured |
|---|---|---|
| Library code | 4,359 lines of Python (+ 144 CSS, 153 JavaScript, 168 Jinja) | `scc src` |
| Test code | 2,538 lines of Python | `scc tests` |
| Tests | 257 (90.3% line coverage, suite runs in 190.4 s) | `coverage run -m pytest`, all extras installed, no keys or servers |
| Runtime dependencies | 5 direct | `[project].dependencies` |
| Scenario run time | p50 149.68 ms, p95 204.6 ms | 19 s two-turn call on loopback, 30 runs; Intel(R) Xeon(R) Processor @ 2.30GHz, 4 CPUs, commit `9fb50d16eab1`, 2026-12-09 |
| Latency measurement error, loopback | p50 0.84 ms, p95 1.32 ms | measured minus a known 1000 ms reply delay, monotonic clock, 30 runs |
| Latency measurement error, Pipecat | p50 2.09 ms, p95 3.28 ms | same, through a Pipecat websocket bot on localhost, 30 runs |
| Suite wall time, loopback, monotonic clock | `-j 1`: p50 16.19 s; `-j 4`: p50 4.06 s, p95 4.08 s | 4 calls of a 4 s scenario, 30 runs each |
| Suite wall time, Pipecat bot | `-j 1`: p50 16.20 s; `-j 4`: p50 4.07 s, p95 4.08 s | 4 calls of a 4 s scenario, 30 runs each |

Regenerate with `make bench stats`; CI fails if this table is out of date. Raw results: [`bench/results.json`](bench/results.json).
<!-- STATS:END -->

## How it works

```mermaid
flowchart LR
  Y["scenario.call.yaml<br/>recorded caller WAVs<br/>expectations per turn"] --> C["synthetic caller<br/>20 ms ticks"]
  C -- "caller audio" --> T{"transport port"}
  T --> L["loopback<br/>scripted fake agent<br/>virtual clock"]
  T --> K["LiveKit room<br/>your LiveKit Agents bot"]
  T --> P["Pipecat websocket<br/>your Pipecat bot"]
  T --> D["Daily room<br/>your Pipecat bot on Daily"]
  L & K & P & D -- "agent audio + tool calls" --> C
  C --> A["timeline analysis<br/>latency, barge-in"]
  A --> S["STT port<br/>tone fake or OpenAI-compatible"]
  S --> J["assertions<br/>judge port for meaning"]
  J --> R["terminal report · HTML report · C1 trajectories"]
```

1. A scenario lists caller turns. Each turn is a WAV recorded once and committed, plus what
   must happen after it. Nothing is synthesised at test time.
2. The synthetic caller joins the call through a transport and plays each turn in 20 ms frames
   at real pace. It waits for the agent to finish, pauses and speaks, or, for a barge-in turn,
   cuts in once the agent has been talking for `after_ms`. A silence turn sends nothing and
   listens for up to `silence_ms`, to check what the agent does when nobody answers.
3. Everything both sides send is stamped on one clock. After the call, the timeline gives each
   turn's reply latency (end of caller speech to first agent audio) and, for barge-in turns,
   how long the agent took to stop, or whether it talked through a backchannel.
4. The agent's audio per turn is transcribed, and every expectation is checked.

A scenario:

```yaml
version: 1
name: order-status
language: en
agent_speaks_first: true
never_say: [as an ai]
turns:
  - audio: ../fixtures/audio/en_order_status.wav   # "Where is my order forty two?"
    expect:
      - tool_called: { name: lookup_order, arguments: { order_id: "42" } }
      - said: ships today                            # or { pattern: ... } or { meaning: ... }
      - respond_within_ms: 1500
  - audio: ../fixtures/audio/en_change_address.wav
    barge_in: { after_ms: 1200, stop_within_ms: 400 }
    expect:
      - said: new address
  - silence_ms: 8000                                 # the caller says nothing
    expect:
      - said: still there
      - respond_within_ms: 7000
```

Assertions: `said` (text, text within a word error rate, regex, or meaning via a judge),
`never_said` (per turn, or `never_say` for the whole call), `tool_called` with an argument
subset, `tool_not_called`, `respond_within_ms`, and `barge_in`.

### Word error rate for real speech-to-text

With a real agent the transcript comes from a speech-to-text model, and "forty two" may come
back as "42". Give `said` a `max_wer` and the text no longer has to appear word for word:

```yaml
    expect:
      - said: { text: order forty two ships today, max_wer: 0.4 }
```

The check finds the stretch of the reply closest to the text and counts the words that differ
(substituted, missing or extra) against the number of words in the text: "order 42 ships
today" is two of five words, a rate of 0.40. Words before and after the stretch do not count,
and case, punctuation, Arabic diacritics and tatweel are ignored as in a plain `said`. The
terminal report prints the rate per turn, and the HTML report and the playground add a WER
column. Use a phrase of five words or more: with two words the only rates are 0, 0.5 and 1.
([ADR 14](docs/adr/0014-word-error-rate.md))

### Backchannels the agent should talk through

A caller who says "mm-hm" or "okay" while the agent explains is not asking it to stop. Mark
that turn with `keeps_talking: true` instead of a stop limit:

```yaml
  - audio: ../fixtures/audio/en_mm_hm.wav
    barge_in: { after_ms: 1200, keeps_talking: true }
```

The caller cuts in `after_ms` into the reply as usual. The check passes when the agent's
utterance is still playing after the caller's backchannel ends, and fails with how fast the
agent stopped if it went quiet first. A turn gives either `stop_within_ms` or
`keeps_talking: true`, never both. Make the backchannel recording longer than your agent's
usual stop reaction, or a late stop looks like talking through. In the scripted fake agent a
reply with `stops_on_barge_in: false` talks through a cut-in and does not answer it, which is
how [`scenarios/backchannel.call.yaml`](scenarios/backchannel.call.yaml) runs in CI.
([ADR 12](docs/adr/0012-backchannel-barge-in.md))

### Silence and no-input turns

A turn with `silence_ms` instead of `audio` is a caller who does not answer. The silence starts
where the agent last stopped talking, the caller listens for up to `silence_ms`, and whatever
the agent says in that time is the turn's reply, checked with the same assertions.
`respond_within_ms` on a silence turn measures how long the agent let the line stay quiet
before speaking. If the agent says nothing within `silence_ms`, the turn has no reply, so `said`
and `respond_within_ms` fail. Set `silence_ms` above your agent's own no-input timeout.
([ADR 11](docs/adr/0011-silence-turns.md))

The scripted fake agent can re-prompt too, which is how
[`scenarios/no_input.call.yaml`](scenarios/no_input.call.yaml) runs in CI:

```yaml
fake_agent:
  no_input: { after_ms: 6000, say: are you still there? }
```

### Pointing it at your agent

| Transport | How the caller connects | What your agent adds |
|---|---|---|
| `loopback` | In-process scripted fake agent (`fake_agent:` in the scenario) | Nothing; this is for CI and for testing Caller itself |
| `livekit` | Joins a fresh room as participant `caller`, publishes the WAV as its microphone, subscribes to the agent | Tool calls as text streams on `caller.tool_calls` (5 lines, see [`examples/livekit_agent`](examples/livekit_agent/agent.py)), or nothing but an OTLP exporter with `--tool-calls otel` |
| `pipecat` | Websocket client to Pipecat's websocket transports (FastAPI or single-client server) with `ProtobufFrameSerializer` | Tool calls as transport messages (see [`examples/pipecat_bot`](examples/pipecat_bot/bot.py)) |
| `daily` | Joins a Daily room with the Daily Python SDK, sends the WAV as its microphone, listens to the bot's microphone | Tool calls as transport messages, which Daily delivers as app messages (see [`examples/pipecat_bot/daily_bot.py`](examples/pipecat_bot/daily_bot.py)) |

```bash
docker compose up        # LiveKit dev server + sample agent + the caller; writes out/report.html
uv run caller run scenarios/order_status.call.yaml --transport pipecat   # against a running bot
```

#### Pipecat bots on Daily

Many Pipecat bots take calls in Daily rooms through `DailyTransport` rather than a websocket.
The `daily` transport (`pip install 'voice-agent-evals[daily]'`) joins the room as a participant
named `Caller`. Each call needs a room with a bot in it, from one of two places:

- `CALLER_DAILY_START_URL`: a Pipecat runner's `/start` endpoint. Every call posts
  `{"transport": "daily", "createDailyRoom": true}` and joins the fresh room and bot it gets
  back, so `-j 4` works. The runner holds the Daily API key; the caller needs none.
- `CALLER_DAILY_ROOM_URL` (or `DAILY_ROOM_URL`), with `CALLER_DAILY_TOKEN` for a private room:
  one room whose bot is already waiting. One call at a time, and only while the bot stays.

The bot is the first other participant in the room, or the one named `CALLER_DAILY_AGENT_NAME`.

```bash
CALLER_DAILY_START_URL=http://localhost:7860/start \
  uv run caller run scenarios/order_status.call.yaml --transport daily
```

The integration test runs the sample bot on Pipecat's `DailyTransport` in a short-lived room it
creates, so it needs `DAILY_API_KEY` and is skipped without it; the unit tests run the transport
against a fake Daily call on virtual time. ([ADR 18](docs/adr/0018-daily-transport.md))

For a real agent, set `CALLER_STT=openai` (any OpenAI-compatible transcription endpoint, with
`CALLER_OPENAI_BASE_URL` and `CALLER_OPENAI_API_KEY`) and `CALLER_JUDGE=openai` for `meaning`
checks. All settings are in [`.env.example`](.env.example).

From Python:

```python
async def test_order_status(caller):  # fixture from the pytest plugin
    result = await caller("scenarios/order_status.call.yaml")
    assert result.passed, result.failures
    assert result.outcomes[1].latency_ms < 1200
```

### Recording a scenario from a real call

Writing scenarios by hand is slow. `caller record` listens in on one real call in a LiveKit room
and writes a draft: one WAV per caller utterance and a `.call.yaml` that plays them back.

```bash
CALLER_STT=openai uv run caller record --room support-call-17 --name refund-request
# ... someone calls the agent in that room; recording ends when the caller hangs up (or Ctrl-C)
uv run caller run scenarios/refund-request.call.yaml --transport livekit
```

The recorder joins as a hidden participant that publishes nothing, so neither the caller nor the
agent sees it. The agent is the participant LiveKit marks as an agent; the caller is
`--caller-identity`, or the first other participant with a microphone. A caller utterance ends
after 700 ms of silence, and each WAV keeps 100 ms of quiet on either side. The draft has, per
turn:

- `transcript`: what the speech-to-text heard the caller say;
- `said: { text: <what the agent answered>, max_wer: 0.3 }`;
- `respond_within_ms`: the measured reply latency plus half again (at least 200 ms more), rounded
  up to 100 ms;
- `barge_in` when the caller cut in, with `stop_within_ms` measured the same way, or
  `keeps_talking: true` when the agent talked through it.

It is a draft: listen to each WAV, fix the transcripts, keep the checks that matter and delete
the rest. Tool calls are not recorded; add `tool_called` checks by hand. The caller's
microphone should cancel echo, or the agent's voice leaks into the caller's fixtures. Transcripts
need a real speech-to-text model (`CALLER_STT=openai`); the tone fake only reads tone speech.

To try it without a server, `--transport loopback --from <scenario>` records the call that
scenario places against its scripted fake agent:

```bash
uv run caller record --transport loopback --from scenarios/order_status.call.yaml \
  --name order-status-recorded --out out/drafts
```

([ADR 15](docs/adr/0015-recording-calls.md))

### Several calls at once

Calls over a real transport take as long as the conversation. `caller run -j 4` (`--jobs`)
places four calls at once; results, reports and trajectories come out in the same order as with
`-j 1`, and on loopback they are identical.

```bash
uv run --extra pipecat --group bot python examples/pipecat_bot/bot.py scenarios/order_status.call.yaml &
s=scenarios/order_status.call.yaml
uv run caller run $s $s $s $s --transport pipecat -j 4   # four calls in about the time of one
```

Your agent has to take that many calls: the sample Pipecat bot gives every connection its own
pipeline, and the sample LiveKit agent accepts up to eight jobs. All calls share the host's CPU, so
keep tight latency limits at `-j 1` on small runners.
([ADR 13](docs/adr/0013-concurrent-calls.md))

### Comparing with an earlier run

`caller run --results out/results.json` writes each turn's reply latency and transcript as a
small JSON file. Give that file to a later run as `--baseline`, and both reports say what
changed: a turn whose latency moved by 100 ms or more (`--latency-threshold MS`), a reply
gained or lost, and a transcript that differs after ignoring case and punctuation, with the
earlier one beside it.

```bash
git stash && uv run caller run scenarios --results out/before.json && git stash pop
uv run caller run scenarios --baseline out/before.json --report out/report.html
#     turn 1      1000 ms  order 42 ships today and arrives friday.  [lookup_order]  WER 0.40
#       ~ latency +300 ms vs baseline (700 ms)
#   ...
#   baseline: changed turns: 1 slower
```

A change is information, not a failure: the exit code still comes from the assertions. Turns
are matched by scenario name and turn number, so renaming a scenario or inserting a turn
shows up as new and not run. In CI, keep the `--results` file of `main` as an artifact and
pass it to pull request runs. ([ADR 16](docs/adr/0016-baseline-comparison.md))

### Reports for large suites

The single-file report carries every call's audio inside it, about 1 MB per 20 s of call. For
a large suite, `--report-dir` writes the same report as a folder instead: `index.html` plus one
8 kHz stereo WAV per scenario in `audio/`, named by position and scenario
(`03-barge-in.wav`). Fifty 19-second calls make 41 MB as one file and 320 KB of HTML as a folder.

```bash
uv run caller run scenarios --report-dir out/report      # opens as out/report/index.html
pytest scenarios --caller-report-dir=out/report          # the same from the pytest plugin
```

Keep the folder together when you upload it as a CI artifact; the page has no other
dependencies. ([ADR 17](docs/adr/0017-report-folders.md))

### Tool calls from OpenTelemetry spans

An agent that already exports OpenTelemetry traces does not need the `caller.tool_calls` hook.
With `--tool-calls otel` (or `CALLER_TOOL_CALLS=otel`, `--caller-tool-calls=otel` in pytest)
the caller listens for OTLP/HTTP on `127.0.0.1:4319` and reads every span with
`gen_ai.operation.name = execute_tool` (or named `execute_tool {tool}`) as a tool call, with
`gen_ai.tool.name`, `gen_ai.tool.call.arguments` and `gen_ai.tool.call.result`. A trace
belongs to a call when one of its spans carries the room name or room id as an attribute;
LiveKit Agents stamps the room id on every span of a job.

```bash
# the agent: no hook, spans to the caller (LiveKit Agents reads the standard variable)
CALLER_AGENT_TOOL_HOOK=off OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4319 \
  uv run --group agent python examples/livekit_agent/agent.py start
uv run caller run scenarios/livekit_order_status.call.yaml --transport livekit --tool-calls otel
```

A tool call is placed in a turn by the time its span started, so a batching exporter that
delivers seconds later is fine; after the last turn the caller waits `CALLER_OTLP_GRACE_MS`
(2 s) for late spans. The agent and the caller must share a clock (same host, or NTP).
Arguments are only in spans when the agent records content: LiveKit Agents does by default
(`OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`); without them, `tool_called` can check
the name only. Pipecat, Daily and loopback calls carry no room id, so this mode needs LiveKit for
now.
([ADR 10](docs/adr/0010-tool-calls-from-spans.md))

`caller run --trajectories DIR` writes each call as a C1 trajectory for
[`agent-trajectory-evals`](https://github.com/issamYahiaoui/agent-trajectory-evals).

### Quality over time in Grafana

```sh
docker compose --profile obs up         # LiveKit scenario + grafana/otel-lgtm on :3000
CALLER_OTEL=on uv run caller run scenarios   # or any run, with a collector on :4318
```

With the `obs` profile up, every `caller run` exports one `invoke_agent` span per scenario,
one `gen_ai.evaluation.result` event per assertion (pass or fail, scenario, turn, commit) and
one `caller.turn` event per caller turn with its reply latency, using the OpenTelemetry GenAI
conventions pinned to v0.1.0. The provisioned dashboard,
[`ops/grafana/caller-quality.json`](ops/grafana/caller-quality.json), shows pass rate and p95
reply latency per scenario and per commit, and lists failed assertions with links to their
traces. Without the profile nothing is sent (`CALLER_OTEL` defaults to `off`), and
transcripts stay out of telemetry unless `CALLER_OTEL_CAPTURE_CONTENT=true`.
([ADR 6](docs/adr/0006-telemetry-evaluation-events.md))

<img src="assets/grafana-dashboard.png" alt="Grafana dashboard: assertion pass rate 98.2%, pass rate and p95 reply latency per scenario, pass rate by commit, and one failed respond_within_ms assertion." width="900">

### Playground

[The playground](https://voice-agent-evals.mr-issam-yahiaoui.workers.dev/playground/) runs
this package in your browser with Pyodide. Pick one of four scenarios (order status, barge-in,
Arabic caller, an agent that talks over the caller), edit the YAML, and it shows each
assertion, per-turn latency and the HTML report with the call audio. The caller audio is the
recorded fixtures; the agent is the scripted loopback fake, not a real voice agent, and
nothing you type leaves the page. `make playground-test` builds the site and drives the page
with Playwright. ([ADR 7](docs/adr/0007-browser-playground.md))

## Design decisions and tradeoffs

- **Recorded callers, not synthesised ones.** The caller audio is the same bytes on every run,
  so a change in the result is a change in the agent. The cost: changing what a caller says
  means recording a new fixture (`caller record`, or [`scripts/make_fixtures.sh`](scripts/make_fixtures.sh)
  for synthetic ones).
- **A fake agent that speaks in tones.** The loopback agent encodes its text as DTMF-like tone
  pairs, which a tone decoder reads back exactly, including through Opus in a LiveKit room.
  CI checks real text without a speech model. Fake speech is slow (80 ms per character).
  ([ADR 2](docs/adr/0002-tone-speech-fakes.md))
- **Virtual time on loopback.** The caller runs in 20 ms ticks on a clock port; loopback uses a
  clock that only moves when the caller sleeps, so a 19 s call takes about 130 ms and is
  identical every run. ([ADR 3](docs/adr/0003-clock-and-timestamps.md))
- **Timestamps were measured, not assumed.** The benchmark against a known reply delay caught
  a 38 ms bias in the first version of the Pipecat path; the fix is in ADR 3.
- **Agents report tool calls, or their spans do.** Tool use cannot be heard, so agents opt in
  with a small JSON message ([ADR 4](docs/adr/0004-tool-calls-and-trajectories.md)), or the
  caller reads the `execute_tool` spans they already export, matched to the call by trace.
  The cost of spans: a shared clock and a local port. ([ADR 10](docs/adr/0010-tool-calls-from-spans.md))
- **Word error rate over a window, not the whole reply.** A `said` text with `max_wer` is
  compared with the closest run of words in the reply, so a long answer is not penalised for
  saying more. Letter variants and digits count as errors; the limit says how many to accept.
  ([ADR 14](docs/adr/0014-word-error-rate.md))
- **Recording listens; it does not join the conversation.** `caller record` is a hidden
  LiveKit participant that only subscribes, so the call it records is the call that would have
  happened anyway. The cost: it needs a LiveKit room, and limits drafted from one call are a
  guess with headroom, not a measurement. ([ADR 15](docs/adr/0015-recording-calls.md))
- **A baseline is a results file, not a report.** `--results` keeps only latency and
  transcript per turn, so a baseline is a few kilobytes and can live in CI artifacts or in
  the repo. The cost: it holds no audio, so the earlier call cannot be replayed from it.
  ([ADR 16](docs/adr/0016-baseline-comparison.md))
- **Ports and adapters.** The LiveKit, Pipecat and Daily SDKs are optional extras behind one
  transport port. ([ADR 1](docs/adr/0001-ports-and-transports.md))
- **Concurrency in one event loop.** `-j N` runs calls side by side as tasks, not processes;
  the caller mostly waits for 20 ms ticks, so one process keeps up with several calls. The
  cost: they share a CPU with each other. ([ADR 13](docs/adr/0013-concurrent-calls.md))
- **One HTML file per run** with the call audio embedded, so a CI artifact is enough to hear
  a failure. ([ADR 5](docs/adr/0005-reports.md)) Large suites write a folder with one WAV per
  scenario instead. ([ADR 17](docs/adr/0017-report-folders.md))
- **Results over time in Loki, not Prometheus.** A test run is a short process that exports
  once, which counters and histograms handle badly; the dashboard computes pass rate and p95
  latency from the evaluation events with LogQL.
  ([ADR 6](docs/adr/0006-telemetry-evaluation-events.md))
- **The playground runs the real package, not a port of it.** The wheel runs under Pyodide in
  a Web Worker; there is no server to run or abuse. The cost is a 13 MB first load and
  loopback only. ([ADR 7](docs/adr/0007-browser-playground.md))
- **Black and white with one accent, states as shapes and words.** The site, playground and report
  share one stylesheet with neutral greys and one violet accent on the primary button, the current nav item and the focus ring, so pass and fail never depend on telling green from red.
  ([ADR 8](docs/adr/0008-black-and-white-pages.md))

## Comparison

| | Caller | [voicecheck](https://github.com/sujitnoronha/voicecheck) | [Pipecat evals](https://github.com/pipecat-ai/pipecat/tree/main/src/pipecat/evals) | [LiveKit Agents testing](https://docs.livekit.io/testing/unit-tests/) |
|---|---|---|---|---|
| Frameworks | LiveKit and Pipecat (websocket or Daily), one scenario format | LiveKit, Daily/Pipecat, VAPI, Retell | Pipecat | LiveKit Agents |
| Caller input | Committed WAV recordings | TTS at test time, or a WAV file provider | Synthesised text, or recorded audio per turn | Text (`session.run(user_input=...)`) |
| Runs with no keys and no server | Yes, scripted fake agent on virtual time | Echo transport with canned replies | Needs a Pipecat bot | Needs an LLM for the agent and judge |
| Latency and barge-in assertions | Yes, with the measurement error benchmarked | Yes (first byte, interrupt) | Event-level checks | No audio timing (text turns) |
| Report | One HTML file with call audio, timeline, failures | HTML reports, SQLite, live dashboard | Terminal and result files | pytest output |
| Beyond that | C1 trajectory export | Personas, audio degradation, load and soak tests, many judges | Persona simulations | Tool mocks, eight built-in judges, simulations |

voicecheck covers more ground: personas, noise and packet loss, load testing, a dashboard.
LiveKit's own tests are the right tool for turn logic and tool use without audio. Pipecat's
evals already play recorded user audio against a Pipecat bot. Caller's narrower point is one
deterministic scenario format across both frameworks, a fake agent that makes the whole call
exact in CI, timing assertions whose error is measured, and one report you can listen to. If
that gap closes upstream, contribute there instead.

## When not to use this

- **Conversation quality at scale.** Caller replays fixed callers; it does not explore. Use
  persona simulations (voicecheck, LiveKit or Pipecat simulations) to find new failures.
- **Telephony.** No SIP, no PSTN, no codecs like G.711. Test the media path elsewhere.
- **Load testing and audio quality scoring.** Out of scope.
- **Fast-changing scripts.** Every caller line is a recording; if your test inputs change
  daily, text-level tests are cheaper.
- **Exact semantic grading in CI without keys.** The keyword judge is a stand-in; `meaning`
  checks need a real judge (`CALLER_JUDGE=openai`).

> [!NOTE]
> The LiveKit scenario runs in CI against a LiveKit dev server and the sample agent in its
> scripted mode. The sample agent's `pipeline` mode (real STT, LLM and TTS through LiveKit
> Inference) needs LiveKit Cloud credentials and is not run in CI.

## Deploy

Each release regenerates the demo and walkthrough from [`demo/`](demo/), then deploys a static
site (docs, demo, walkthrough, latest report, playground) to Cloudflare Workers static assets
with [`wrangler.jsonc`](wrangler.jsonc), and smoke-tests it, including a Playwright run of the
live playground. The deploy job is skipped with a notice
when `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` are not set. Set the repository
variable `SITE_URL` to pin the URL the smoke test checks.

## Development

```bash
make install      # uv sync --all-extras --all-groups, pnpm install
make lint typecheck test
make bench stats  # benchmark, then regenerate the table above
make demo walkthrough site
make playground-test  # build the site, drive the playground in Chromium
```

Conventional commits are enforced in CI. Merging to `main` cuts a release with
semantic-release and updates [`CHANGELOG.md`](CHANGELOG.md); versions stay below 1.0.0.

## Contributing

Bug reports and ideas are welcome in [issues](https://github.com/issamYahiaoui/voice-agent-evals/issues). Changes per release are in [`CHANGELOG.md`](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE).

<!-- SERIES:START -->
## Part of a series

Small, measured pieces of the agent stack. Each works alone and plugs into the next.

| | Repo | What it is |
|---|---|---|
| 📼 Tape | [`llm-replay-proxy`](https://github.com/issamYahiaoui/llm-replay-proxy) | Record real LLM API traffic once, replay it byte for byte in tests, in any language. |
| 🧰 Once | [`tool-once`](https://github.com/issamYahiaoui/tool-once) | Define an agent tool once in TypeScript; use it in every SDK and over MCP. |
| 🤺 Shootout | [`agent-harness-shootout`](https://github.com/issamYahiaoui/agent-harness-shootout) | The same ten agent tasks run through five harnesses, with trajectories, tokens, latency and success side by side. |
| 👣 Trail | [`agent-trajectory-evals`](https://github.com/issamYahiaoui/agent-trajectory-evals) | pytest assertions for what an agent did, not just what it said, with the score change posted on every pull request. |
| 📒 Ledger | [`agent-memory-ledger`](https://github.com/issamYahiaoui/agent-memory-ledger) | A memory service for agents where every write records why it happened and every recall shows its score. |
| 🎧 Callsift | [`callsift`](https://github.com/issamYahiaoui/callsift) | Classify call recordings into a strict QA schema using several engines fused by deterministic rules, with reproducible evals. |
| 🚧 Gatekeeper | [`rag-pr-gate`](https://github.com/issamYahiaoui/rag-pr-gate) | A RAG service where no retrieval change merges without its effect on recall and citation correctness showing up on the pull request. |
| ✍️ Countersign | [`agent-tool-confirm`](https://github.com/issamYahiaoui/agent-tool-confirm) | Human approval for destructive agent tool calls, as a small library: the model cannot change the arguments between preview and execution. |
| ⏱️ Stopwatch | [`voice-latency-bench`](https://github.com/issamYahiaoui/voice-latency-bench) | How much latency does your voice agent framework add, and how do Arabic and English compare? |
| **📞 Caller** | [`voice-agent-evals`](https://github.com/issamYahiaoui/voice-agent-evals) | Regression tests for voice agents with pre-recorded callers, so the same call is placed the same way every time. |
| 🔦 Beacon | [`agent-observability-grafana`](https://github.com/issamYahiaoui/agent-observability-grafana) | One Grafana stack for agents built on any SDK: collector rules that normalise each SDK's telemetry to the OpenTelemetry GenAI conventions, and dashboards built only on those names. |
| ✂️ Tailor | [`llm-context-fit`](https://github.com/issamYahiaoui/llm-context-fit) | Fit a conversation into a token budget without breaking it: tool results are cut by whole records, stay valid JSON, and say how much was removed. |
| 🧹 Thrift | [`prompt-cache-lint`](https://github.com/issamYahiaoui/prompt-cache-lint) | Find what breaks your prompt cache, offline, in CI, and put a price on it. |
| ⚖️ Verdict | [`llm-decide`](https://github.com/issamYahiaoui/llm-decide) | Ask a model a typed question and get probabilities, not prose. |
| 🚪 Open Door | [`ai-crawl-readiness`](https://github.com/issamYahiaoui/ai-crawl-readiness) | Can AI crawlers and answer engines actually read your site? One binary, one score, with evidence. |
| 🧱 Stack | [`agent-stack`](https://github.com/issamYahiaoui/agent-stack) | The whole series running together from one compose file. |
<!-- SERIES:END -->
