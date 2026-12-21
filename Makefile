-include .env
export

.PHONY: run test lint

# Runs the Redis Streams consumer loop (ADR-0044) against REDIS_URL/
# SPACES_*/INTERNAL_API_* from .env — the same process cmd/api's own
# worker-facing endpoints (GET /jobs/{id}, POST /internal/jobs/{id}/
# complete|fail) expect to be talking to.
run:
	uv run worker

test:
	uv run pytest

lint:
	uv run ruff format --check . && uv run ruff check . && uv run mypy .
