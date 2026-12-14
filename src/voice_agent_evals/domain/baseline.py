"""Compare a run with an earlier one: which turns got slower or faster, which replies changed.

A run is reduced to what a reviewer compares by eye: per scenario, per turn, the reply latency
and the transcript. Turns are matched by scenario name and turn index. Latency counts as
changed when it moved by at least the threshold, or when a reply appeared or disappeared.
Transcripts are compared after the same normalisation as the `said` checks, so case and
punctuation never count as a change.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from voice_agent_evals.domain.text import normalise


@dataclass(frozen=True, slots=True)
class TurnRecord:
    """One turn of a run as the baseline keeps it (index -1 is the greeting)."""

    index: int
    latency_ms: float | None
    transcript: str


@dataclass(frozen=True, slots=True)
class ScenarioRecord:
    name: str
    passed: bool
    turns: tuple[TurnRecord, ...]


@dataclass(frozen=True, slots=True)
class TurnChange:
    """How one turn differs from the baseline. Only turns with a change are kept."""

    scenario: str
    turn: int
    latency_ms: float | None
    baseline_latency_ms: float | None
    latency_changed: bool
    transcript_changed: bool
    baseline_transcript: str

    @property
    def latency_delta_ms(self) -> float | None:
        if self.latency_ms is None or self.baseline_latency_ms is None:
            return None
        return self.latency_ms - self.baseline_latency_ms

    def describe_latency(self) -> str:
        """`+312 ms`, `-120 ms`, `no reply (was 480 ms)` or `reply (none before)`."""
        delta = self.latency_delta_ms
        if delta is not None:
            return f"{delta:+.0f} ms"
        if self.latency_ms is None:
            return f"no reply (was {self.baseline_latency_ms:.0f} ms)"
        return "reply (none before)"


@dataclass(frozen=True, slots=True)
class BaselineDiff:
    threshold_ms: float
    changes: tuple[TurnChange, ...]
    new_scenarios: tuple[str, ...]
    missing_scenarios: tuple[str, ...]
    new_turns: tuple[tuple[str, int], ...]
    """Turns this run has that the baseline does not: (scenario, turn index)."""

    def change(self, scenario: str, turn: int) -> TurnChange | None:
        return next(
            (c for c in self.changes if c.scenario == scenario and c.turn == turn),
            None,
        )

    @property
    def slower(self) -> int:
        return sum(1 for c in self.changes if c.latency_changed and (c.latency_delta_ms or 0) > 0)

    @property
    def faster(self) -> int:
        return sum(1 for c in self.changes if c.latency_changed and (c.latency_delta_ms or 0) < 0)

    @property
    def transcripts_changed(self) -> int:
        return sum(1 for c in self.changes if c.transcript_changed)

    def summary(self) -> str:
        """One line for the end of a report."""
        parts = [
            f"{count} {label}"
            for count, label in (
                (self.slower, "slower"),
                (self.faster, "faster"),
                (self.transcripts_changed, "with a changed transcript"),
            )
            if count
        ]
        replies = sum(1 for c in self.changes if c.latency_changed and c.latency_delta_ms is None)
        if replies:
            parts.append(f"{replies} with a reply gained or lost")
        text = (
            f"changed turns: {', '.join(parts)}"
            if parts
            else f"no turn changed by {self.threshold_ms:.0f} ms or more"
        )
        if self.new_scenarios:
            text += f"; new: {', '.join(self.new_scenarios)}"
        if self.missing_scenarios:
            text += f"; not run: {', '.join(self.missing_scenarios)}"
        return text


def _compare_turn(
    scenario: str, now: TurnRecord, before: TurnRecord, threshold_ms: float
) -> TurnChange | None:
    if now.latency_ms is None or before.latency_ms is None:
        latency_changed = (now.latency_ms is None) != (before.latency_ms is None)
    else:
        latency_changed = abs(now.latency_ms - before.latency_ms) >= threshold_ms
    transcript_changed = normalise(now.transcript) != normalise(before.transcript)
    if not (latency_changed or transcript_changed):
        return None
    return TurnChange(
        scenario=scenario,
        turn=now.index,
        latency_ms=now.latency_ms,
        baseline_latency_ms=before.latency_ms,
        latency_changed=latency_changed,
        transcript_changed=transcript_changed,
        baseline_transcript=before.transcript,
    )


def compare(
    current: Sequence[ScenarioRecord],
    baseline: Sequence[ScenarioRecord],
    threshold_ms: float = 100.0,
) -> BaselineDiff:
    """Every turn of `current` that differs from the same turn of `baseline`."""
    if threshold_ms < 0:
        raise ValueError(f"threshold_ms must not be negative, got {threshold_ms}")
    before_by_name = {record.name: record for record in baseline}
    current_names = {record.name for record in current}
    changes: list[TurnChange] = []
    new_turns: list[tuple[str, int]] = []
    new_scenarios: list[str] = []
    for record in current:
        before = before_by_name.get(record.name)
        if before is None:
            new_scenarios.append(record.name)
            continue
        before_turns = {turn.index: turn for turn in before.turns}
        for turn in record.turns:
            old = before_turns.get(turn.index)
            if old is None:
                new_turns.append((record.name, turn.index))
            elif (change := _compare_turn(record.name, turn, old, threshold_ms)) is not None:
                changes.append(change)
    missing = tuple(r.name for r in baseline if r.name not in current_names)
    return BaselineDiff(
        threshold_ms=threshold_ms,
        changes=tuple(changes),
        new_scenarios=tuple(new_scenarios),
        missing_scenarios=missing,
        new_turns=tuple(new_turns),
    )
