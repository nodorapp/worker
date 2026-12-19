# Minimal image for Phase 0 (ADR-0004, ADR-0044): installs the locked
# dependency set so the image builds and CI can smoke-test it. There is no
# entry point yet — the XREADGROUP consumer loop lands in Phase 1 and sets
# the CMD then.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-dev

COPY src ./src
RUN uv sync --locked --no-dev
