"""Write a recording as a draft scenario: one WAV per caller turn and a `.call.yaml` beside them.

The draft is a starting point. Its `said` checks hold what the agent said on the recorded call,
with room for transcription differences, and its limits leave headroom over what was measured.
Someone reviews and trims it before it is committed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from voice_agent_evals.adapters.scenario_yaml import ScenarioSpec
from voice_agent_evals.adapters.wav import write_wav
from voice_agent_evals.application.record_call import Recording, TranscribedTurn
from voice_agent_evals.domain.recording import suggested_limit_ms
from voice_agent_evals.domain.text import words

NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
DRAFT_MAX_WER = 0.3
"""Word error rate the drafted `said` checks allow: a second transcription of the same reply
rarely matches the first word for word."""


class DraftExistsError(FileExistsError):
    pass


def check_name(name: str) -> str:
    if not NAME.fullmatch(name):
        raise ValueError(
            f"scenario name {name!r}: use lowercase letters, digits, '-' and '_' (at most 64)"
        )
    return name


def _turn(recorded: TranscribedTurn, audio: str) -> dict[str, Any]:
    turn = recorded.turn
    spec: dict[str, Any] = {"audio": audio, "transcript": recorded.transcript}
    after = turn.barge_in_after_ms
    if after is not None:
        stopped = turn.agent_stopped_in_ms
        spec["barge_in"] = (
            {"after_ms": round(after), "keeps_talking": True}
            if stopped is None
            else {
                "after_ms": round(after),
                "stop_within_ms": int(suggested_limit_ms(stopped, 300.0)),
            }
        )
    expect: list[dict[str, Any]] = []
    if words(recorded.reply_transcript):
        expect.append({"said": {"text": recorded.reply_transcript, "max_wer": DRAFT_MAX_WER}})
    if turn.latency_ms is not None:
        expect.append({"respond_within_ms": int(suggested_limit_ms(turn.latency_ms))})
    if expect:
        spec["expect"] = expect
    return spec


def draft_spec(recording: Recording, name: str, audio_dir: str) -> dict[str, Any]:
    """The draft scenario as plain data, in the order a person reads a scenario file."""
    spec: dict[str, Any] = {
        "version": 1,
        "name": name,
        "description": f"Recorded call, {len(recording.turns)} caller turns. Review before use.",
        "language": recording.language,
        "agent_speaks_first": recording.agent_speaks_first,
        "turns": [
            _turn(t, f"{audio_dir}/turn_{i + 1:02d}.wav") for i, t in enumerate(recording.turns)
        ],
    }
    ScenarioSpec.model_validate(spec)
    return spec


def _header(recording: Recording, source: str) -> str:
    lines = [
        f"# Drafted by `caller record` from {source} ({recording.duration_ms / 1000:.1f} s).",
        "# Check each transcript against its WAV, keep the expectations that matter, and delete",
        "# the rest before committing.",
    ]
    if recording.greeting_transcript:
        lines.append(f"# The agent opened with: {recording.greeting_transcript}")
    return "\n".join(lines) + "\n"


def write_draft(
    recording: Recording, out_dir: Path, name: str, *, source: str, overwrite: bool = False
) -> Path:
    """Write `<out_dir>/<name>.call.yaml` and its fixtures in `<out_dir>/<name>/`."""
    check_name(name)
    path = out_dir / f"{name}.call.yaml"
    audio_dir = out_dir / name
    if not overwrite and (path.exists() or audio_dir.exists()):
        raise DraftExistsError(f"{path} or {audio_dir}/ already exists; pass --force to replace")
    spec = draft_spec(recording, name, name)
    audio_dir.mkdir(parents=True, exist_ok=True)
    for i, turn in enumerate(recording.turns):
        write_wav(audio_dir / f"turn_{i + 1:02d}.wav", turn.turn.audio)
    body: str = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=100)  # pyright: ignore[reportUnknownMemberType]  # the stubs leave `width` partly untyped
    path.write_text(_header(recording, source) + body, encoding="utf-8")
    return path
