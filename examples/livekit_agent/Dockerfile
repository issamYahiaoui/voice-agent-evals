# Sample LiveKit Agents bot. Build from the repository root:
#   docker build -f examples/livekit_agent/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project --extra livekit --group agent
COPY src ./src
RUN uv sync --locked --no-dev --extra livekit --group agent
COPY examples ./examples
COPY scenarios ./scenarios
COPY fixtures ./fixtures
CMD ["python", "examples/livekit_agent/agent.py", "start"]
