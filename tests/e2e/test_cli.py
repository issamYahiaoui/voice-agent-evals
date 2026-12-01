"""End to end: the CLI runs the bundled scenarios on loopback and writes every output."""

import json
from pathlib import Path

import pytest

from voice_agent_evals.cli import main


def test_cli_runs_scenarios_and_writes_report(
    tmp_path: Path, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.html"
    trajectories = tmp_path / "traj"
    code = main(
        [
            "run",
            str(scenarios_dir),
            "--transport",
            "loopback",
            "--report",
            str(report),
            "--trajectories",
            str(trajectories),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0, out
    assert "4/4 scenarios passed" in out
    assert report.read_text(encoding="utf-8").count("<section") == 4
    data = json.loads((trajectories / "order-status.trajectory.json").read_text(encoding="utf-8"))
    assert data["task_id"] == "order-status"


def test_cli_exit_codes(
    tmp_path: Path, fixtures_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", str(tmp_path)]) == 2
    failing = tmp_path / "f.call.yaml"
    failing.write_text(
        f"name: f\nturns:\n  - audio: {fixtures_dir / 'en_thanks.wav'}\n"
        "    expect:\n      - said: hi\n"
        "fake_agent:\n  replies:\n    - say: bye\n",
        encoding="utf-8",
    )
    assert main(["run", str(failing)]) == 1
    broken = tmp_path / "b.call.yaml"
    broken.write_text("name: b\n", encoding="utf-8")
    assert main(["run", str(broken)]) == 2
    assert "turns" in capsys.readouterr().err


def test_pytest_plugin_collects_scenarios(pytester: pytest.Pytester, scenarios_dir: Path) -> None:
    for name in ("order_status", "barge_in"):
        pytester.makefile(
            ".call.yaml",
            **{
                name: (scenarios_dir / f"{name}.call.yaml")
                .read_text(encoding="utf-8")
                .replace("../fixtures", str(scenarios_dir.parent / "fixtures"))
            },
        )
    pytester.makepyfile(
        test_fixture="""
async def test_with_fixture(caller):
    result = await caller("order_status.call.yaml")
    assert result.passed
"""
    )
    result = pytester.runpytest("--caller-report=r.html", "-o", "asyncio_mode=auto")
    result.assert_outcomes(passed=3)
    assert (pytester.path / "r.html").exists()
