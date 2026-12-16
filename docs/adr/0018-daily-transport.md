# 18. A Daily transport for Pipecat bots

Date: 2026-12-16 · Status: accepted

## Context

The `pipecat` transport speaks Pipecat's websocket protocol. Many Pipecat bots are not reachable
that way: they run `DailyTransport` and take calls in Daily rooms, usually started per call by
Pipecat's runner, which creates the room and a bot for it. To test those bots without changing
them, the caller has to join a Daily room like any other participant.

## Decision

- A `daily` transport joins the room with the Daily Python SDK (`daily-python`, the `daily`
  extra), the same SDK Pipecat's `DailyTransport` uses. The caller publishes a custom microphone
  track and writes each 20 ms frame to it, waiting until Daily has taken the frame, so it never
  buffers ahead of the caller's clock. It renders the bot's microphone at 16 kHz in 20 ms chunks
  and stamps each chunk as starting one chunk before it arrived, as the LiveKit transport does.
- Tool calls use the existing `caller.tool_call` payload. A Pipecat bot that pushes it as a
  transport message reaches the caller as a Daily app message; anything else on the app message
  channel (RTVI events, other apps) is ignored.
- Rooms come from a small strategy, `RoomSource`. `PipecatRunnerRooms` posts to a runner's
  `/start` endpoint for a fresh room and bot per call, so concurrent calls (`-j`) work and the
  caller never holds a Daily API key. `FixedRoom` joins one room whose bot is already there, for
  a bot started by hand. The start URL wins when both are set.
- The SDK sits behind a `DailyCall` seam in the adapter. The SDK calls back on its own threads;
  the binding hands every event to the joining event loop with `call_soon_threadsafe`, and makes
  its own SDK calls (subscribing, starting the audio renderer) only from that loop. The session
  is then plain asyncio, and unit tests drive it with a fake call on virtual time, which places
  the bundled scenario with the same latencies and tool calls as loopback.
- The bot is the first other participant in the room, or the participant named
  `CALLER_DAILY_AGENT_NAME` when a room holds more than the bot.

## Consequences

- The integration test needs a real Daily room. It creates one with `DAILY_API_KEY`, runs the
  sample bot on Pipecat's `DailyTransport` in it, and deletes it; without the key it is skipped,
  so CI without the secret covers the transport through the fake only.
- The latency benchmark is not repeated over Daily: a WebRTC path through Daily's servers adds
  network jitter that would measure Daily, not the caller.
- A fixed room takes one call at a time, and a bot that leaves when the caller hangs up (the
  usual Pipecat pattern) takes only one. Suites against such bots should use the runner.
- Tool calls from spans (`--tool-calls otel`) still need a room id on the agent's spans, which
  Pipecat does not add, so that mode stays LiveKit-only.
