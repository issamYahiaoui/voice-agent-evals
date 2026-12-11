# 15. Recording scenarios from real calls

Date: 2026-12-11 · Status: accepted

## Context

A scenario is only as good as its caller audio, and writing one means producing a WAV per turn
and typing what the agent should answer. The fastest source of realistic turns is a real
conversation with the agent: a person calls once, and that call becomes a regression test. The
recording must not change the call it records, must work with any LiveKit agent, and must leave
a file a person can review rather than a test that passes by construction.

## Decision

- `caller record --room <room> --name <name>` joins the LiveKit room with a token that has
  `hidden: true`, `can_publish: false` and `can_publish_data: false`. Other participants do not
  see it, and LiveKit Agents does not mistake it for the caller.
- The agent is the participant whose kind is `AGENT`. The caller is `--caller-identity`, or the
  first other participant whose audio track arrives. Recording stops when the caller leaves, the
  room closes, Ctrl-C is pressed, or `--max-duration` passes.
- Both microphones are read as 20 ms, 16 kHz mono frames and stamped on one monotonic clock, the
  same way the LiveKit transport stamps agent audio, so latencies in the draft are measured like
  latencies in a run.
- Splitting is pure domain code (`domain/recording.py`) and reuses the speech segmentation the
  timeline analysis uses. A caller utterance ends after 700 ms of silence (the scenario default
  for the end of an agent reply); sounds under 200 ms are dropped as clicks; each fixture keeps
  100 ms of padding. The agent audio of a turn runs from the caller starting to the next caller
  starting, or to the end of the agent utterance the next caller cut into.
- The draft is checked against the scenario schema before it is written. Every limit is the
  observed value plus half again, at least 200 ms more, rounded up to 100 ms: one call is one
  sample, and a draft that fails on its next run teaches people to delete limits. `said` checks
  carry `max_wer: 0.3`, because a second transcription of the same audio rarely matches the
  first word for word (ADR 14).
- The listener is a port (`CallListener`). The LiveKit adapter is one implementation; the other
  places a scenario's call on any transport and hands over both sides, which on loopback is a
  deterministic fake that needs no server. The CLI exposes it as `--transport loopback --from`.
  A test records the loopback call of a scenario, replays the draft against the same scripted
  agent and expects it to pass; CI does the same over a LiveKit room with the sample agent.

## Consequences

- No tool calls in the draft. The recorder does not collect the agent's tool-call reports,
  which are meant for the caller, and span matching needs the agent's exporter pointed at the
  recorder. They are added by hand.
- Only LiveKit rooms can be recorded. Pipecat bots usually hold one websocket client, so there is
  no place for a third party to listen; a Pipecat recorder would need a hook in the bot.
- Echo on the caller's side ends up in the fixtures. Real calls through browsers and SIP have
  echo cancellation; a laptop on speakers without it does not.
- Caller transcripts need a real speech-to-text model. With the tone fake, transcripts of human
  speech come out as noise; the agent's replies on loopback are exact.
