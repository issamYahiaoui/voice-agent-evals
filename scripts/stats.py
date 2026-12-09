"""Generate the README "By the numbers" table. Numbers come from tools, never by hand.

    uv run python scripts/stats.py --write   # measure, update bench/stats.json and README.md
    uv run python scripts/stats.py --check   # CI: fail if README or stats.json is out of date

Deterministic numbers (lines of code, test count, dependencies) are re-measured by --check.
Run-dependent numbers (coverage, suite wall time, image size) are measured by --write and kept
in bench/stats.json; the benchmark rows come from bench/results.json (`make bench`).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
STATS = ROOT / "bench" / "stats.json"
RESULTS = ROOT / "bench" / "results.json"
START, END = "<!-- STATS:START -->", "<!-- STATS:END -->"
HEAD_START, HEAD_END = "<!-- HEADLINE:START -->", "<!-- HEADLINE:END -->"
IMAGE = "voice-agent-evals:stats"


def run(*cmd: str) -> str:
    return subprocess.check_output(cmd, cwd=ROOT, text=True)


def scc_code_lines(*paths: str) -> dict[str, int]:
    binary = shutil.which("scc") or str(Path.home() / "go" / "bin" / "scc")
    data: list[dict[str, Any]] = json.loads(run(binary, "--format", "json", "--no-cocomo", *paths))
    return {str(lang["Name"]): int(lang["Code"]) for lang in data}


def test_count() -> int:
    out = run(sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:randomly")
    match = re.search(r"(\d+) tests? collected", out)
    if match is None:
        raise SystemExit(f"could not count tests:\n{out[-500:]}")
    return int(match.group(1))


def runtime_dependencies() -> int:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return len(project["dependencies"])


def deterministic() -> dict[str, Any]:
    return {
        "source_lines": scc_code_lines("src"),
        "test_lines": scc_code_lines("tests"),
        "tests": test_count(),
        "runtime_dependencies": runtime_dependencies(),
    }


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    probe = subprocess.run(["docker", "info"], capture_output=True, check=False)
    return probe.returncode == 0


def measured() -> dict[str, Any]:
    # coverage run, not pytest-cov: the pytest plugin entry point imports the package
    # before pytest-cov starts, which would hide module-level lines.
    started = time.perf_counter()
    subprocess.run(
        [sys.executable, "-m", "coverage", "run", "-m", "pytest", "-q"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    wall = time.perf_counter() - started
    subprocess.run(
        [sys.executable, "-m", "coverage", "json", "-q", "-o", "out/coverage.json"],
        cwd=ROOT,
        check=True,
    )
    coverage = json.loads((ROOT / "out" / "coverage.json").read_text())["totals"]["percent_covered"]
    values: dict[str, Any] = {
        "coverage_percent": round(coverage, 1),
        "suite_seconds": round(wall, 1),
    }
    if docker_available():
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, "."],
            cwd=ROOT,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        size = int(run("docker", "image", "inspect", IMAGE, "--format", "{{.Size}}").strip())
        values["image_mb"] = round(size / 1_000_000, 1)
    elif STATS.exists() and "image_mb" in (previous := json.loads(STATS.read_text())):
        values["image_mb"] = previous["image_mb"]  # no Docker here: keep the last measurement
    return values


def _p(entry: dict[str, Any]) -> str:
    return f"p50 {entry['p50']} ms, p95 {entry['p95']} ms"


def table(stats: dict[str, Any], bench: dict[str, Any] | None) -> str:
    src, tests = stats["source_lines"], stats["test_lines"]
    other = ", ".join(f"{n} {lang}" for lang, n in sorted(src.items()) if lang != "Python")
    code = f"{src.get('Python', 0):,} lines of Python" + (f" (+ {other})" if other else "")
    suite = (
        f"{stats['tests']} ({stats['coverage_percent']}% line coverage, "
        f"suite runs in {stats['suite_seconds']} s)"
    )
    rows = [
        ("Library code", code, "`scc src`"),
        ("Test code", f"{tests.get('Python', 0):,} lines of Python", "`scc tests`"),
        ("Tests", suite, "`coverage run -m pytest`, all extras installed, no keys or servers"),
        (
            "Runtime dependencies",
            f"{stats['runtime_dependencies']} direct",
            "`[project].dependencies`",
        ),
    ]
    if "image_mb" in stats:
        rows.append(("Docker image", f"{stats['image_mb']} MB", "`docker image inspect`"))
    if bench:
        m, b = bench["machine"], bench["benchmarks"]
        where = f"{m['cpu']}, {m['cpus']} CPUs, commit `{bench['commit']}`, {bench['date']}"
        delay = f"a known {bench['known_delay_ms']:.0f} ms reply delay"
        run_time = b["scenario_run_time_ms"]
        rows.append(
            (
                "Scenario run time",
                _p(run_time),
                f"19 s two-turn call on loopback, {run_time['runs']} runs; {where}",
            )
        )
        loop = b["latency_error_loopback_ms"]
        rows.append(
            (
                "Latency measurement error, loopback",
                _p(loop),
                f"measured minus {delay}, monotonic clock, {loop['runs']} runs",
            )
        )
        if "latency_error_pipecat_ms" in b:
            pipe = b["latency_error_pipecat_ms"]
            rows.append(
                (
                    "Latency measurement error, Pipecat",
                    _p(pipe),
                    f"same, through a Pipecat websocket bot on localhost, {pipe['runs']} runs",
                )
            )
        rows += _suite_rows(bench)
    lines = ["| | Number | How it was measured |", "|---|---|---|"]
    lines += [f"| {a} | {b} | {c} |" for a, b, c in rows]
    lines.append("")
    lines.append(
        "Regenerate with `make bench stats`; CI fails if this table is out of date. "
        "Raw results: [`bench/results.json`](bench/results.json)."
    )
    return "\n".join(lines)


def _suite_rows(bench: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Suite wall time placed one call at a time and `-j N` at a time, per transport."""
    b, calls = bench["benchmarks"], bench.get("suite_calls")
    rows: list[tuple[str, str, str]] = []
    for transport, label in (("loopback", "loopback, monotonic clock"), ("pipecat", "Pipecat bot")):
        one, many = b.get(f"suite_wall_time_{transport}_j1_ms"), None
        if calls is not None:
            many = b.get(f"suite_wall_time_{transport}_j{calls}_ms")
        if one is None or many is None:
            continue
        rows.append(
            (
                f"Suite wall time, {label}",
                f"`-j 1`: p50 {one['p50'] / 1000:.2f} s; `-j {calls}`: p50 "
                f"{many['p50'] / 1000:.2f} s, p95 {many['p95'] / 1000:.2f} s",
                f"{calls} calls of a 4 s scenario, {many['runs']} runs each",
            )
        )
    return rows


