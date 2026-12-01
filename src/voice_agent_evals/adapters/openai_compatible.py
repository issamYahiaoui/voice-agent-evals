"""Real STT and judge over any OpenAI-compatible endpoint (contract C4: base URL + key).

Used only when configured; CI runs on the tone STT and the keyword judge.
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel, ValidationError

from voice_agent_evals.adapters.wav import wav_bytes
from voice_agent_evals.application.ports import Judge, SpeechToText, Verdict
from voice_agent_evals.domain.audio import AudioClip

JUDGE_PROMPT = (
    "You check a voice agent's reply against an expectation. Reply with JSON only: "
    '{"passed": true|false, "reason": "<one sentence>"}. Pass if the reply conveys the '
    "expected meaning, in any wording or language."
)


class ProviderError(RuntimeError):
    pass


class _TranscriptionResponse(BaseModel):
    text: str


class _Message(BaseModel):
    content: str


class _Choice(BaseModel):
    message: _Message


class _ChatResponse(BaseModel):
    choices: list[_Choice]


class _JudgeOutput(BaseModel):
    passed: bool
    reason: str


class _Endpoint:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_s
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            headers={"Authorization": f"Bearer {self._api_key}"},
            timeout=self._timeout,
            transport=self._transport,
        )


class OpenAICompatibleSpeechToText(_Endpoint, SpeechToText):
    async def transcribe(self, clip: AudioClip, language: str) -> str:
        async with self._client() as client:
            response = await client.post(
                "/audio/transcriptions",
                files={"file": ("turn.wav", wav_bytes(clip), "audio/wav")},
                data={"model": self._model, "language": language},
            )
        if response.status_code >= 400:
            raise ProviderError(f"transcription failed: HTTP {response.status_code}")
        try:
            return _TranscriptionResponse.model_validate_json(response.content).text.strip()
        except ValidationError as error:
            raise ProviderError(f"unexpected transcription response: {error}") from error


class OpenAICompatibleJudge(_Endpoint, Judge):
    async def judge(self, transcript: str, meaning: str, language: str) -> Verdict:
        body = {
            "model": self._model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": JUDGE_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Language: {language}\nExpected meaning: {meaning}\nReply: {transcript}"
                    ),
                },
            ],
        }
        async with self._client() as client:
            response = await client.post("/chat/completions", json=body)
        if response.status_code >= 400:
            raise ProviderError(f"judge call failed: HTTP {response.status_code}")
        try:
            content = _ChatResponse.model_validate_json(response.content).choices[0].message.content
            output = _JudgeOutput.model_validate_json(content)
        except (ValidationError, IndexError) as error:
            raise ProviderError(f"judge returned an unusable answer: {error}") from error
        return Verdict(output.passed, output.reason)
