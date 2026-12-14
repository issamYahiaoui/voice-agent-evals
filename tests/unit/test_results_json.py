"""The results file round-trips and rejects anything else with a readable error."""

from pathlib import Path

import pytest

from tests.helpers import run_loopback, scenario
from voice_agent_evals.adapters.results_json import (
    BaselineFileError,
    read_baseline,
    write_results,
)


async def test_results_file_round_trips(tmp_path: Path) -> None:
    result = await run_loopback(scenario("order_status"))
    path = tmp_path / "out" / "results.json"
    write_results(path, [result], commit="abc1234")
    records, commit = read_baseline(path)
    assert commit == "abc1234"
    assert records == [result.record()]
    assert records[0].turns[0].index == -1  # the greeting is kept


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not json", "not a caller results file"),
        ('{"schema_version": "2", "scenarios": []}', "schema_version"),
        ('{"scenarios": [{"name": "a", "passed": true}]}', "scenarios.0.turns"),
        ('{"scenarios": [], "extra": 1}', "extra"),
    ],
)
def test_bad_results_files_are_rejected(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "results.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(BaselineFileError, match=message):
        read_baseline(path)


def test_a_missing_baseline_is_a_readable_error(tmp_path: Path) -> None:
    with pytest.raises(BaselineFileError, match="cannot read baseline"):
        read_baseline(tmp_path / "nope.json")
