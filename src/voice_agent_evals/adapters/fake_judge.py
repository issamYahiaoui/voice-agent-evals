"""Deterministic judge: passes when most content words of the expected meaning are present."""

from __future__ import annotations

from voice_agent_evals.application.ports import Judge, Verdict
from voice_agent_evals.domain.assertions import normalise

MIN_OVERLAP = 0.6


class KeywordJudge(Judge):
    async def judge(self, transcript: str, meaning: str, language: str) -> Verdict:
        wanted = {w for w in normalise(meaning).split() if len(w) > 2}
        heard = set(normalise(transcript).split())
        if not wanted:
            return Verdict(True, "nothing to check")
        overlap = len(wanted & heard) / len(wanted)
        return Verdict(
            overlap >= MIN_OVERLAP,
            f"{overlap:.0%} of the key words of {meaning!r} appear in {transcript!r}",
        )