def _suite_sentence(bench: dict[str, Any]) -> str:
    b, calls = bench["benchmarks"], bench.get("suite_calls")
    one = b.get("suite_wall_time_pipecat_j1_ms")
    many = b.get(f"suite_wall_time_pipecat_j{calls}_ms") if calls else None
    if one is None or many is None:
        return ""
    return (
        f" Against a Pipecat bot, `caller run -j {calls}` places {calls} calls in "
        f"{many['p50'] / 1000:.1f} s instead of {one['p50'] / 1000:.1f} s."
    )


def headline(bench: dict[str, Any] | None) -> str:
    if bench is None:
        return "Run `make bench` to measure."
    b, m = bench["benchmarks"], bench["machine"]
    loop = abs(b["latency_error_loopback_ms"]["p95"])
    first = (
        f"**Reply latency is measured to within {loop:.1f} ms (p95)** of a known "
        f"{bench['known_delay_ms']:.0f} ms delay on loopback"
    )
    if "latency_error_pipecat_ms" in b:
        pipe = abs(b["latency_error_pipecat_ms"]["p95"])
        first += (
            f", and to within {pipe:.1f} ms through a real Pipecat websocket bot, where the "
            "difference includes the real transport delay"
        )
    run_time = b["scenario_run_time_ms"]
    return "\n".join(
        [
            first + ".",
            f"A 19 s two-turn scenario runs in {run_time['p50']:.0f} ms (p50) on loopback, because "
            "the fake agent runs on virtual time." + _suite_sentence(bench),
            "",
            f"Reproduce: `make bench` ({run_time['runs']} measured runs after "
            f"{bench['warmup_runs']} warm-up runs; {m['cpu']}, "
            f"commit `{bench['commit']}`, {bench['date']}).",
        ]
    )


def _replace(text: str, start: str, end: str, block: str) -> str:
    if start not in text or end not in text:
        raise SystemExit(f"README.md needs {start} and {end} markers")
    head, rest = text.split(start, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{start}\n{block}\n{end}{tail}"


def render_readme(text: str, block: str, bench: dict[str, Any] | None = None) -> str:
    return _replace(_replace(text, START, END, block), HEAD_START, HEAD_END, headline(bench))


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    bench = json.loads(RESULTS.read_text()) if RESULTS.exists() else None
    if args.write:
        stats = {**deterministic(), **measured()}
        STATS.parent.mkdir(exist_ok=True)
        STATS.write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        README.write_text(
            render_readme(README.read_text(encoding="utf-8"), table(stats, bench), bench),
            encoding="utf-8",
        )
        print(table(stats, bench))
        return 0
    stats = json.loads(STATS.read_text())
    fresh = deterministic()
    stale = {k: (stats.get(k), v) for k, v in fresh.items() if stats.get(k) != v}
    expected = render_readme(README.read_text(encoding="utf-8"), table(stats, bench), bench)
    if stale or expected != README.read_text(encoding="utf-8"):
        for key, (old, new) in stale.items():
            print(f"stale: {key}: recorded {old}, measured {new}", file=sys.stderr)
        print("README 'By the numbers' is out of date: run `make bench stats`", file=sys.stderr)
        return 1
    print("README numbers are up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
