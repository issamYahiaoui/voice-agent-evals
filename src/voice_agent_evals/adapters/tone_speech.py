"""Fake TTS and STT: text encoded as two-tone symbols, like DTMF with a bigger keypad.

Fakes need a way for the caller to "hear" what a fake agent said without a real speech model,
and the audio must survive a real media path (Opus over LiveKit, resampling in Pipecat). Pure
tone pairs with silent gaps do. Each character is one 50 ms tone pair followed by 30 ms of
silence; a shift symbol switches between a Latin and an Arabic table.
"""

from __future__ import annotations

import math
from array import array

from voice_agent_evals.application.ports import SpeechToText
from voice_agent_evals.domain.audio import SAMPLE_RATE, AudioClip, rms, samples_for

LOW_HZ = (500, 620, 740, 860, 980, 1100, 1220, 1340)
HIGH_HZ = (1700, 1900, 2100, 2300, 2500, 2700)
TONE_MS = 50
GAP_MS = 30
AMPLITUDE = 6000
SHIFT = len(LOW_HZ) * len(HIGH_HZ) - 1

LATIN = " abcdefghijklmnopqrstuvwxyz0123456789'?.,!-"
ARABIC = " " + "".join(chr(c) for c in range(0x0621, 0x064B)) + "؟،"
assert len(LATIN) < SHIFT
assert len(ARABIC) < SHIFT


def _symbols(text: str) -> list[int]:
    symbols: list[int] = []
    table = LATIN
    for char in text.casefold():
        if char in table:
            symbols.append(table.index(char))
            continue
        other = ARABIC if table is LATIN else LATIN
        if char in other:
            symbols.append(SHIFT)
            table = other
            symbols.append(table.index(char))
    return symbols


def synthesize(text: str, sample_rate: int = SAMPLE_RATE) -> AudioClip:
    """Encode `text` as tone-pair audio. Unknown characters are dropped."""
    tone = samples_for(TONE_MS, sample_rate)
    gap = bytes(2 * samples_for(GAP_MS, sample_rate))
    out = bytearray()
    for symbol in _symbols(text):
        low, high = LOW_HZ[symbol // len(HIGH_HZ)], HIGH_HZ[symbol % len(HIGH_HZ)]
        burst = array(
            "h",
            (
                int(
                    AMPLITUDE
                    * (
                        math.sin(2 * math.pi * low * i / sample_rate)
                        + math.sin(2 * math.pi * high * i / sample_rate)
                    )
                    / 2
                )
                for i in range(tone)
            ),
        )
        out += burst.tobytes() + gap
    return AudioClip(bytes(out), sample_rate)


def _goertzel(samples: array[int], freq: float, sample_rate: int) -> float:
    coeff = 2 * math.cos(2 * math.pi * freq / sample_rate)
    s1 = s2 = 0.0
    for x in samples:
        s1, s2 = x + coeff * s1 - s2, s1
    return s1 * s1 + s2 * s2 - coeff * s1 * s2


def _bursts(samples: array[int], sample_rate: int) -> list[array[int]]:
    """Split audio into loud bursts using 5 ms windows."""
    window = samples_for(5, sample_rate)
    threshold = AMPLITUDE / 8
    bursts: list[array[int]] = []
    start: int | None = None
    for i in range(0, len(samples) + window, window):
        loud = i < len(samples) and rms(samples[i : i + window]) >= threshold
        if loud and start is None:
            start = i
        elif not loud and start is not None:
            if i - start >= window * 4:
                bursts.append(samples[start:i])
            start = None
    return bursts


def decode(clip: AudioClip) -> str:
    """Decode tone-pair audio back to text. Anything that is not a tone pair is skipped."""
    samples = clip.samples()
    rate = clip.sample_rate
    chars: list[str] = []
    table = LATIN
    for burst in _bursts(samples, rate):
        trim = len(burst) // 5
        core = burst[trim : len(burst) - trim]
        low = max(range(len(LOW_HZ)), key=lambda k: _goertzel(core, LOW_HZ[k], rate))
        high = max(range(len(HIGH_HZ)), key=lambda k: _goertzel(core, HIGH_HZ[k], rate))
        symbol = low * len(HIGH_HZ) + high
        if symbol == SHIFT:
            table = ARABIC if table is LATIN else LATIN
        elif symbol < len(table):
            chars.append(table[symbol])
    return " ".join("".join(chars).split())


class ToneSpeechToText(SpeechToText):
    """Deterministic STT for agents that speak through `synthesize`."""

    async def transcribe(self, clip: AudioClip, language: str) -> str:
        return decode(clip)
