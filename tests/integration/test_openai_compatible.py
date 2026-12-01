"""OpenAI-compatible STT and judge: against a mock server always, against the real API when
CALLER_OPENAI_API_KEY is set."""

import json
import os

import httpx
import pytest

from tests.conftest import FIXTURES
from voice_agent_evals.adapters.openai_compatible import (
    OpenAICompatibleJudge,
    OpenAICompatibleSpeechToText,
    ProviderError,
)
from voice_agent_evals.adapters.wav import read_wav
from voice_agent_evals.domain.audio import AudioClip


def mock(handler: httpx.MockTransport) -> dict[str, str | httpx.MockTransport]:
    return {"base_url": "https://llm.test/v1/", "api_key": "k", "model": "m", "transport": handler}


async def test_transcribe_posts_wav_and_reads_text() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"text": " hello "})

    stt = OpenAICompatibleSpeechToText(
        "https://llm.test/v1/", "k", "m", transport=httpx.MockTransport(handler)
    )
    assert await stt.transcribe(AudioClip.silence(100), "en") == "hello"
    assert str(seen[0].url) == "https://llm.test/v1/audio/transcriptions"
    assert seen[0].headers["authorization"] == "Bearer k"
    assert b"RIFF" in seen[0].content


async def test_judge_validates_the_model_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        content = json.dumps({"passed": True, "reason": "same meaning"})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    judge = OpenAICompatibleJudge(
        "https://llm.test/v1", "k", "m", transport=httpx.MockTransport(handler)
    )
    verdict = await judge.judge("it ships today", "order ships today", "en")
    assert verdict.passed
    assert verdict.reason == "same meaning"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}),
    ],
)
async def test_judge_errors_are_typed(response: httpx.Response) -> None:
    judge = OpenAICompatibleJudge(
        "https://llm.test/v1", "k", "m", transport=httpx.MockTransport(lambda _: response)
    )
    with pytest.raises(ProviderError):
        await judge.judge("a", "b", "en")


@pytest.mark.skipif(
    not os.environ.get("CALLER_OPENAI_API_KEY"), reason="needs CALLER_OPENAI_API_KEY"
)
async def test_real_transcription_of_a_fixture() -> None:
    stt = OpenAICompatibleSpeechToText(
        os.environ.get("CALLER_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        os.environ["CALLER_OPENAI_API_KEY"],
        os.environ.get("CALLER_STT_MODEL", "gpt-4o-transcribe"),
    )
    text = await stt.transcribe(read_wav(FIXTURES / "en_order_status.wav"), "en")
    assert "order" in text.lower()
