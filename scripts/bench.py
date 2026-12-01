"""Benchmark: scenario run time, and the error of the caller's latency measurement against a
fake agent whose reply delay is known.

Rules (STANDARDS 4.13): warm-up runs, at least 30 measured runs, monotonic clock, fakes with a
known fixed delay, raw results committed as JSON. Writes bench/results.json.

    uv run python scripts/bench.py [--runs 30] [--skip-pipecat]
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import json
import os
import platform
import statistics
import subprocess
import sys
import time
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


async def pipecat_errors(scenario: Scenario, runs: int) -> list[float]:
    import socket

    from examples.pipecat_bot.bot import build_worker
    from pipecat.workers.runner import WorkerRunner

    from voice_agent_evals.adapters.pipecat_transport import PipecatTransport

    assert scenario.fake_agent is not None
    known = ENDPOINT_SILENCE_MS + scenario.fake_agent.replies[0].delay_ms
    errors: list[float] = []
    for i in range(WARMUP + runs):
        # The sample bot serves one call per pipeline, like a real single-client bot.
        with socket.socket() as s:
            s.bind(("localhost", 0))
            port = int(s.getsockname()[1])
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(build_worker(scenario.fake_agent, port=port))
        task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.5)
        result = await RunScenario(
            PipecatTransport(f"ws://localhost:{port}"), ToneSpeechToText(), KeywordJudge()
        )(scenario)
        await runner.cancel()
        with contextlib.suppress(asyncio.CancelledError, TimeoutError):
            await asyncio.wait_for(task, 5)
        latency = result.outcomes[1].latency_ms
        if latency is None:
            raise RuntimeError(f"pipecat run {i}: the bot did not reply")
        if i >= WARMUP:
            errors.append(latency - known)
    return errors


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
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for name, data in results["benchmarks"].items():
        print(
            f"{name:<30} p50 {data['p50']:>8} ms   p95 {data['p95']:>8} ms   ({data['runs']} runs)"
        )


if __name__ == "__main__":
    asyncio.run(main())
