"""The playground entry point, run on CPython exactly as the browser runs it under Pyodide."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from voice_agent_evals.playground import MAX_YAML_BYTES, run_yaml

ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def root(tmp_path: Path, fixtures_dir: Path) -> Path:
    shutil.copytree(fixtures_dir, tmp_path / "fixtures" / "audio")
    return tmp_path


async def run(text: str, root: Path) -> dict[str, Any]:
    return json.loads(await run_yaml(text, str(root)))


def scenario_text(name: str) -> str:
    return (ROOT / "scenarios" / f"{name}.call.yaml").read_text(encoding="utf-8")


async def test_bundled_scenario_passes_with_report_and_turns(root: Path) -> None:
    out = await run(scenario_text("order_status"), root)
    assert out["ok"]
    assert out["passed"]
    assert out["name"] == "order-status"
    assert len(out["assertions"]) == 10
    assert out["turns"][1]["wer"] == pytest.approx(0.4)
    assert out["turns"][2]["wer"] is None
    assert [t["turn"] for t in out["turns"]] == ["greeting", "turn 1", "turn 2"]
    assert out["turns"][1]["tools"] == ["lookup_order"]
    assert out["turns"][1]["latency_ms"] == pytest.approx(1000, abs=60)
    assert "1/1 scenarios passed" in out["terminal"]
    assert "data:audio/wav;base64," in out["report_html"]


async def test_edited_limits_fail(root: Path) -> None:
    slow = scenario_text("order_status").replace(
        "respond_within_ms: 1500", "respond_within_ms: 600"
    )
    out = await run(slow, root)
    assert out["ok"]
    assert not out["passed"]
    [failed] = [a for a in out["assertions"] if not a["passed"]]
    assert failed["kind"] == "respond_within_ms"
    assert "limit 600 ms" in failed["message"]

    strict = scenario_text("barge_in").replace("stop_within_ms: 400", "stop_within_ms: 50")
    out = await run(strict, root)
    assert [a["kind"] for a in out["assertions"] if not a["passed"]] == ["barge_in"]


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("turns: [", "while parsing"),
        ("name: x\nturns: []\n", "turns"),
        ("name: x\nturns:\n  - audio: ../fixtures/audio/missing.wav\n", "audio fixture not found"),
        ("name: x\nturns:\n  - audio: ../fixtures/audio/en_thanks.wav\n", "no fake_agent script"),
        ("x" * (MAX_YAML_BYTES + 1), "larger than"),
    ],
)
async def test_bad_input_returns_a_readable_error(root: Path, text: str, error: str) -> None:
    out = await run(text, root)
    assert not out["ok"]
    assert error in out["error"]
    assert str(root) not in out["error"]


async def test_a_tighter_word_error_rate_fails(root: Path) -> None:
    strict = scenario_text("order_status").replace("max_wer: 0.4", "max_wer: 0.2")
    out = await run(strict, root)
    [failed] = [a for a in out["assertions"] if not a["passed"]]
    assert failed["kind"] == "said"
    assert "WER 0.40" in failed["message"]
