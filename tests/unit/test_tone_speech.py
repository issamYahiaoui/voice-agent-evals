import pytest

from voice_agent_evals.adapters.tone_speech import ToneSpeechToText, decode, synthesize
from voice_agent_evals.domain.audio import AudioClip


@pytest.mark.parametrize(
    "text",
    ["order 42 ships today.", "طلبك رقم 42 يصل يوم الجمعة.", "mixed عربي and latin!"],
)
def test_round_trip(text: str) -> None:
    assert decode(synthesize(text)) == text


def test_survives_resampling_like_a_media_path() -> None:
    clip = synthesize("you are welcome. goodbye!").resample(48_000).resample(16_000)
    assert decode(clip) == "you are welcome. goodbye!"


def test_unknown_characters_are_dropped() -> None:
    assert decode(synthesize("hello ☎ there")) == "hello there"


def test_silence_decodes_to_nothing() -> None:
    assert decode(AudioClip.silence(500)) == ""


async def test_stt_adapter_uses_the_decoder() -> None:
    assert await ToneSpeechToText().transcribe(synthesize("hi"), "en") == "hi"
