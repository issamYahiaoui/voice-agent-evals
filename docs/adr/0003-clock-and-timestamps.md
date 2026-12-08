# 3. Virtual time for loopback, and where a frame's timestamp points

Date: 2026-12-01 · Status: accepted

## Context

A loopback scenario must be exactly reproducible, and latency measured over a real transport
must not be biased by how frames are stamped.

## Decision

- The caller runs in 20 ms ticks on a `Clock` port. Loopback uses a `VirtualClock` that moves
  only when the caller sleeps, so a 19 s call takes about 130 ms and gives identical results
  every run. Network transports use `time.perf_counter`.
- A caller frame covering `[t, t + 20 ms)` is sent at `t + 20 ms`, once captured, like a
  microphone.
- Received agent frames are stamped with the time they start playing: arrival minus frame
  length for transports whose frames arrive once captured (LiveKit, realtime loopback), arrival
  itself for Pipecat, whose output transport paces at the sender.
- Latency is the time from the end of the caller's speech (2 ms windows over the fixture) to
  the agent's first audible 2 ms window. Barge-in reaction is the time from the caller starting
  to speak to the end of the agent utterance that was playing. For a backchannel turn the same
  end is compared with the end of the caller's speech instead (ADR 12).

## Consequences

The benchmark measures the error against a fake with a known reply delay. It caught the
original convention (send at tick start, stamp every arrival minus duration) biasing Pipecat
latency by -38 ms; with this convention the remaining error is the real transport delay.
