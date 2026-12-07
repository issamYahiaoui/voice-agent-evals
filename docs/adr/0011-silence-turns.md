# 11. Silence turns

Date: 2026-12-07 · Status: accepted

## Context

"The agent checks in after a few seconds of silence" is a common voice-agent requirement and an
easy one to break: a new turn-detection setting or a longer system prompt changes it without any
test noticing. Every caller turn used to be a recording, so a caller who says nothing could not
be written.

## Decision

- A turn has either `audio` or `silence_ms`, never both, and a silence turn cannot barge in.
  The loader rejects anything else.
- The silence starts where the floor passed to the caller: the end of the agent's last speech,
  or the start of the call if the agent has not spoken. The caller knows that point to the
  frame (20 ms); the timeline moves it to the end of the merged speech segment (2 ms), as it
  does for reply onsets.
- The caller sends silent frames and listens for up to `silence_ms` from that point. A reply
  that starts in that window is heard to the end like any other reply; with none, the turn ends
  with no reply. `silence_ms` is therefore the longest silence the scenario tolerates, and
  `respond_within_ms` the exact limit on when the agent must speak.
- Silence turns use the same assertions as spoken turns, so no new assertion kind is needed.
- The scripted fake agent gains `no_input: { after_ms, say }`. It counts quiet time from the
  later of the caller's last speech and the end of its own last utterance, and prompts again
  each time the silence lasts another `after_ms`, which is how most production agents behave.

## Consequences

- A silence turn's latency is the silence the agent allowed, not a processing delay; reports
  label the turn so the two are not confused.
- The fake agent's prompt is aligned to the 20 ms caller frames, and its tone speech ends with a
  short silent tail, so on loopback the measured silence is up to about 60 ms longer than
  `after_ms`. Tests allow for that.
- An agent that talks again on its own for another reason (a hold message, a timer) is
  indistinguishable from a re-prompt; check what it said with `said`.
