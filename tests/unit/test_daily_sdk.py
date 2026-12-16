"""How the Daily SDK binding picks the agent and hands its audio to the session. The SDK's call
client is replaced by a recorder, so nothing joins a room."""

# pyright: reportPrivateUsage=false

from __future__ import annotations

import asyncio
from array import array
from dataclasses import dataclass, field
from typing import Any

import pytest

pytest.importorskip("daily")

from voice_agent_evals.adapters.daily_sdk import SdkDailyCall
from voice_agent_evals.domain.audio import AudioClip


@dataclass
class RecordingClient:
    subscribed: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    rendered: list[str] = field(default_factory=list[str])

    def update_subscriptions(self, participant_settings: dict[str, Any]) -> None:
        self.subscribed.append(participant_settings)

    def set_audio_renderer(self, participant_id: str, callback: Any, **_options: Any) -> None:
        self.rendered.append(participant_id)

    def release(self) -> None:
        return None


@dataclass
class Events:
    joined: int = 0
    audio: list[AudioClip] = field(default_factory=list[AudioClip])
    messages: list[Any] = field(default_factory=list[Any])

    def on_agent_joined(self) -> None:
        self.joined += 1

    def on_agent_audio(self, clip: AudioClip) -> None:
        self.audio.append(clip)

    def on_app_message(self, message: Any) -> None:
        self.messages.append(message)


@dataclass
class Audio:
    audio_frames: bytes
    sample_rate: int = 16_000
    num_channels: int = 1


def participant(pid: str, name: str = "bot", local: bool = False) -> dict[str, Any]:
    return {"id": pid, "info": {"userName": name, "isLocal": local}}


def joined_call(agent_name: str | None = None) -> tuple[SdkDailyCall, RecordingClient, Events]:
    call = SdkDailyCall(agent_name)
    client = RecordingClient()
    events = Events()
    call._client.release()
    call._client = client  # pyright: ignore[reportAttributeAccessIssue]  # a recorder stands in for the SDK client
    call._loop = asyncio.get_running_loop()
    call._events = events
    call._joined = True
    return call, client, events


async def test_the_first_other_participant_is_the_agent() -> None:
    call, client, events = joined_call()

    call.participant_present(participant("me", local=True))
    call.participant_present(participant("p1"))
    call.participant_present(participant("p2"))

    assert client.rendered == ["p1"]
    assert client.subscribed == [{"p1": {"media": {"microphone": "subscribed"}}}]
    assert events.joined == 1


async def test_with_an_agent_name_only_that_participant_is_the_agent() -> None:
    call, client, events = joined_call(agent_name="Scripted bot")

    call.participant_present(participant("p1", name="Observer"))
    call.participant_present(participant("p2", name="Scripted bot"))

    assert client.rendered == ["p2"]
    assert events.joined == 1


async def test_participants_seen_before_the_join_completes_are_ignored() -> None:
    call, client, _ = joined_call()
    call._joined = False

    call.participant_present(participant("p1"))

    assert client.rendered == []


async def test_stereo_agent_audio_is_mixed_down_to_its_left_channel_on_the_loop() -> None:
    call, _, events = joined_call()
    stereo = array("h", [100, -1, 200, -1, 300, -1])

    call._render("p1", Audio(stereo.tobytes(), num_channels=2), "microphone")  # pyright: ignore[reportArgumentType]  # duck-typed AudioData
    assert events.audio == []  # delivered on the loop, not on the SDK thread
    await asyncio.sleep(0)

    (clip,) = events.audio
    assert list(clip.samples()) == [100, 200, 300]


async def test_app_messages_reach_the_session() -> None:
    call, _, events = joined_call()

    call.app_message({"type": "caller.tool_call", "name": "x"})

    assert events.messages == [{"type": "caller.tool_call", "name": "x"}]
