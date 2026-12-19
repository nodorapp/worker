# Image for the worker process (ADR-0004, ADR-0044): consumes
# nodora:jobs:worker, dispatches by job_type, and calls back into Go. Still
# no real job type (just `echo`, Phase 1's end-to-end plumbing check) —
# that lands once the first PDF/image feature is built.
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

CMD ["worker"]
