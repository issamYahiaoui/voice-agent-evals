# 1. Ports and adapters, with the transport as the main port

Date: 2026-12-01 · Status: accepted

## Context

Caller must place the same call against agents built on different stacks (LiveKit Agents,
Pipecat) and against an in-process fake in CI. Speech-to-text and the meaning judge must be
swappable between deterministic fakes and real providers.

## Decision

- `domain/`: audio, scenario, call log, timeline analysis and assertions. Pure functions over
  frozen dataclasses; no I/O and no SDK imports.
- `application/`: the `PlaceCall` and `RunScenario` use cases and the ports they depend on:
  `Transport` / `CallSession`, `Clock`, `SpeechToText`, `Judge`.
- `adapters/`: loopback, LiveKit and Pipecat transports; tone and OpenAI-compatible STT;
  keyword and OpenAI-compatible judges; YAML loading (Pydantic); HTML and terminal reports.
- `cli.py` and `pytest_plugin.py` are thin entry points; `wiring.py` is the only module that
  knows every adapter.

`CallSession` is deliberately small: `send(frame)`, `drain_audio()`, `drain_tool_calls()`,
`close()`. The caller owns pacing and turn-taking, so a new transport only moves frames.

Patterns: **adapter** for each SDK and provider, **strategy** for STT and judge.

## Consequences

Adding a transport is one file. The LiveKit and Pipecat SDKs are optional extras imported only
by their adapter. Turn-taking logic is tested once, on loopback, for every transport.
