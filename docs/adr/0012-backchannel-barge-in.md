# 12. Backchannels the agent should talk through

Date: 2026-12-08 · Status: accepted

## Context

A barge-in turn could only require the agent to stop. Callers also say "mm-hm", "okay" or
"right" while an agent explains, and an agent that stops for each of those sounds broken. Voice
frameworks now ship settings for this (minimum interruption length, adaptive interruption
handling, uninterruptible speech), and a change to any of them can turn a smooth call into one
where the agent keeps cutting itself off. That regression could not be written as a test.

## Decision

- `barge_in` takes either `stop_within_ms` or `keeps_talking: true`, never both and never
  neither. The loader and the domain object both reject anything else. The caller cuts in the
  same way for both: once the agent has been talking for `after_ms`.
- A backchannel passes when the agent utterance that was playing at the cut-in is still
  playing after the caller's speech ends. It fails when that utterance ends first, and the
  message gives how fast the agent stopped. Both are read from the same merged speech segments
  as the stop reaction (ADR 3), so no new measurement is needed.
- The assertion keeps the kind `barge_in`, so dashboards and telemetry group it with the other
  interruption checks. Reports say "kept talking" for a passing backchannel and do not record a
  stop reaction for it.
- The scripted fake agent treats caller speech that starts during an utterance it does not stop
  for (`stops_on_barge_in: false`) as a backchannel: it keeps talking and does not reply to it.
  This matches frameworks that drop caller audio heard while the agent cannot be interrupted,
  and lets `scenarios/backchannel.call.yaml` continue with a normal turn afterwards.

## Consequences

- The check cannot tell "talked through it" from "stopped late, just after the caller
  finished". A backchannel recording longer than the agent's stop reaction avoids that; the
  bundled `en_mm_hm.wav` has about 920 ms of speech.
- An agent that stops and then resumes the same sentence fails, which is intended: the caller
  heard a stop.
- A reply with `stops_on_barge_in: false` in the fake agent no longer answers what the caller
  said over it. Scenarios that relied on that reply need an interruptible reply instead.
