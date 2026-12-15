"""The report as a folder: index.html links one WAV file per scenario instead of embedding it."""

import wave
from dataclasses import replace
from pathlib import Path

from tests.helpers import run_loopback, scenario
from voice_agent_evals.adapters.report_html import (
    audio_file_name,
    render_report,
    write_report_dir,
)


async def test_report_dir_writes_index_and_one_wav_per_scenario(tmp_path: Path) -> None:
    results = [await run_loopback(scenario(n)) for n in ("order_status", "barge_in")]
    index = write_report_dir(tmp_path / "report", results, commit="abc123")
    assert index == tmp_path / "report" / "index.html"
    html = index.read_text(encoding="utf-8")
    assert "data:audio" not in html
    assert "abc123" in html
    wavs = sorted((tmp_path / "report" / "audio").iterdir())
    assert [w.name for w in wavs] == ["01-order-status.wav", "02-barge-in.wav"]
    for wav_path in wavs:
        assert f'src="audio/{wav_path.name}"' in html
        with wave.open(str(wav_path), "rb") as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (2, 2, 8000)
            assert wav.getnframes() > 0


async def test_audio_file_names_are_safe_and_unique() -> None:
    result = await run_loopback(scenario("order_status"))
    odd = replace(result, scenario=replace(result.scenario, name="../ordre status: café?"))
    assert audio_file_name(0, odd) == "01-ordre-status-caf.wav"
    blank = replace(result, scenario=replace(result.scenario, name="///"))
    assert audio_file_name(11, blank) == "12-scenario.wav"
    assert audio_file_name(0, result) != audio_file_name(1, result)


async def test_a_fifty_scenario_report_stays_under_two_megabytes(tmp_path: Path) -> None:
    result = await run_loopback(scenario("order_status"))
    results = [replace(result, scenario=replace(result.scenario, name=f"s{i}")) for i in range(50)]
    index = write_report_dir(tmp_path, results)
    folder_html = index.stat().st_size
    assert folder_html < 2 * 1024 * 1024
    assert len(list((tmp_path / "audio").glob("*.wav"))) == 50
    single_file = len(render_report(results).encode("utf-8"))
    assert single_file > 10 * folder_html  # the audio was the size, not the markup
