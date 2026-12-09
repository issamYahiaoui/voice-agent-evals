"""A Pipecat bot driven by the scripted fake agent, behind Pipecat's websocket transport.

It is the system under test for the Pipecat transport: real Pipecat pipeline, real websocket
transport and protobuf serializer, no models or keys. Swap `ScriptedAgentProcessor` for STT,
LLM and TTS services to test a real bot the same way.

Every websocket connection is one call with its own pipeline (FastAPI websocket transport
under uvicorn), so `caller run -j 4 --transport pipecat` places four calls at once.

    uv run --extra pipecat --group bot python examples/pipecat_bot/bot.py \
        scenarios/order_status.call.yaml
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket
from pipecat.frames.frames import (
    CancelFrame,
    EndFrame,
    Frame,
    InputAudioRawFrame,
    OutputAudioRawFrame,
    OutputTransportMessageUrgentFrame,
    StartFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.protobuf import ProtobufFrameSerializer
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat.workers.runner import WorkerRunner

from voice_agent_evals.adapters.agent_events import ToolCallMessage
from voice_agent_evals.adapters.fake_agent import ScriptedAgentCore
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip
from voice_agent_evals.domain.scenario import AgentScript


class ScriptedAgentProcessor(FrameProcessor):
    """Feeds caller audio to the scripted agent and plays its replies every 20 ms."""

    def __init__(self, script: AgentScript) -> None:
        super().__init__()  # pyright: ignore[reportUnknownMemberType]  # Pipecat's **kwargs is untyped
        self._core = ScriptedAgentCore(script)
        self._origin = time.perf_counter()
        self._player: asyncio.Task[None] | None = None
        self._started = False

    def _now_ms(self) -> float:
        return 1000.0 * (time.perf_counter() - self._origin)

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            clip = AudioClip(frame.audio, frame.sample_rate).resample(SAMPLE_RATE)
            if not self._started:  # the call starts when the caller's first frame arrives
                self._started = True
                self._core.start(self._now_ms() - clip.duration_ms)
            self._core.on_caller_frame(self._now_ms() - clip.duration_ms, clip)
            return
        if isinstance(frame, StartFrame):
            self._player = asyncio.create_task(self._play())
        elif isinstance(frame, EndFrame | CancelFrame) and self._player:
            self._player.cancel()
        await self.push_frame(frame, direction)

    async def _play(self) -> None:
        t = self._now_ms()
        while True:
            clip = self._core.render(t)
            for call in self._core.take_tool_calls(t):
                message = ToolCallMessage(name=call.name, arguments=call.arguments)
                await self.push_frame(
                    OutputTransportMessageUrgentFrame(message=message.model_dump())
                )
            if clip.is_speech():
                await self.push_frame(OutputAudioRawFrame(clip.pcm, clip.sample_rate, 1))
            t += FRAME_MS
            await asyncio.sleep(max(0.0, (t - self._now_ms()) / 1000.0))


def build_worker(script: AgentScript, websocket: WebSocket) -> PipelineWorker:
    """One call: a pipeline on an accepted websocket, ending when the caller hangs up."""
    transport = FastAPIWebsocketTransport(
        websocket,
        FastAPIWebsocketParams(
            serializer=ProtobufFrameSerializer(),
            audio_in_enabled=True,
            audio_in_sample_rate=SAMPLE_RATE,
            audio_out_enabled=True,
            audio_out_sample_rate=SAMPLE_RATE,
            audio_out_10ms_chunks=2,
            allowed_origins=[],
        ),
    )
    pipeline = Pipeline([transport.input(), ScriptedAgentProcessor(script), transport.output()])
    worker = PipelineWorker(pipeline, idle_timeout_secs=None, enable_rtvi=False)

    @transport.event_handler("on_client_disconnected")
    async def _hang_up(_transport: FastAPIWebsocketTransport, _ws: WebSocket) -> None:
        await worker.cancel()

    return worker


def build_app(script: AgentScript) -> FastAPI:
    app = FastAPI()

    @app.websocket("/")
    async def call(websocket: WebSocket) -> None:
        await websocket.accept()
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(build_worker(script, websocket))
        await runner.run()

    return app


def build_server(script: AgentScript, host: str = "localhost", port: int = 8765) -> uvicorn.Server:
    config = uvicorn.Config(build_app(script), host=host, port=port, log_level="warning")
    return uvicorn.Server(config)


@asynccontextmanager
async def running(script: AgentScript, port: int, host: str = "localhost") -> AsyncGenerator[str]:
    """Serve the bot in this event loop while the block runs; yields its websocket URL."""
    server = build_server(script, host, port)
    task = asyncio.create_task(server.serve())
    for _ in range(400):  # up to 10 s
        if server.started or task.done():
            break
        await asyncio.sleep(0.025)
    if not server.started:
        task.cancel()
        raise RuntimeError(f"the sample bot did not start on {host}:{port}")
    try:
        yield f"ws://{host}:{port}"
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError, TimeoutError):
            await asyncio.wait_for(task, 10)


async def main(scenario_path: str, port: int = 8765) -> None:
    script = load_scenario(Path(scenario_path)).fake_agent
    if script is None:
        raise SystemExit(f"{scenario_path} has no fake_agent section")
    await build_server(script, "0.0.0.0", port).serve()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
