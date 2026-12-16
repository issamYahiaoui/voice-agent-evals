"""`DailyCall` on the Daily Python SDK (`daily-python`, the `daily` extra).

The SDK calls back on its own worker threads. Everything it reports is handed to the event loop
that joined with `call_soon_threadsafe`, so the session, and every SDK call made in response,
runs on that loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
from collections.abc import Callable, Mapping
from typing import Any

from daily import AudioData, CallClient, CustomAudioSource, CustomAudioTrack, Daily, EventHandler

from voice_agent_evals.adapters.daily_transport import (
    DailyCall,
    DailyCallEvents,
    DailyError,
    DailyRoom,
)
from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip

CALLER_NAME = "Caller"
LEAVE_TIMEOUT_S = 5.0

_init_lock = threading.Lock()
_initialized = False


def _init_daily() -> None:
    """`Daily.init` must run once per process, before the first client."""
    global _initialized
    with _init_lock:
        if not _initialized:
            Daily.init()
            _initialized = True


class _Handler(EventHandler):
    def __init__(self, owner: SdkDailyCall) -> None:
        super().__init__()
        self._owner = owner

    def on_participant_joined(self, participant: Mapping[str, Any]) -> None:
        self._owner.post(self._owner.participant_present, participant)

    def on_app_message(self, message: Any, sender: str) -> None:
        self._owner.post(self._owner.app_message, message)


class SdkDailyCall(DailyCall):
    """Joins with a custom microphone track and renders the agent's microphone at 16 kHz.

    The agent is the first other participant in the room, or the first one whose user name is
    `agent_name` when that is set.
    """

    def __init__(self, agent_name: str | None = None) -> None:
        _init_daily()
        self._agent_name = agent_name
        self._source = CustomAudioSource(SAMPLE_RATE, 1)
        self._track = CustomAudioTrack(self._source)
        self._client = CallClient(event_handler=_Handler(self))
        self._client.set_user_name(CALLER_NAME)
        self._agent_id: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._events: DailyCallEvents | None = None
        self._joined = False

    def post(self, callback: Callable[..., None], *args: Any) -> None:
        """Run `callback` on the joining loop; drop it once the loop has gone."""
        loop = self._loop
        if loop is not None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(callback, *args)

    def _settle(self, future: asyncio.Future[None], error: str | None) -> None:
        if future.done():
            return
        if error:
            future.set_exception(DailyError(error))
        else:
            future.set_result(None)

    def _completion(self, future: asyncio.Future[None]) -> Callable[..., None]:
        """An SDK completion callback that settles `future`. Its last argument is the error."""

        def done(*args: Any) -> None:
            error = args[-1] if args else None
            self.post(self._settle, future, str(error) if error else None)

        return done

    async def join(self, room: DailyRoom, events: DailyCallEvents) -> None:
        self._loop = asyncio.get_running_loop()
        self._events = events
        joined: asyncio.Future[None] = self._loop.create_future()
        settings = {
            "inputs": {
                "camera": {"isEnabled": False},
                "microphone": {
                    "isEnabled": True,
                    "settings": {"customTrack": {"id": self._track.id}},
                },
            },
            "publishing": {
                "camera": {"isPublishing": False},
                "microphone": {"isPublishing": True},
            },
        }
        self._client.join(
            room.url, room.token, client_settings=settings, completion=self._completion(joined)
        )
        await joined
        self._joined = True
        for key, participant in self._client.participants().items():
            if key != "local":
                self.participant_present(participant)

    def participant_present(self, participant: Mapping[str, Any]) -> None:
        """Pick the agent and start listening to it. Runs on the loop, after the join."""
        if not self._joined or self._agent_id is not None:
            return
        info: Mapping[str, Any] = participant.get("info", {})
        if info.get("isLocal"):
            return
        if self._agent_name is not None and info.get("userName") != self._agent_name:
            return
        participant_id = str(participant.get("id", ""))
        if not participant_id:
            return
        self._agent_id = participant_id
        self._client.update_subscriptions(
            participant_settings={participant_id: {"media": {"microphone": "subscribed"}}}
        )
        self._client.set_audio_renderer(
            participant_id,
            self._render,
            audio_source="microphone",
            sample_rate=SAMPLE_RATE,
            callback_interval_ms=FRAME_MS,
        )
        if self._events is not None:
            self._events.on_agent_joined()

    def _render(self, participant_id: str, audio: AudioData, audio_source: str) -> None:
        clip = AudioClip(bytes(audio.audio_frames), audio.sample_rate)
        if audio.num_channels == 2:
            clip = AudioClip.from_samples(clip.samples()[::2], clip.sample_rate)
        if self._events is not None:
            self.post(self._events.on_agent_audio, clip)

    def app_message(self, message: Any) -> None:
        if self._events is not None:
            self._events.on_app_message(message)

    async def send_audio(self, clip: AudioClip) -> None:
        if clip.sample_rate != SAMPLE_RATE:
            clip = clip.resample(SAMPLE_RATE)
        loop = asyncio.get_running_loop()
        written: asyncio.Future[None] = loop.create_future()
        self._source.write_frames(
            clip.pcm, completion=lambda _count: self.post(self._settle, written, None)
        )
        await written

    async def leave(self) -> None:
        if self._joined and self._loop is not None:
            left: asyncio.Future[None] = self._loop.create_future()
            self._client.leave(completion=self._completion(left))
            with contextlib.suppress(DailyError, TimeoutError):
                await asyncio.wait_for(left, LEAVE_TIMEOUT_S)
        self._events = None
        self._loop = None
        self._client.release()
