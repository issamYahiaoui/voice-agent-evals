"""Run a list of scenarios, several calls at a time, and return results in input order.

Each call gets its own session and clock from the transport, so calls never share state; the
only shared things are the transport itself, the speech-to-text and the judge. Running calls
side by side changes wall time, not results: on the virtual clock a loopback call is the same
call whether it runs alone or beside three others.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from typing import cast

from voice_agent_evals.application.run_scenario import ScenarioResult
from voice_agent_evals.domain.scenario import Scenario

ScenarioRunner = Callable[[Scenario], Awaitable[ScenarioResult]]
ResultSink = Callable[[ScenarioResult], None]


class RunSuite:
    def __init__(self, run_scenario: ScenarioRunner, jobs: int = 1) -> None:
        if jobs < 1:
            raise ValueError(f"jobs must be at least 1, got {jobs}")
        self._run_scenario = run_scenario
        self._jobs = jobs

    async def __call__(
        self, scenarios: Sequence[Scenario], on_result: ResultSink | None = None
    ) -> list[ScenarioResult]:
        """Run every scenario with at most `jobs` calls in flight. `on_result` sees each result
        as its call ends. If a call fails, the calls still in flight are cancelled and the error
        is raised."""
        slots = asyncio.Semaphore(self._jobs)

        async def run_one(scenario: Scenario) -> ScenarioResult:
            async with slots:
                started = time.perf_counter()
                result = await self._run_scenario(scenario)
                result = replace(result, wall_time_ms=1000 * (time.perf_counter() - started))
            if on_result is not None:
                on_result(result)
            return result

        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(run_one(s)) for s in scenarios]
        except ExceptionGroup as failed:
            # Report the first call's error as it was raised, so callers catch it by type.
            raise _first(failed) from None
        return [task.result() for task in tasks]


def _first(group: BaseExceptionGroup[BaseException]) -> BaseException:
    error: BaseException = group.exceptions[0]
    while isinstance(error, BaseExceptionGroup):
        nested = cast(BaseExceptionGroup[BaseException], error)
        error = nested.exceptions[0]
    return error
