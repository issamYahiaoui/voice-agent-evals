"""Entry point for the in-browser playground: run one scenario's YAML on the loopback transport.

The playground page runs this module under Pyodide. It is a transport layer like the CLI: it
writes the visitor's YAML next to the bundled fixtures, loads it with the same loader, runs it
with the same runner, and maps the result to JSON for the page. Nothing here is browser-only,
so the tests run it on CPython.
"""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

from pydantic import BaseModel

from voice_agent_evals.adapters.report_html import render_report
from voice_agent_evals.adapters.scenario_yaml import ScenarioFileError, load_scenario
from voice_agent_evals.adapters.terminal_report import render
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.config import Settings
from voice_agent_evals.domain.scenario import Scenario
from voice_agent_evals.wiring import build_runner

MAX_YAML_BYTES = 20_000
"""Scenario files in this repo are under 2 KB; anything far larger is a mistake."""

SCENARIO_FILE = "scenarios/playground.call.yaml"


class AssertionOut(BaseModel):
    turn: str
    kind: str
    passed: bool
    message: str


class TurnOut(BaseModel):
    turn: str
    latency_ms: float | None
    said: str
    tools: list[str]
    stopped_in_ms: float | None
    wer: float | None = None


class PlaygroundResult(BaseModel):
    ok: bool
    error: str = ""
    name: str = ""
    passed: bool = False
    call_ms: float = 0.0
    wall_ms: float = 0.0
    assertions: list[AssertionOut] = []
    turns: list[TurnOut] = []
    terminal: str = ""
    report_html: str = ""


def _label(index: int) -> str:
    return "greeting" if index < 0 else f"turn {index + 1}"


def _to_output(result: ScenarioResult) -> PlaygroundResult:
    return PlaygroundResult(
        ok=True,
        name=result.scenario.name,
        passed=result.passed,
        call_ms=result.log.duration_ms,
        wall_ms=result.wall_time_ms,
        assertions=[
            AssertionOut(turn=_label(a.turn), kind=a.kind, passed=a.passed, message=a.message)
            for a in result.assertions
        ],
        turns=[
            TurnOut(
                turn=_label(o.index),
                latency_ms=o.latency_ms,
                said=o.transcript,
                tools=[c.name for c in o.tool_calls],
                stopped_in_ms=result.stopped_in_ms(o),
                wer=result.wer(o),
            )
            for o in result.outcomes
        ],
        terminal=render([result], color=False),
        report_html=render_report([result], title=f"Caller playground: {result.scenario.name}"),
    )


def _error(message: str) -> str:
    return PlaygroundResult(ok=False, error=message).model_dump_json()


def _load(text: str, root: str) -> Scenario:
    """Save the YAML next to the fixtures and load it with the same loader the CLI uses."""
    base = Path(root).resolve()
    path = base / SCENARIO_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        return load_scenario(path)
    except ScenarioFileError as error:
        message = str(error).replace(str(path), "scenario").replace(f"{base}/", "")
        raise ScenarioFileError(message) from error


async def run_yaml(text: str, root: str) -> str:
    """Run the scenario in `text` on loopback and return a `PlaygroundResult` as JSON.

    `root` holds `fixtures/audio/`; the YAML is saved as `root/scenarios/playground.call.yaml`
    so the bundled scenarios' relative audio paths (`../fixtures/audio/...`) resolve.
    """
    if len(text.encode("utf-8")) > MAX_YAML_BYTES:
        return _error(f"the scenario is larger than {MAX_YAML_BYTES // 1000} KB")
    settings = Settings(transport="loopback", stt="tone", judge="keyword", otel="off")
    try:
        scenario = _load(text, root)
        started = time.perf_counter()
        result = await build_runner(settings, "loopback")(scenario)
    except (ScenarioFileError, TransportError) as error:
        return _error(str(error))
    except (ValueError, OSError, EOFError) as error:
        # A fixture that is not a readable 16-bit WAV, or a regex that does not compile.
        return _error(f"{type(error).__name__}: {error}")
    result = replace(result, wall_time_ms=1000 * (time.perf_counter() - started))
    return _to_output(result).model_dump_json()
