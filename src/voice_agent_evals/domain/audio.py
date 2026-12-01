"""Mono 16-bit PCM audio and the small amount of signal logic the caller needs.

Everything here is pure: no files, no clocks, no SDKs.
"""

from __future__ import annotations

import math
from array import array
from dataclasses import dataclass

SAMPLE_RATE = 16_000
FRAME_MS = 20
SPEECH_RMS_THRESHOLD = 500.0
"""RMS level (on the int16 scale) above which a frame counts as speech."""


def _samples(pcm: bytes) -> array[int]:
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    return samples


@dataclass(frozen=True, slots=True)
class AudioClip:
    """A mono, signed 16-bit little-endian PCM clip."""

    pcm: bytes
    sample_rate: int = SAMPLE_RATE

    @staticmethod
    def silence(duration_ms: int, sample_rate: int = SAMPLE_RATE) -> AudioClip:
        return AudioClip(bytes(2 * samples_for(duration_ms, sample_rate)), sample_rate)

    @staticmethod
    def from_samples(samples: array[int], sample_rate: int = SAMPLE_RATE) -> AudioClip:
        return AudioClip(samples.tobytes(), sample_rate)

    @property
    def sample_count(self) -> int:
        return len(self.pcm) // 2

    @property
    def duration_ms(self) -> float:
        return 1000.0 * self.sample_count / self.sample_rate

    def samples(self) -> array[int]:
        return _samples(self.pcm)

    def concat(self, other: AudioClip) -> AudioClip:
        if other.sample_rate != self.sample_rate:
            other = other.resample(self.sample_rate)
        return AudioClip(self.pcm + other.pcm, self.sample_rate)

    def slice_ms(self, start_ms: float, end_ms: float) -> AudioClip:
        start = max(0, samples_for(start_ms, self.sample_rate))
        end = min(self.sample_count, samples_for(end_ms, self.sample_rate))
        return AudioClip(self.pcm[2 * start : 2 * max(start, end)], self.sample_rate)

    def frames(self, frame_ms: int = FRAME_MS) -> list[AudioClip]:
        """Split into frames of `frame_ms`, padding the last one with silence."""
        size = 2 * samples_for(frame_ms, self.sample_rate)
        chunks = [self.pcm[i : i + size] for i in range(0, len(self.pcm), size)]
        return [AudioClip(c.ljust(size, b"\x00"), self.sample_rate) for c in chunks]

    def resample(self, sample_rate: int) -> AudioClip:
        """Linear-interpolation resampling. Good enough for VAD and tone decoding."""
        if sample_rate == self.sample_rate or self.sample_count == 0:
            return AudioClip(self.pcm, sample_rate)
        src = self.samples()
        count = max(1, round(len(src) * sample_rate / self.sample_rate))
        ratio = (len(src) - 1) / max(1, count - 1)
        out = array("h", bytes(2 * count))
        for i in range(count):
            pos = i * ratio
            left = int(pos)
            right = min(left + 1, len(src) - 1)
            frac = pos - left
            out[i] = int(src[left] * (1 - frac) + src[right] * frac)
        return AudioClip.from_samples(out, sample_rate)

    def rms(self) -> float:
        return rms(self.samples())

    def is_speech(self, threshold: float = SPEECH_RMS_THRESHOLD) -> bool:
        return self.rms() >= threshold

    def speech_bounds_ms(
        self, threshold: float = SPEECH_RMS_THRESHOLD, window_ms: int = 10
    ) -> tuple[float, float] | None:
        """Start and end of the audible part, at `window_ms` resolution, or None if silent."""
        window = samples_for(window_ms, self.sample_rate)
        samples = self.samples()
        loud = [
            i for i in range(0, len(samples), window) if rms(samples[i : i + window]) >= threshold
        ]
        if not loud:
            return None
        start = 1000.0 * loud[0] / self.sample_rate
        end = 1000.0 * min(len(samples), loud[-1] + window) / self.sample_rate
        return start, end

    def trimmed(self, threshold: float = SPEECH_RMS_THRESHOLD) -> AudioClip:
        bounds = self.speech_bounds_ms(threshold)
        if bounds is None:
            return AudioClip(b"", self.sample_rate)
        return self.slice_ms(*bounds)


def samples_for(duration_ms: float, sample_rate: int) -> int:
    return round(duration_ms * sample_rate / 1000.0)


def rms(samples: array[int]) -> float:
    if len(samples) == 0:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def onset_offset_ms(clip: AudioClip, threshold: float = SPEECH_RMS_THRESHOLD) -> float | None:
    """Offset of the first audible 2 ms window inside a clip, for sub-frame latency precision."""
    bounds = clip.speech_bounds_ms(threshold, window_ms=2)
    return None if bounds is None else bounds[0]
