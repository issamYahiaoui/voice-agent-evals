"""A listener that places a scenario's call itself and hands over both sides of the audio.

On the loopback transport this is the deterministic fake of a recorded call: no server, no
keys, the same audio every time. It is how `caller record --transport loopback` works.
"""

from __future__ import annotations

import asyncio

from voice_agent_evals.application.place_call import PlaceCall
from voice_agent_evals.application.ports import CallListener, Transport
from voice_agent_evals.domain.recording import RecordedAudio
from voice_agent_evals.domain.scenario import Scenario


class PlacedCallListener(CallListener):
    def __init__(self, transport: Transport, scenario: Scenario) -> None:
        self._transport = transport
        self._scenario = scenario

    async def record(self, stop: asyncio.Event) -> RecordedAudio:
        log = await PlaceCall(self._transport)(self._scenario)
        return RecordedAudio(log.caller_frames, log.agent_frames, log.duration_ms)
