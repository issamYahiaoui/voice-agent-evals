"""Port for exporting run results as telemetry. Off by default; the OpenTelemetry adapter
implements it when the `obs` profile is up."""

from __future__ import annotations

from abc import ABC, abstractmethod

from voice_agent_evals.application.run_scenario import ScenarioResult


class Telemetry(ABC):
    @abstractmethod
    def record(self, result: ScenarioResult) -> None:
        """Export one finished scenario: its run, each caller turn and each assertion."""

    @abstractmethod
    def shutdown(self) -> None:
        """Flush everything recorded. Called once, after the last scenario."""


class NoTelemetry(Telemetry):
    """The default: nothing is recorded or sent."""

    def record(self, result: ScenarioResult) -> None:
        return None

    def shutdown(self) -> None:
        return None
