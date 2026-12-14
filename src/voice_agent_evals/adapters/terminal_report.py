"""A readable terminal report: one block per scenario, one line per turn, failures in full."""

from __future__ import annotations

from collections.abc import Sequence

from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.domain.baseline import BaselineDiff, TurnChange

GREEN, RED, YELLOW, DIM, BOLD, RESET = (
    "\033[32m",
    "\033[31m",
    "\033[33m",
    "\033[2m",
    "\033[1m",
    "\033[0m",
)


def _paint(text: str, code: str, color: bool) -> str:
    return f"{code}{text}{RESET}" if color else text


def _turn_line(result: ScenarioResult, index: int, color: bool) -> str:
    outcome = result.outcomes[index]
    label = "greeting" if outcome.index < 0 else f"turn {outcome.index + 1}"
    latency = f"{outcome.latency_ms:6.0f} ms" if outcome.latency_ms is not None else "       — "
    tools = ", ".join(c.name for c in outcome.tool_calls)
    stopped_in = result.stopped_in_ms(outcome)
    stop = f"  stopped in {stopped_in:.0f} ms" if stopped_in is not None else ""
    if result.kept_talking(outcome):
        stop = "  kept talking"
    wer = result.wer(outcome)
    stop += f"  WER {wer:.2f}" if wer is not None else ""
    said = outcome.transcript or "—"
    extra = _paint(f"  [{tools}]", DIM, color) if tools else ""
    return f"    {label:<9} {latency}  {said[:70]}{extra}{stop}"


def _change_lines(change: TurnChange, color: bool) -> list[str]:
    lines: list[str] = []
    if change.latency_changed:
        before = (
            f"{change.baseline_latency_ms:.0f} ms"
            if change.baseline_latency_ms is not None
            else "—"
        )
        lines.append(f"      ~ latency {change.describe_latency()} vs baseline ({before})")
    if change.transcript_changed:
        lines.append(f"      ~ was: {change.baseline_transcript[:70] or '—'}")
    return [_paint(line, YELLOW, color) for line in lines]


def render(
    results: Sequence[ScenarioResult], color: bool = False, diff: BaselineDiff | None = None
) -> str:
    lines: list[str] = []
    for result in results:
        mark = _paint("PASS", GREEN, color) if result.passed else _paint("FAIL", RED, color)
        seconds = result.log.duration_ms / 1000
        lines.append(
            f"{mark}  {_paint(result.scenario.name, BOLD, color)}  "
            f"{_paint(f'{result.log.transport}, {seconds:.1f} s call', DIM, color)}"
        )
        for index in range(len(result.outcomes)):
            if result.outcomes[index].caller is not None or result.outcomes[index].transcript:
                lines.append(_turn_line(result, index, color))
                change = diff and diff.change(result.scenario.name, result.outcomes[index].index)
                if change:
                    lines.extend(_change_lines(change, color))
        for failure in result.failures:
            turn = "greeting" if failure.turn < 0 else f"turn {failure.turn + 1}"
            lines.append(_paint(f"    ✗ {turn} {failure.kind}: {failure.message}", RED, color))
        lines.append("")
    passed = sum(r.passed for r in results)
    total_assertions = sum(len(r.assertions) for r in results)
    lines.append(f"{passed}/{len(results)} scenarios passed, {total_assertions} assertions checked")
    if diff is not None:
        lines.append(f"baseline: {diff.summary()}")
    return "\n".join(lines)
