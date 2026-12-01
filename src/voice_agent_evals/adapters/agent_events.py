"""The small message an agent under test sends to report a tool call.

Over LiveKit it travels as a text stream on `TOOL_CALL_TOPIC`; over Pipecat as a transport
message. Agents opt in with a few lines (see `examples/`); the caller validates every message.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

TOOL_CALL_TOPIC = "caller.tool_calls"


class ToolCallMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: Literal["caller.tool_call"] = "caller.tool_call"
    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict[str, Any])
    result: Any = None
    error: str | None = None


def parse_tool_call(payload: str | bytes | dict[str, Any]) -> ToolCallMessage | None:
    """Parse a tool-call report; anything else (other app messages) gives None."""
    try:
        if isinstance(payload, dict):
            return ToolCallMessage.model_validate(payload)
        return ToolCallMessage.model_validate_json(payload)
    except ValidationError:
        return None
