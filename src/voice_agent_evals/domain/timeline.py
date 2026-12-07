"""Turn a raw call log into per-turn outcomes: when the agent spoke, how fast it replied,
and how fast it went quiet when interrupted."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip, onset_offset_ms
from voice_agent_evals.domain.call import CallLog, Segment, TimedFrame, TurnOutcome, TurnWindow


def speech_segments(frames: Sequence[TimedFrame], merge_gap_ms: float) -> list[Segment]:
    """Audible stretches of a frame stream, merging gaps shorter than `merge_gap_ms`.

    Onsets are refined inside the frame to 2 ms so latency is not quantised to the frame size.
    """
    segments: list[Segment] = []
    for frame in frames:
        offset = onset_offset_ms(frame.clip)
        if offset is None:
            continue
        bounds = frame.clip.speech_bounds_ms(window_ms=2)
        start = frame.t_ms + offset
        end = frame.t_ms + (bounds[1] if bounds else frame.clip.duration_ms)
        if segments and start - segments[-1].end_ms < merge_gap_ms:
            segments[-1] = Segment(segments[-1].start_ms, max(end, segments[-1].end_ms))
        else:
            segments.append(Segment(start, end))
    return segments


def audio_between(frames: Sequence[TimedFrame], start_ms: float, end_ms: float) -> AudioClip:
    """Concatenate the frames that start inside [start_ms, end_ms)."""
    picked = [f.clip for f in frames if start_ms <= f.t_ms < end_ms]
    if not picked:
        return AudioClip(b"", SAMPLE_RATE)
    clip = picked[0]
    for other in picked[1:]:
        clip = clip.concat(other)
    return clip


def analyse(log: CallLog, merge_gap_ms: float) -> list[TurnOutcome]:
    """Per-turn outcomes. The first outcome (index -1) covers anything before the first turn."""
    segments = speech_segments(log.agent_frames, merge_gap_ms)
    bounds = [0.0, *(_boundary(t, segments) for t in log.turns), log.duration_ms]
    outcomes: list[TurnOutcome] = []
    for i in range(len(bounds) - 1):
        caller = log.turns[i - 1] if i > 0 else None
        if caller is not None and caller.silent:
            caller = _refine_floor(caller, segments)
        outcome = TurnOutcome(
            index=i - 1,
            window_start_ms=bounds[i],
            window_end_ms=bounds[i + 1],
            caller=caller,
            agent_audio=audio_between(log.agent_frames, bounds[i], bounds[i + 1]),
            tool_calls=[c for c in log.tool_calls if bounds[i] <= c.t_ms < bounds[i + 1]],
        )
        if caller is not None:
            outcome.response_onset_ms = _first_onset_after(
                segments, caller.speech_end_ms, outcome.window_end_ms
            )
            if caller.barge_in:
                active = _segment_at(segments, caller.speech_start_ms)
                outcome.agent_was_speaking_at_barge_in = active is not None
                outcome.barge_in_stop_ms = active.end_ms if active else None
        outcomes.append(outcome)
    return outcomes


def _refine_floor(turn: TurnWindow, segments: Sequence[Segment]) -> TurnWindow:
    """A silent turn starts where the agent last went quiet. The caller only knows that to the
    frame; the merged speech segments know it to 2 ms."""
    ends = [s.end_ms for s in segments if s.start_ms <= turn.start_ms]
    if not ends or abs(ends[-1] - turn.start_ms) > 2 * FRAME_MS:
        return turn
    floor = ends[-1]
    return replace(turn, start_ms=floor, speech_start_ms=floor, speech_end_ms=floor, end_ms=floor)


def _boundary(turn: TurnWindow, segments: Sequence[Segment]) -> float:
    """Where the previous turn's agent audio ends: when the caller starts, or, if the caller
    cut in, when the interrupted utterance stops."""
    if turn.barge_in:
        active = _segment_at(segments, turn.speech_start_ms)
        if active is not None:
            return max(turn.start_ms, active.end_ms)
    return turn.start_ms


def _first_onset_after(
    segments: Sequence[Segment], after_ms: float, before_ms: float
) -> float | None:
    for segment in segments:
        if after_ms <= segment.start_ms < before_ms:
            return segment.start_ms
    return None


def _segment_at(segments: Sequence[Segment], t_ms: float) -> Segment | None:
    for segment in segments:
        if segment.start_ms <= t_ms < segment.end_ms:
            return segment
    return None
