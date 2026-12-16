"""pytest plugin: every `*.call.yaml` file is a test, and a `caller` fixture runs scenarios
from Python tests.

    pytest scenarios/ --caller-transport=loopback --caller-report=report.html
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from voice_agent_evals.adapters.report_html import write_report, write_report_dir
from voice_agent_evals.adapters.scenario_yaml import is_scenario_file, load_scenario
from voice_agent_evals.adapters.terminal_report import render
from voice_agent_evals.adapters.trajectory import to_trajectory
from voice_agent_evals.application.run_scenario import RunScenario, ScenarioResult
from voice_agent_evals.config import Settings, ToolCallsFrom, TransportName
from voice_agent_evals.domain.scenario import Scenario
from voice_agent_evals.wiring import build_runner

RESULTS = pytest.StashKey[list[ScenarioResult]]()


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("caller", "voice agent scenarios")
    group.addoption(
        "--caller-transport",
        choices=["loopback", "livekit", "pipecat", "daily"],
        default=None,
        help="transport for *.call.yaml scenarios (default: CALLER_TRANSPORT or loopback)",
    )
    group.addoption(
        "--caller-tool-calls",
        choices=["hook", "otel"],
        default=None,
        help="read tool calls from the agent's reports (hook) or its OpenTelemetry spans (otel)",
    )
    group.addoption(
        "--caller-report", default=None, help="write an HTML report of all scenarios here"
    )
    group.addoption(
        "--caller-report-dir",
        default=None,
        help="write the HTML report as a folder: index.html plus one WAV file per scenario",
    )
    group.addoption(
        "--caller-trajectories", default=None, help="write C1 trajectory JSON files here"
    )


def pytest_configure(config: pytest.Config) -> None:
    config.stash[RESULTS] = []


def _runner(config: pytest.Config) -> RunScenario:
    transport: TransportName | None = config.getoption("--caller-transport")
    tool_calls: ToolCallsFrom | None = config.getoption("--caller-tool-calls")
    return build_runner(Settings(), transport, tool_calls)


async def _run_once(runner: RunScenario, scenario: Scenario) -> ScenarioResult:
    """One scenario, then release the transport: each pytest test has its own event loop."""
    try:
        return await runner(scenario)
    finally:
        await runner.aclose()


class ScenarioFailedError(AssertionError):
    def __init__(self, result: ScenarioResult) -> None:
        super().__init__(render([result]))
        self.result = result


class ScenarioItem(pytest.Item):
    def __init__(self, *, path: Path, **kwargs: Any) -> None:
        super().__init__(**kwargs)  # pyright: ignore[reportUnknownMemberType]  # pytest's **kw is untyped
        self.scenario_path = path

    def runtest(self) -> None:
        scenario = load_scenario(self.scenario_path)
        result = asyncio.run(_run_once(_runner(self.config), scenario))
        self.config.stash[RESULTS].append(result)
        if not result.passed:
            raise ScenarioFailedError(result)

    def repr_failure(self, excinfo: pytest.ExceptionInfo[BaseException], style: Any = None) -> str:
        if isinstance(excinfo.value, ScenarioFailedError):
            return str(excinfo.value)
        return str(super().repr_failure(excinfo))

    def reportinfo(self) -> tuple[Path, int | None, str]:
        return self.scenario_path, None, f"scenario {self.name}"


class ScenarioFile(pytest.File):
    def collect(self) -> Iterator[ScenarioItem]:
        name = self.path.name.split(".call.")[0]
        # pytest's from_parent takes untyped **kw
        yield ScenarioItem.from_parent(self, name=name, path=self.path)  # pyright: ignore[reportUnknownMemberType]


def pytest_collect_file(parent: pytest.Collector, file_path: Path) -> ScenarioFile | None:
    if is_scenario_file(file_path):
        return ScenarioFile.from_parent(parent, path=file_path)  # pyright: ignore[reportUnknownMemberType]
    return None


@pytest.fixture
def caller(
    request: pytest.FixtureRequest,
) -> Callable[[str | os.PathLike[str]], Awaitable[ScenarioResult]]:
    """Run a scenario file from a test: `result = await caller("scenarios/x.call.yaml")`."""
    runner = _runner(request.config)

    async def run(path: str | os.PathLike[str]) -> ScenarioResult:
        result = await _run_once(runner, load_scenario(Path(path)))
        request.config.stash[RESULTS].append(result)
        return result

    return run


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    empty: list[ScenarioResult] = []
    results = config.stash.get(RESULTS, empty)
    if not results:
        return
    commit = os.environ.get("GITHUB_SHA", "")[:12]
    report = config.getoption("--caller-report")
    if report:
        write_report(Path(report), results, commit=commit)
    report_dir = config.getoption("--caller-report-dir")
    if report_dir:
        write_report_dir(Path(report_dir), results, commit=commit)
    folder = config.getoption("--caller-trajectories")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        for result in results:
            target = Path(folder) / f"{result.scenario.name}.trajectory.json"
            target.write_text(to_trajectory(result).model_dump_json(indent=2), encoding="utf-8")
