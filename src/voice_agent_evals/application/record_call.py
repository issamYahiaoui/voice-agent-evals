"""Record a call and turn it into a draft scenario: one turn per caller utterance, each with
the caller's audio, its transcript, and what the agent answered."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from voice_agent_evals.application.ports import CallListener, SpeechToText
from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.recording import (
    DEFAULT_SPLIT,
    RecordedTurn,
    SplitOptions,
    split_call,
)


@dataclass(frozen=True, slots=True)
class TranscribedTurn:
    turn: RecordedTurn
    transcript: str
    reply_transcript: str


@dataclass(frozen=True, slots=True)
class Recording:
    language: str
    agent_speaks_first: bool
    greeting_transcript: str
    turns: tuple[TranscribedTurn, ...]
    duration_ms: float


class RecordCall:
    def __init__(
        self, listener: CallListener, stt: SpeechToText, options: SplitOptions = DEFAULT_SPLIT
    ) -> None:
        self._listener = listener
        self._stt = stt
        self._options = options

    async def __call__(self, stop: asyncio.Event, language: str = "en") -> Recording:
        audio = await self._listener.record(stop)
        split = split_call(audio, self._options)
        greeting = await self._transcribe_reply(split.greeting, language)
        turns = [
            TranscribedTurn(
                turn,
                (await self._stt.transcribe(turn.audio, language)).strip(),
                await self._transcribe_reply(turn.reply, language),
            )
            for turn in split.turns
        ]
        return Recording(
            language=language,
            agent_speaks_first=split.agent_speaks_first,
            greeting_transcript=greeting,
            turns=tuple(turns),
            duration_ms=audio.duration_ms,
        )

    async def _transcribe_reply(self, clip: AudioClip, language: str) -> str:
        """Transcribe agent audio; silence is no reply, not a request to the provider."""
        if clip.trimmed().sample_count == 0:
            return ""
        return (await self._stt.transcribe(clip, language)).strip()
