"""Benchmark: scenario run time, the error of the caller's latency measurement against a
fake agent whose reply delay is known, and the wall time of a suite placed one call at a time
against four at a time (`caller run -j 4`).

Rules: warm-up runs, at least 30 measured runs, monotonic clock, fakes with a
known fixed delay, raw results committed as JSON. Writes bench/results.json.

    uv run python scripts/bench.py [--runs 30] [--skip-pipecat] [--skip-suites]
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from voice_agent_evals.adapters.fake_agent import ENDPOINT_SILENCE_MS  # noqa: E402
from voice_agent_evals.adapters.fake_judge import KeywordJudge  # noqa: E402
from voice_agent_evals.adapters.loopback import LoopbackTransport  # noqa: E402
from voice_agent_evals.adapters.scenario_yaml import load_scenario  # noqa: E402
from voice_agent_evals.adapters.tone_speech import ToneSpeechToText  # noqa: E402
from voice_agent_evals.application.ports import Transport  # noqa: E402
from voice_agent_evals.application.run_scenario import RunScenario  # noqa: E402
from voice_agent_evals.application.run_suite import RunSuite  # noqa: E402
from voice_agent_evals.domain.scenario import Scenario  # noqa: E402

WARMUP = int(os.environ.get("BENCH_WARMUP", "3"))


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    k = (len(ordered) - 1) * q
    low, high = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (k - low)


def summary(values: list[float]) -> dict[str, float]:
    return {
        "p50": round(percentile(values, 0.5), 2),
        "p95": round(percentile(values, 0.95), 2),
        "mean": round(statistics.fmean(values), 2),
        "runs": len(values),
    }


async def run_times(scenario: Scenario, runs: int) -> list[float]:
    runner = RunScenario(LoopbackTransport(), ToneSpeechToText(), KeywordJudge())
    for _ in range(WARMUP):
        await runner(scenario)
    times: list[float] = []
    for _ in range(runs):
        start = time.perf_counter()
        result = await runner(scenario)
        times.append(1000 * (time.perf_counter() - start))
        assert result.passed, result.failures
    return times


async def latency_errors(transport: Transport, scenario: Scenario, runs: int) -> list[float]:
    assert scenario.fake_agent is not None
    known = ENDPOINT_SILENCE_MS + scenario.fake_agent.replies[0].delay_ms
    runner = RunScenario(transport, ToneSpeechToText(), KeywordJudge())
    errors: list[float] = []
    for i in range(WARMUP + runs):
        result = await runner(scenario)
        latency = result.outcomes[1].latency_ms
        if latency is None:
            raise RuntimeError(f"run {i}: the fake agent did not reply")
        if i >= WARMUP:
            errors.append(latency - known)
    return errors


@asynccontextmanager
async def pipecat_bot(scenario: Scenario) -> AsyncGenerator[Transport]:
    """The sample Pipecat bot on a free localhost port, one pipeline per call."""
    import socket

    from examples.pipecat_bot.bot import running

    from voice_agent_evals.adapters.pipecat_transport import PipecatTransport

    assert scenario.fake_agent is not None
    with socket.socket() as s:
        s.bind(("localhost", 0))
        port = int(s.getsockname()[1])
    async with running(scenario.fake_agent, port) as url:
        yield PipecatTransport(url)


async def pipecat_errors(scenario: Scenario, runs: int) -> list[float]:
    async with pipecat_bot(scenario) as transport:
        return await latency_errors(transport, scenario, runs)


SUITE_CALLS = 4


async def suite_times(
    transport: Transport, scenario: Scenario, jobs: int, runs: int
) -> list[float]:
    """Wall time of a suite of SUITE_CALLS calls, placed `jobs` at a time."""
    suite = RunSuite(RunScenario(transport, ToneSpeechToText(), KeywordJudge()), jobs)
    times: list[float] = []
    for i in range(WARMUP + runs):
        start = time.perf_counter()
        results = await suite([scenario] * SUITE_CALLS)
        elapsed = 1000 * (time.perf_counter() - start)
        if not all(r.passed for r in results):
            raise RuntimeError(f"suite run {i} with -j {jobs}: a call failed")
        if i >= WARMUP:
            times.append(elapsed)
    return times


async def suite_benchmarks(scenario: Scenario, runs: int, pipecat: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for jobs in (1, SUITE_CALLS):
        raw = await suite_times(LoopbackTransport(realtime=True), scenario, jobs, runs)
        out[f"suite_wall_time_loopback_j{jobs}_ms"] = {
            "what": f"wall time of {SUITE_CALLS} calls of bench/known_delay.call.yaml, "
            f"-j {jobs}, loopback on the monotonic clock",
            **summary(raw),
            "raw": [round(v, 3) for v in raw],
        }
    if pipecat:
        async with pipecat_bot(scenario) as transport:
            for jobs in (1, SUITE_CALLS):
                raw = await suite_times(transport, scenario, jobs, runs)
                out[f"suite_wall_time_pipecat_j{jobs}_ms"] = {
                    "what": f"wall time of {SUITE_CALLS} calls of bench/known_delay.call.yaml, "
                    f"-j {jobs}, Pipecat websocket bot on localhost",
                    **summary(raw),
                    "raw": [round(v, 3) for v in raw],
                }
    return out


def machine() -> dict[str, Any]:
    cpu = platform.processor() or platform.machine()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "cpu": cpu,
        "cpus": os.cpu_count(),
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
    }


def commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--skip-pipecat", action="store_true")
    parser.add_argument("--skip-suites", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "bench" / "results.json")
    args = parser.parse_args()
    if args.runs < 30:
        print("note: fewer than 30 runs is not a valid benchmark", file=sys.stderr)

    order_status = load_scenario(ROOT / "scenarios" / "order_status.call.yaml")
    known_delay = load_scenario(ROOT / "bench" / "known_delay.call.yaml")
    results: dict[str, Any] = {
        "commit": commit(),
        "date": dt.datetime.now(dt.UTC).strftime("%Y-%m-%d"),
        "machine": machine(),
        "warmup_runs": WARMUP,
        "known_delay_ms": ENDPOINT_SILENCE_MS
        + (known_delay.fake_agent.replies[0].delay_ms if known_delay.fake_agent else 0),
        "benchmarks": {},
    }
    raw = await run_times(order_status, args.runs)
    results["benchmarks"]["scenario_run_time_ms"] = {
        "what": "wall time to run scenarios/order_status.call.yaml (19 s, 2 turns) on loopback",
        **summary(raw),
        "raw": [round(v, 3) for v in raw],
    }
    raw = await latency_errors(LoopbackTransport(realtime=True), known_delay, args.runs)
    results["benchmarks"]["latency_error_loopback_ms"] = {
        "what": "measured minus scripted reply latency, loopback on the monotonic clock",
        **summary(raw),
        "raw": [round(v, 3) for v in raw],
    }
    if not args.skip_pipecat:
        raw = await pipecat_errors(known_delay, args.runs)
        results["benchmarks"]["latency_error_pipecat_ms"] = {
            "what": "measured minus scripted reply latency, Pipecat websocket bot on localhost",
            **summary(raw),
            "raw": [round(v, 3) for v in raw],
        }
    if not args.skip_suites:
        results["suite_calls"] = SUITE_CALLS
        results["benchmarks"].update(
            await suite_benchmarks(known_delay, args.runs, pipecat=not args.skip_pipecat)
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for name, data in results["benchmarks"].items():
        print(
            f"{name:<34} p50 {data['p50']:>8} ms   p95 {data['p95']:>8} ms   ({data['runs']} runs)"
        )


if __name__ == "__main__":
    asyncio.run(main())
