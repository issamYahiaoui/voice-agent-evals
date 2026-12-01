"""Ports the use cases depend on. Adapters implement them; fakes ship for each one."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from voice_agent_evals.domain.audio import AudioClip
from voice_agent_evals.domain.call import TimedFrame, ToolCall
from voice_agent_evals.domain.scenario import Scenario


class Clock(ABC):
    """Call-relative time in milliseconds."""

    @abstractmethod
    def now_ms(self) -> float: ...

    @abstractmethod
    async def sleep_until(self, t_ms: float) -> None: ...


class CallSession(ABC):
    """One live call between the synthetic caller and the agent."""

    @abstractmethod
    async def send(self, frame: AudioClip) -> None:
        """Send one caller frame. The caller paces frames; the session must not buffer ahead."""

    @abstractmethod
    def drain_audio(self) -> list[TimedFrame]:
        """Agent frames heard since the last call, stamped with the clock time they arrived."""

    @abstractmethod
    def drain_tool_calls(self) -> list[ToolCall]:
        """Tool calls the agent reported since the last call, stamped on arrival."""

    @abstractmethod
    async def close(self) -> None: ...


class Transport(ABC):
    """How the synthetic caller reaches an agent: in-process loopback, LiveKit, Pipecat."""

    name: str

    @abstractmethod
    def clock(self) -> Clock:
        """The clock calls on this transport run on. Loopback uses virtual time."""

    @abstractmethod
    async def connect(self, scenario: Scenario, clock: Clock) -> CallSession: ...


class SpeechToText(ABC):
    @abstractmethod
    async def transcribe(self, clip: AudioClip, language: str) -> str: ...


@dataclass(frozen=True, slots=True)
class Verdict:
    passed: bool
    reason: str


class Judge(ABC):
    """Decides whether a transcript means what an expectation describes."""

    @abstractmethod
    async def judge(self, transcript: str, meaning: str, language: str) -> Verdict: ...


class TransportError(RuntimeError):
    """The transport could not place or keep the call up."""
