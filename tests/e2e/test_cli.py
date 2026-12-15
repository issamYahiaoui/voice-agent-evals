"""End to end: the CLI runs the bundled scenarios on loopback and writes every output."""

import json
from pathlib import Path

import pytest

from voice_agent_evals.adapters.scenario_yaml import load_scenario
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
    assert "6/6 scenarios passed" in out
    assert report.read_text(encoding="utf-8").count("<section") == 6
    data = json.loads((trajectories / "order-status.trajectory.json").read_text(encoding="utf-8"))
    assert data["task_id"] == "order-status"


def test_cli_jobs_give_the_same_report_as_one_at_a_time(
    tmp_path: Path, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    outputs: list[str] = []
    for jobs in ("1", "4"):
        code = main(["run", str(scenarios_dir), "-j", jobs, "--trajectories", str(tmp_path / jobs)])
        assert code == 0
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1]  # same scenarios, turns and latencies, in the same order
    for path in (tmp_path / "1").iterdir():
        one = json.loads(path.read_text(encoding="utf-8"))
        four = json.loads((tmp_path / "4" / path.name).read_text(encoding="utf-8"))
        assert {**four, "run_id": ""} == {**one, "run_id": ""}  # run ids are unique per run


def test_cli_compares_a_run_with_a_baseline(
    tmp_path: Path, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    results = tmp_path / "results.json"
    assert main(["run", str(scenarios_dir), "--results", str(results)]) == 0
    capsys.readouterr()
    data = json.loads(results.read_text(encoding="utf-8"))
    order = next(s for s in data["scenarios"] if s["name"] == "order-status")
    turn = next(t for t in order["turns"] if t["index"] == 0)
    turn["latency_ms"] -= 300
    turn["transcript"] = "an older reply"
    results.write_text(json.dumps(data), encoding="utf-8")

    report = tmp_path / "report.html"
    args = ["run", str(scenarios_dir), "--baseline", str(results), "--report", str(report)]
    assert main(args) == 0  # a change is reported, not a failure
    out = capsys.readouterr().out
    assert "~ latency +300 ms vs baseline" in out
    assert "~ was: an older reply" in out
    assert "baseline: changed turns: 1 slower, 1 with a changed transcript" in out
    assert "was: an older reply" in report.read_text(encoding="utf-8")

    args = [*args[:4], "--latency-threshold", "400"]
    assert main(args) == 0
    assert "baseline: changed turns: 1 with a changed transcript" in capsys.readouterr().out


def test_cli_rejects_a_bad_baseline(
    tmp_path: Path, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("[]", encoding="utf-8")
    assert main(["run", str(scenarios_dir), "--baseline", str(bad)]) == 2
    assert "not a caller results file" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["run", str(scenarios_dir), "--latency-threshold", "-5"])


@pytest.mark.parametrize("jobs", ["0", "-2", "many"])
def test_cli_rejects_a_bad_job_count(
    jobs: str, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["run", str(scenarios_dir), "--jobs", jobs])
    assert exit_info.value.code == 2
    assert "--jobs" in capsys.readouterr().err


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
    result = pytester.runpytest(
        "--caller-report=r.html", "--caller-report-dir=r", "-o", "asyncio_mode=auto"
    )
    result.assert_outcomes(passed=3)
    assert (pytester.path / "r.html").exists()
    assert len(list((pytester.path / "r" / "audio").glob("*.wav"))) == 3


def test_cli_sends_telemetry_to_the_collector(
    scenarios_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest

    received: dict[str, list[bytes]] = {"/v1/logs": [], "/v1/traces": []}

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.setdefault(self.path, []).append(body)
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return None

    server = HTTPServer(("127.0.0.1", 0), Collector)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("CALLER_OTEL", "auto")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
    try:
        code = main(["run", str(scenarios_dir / "order_status.call.yaml"), "--commit", "e2e1"])
    finally:
        server.shutdown()
    assert code == 0, capsys.readouterr().out
    assert received["/v1/traces"]
    events: list[dict[str, str | float | int]] = []
    for body in received["/v1/logs"]:
        request = ExportLogsServiceRequest.FromString(body)
        for resource_logs in request.resource_logs:
            for scope_logs in resource_logs.scope_logs:
                for record in scope_logs.log_records:
                    attributes = {a.key: a.value for a in record.attributes}
                    events.append(
                        {
                            "event": record.event_name,
                            "label": attributes["gen_ai.evaluation.score.label"].string_value
                            if "gen_ai.evaluation.score.label" in attributes
                            else "",
                            "commit": attributes["vcs.ref.head.revision"].string_value,
                        }
                    )
    evaluations = [e for e in events if e["event"] == "gen_ai.evaluation.result"]
    assert len(evaluations) == 10
    assert {e["label"] for e in evaluations} == {"pass"}
    assert {e["commit"] for e in events} == {"e2e1"}


def test_cli_records_a_loopback_call_into_a_draft_that_loads(
    tmp_path: Path, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = scenarios_dir / "order_status.call.yaml"
    args = ["record", "--transport", "loopback", "--from", str(source), "--name", "drafted"]
    code = main([*args, "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "agent:  order 42 ships today and arrives friday." in out
    assert "(2 turns)" in out
    drafted = load_scenario(tmp_path / "drafted.call.yaml")
    assert [t.audio_path for t in drafted.turns] == [
        str(tmp_path / "drafted" / "turn_01.wav"),
        str(tmp_path / "drafted" / "turn_02.wav"),
    ]
    assert main([*args, "--out", str(tmp_path)]) == 2
    assert "--force" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--transport", "livekit"], "needs --room"),
        (["--transport", "loopback"], "needs --from"),
    ],
)
def test_cli_record_explains_missing_options(
    args: list[str], message: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["record", *args, "--name", "x", "--out", str(tmp_path)]) == 2
    assert message in capsys.readouterr().err


def test_cli_writes_a_report_folder(
    tmp_path: Path, scenarios_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "report"
    code = main(["run", str(scenarios_dir), "--transport", "loopback", "--report-dir", str(folder)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"report: {folder / 'index.html'}" in out
    html = (folder / "index.html").read_text(encoding="utf-8")
    assert html.count("<section") == 6
    assert "data:audio" not in html
    assert len(list((folder / "audio").glob("*.wav"))) == 6
