"""Sample LiveKit Agents bot: the system under test for the LiveKit transport.

Two modes, chosen with CALLER_AGENT_MODE:

- `scripted` (default, no keys): the scripted fake agent from a scenario's `fake_agent`
  section, speaking tone speech over a real LiveKit room. This is what CI tests against.
- `pipeline`: a real STT, LLM and TTS AgentSession through LiveKit Inference, with a
  `lookup_order` tool. Needs LiveKit Cloud credentials; use it with `CALLER_STT=openai`.

Both report tool calls to the caller as text streams on `caller.tool_calls`. Set
CALLER_AGENT_TOOL_HOOK=off to drop that hook and let the caller read the tool calls from the
agent's OpenTelemetry spans instead (`caller run --tool-calls otel`). Spans are exported when
OTEL_EXPORTER_OTLP_ENDPOINT is set, for example to http://localhost:4319, the caller's receiver.

    uv run --group agent python examples/livekit_agent/agent.py dev
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from livekit import agents, rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    RunContext,
    function_tool,
    inference,
    telemetry,
)

from voice_agent_evals.adapters.agent_events import TOOL_CALL_TOPIC, ToolCallMessage
from voice_agent_evals.adapters.fake_agent import ScriptedAgentCore
from voice_agent_evals.adapters.scenario_yaml import load_scenario
from voice_agent_evals.domain.audio import FRAME_MS, SAMPLE_RATE, AudioClip

SCRIPT = Path(os.environ.get("CALLER_AGENT_SCRIPT", "scenarios/livekit_order_status.call.yaml"))
ORDERS = {"42": "ships today and arrives friday"}

# Room for `caller run -j 4` plus jobs from earlier calls that are still shutting down.
MAX_CALLS = 8
TOOL_HOOK = os.environ.get("CALLER_AGENT_TOOL_HOOK", "on") != "off"


def calls_load(server: AgentServer) -> float:
    """Load as the share of MAX_CALLS in progress. The default is host CPU, which the caller and
    pytest share with this agent in CI; a CPU spike there made the worker refuse the only job."""
    return min(len(server.active_jobs) / MAX_CALLS, 1.0)


# Full only when MAX_CALLS calls are in progress. The default threshold (0.7) would turn calls
# away while the worker still has room.
server = AgentServer(load_fnc=calls_load, load_threshold=1.0)


async def report_tool_call(room: rtc.Room, message: ToolCallMessage) -> None:
    if TOOL_HOOK:
        await room.local_participant.send_text(message.model_dump_json(), topic=TOOL_CALL_TOPIC)


def export_traces(ctx: JobContext) -> None:
    """Send this job's spans over OTLP/HTTP, as the LiveKit tracing docs show. Each job runs in
    its own process, so the provider and its room-name attribute belong to this call only."""
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider()
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(), schedule_delay_millis=200))
    telemetry.set_tracer_provider(provider, metadata={"gen_ai.conversation.id": ctx.room.name})

    async def flush() -> None:
        provider.force_flush()

    ctx.add_shutdown_callback(flush)


def trace_scripted_tool(name: str, arguments: dict[str, object]) -> None:
    """The scripted agent has no LLM, so LiveKit never runs its tools. Open the same span a
    real tool run opens, with LiveKit's tracer and attribute helper."""
    with telemetry.tracer.start_as_current_span("function_tool") as span:
        telemetry.gen_ai.set_tool_attributes(span, name=name, arguments=json.dumps(arguments))
        telemetry.gen_ai.set_tool_result(span, result=None, is_error=False)


async def run_scripted(ctx: JobContext) -> None:
    script = load_scenario(SCRIPT).fake_agent
    if script is None:
        raise RuntimeError(f"{SCRIPT} has no fake_agent section")
    caller = await ctx.wait_for_participant()
    origin = time.perf_counter()

    def now_ms() -> float:
        return 1000.0 * (time.perf_counter() - origin)

    core = ScriptedAgentCore(script)
    source = rtc.AudioSource(SAMPLE_RATE, 1, queue_size_ms=100)
    track = rtc.LocalAudioTrack.create_audio_track("agent-voice", source)
    options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    await ctx.room.local_participant.publish_track(track, options)
    core.start(now_ms())

    async def listen() -> None:
        stream = rtc.AudioStream.from_participant(
            participant=caller,
            track_source=rtc.TrackSource.SOURCE_MICROPHONE,
            sample_rate=SAMPLE_RATE,
            num_channels=1,
            frame_size_ms=FRAME_MS,
        )
        async for event in stream:
            clip = AudioClip(bytes(event.frame.data), event.frame.sample_rate)
            core.on_caller_frame(now_ms() - clip.duration_ms, clip)

    async def speak() -> None:
        t = now_ms()
        while True:
            clip = core.render(t)
            await source.capture_frame(rtc.AudioFrame(clip.pcm, SAMPLE_RATE, 1, clip.sample_count))
            for call in core.take_tool_calls(t):
                trace_scripted_tool(call.name, call.arguments)
                await report_tool_call(
                    ctx.room, ToolCallMessage(name=call.name, arguments=call.arguments)
                )
            t += FRAME_MS
            await asyncio.sleep(max(0.0, (t - now_ms()) / 1000.0))

    await asyncio.gather(listen(), speak())


class OrderAgent(Agent):
    def __init__(self) -> None:
        super().__init__(  # pyright: ignore[reportUnknownMemberType]  # untyped **kwargs upstream
            instructions=(
                "You are a phone agent for Acme. Keep answers to one or two short sentences. "
                "When the caller asks about an order, call lookup_order first."
            )
        )

    @function_tool()
    async def lookup_order(self, context: RunContext[None], order_id: str) -> str:
        """Look up the delivery status of an order.

        Args:
            order_id: The order number the caller gave, digits only.
        """
        return ORDERS.get(order_id, "not found")


async def run_pipeline(ctx: JobContext) -> None:
    session = AgentSession[None](
        stt=inference.STT(
            model=os.environ.get("CALLER_AGENT_STT", "assemblyai/assemblyai-stt-3-7-realtime-agent")
        ),
        llm=inference.LLM(model=os.environ.get("CALLER_AGENT_LLM", "google/gemma-4-31b-it")),
        tts=inference.TTS(model=os.environ.get("CALLER_AGENT_TTS", "fishaudio/s2.1-pro")),
    )
    tasks: set[asyncio.Task[None]] = set()

    def _on_tools(event: agents.FunctionToolsExecutedEvent) -> None:
        for call in event.function_calls:
            arguments = json.loads(
                call.arguments or "{}"
            )  # FunctionCall.arguments is a JSON string
            message = ToolCallMessage.model_validate({"name": call.name, "arguments": arguments})
            task = asyncio.create_task(report_tool_call(ctx.room, message))
            tasks.add(task)
            task.add_done_callback(tasks.discard)

    # EventEmitter.on takes an untyped callback
    session.on("function_tools_executed", _on_tools)  # pyright: ignore[reportUnknownMemberType]
    await session.start(room=ctx.room, agent=OrderAgent())  # pyright: ignore[reportUnknownMemberType]
    await session.generate_reply(instructions="Greet the caller and offer help.")


@server.rtc_session()
async def entrypoint(ctx: JobContext) -> None:
    export_traces(ctx)
    if os.environ.get("CALLER_AGENT_MODE", "scripted") == "pipeline":
        await run_pipeline(ctx)
    else:
        await run_scripted(ctx)


if __name__ == "__main__":
    agents.cli.run_app(server)
