"""The sample Pipecat bot on Pipecat's `DailyTransport`: the same scripted agent as `bot.py`,
reached through a Daily room instead of a websocket. No models, no keys beyond the room.

It joins one room, takes one call and leaves when the caller hangs up. Run it in a room you
created, then point the caller at the same room:

    uv run --extra pipecat --extra daily python -m examples.pipecat_bot.daily_bot \
        scenarios/order_status.call.yaml https://<your-domain>.daily.co/<room>
    CALLER_DAILY_ROOM_URL=https://<your-domain>.daily.co/<room> \
        uv run caller run scenarios/order_status.call.yaml --transport daily

A real bot started by Pipecat's runner gets a fresh room per call; set `CALLER_DAILY_START_URL`
to the runner's `/start` endpoint instead.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.transports.daily.transport import DailyParams, DailyTransport
from pipecat.workers.runner import WorkerRunner

from examples.pipecat_bot.bot import ScriptedAgentProcessor
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.domain.audio import SAMPLE_RATE
from voice_agent_evals.domain.scenario import AgentScript

BOT_NAME = "Scripted bot"


def build_worker(script: AgentScript, room_url: str, token: str | None = None) -> PipelineWorker:
    """One call in a Daily room, ending when the caller leaves."""
    transport = DailyTransport(
        room_url,
        token,
        BOT_NAME,
        DailyParams(
            audio_in_enabled=True,
            audio_in_sample_rate=SAMPLE_RATE,
            audio_out_enabled=True,
            audio_out_sample_rate=SAMPLE_RATE,
            audio_out_10ms_chunks=2,
            camera_out_enabled=False,
        ),
    )
    pipeline = Pipeline([transport.input(), ScriptedAgentProcessor(script), transport.output()])
    worker = PipelineWorker(pipeline, idle_timeout_secs=None, enable_rtvi=False)

    @transport.event_handler("on_participant_left")
    async def _hang_up(_transport: DailyTransport, _p: Mapping[str, Any], _reason: str) -> None:
        await worker.cancel()

    return worker


@asynccontextmanager
async def running_in_room(
    script: AgentScript, room_url: str, token: str | None = None
) -> AsyncGenerator[None]:
    """Run the bot in `room_url` in this event loop while the block runs."""
    runner = WorkerRunner(handle_sigint=False)
    worker = build_worker(script, room_url, token)
    await runner.add_workers(worker)
    task = asyncio.create_task(runner.run())
    try:
        yield
    finally:
        await worker.cancel()
        with contextlib.suppress(asyncio.CancelledError, TimeoutError):
            await asyncio.wait_for(task, 10)


async def main(scenario_path: str, room_url: str, token: str | None = None) -> None:
    script = load_scenario(Path(scenario_path)).fake_agent
    if script is None:
        raise SystemExit(f"{scenario_path} has no fake_agent section")
    runner = WorkerRunner(handle_sigint=True)
    await runner.add_workers(build_worker(script, room_url, token))
    await runner.run()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
