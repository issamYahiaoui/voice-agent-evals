"""`caller record`: listen to a call and write a draft scenario with one WAV per caller turn."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import signal
import sys
from pathlib import Path

from voice_agent_evals.adapters.scenario_draft import (
    DraftExistsError,
    check_name,
    write_draft,
)
from voice_agent_evals.adapters.scenario_yaml import ScenarioFileError, load_scenario
from voice_agent_evals.application.ports import TransportError
from voice_agent_evals.application.record_call import RecordCall, Recording
from voice_agent_evals.config import Settings
from voice_agent_evals.wiring import ConfigError, build_listener, build_stt


def _name(text: str) -> str:
    try:
        return check_name(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def add_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:  # pyright: ignore[reportPrivateUsage]  # argparse exposes no public type for it
    record = sub.add_parser(
        "record",
        help="record a call and write a draft scenario (*.call.yaml plus one WAV per turn)",
    )
    record.add_argument(
        "--transport",
        choices=["livekit", "loopback"],
        default="livekit",
        help="livekit: listen in on a room (default). loopback: record a scenario's call "
        "placed in-process, to try the command without a server",
    )
    record.add_argument("--room", help="LiveKit room to listen in on")
    record.add_argument(
        "--caller-identity",
        help="LiveKit identity of the caller (default: the first participant that is not an agent)",
    )
    record.add_argument(
        "--from",
        dest="scenario",
        type=Path,
        help="loopback only: the scenario whose call to record",
    )
    record.add_argument("--name", required=True, type=_name, help="name of the draft scenario")
    record.add_argument(
        "--out", type=Path, default=Path("scenarios"), help="where to write it (default scenarios)"
    )
    record.add_argument(
        "--language",
        help="language of the call, for transcripts (default: the --from scenario's, else en)",
    )
    record.add_argument(
        "--max-duration",
        type=float,
        default=600.0,
        help="stop recording after this many seconds (default 600)",
    )
    record.add_argument("--force", action="store_true", help="replace an existing draft")


async def _record(args: argparse.Namespace, settings: Settings) -> Recording:
    scenario = None
    if args.transport == "loopback":
        if args.scenario is None:
            raise ConfigError("caller record --transport loopback needs --from <scenario>")
        scenario = load_scenario(args.scenario)
    listener = build_listener(
        settings,
        room=args.room,
        caller_identity=args.caller_identity,
        scenario=scenario,
        max_duration_s=args.max_duration,
    )
    stop = asyncio.Event()
    if args.transport == "livekit":
        # Windows event loops have no signal handlers; Ctrl-C there ends the process instead.
        with contextlib.suppress(NotImplementedError):
            asyncio.get_running_loop().add_signal_handler(signal.SIGINT, stop.set)
        print(f"recording room {args.room}; press Ctrl-C to stop", file=sys.stderr)
    language = args.language or (scenario.language if scenario else "en")
    return await RecordCall(listener, build_stt(settings))(stop, language)


def _source(args: argparse.Namespace) -> str:
    if args.transport == "loopback":
        return f"a loopback call of {args.scenario}"
    return f"LiveKit room {args.room}"


def _summary(recording: Recording) -> str:
    lines: list[str] = []
    for i, t in enumerate(recording.turns):
        latency = t.turn.latency_ms
        reply = f"reply after {latency:.0f} ms" if latency is not None else "no reply"
        lines.append(f"  turn {i + 1}: {t.turn.audio.duration_ms / 1000:.1f} s, {reply}")
        lines.append(f"    caller: {t.transcript or '(no transcript)'}")
        if t.reply_transcript:
            lines.append(f"    agent:  {t.reply_transcript}")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    settings = Settings()
    try:
        recording = asyncio.run(_record(args, settings))
        if not recording.turns:
            print("caller: no caller speech was recorded; nothing written", file=sys.stderr)
            return 1
        path = write_draft(
            recording, args.out, args.name, source=_source(args), overwrite=args.force
        )
    except (ScenarioFileError, TransportError, ConfigError, DraftExistsError) as error:
        print(f"caller: {error}", file=sys.stderr)
        return 2
    print(_summary(recording))
    print(f"draft: {path} ({len(recording.turns)} turns); review it before committing")
    return 0
