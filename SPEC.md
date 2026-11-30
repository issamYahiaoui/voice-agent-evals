# Spec: voice-agent-evals

Read `STANDARDS.md` first; it applies to everything here.

## `voice-agent-evals` — 📞 Caller

**Pitch.** Regression tests for voice agents with pre-recorded callers, so the same call is placed the same way every time.

**Why it exists.** A small pytest plugin already sends audio through voice frameworks, and
Pipecat and LiveKit each ship testing for their own stack. The gap is narrow and specific:
deterministic pre-recorded caller audio (including Arabic) and one report with audio playback
across both frameworks. If that gap closes upstream, contribute there instead.

**Stack.** Python library, pytest plugin.

**Scope.**
- Scenarios in YAML: caller turns as audio fixtures (no synthesis at test time), expectations per turn.
- A synthetic caller joins the session, plays the audio, records and transcribes the agent. Transports behind a port: LiveKit (local dev server in compose) and Pipecat.
- Assertions: said and never said, tool called (through `agent-trajectory-evals`), per-turn response latency, barge-in handled within a limit.
- Fakes for transport, STT and judge, and a loopback fake agent, so CI needs no server and no keys.
- HTML report: per-scenario timeline with audio playback, transcript, latencies, failed assertion highlighted.
- A small sample LiveKit Agents bot as the system under test.

**Out of scope.** Telephony and SIP, load testing, audio quality scoring.

**Acceptance.**
- A scenario against the loopback fake is deterministic in CI.
- One scenario runs against the sample agent on the local LiveKit dev server.
- The barge-in assertion has passing and failing tests.
- README compares honestly with `voicecheck`, Pipecat evals and LiveKit's testing.

**Milestones**
- [ ] M1 Scenario model, ports, loopback fake agent, core assertions, CI
- [ ] M2 Pipecat transport and LiveKit transport behind the port
- [ ] M3 Barge-in and latency assertions; sample LiveKit agent; compose with dev server
- [ ] M4 HTML report with audio playback; Arabic fixture scenario
- [ ] M5 README, logo and banner, ADRs, comparison section
