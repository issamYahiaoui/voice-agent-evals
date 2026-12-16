"""`caller run <path>`: run scenarios, print a terminal report, optionally write HTML and a
results file, optionally compare with an earlier results file. `caller record`: see
`cli_record`."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from voice_agent_evals import cli_record
from voice_agent_evals.adapters.report_html import write_report, write_report_dir
from voice_agent_evals.adapters.results_json import BaselineFileError, read_baseline, write_results
from voice_agent_evals.adapters.scenario_yaml import (
    ScenarioFileError,
    find_scenarios,
    load_scenario,
)
from voice_agent_evals.adapters.terminal_report import render
from voice_agent_evals.adapters.trajectory import to_trajectory
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.application.run_suite import RunSuite
from voice_agent_evals.application.telemetry import Telemetry
from voice_agent_evals.config import Settings
from voice_agent_evals.domain.baseline import BaselineDiff, ScenarioRecord, compare
from voice_agent_evals.wiring import ConfigError, build_runner, build_telemetry


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def _milliseconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected milliseconds, got {text!r}") from None
    if not value >= 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, got {text}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="caller", description="Regression tests for voice agents."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run scenario files (*.call.yaml)")
    run.add_argument("paths", nargs="+", type=Path, help="scenario files or directories")
    run.add_argument(
        "--transport",
        choices=["loopback", "livekit", "pipecat", "daily"],
        help="overrides CALLER_TRANSPORT",
    )
    run.add_argument(
        "--tool-calls",
        choices=["hook", "otel"],
        help="where tool calls come from: the agent's reports (hook) or its OpenTelemetry "
        "execute_tool spans sent to the caller over OTLP/HTTP (otel). Overrides CALLER_TOOL_CALLS",
    )
    run.add_argument(
        "-j",
        "--jobs",
        type=_positive_int,
        default=1,
        help="calls to place at once (default 1). Results and their order do not change",
    )
    run.add_argument("--report", type=Path, help="write a self-contained HTML report here")
    run.add_argument(
        "--report-dir",
        type=Path,
        help="write the HTML report as a folder here: index.html plus one WAV file per "
        "scenario, for suites too large for one file",
    )
    run.add_argument(
        "--trajectories", type=Path, help="write one C1 trajectory JSON per scenario here"
    )
    run.add_argument(
        "--results",
        type=Path,
        help="write per-turn latencies and transcripts as JSON here, to compare a later run with",
    )
    run.add_argument(
        "--baseline",
        type=Path,
        help="a results file from an earlier run: mark turns whose latency or transcript changed",
    )
    run.add_argument(
        "--latency-threshold",
        type=_milliseconds,
        default=100.0,
        metavar="MS",
        help="with --baseline, the latency change in ms that counts as a change (default 100)",
    )
    run.add_argument(
        "--commit",
        default="",
        help="commit id for the HTML report and telemetry (default: CALLER_COMMIT or GITHUB_SHA)",
    )
    run.add_argument(
        "--agent",
        default="",
        help="agent name on telemetry spans (default: the transport name)",
    )
    cli_record.add_parser(sub)
    return parser


async def _run(
    args: argparse.Namespace, settings: Settings, telemetry: Telemetry
) -> list[ScenarioResult]:
    scenarios = [load_scenario(path) for root in args.paths for path in find_scenarios(root)]
    runner = build_runner(settings, args.transport, args.tool_calls)
    try:
        return await RunSuite(runner, args.jobs)(scenarios, on_result=telemetry.record)
    finally:
        await runner.aclose()


def _run_with_telemetry(args: argparse.Namespace, settings: Settings) -> list[ScenarioResult]:
    telemetry = build_telemetry(
        settings, commit=args.commit, agent=args.agent or args.transport or settings.transport
    )
    try:
        return asyncio.run(_run(args, settings, telemetry))
    finally:
        telemetry.shutdown()


def _compare(
    results: list[ScenarioResult], baseline: list[ScenarioRecord] | None, threshold_ms: float
) -> BaselineDiff | None:
    if baseline is None:
        return None
    return compare([r.record() for r in results], baseline, threshold_ms)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "record":
        return cli_record.run(args)
    settings = Settings()
    args.commit = args.commit or settings.commit
    try:
        baseline, baseline_commit = read_baseline(args.baseline) if args.baseline else (None, "")
        results = _run_with_telemetry(args, settings)
    except (ScenarioFileError, TransportError, ConfigError, BaselineFileError) as error:
        print(f"caller: {error}", file=sys.stderr)
        return 2
    if not results:
        print("caller: no *.call.yaml scenarios found", file=sys.stderr)
        return 2
    diff = _compare(results, baseline, args.latency_threshold)
    print(render(results, color=sys.stdout.isatty(), diff=diff))
    if args.report:
        write_report(
            args.report, results, commit=args.commit, diff=diff, baseline_commit=baseline_commit
        )
        print(f"report: {args.report}")
    if args.report_dir:
        index = write_report_dir(
            args.report_dir, results, commit=args.commit, diff=diff, baseline_commit=baseline_commit
        )
        print(f"report: {index}")
    if args.results:
        write_results(args.results, results, commit=args.commit)
        print(f"results: {args.results}")
    if args.trajectories:
        args.trajectories.mkdir(parents=True, exist_ok=True)
        for result in results:
            path = args.trajectories / f"{result.scenario.name}.trajectory.json"
            path.write_text(to_trajectory(result).model_dump_json(indent=2), encoding="utf-8")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
