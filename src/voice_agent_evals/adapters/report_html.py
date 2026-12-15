"""HTML report: per scenario a timeline, the call audio, transcripts, latencies, and every
assertion with failures highlighted. By default one file with the audio inside; for large
suites a folder with `index.html` and one WAV file per scenario. No network either way."""

from __future__ import annotations

import base64
import datetime as dt
import io
import re
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote

from jinja2 import Environment, PackageLoader, select_autoescape

from voice_agent_evals.adapters.call_audio import stereo_pcm
from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.domain.audio import SAMPLE_RATE
from voice_agent_evals.domain.baseline import BaselineDiff, TurnChange
from voice_agent_evals.domain.call import Segment
from voice_agent_evals.domain.timeline import speech_segments

REPORT_RATE = SAMPLE_RATE // 2
"""Audio in the report is 8 kHz stereo: enough to hear a call, half the size."""


@dataclass(frozen=True, slots=True)
class Bar:
    x: float
    width: float
    who: str


@dataclass(frozen=True, slots=True)
class Marker:
    x: float
    label: str
    failed: bool


AUDIO_FOLDER = "audio"
"""Where a report folder keeps its audio, relative to its `index.html`."""

AudioSource = Callable[[int, ScenarioResult], str]
"""The `src` of a scenario's audio element, from its position in the report and its result."""


def call_wav(result: ScenarioResult) -> bytes:
    """The call as a WAV file: caller on the left channel, agent on the right."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(REPORT_RATE)
        wav.writeframes(stereo_pcm(result.log, REPORT_RATE))
    return buffer.getvalue()


def _wav_data_uri(_index: int, result: ScenarioResult) -> str:
    return "data:audio/wav;base64," + base64.b64encode(call_wav(result)).decode("ascii")


def audio_file_name(index: int, result: ScenarioResult) -> str:
    """A file name per scenario that is safe on every file system and unique in the report,
    even when two scenarios share a name: `03-order_status.wav`."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", result.scenario.name).strip("-")[:80] or "scenario"
    return f"{index + 1:02d}-{stem}.wav"


def _audio_file_src(index: int, result: ScenarioResult) -> str:
    return f"{AUDIO_FOLDER}/{quote(audio_file_name(index, result))}"


def _bars(segments: Sequence[Segment], who: str, scale: float) -> list[Bar]:
    return [
        Bar(s.start_ms * scale, max(1.0, (s.end_ms - s.start_ms) * scale), who) for s in segments
    ]


def _timeline(result: ScenarioResult, width: float) -> tuple[list[Bar], list[Marker]]:
    scale = width / max(1.0, result.log.duration_ms)
    gap = result.scenario.timing.merge_gap_ms
    bars = _bars(speech_segments(result.log.caller_frames, gap), "caller", scale)
    bars += _bars(speech_segments(result.log.agent_frames, gap), "agent", scale)
    failed_turns = {a.turn for a in result.failures}
    markers = [Marker(c.t_ms * scale, c.name, False) for c in result.log.tool_calls]
    for outcome in result.outcomes:
        if outcome.caller is not None and outcome.response_onset_ms is not None:
            markers.append(
                Marker(
                    outcome.response_onset_ms * scale,
                    f"{outcome.latency_ms:.0f} ms",
                    outcome.index in failed_turns,
                )
            )
    return bars, markers


def _design_file(name: str) -> str:
    return files("voice_agent_evals.adapters").joinpath("templates", name).read_text("utf-8")


def _design_css() -> str:
    """The site's stylesheet, inlined so the report stays one file. Its fonts resolve next to
    the report when it is served from the site; anywhere else the system fonts take over."""
    return _design_file("ink.css")


def _design_js() -> str:
    """The site's behaviour script (theme switch, copy, table sorting), inlined for the same
    reason. Escaped so it cannot close its own <script> element."""
    return _design_file("ink.js").replace("</", "<\\/")


def _environment() -> Environment:
    return Environment(
        loader=PackageLoader("voice_agent_evals.adapters", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _changes(result: ScenarioResult, diff: BaselineDiff | None) -> dict[int, TurnChange]:
    if diff is None:
        return {}
    name = result.scenario.name
    return {c.turn: c for c in diff.changes if c.scenario == name}


def render_report(
    results: Sequence[ScenarioResult],
    title: str = "Caller report",
    commit: str = "",
    diff: BaselineDiff | None = None,
    baseline_commit: str = "",
    audio_src: AudioSource = _wav_data_uri,
) -> str:
    """With `diff`, turns that differ from the baseline say how: latency moved by at least
    the threshold, or the agent said something else (the earlier transcript is shown).
    `audio_src` decides where each call's audio lives; by default it is embedded."""
    width = 960.0
    scenarios: list[dict[str, object]] = []
    for index, result in enumerate(results):
        bars, markers = _timeline(result, width)
        scenarios.append(
            {
                "result": result,
                "audio": audio_src(index, result),
                "bars": bars,
                "markers": markers,
                "width": width,
                "duration_s": result.log.duration_ms / 1000.0,
                "failed_turns": {a.turn for a in result.failures},
                "has_wer": any(a.wer is not None for a in result.assertions),
                "changes": _changes(result, diff),
                "is_new": diff is not None and result.scenario.name in diff.new_scenarios,
            }
        )
    template = _environment().get_template("report.html.j2")
    return template.render(
        title=title,
        ink_css=_design_css(),
        ink_js=_design_js(),
        scenarios=scenarios,
        passed=sum(r.passed for r in results),
        total=len(results),
        generated=dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC"),
        commit=commit,
        diff=diff,
        baseline_commit=baseline_commit,
    )


def write_report(
    path: Path,
    results: Sequence[ScenarioResult],
    commit: str = "",
    diff: BaselineDiff | None = None,
    baseline_commit: str = "",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    html = render_report(results, commit=commit, diff=diff, baseline_commit=baseline_commit)
    path.write_text(html, encoding="utf-8")


def write_report_dir(
    directory: Path,
    results: Sequence[ScenarioResult],
    commit: str = "",
    diff: BaselineDiff | None = None,
    baseline_commit: str = "",
) -> Path:
    """The same report as a folder: `index.html` links `audio/NN-<scenario>.wav`, so the HTML
    stays small however long the calls are. Returns the path of `index.html`."""
    audio = directory / AUDIO_FOLDER
    audio.mkdir(parents=True, exist_ok=True)
    for index, result in enumerate(results):
        (audio / audio_file_name(index, result)).write_bytes(call_wav(result))
    html = render_report(
        results,
        commit=commit,
        diff=diff,
        baseline_commit=baseline_commit,
        audio_src=_audio_file_src,
    )
    index_path = directory / "index.html"
    index_path.write_text(html, encoding="utf-8")
    return index_path
