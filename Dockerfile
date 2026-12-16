# The caller: runs scenarios from the command line. LiveKit, Pipecat, Daily and otel extras.
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --extra livekit --extra pipecat --extra daily --extra otel
COPY src ./src
RUN uv sync --locked --no-dev --extra livekit --extra pipecat --extra daily --extra otel
COPY scenarios ./scenarios
COPY fixtures ./fixtures
ENTRYPOINT ["caller"]
CMD ["run", "scenarios", "--transport", "loopback"]
