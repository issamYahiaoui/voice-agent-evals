"""The results file: per scenario, per turn, reply latency and transcript, as JSON.

`caller run --results out/results.json` writes it; a later `caller run --baseline` reads it
back and compares. It is small on purpose (no audio, no assertions), so it can be kept as a CI
artifact or committed beside the scenarios.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.domain.baseline import ScenarioRecord, TurnRecord


class BaselineFileError(ValueError):
    """The baseline file is missing or is not a results file."""


class _Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: int = Field(ge=-1)
    latency_ms: float | None
    transcript: str


class _Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    passed: bool
    turns: list[_Turn]


class ResultsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1"] = "1"
    commit: str = ""
    scenarios: list[_Scenario]


def to_results_file(results: Sequence[ScenarioResult], commit: str = "") -> ResultsFile:
    return ResultsFile(
        commit=commit,
        scenarios=[
            _Scenario(
                name=record.name,
                passed=record.passed,
                turns=[
                    _Turn(index=t.index, latency_ms=t.latency_ms, transcript=t.transcript)
                    for t in record.turns
                ],
            )
            for record in (result.record() for result in results)
        ],
    )


def write_results(path: Path, results: Sequence[ScenarioResult], commit: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = to_results_file(results, commit).model_dump_json(indent=2)
    path.write_text(data + "\n", encoding="utf-8")


def read_baseline(path: Path) -> tuple[list[ScenarioRecord], str]:
    """The scenarios of a results file and the commit it was made at."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise BaselineFileError(f"cannot read baseline {path}: {error.strerror}") from error
    try:
        parsed = ResultsFile.model_validate_json(text)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "file"
        raise BaselineFileError(
            f"{path} is not a caller results file ({where}: {first['msg']})"
        ) from None
    records = [
        ScenarioRecord(
            s.name,
            s.passed,
            tuple(TurnRecord(t.index, t.latency_ms, t.transcript) for t in s.turns),
        )
        for s in parsed.scenarios
    ]
    return records, parsed.commit
