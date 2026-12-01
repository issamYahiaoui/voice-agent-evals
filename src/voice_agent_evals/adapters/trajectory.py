"""Export a call as a C1 trajectory, so `agent-trajectory-evals` (or anything reading C1) can
assert on the tool calls the agent made. Optional; nothing here imports that project."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from voice_agent_evals.application.run_scenario import ScenarioResult


class Step(BaseModel):
    index: int
    type: Literal["tool_call", "message"]
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict[str, Any])
    result: Any = None
    error: str | None = None
    duration_ms: float = 0.0


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0


class Trajectory(BaseModel):
    schema_version: Literal["1"] = "1"
    run_id: str
    task_id: str
    harness: str
    model: str
    steps: list[Step]
    final_answer: str
    stop_reason: Literal["completed", "step_limit", "timeout", "error"]
    usage: Usage = Usage()
    duration_ms: float


def to_trajectory(result: ScenarioResult, model: str = "unknown") -> Trajectory:
    """Agent turns become `message` steps (name = turn index), tool calls `tool_call` steps,
    in call order."""
    steps: list[Step] = []
    for outcome in result.outcomes:
        for call in outcome.tool_calls:
            steps.append(
                Step(
                    index=len(steps),
                    type="tool_call",
                    name=call.name,
                    arguments=call.arguments,
                    result=call.result,
                    error=call.error,
                )
            )
        if outcome.transcript:
            steps.append(
                Step(
                    index=len(steps),
                    type="message",
                    name=f"turn {outcome.index}",
                    result=outcome.transcript,
                )
            )
    last = next((o.transcript for o in reversed(result.outcomes) if o.transcript), "")
    return Trajectory(
        run_id=uuid.uuid4().hex,
        task_id=result.scenario.name,
        harness=f"voice-agent-evals/{result.log.transport}",
        model=model,
        steps=steps,
        final_answer=last,
        stop_reason="completed",
        duration_ms=result.log.duration_ms,
    )
