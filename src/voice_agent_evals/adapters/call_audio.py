"""Rebuild the whole call as one stereo track: caller on the left, agent on the right."""

from __future__ import annotations

from array import array
from collections.abc import Sequence

from voice_agent_evals.domain.audio import SAMPLE_RATE, samples_for
from voice_agent_evals.domain.call import CallLog, TimedFrame


def _place(track: array[int], frames: Sequence[TimedFrame], rate: int) -> None:
    for frame in frames:
        clip = frame.clip if frame.clip.sample_rate == rate else frame.clip.resample(rate)
        start = samples_for(frame.t_ms, rate)
        for i, sample in enumerate(clip.samples()):
            k = start + i
            if 0 <= k < len(track):
                track[k] = sample


def stereo_pcm(log: CallLog, rate: int = SAMPLE_RATE) -> bytes:
    """Interleaved 16-bit stereo PCM of the call."""
    length = samples_for(log.duration_ms, rate)
    left = array("h", bytes(2 * length))
    right = array("h", bytes(2 * length))
    _place(left, log.caller_frames, rate)
    _place(right, log.agent_frames, rate)
    out = array("h", bytes(4 * length))
    out[0::2] = left
    out[1::2] = right
    return out.tobytes()
