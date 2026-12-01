# 2. Fake speech as tone pairs

Date: 2026-12-01 · Status: accepted

## Context

CI must run scenarios with no keys and no models, deterministically. The caller has to
"hear" what a fake agent said. Hashing the agent's audio and looking it up only works when
bytes arrive untouched; over LiveKit the audio goes through Opus, and Pipecat may resample.

## Decision

The fake agent speaks through a tone codec: each character is a 50 ms pair of tones (one of
eight low and one of six high frequencies, like DTMF with a bigger keypad) followed by 30 ms of
silence. A shift symbol switches between a Latin and an Arabic table. The tone STT finds the
bursts by energy and decodes each with the Goertzel algorithm.

Caller fixtures are real speech recorded once with espeak-ng (`scripts/make_fixtures.sh`) and
committed. Nothing is synthesised at test time.

## Consequences

The same fake agent works in-process, inside a LiveKit room and behind a Pipecat websocket, and
the assertions see real text. Fake speech is 80 ms per character, so fake replies are slower
than real ones; scenario timings account for that. The fake agent does not understand the
caller; it replies from a script in order. Real agents use real STT (`CALLER_STT=openai`).
