"""WAV files in and out, through the standard library."""

from __future__ import annotations

import io
import wave
from pathlib import Path

from voice_agent_evals.domain.audio import AudioClip


class WavFormatError(ValueError):
    pass


def read_wav(path: Path) -> AudioClip:
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise WavFormatError(f"{path}: need 16-bit PCM, got {8 * wav.getsampwidth()}-bit")
        channels = wav.getnchannels()
        pcm = wav.readframes(wav.getnframes())
        rate = wav.getframerate()
    if channels == 1:
        return AudioClip(pcm, rate)
    if channels == 2:
        stereo = AudioClip(pcm, rate).samples()
        mono = stereo[::2]
        for i in range(len(mono)):
            mono[i] = (stereo[2 * i] + stereo[2 * i + 1]) // 2
        return AudioClip.from_samples(mono, rate)
    raise WavFormatError(f"{path}: need mono or stereo, got {channels} channels")


def wav_bytes(clip: AudioClip) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(clip.sample_rate)
        wav.writeframes(clip.pcm)
    return buffer.getvalue()


def write_wav(path: Path, clip: AudioClip) -> None:
    path.write_bytes(wav_bytes(clip))
