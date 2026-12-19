"""Integration tests against a real Redis (standards/testing.md: a thin
integration test beats ten unit tests around a mock for boundary-heavy
code). CI runs a redis:7-alpine service for this; locally, point
WORKER_TEST_REDIS_URL at any disposable Redis.
"""

import json
import os
from unittest.mock import MagicMock

import pytest
import redis

from worker.consumer import GROUP_NAME, MAX_ATTEMPTS, STREAM_NAME, Consumer
from worker.registry import HandlerRegistry

TEST_REDIS_URL = os.environ.get("WORKER_TEST_REDIS_URL", "redis://localhost:6379/15")


@pytest.fixture
def redis_client():
    client: redis.Redis = redis.Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    client.flushdb()
    yield client
    client.flushdb()
    client.close()


def add_job(
    client: "redis.Redis",
    job_id: str = "job-1",
    job_type: str = "echo",
    payload: dict | None = None,
) -> None:
    client.xadd(
        STREAM_NAME,
        {
            "job_id": job_id,
            "job_type": job_type,
            "idempotency_key": f"idem-{job_id}",
            "payload": json.dumps(payload or {}),
            "enqueued_at": "2026-12-19T00:00:00Z",
            "attempt": "0",
        },
    )


def make_consumer(
    client: "redis.Redis", registry: HandlerRegistry | None = None
) -> tuple[Consumer, MagicMock]:
    internal_api = MagicMock()
    consumer = Consumer(client, registry or HandlerRegistry(), internal_api, consumer_name="test")
    consumer.ensure_group()
    return consumer, internal_api


def pending_count(client: "redis.Redis") -> int:
    return int(client.xpending(STREAM_NAME, GROUP_NAME)["pending"])


def test_run_once_dispatches_and_reports_completion(redis_client: "redis.Redis") -> None:
    registry = HandlerRegistry()
    registry.register("echo", lambda payload: f"echo/{payload['message']}")
    add_job(redis_client, payload={"message": "hi"})

    consumer, internal_api = make_consumer(redis_client, registry)
    consumer.run_once()

    internal_api.complete.assert_called_once_with("job-1", "echo/hi")
    internal_api.fail.assert_not_called()
    assert pending_count(redis_client) == 0


def test_run_once_fails_permanently_for_an_unknown_job_type(
    redis_client: "redis.Redis",
) -> None:
    add_job(redis_client, job_type="mystery")

    consumer, internal_api = make_consumer(redis_client)
    consumer.run_once()

    internal_api.complete.assert_not_called()
    internal_api.fail.assert_called_once()
    assert "mystery" in internal_api.fail.call_args[0][1]
    assert pending_count(redis_client) == 0


def test_run_once_leaves_a_failing_job_unacked_before_max_attempts(
    redis_client: "redis.Redis",
) -> None:
    registry = HandlerRegistry()

    def boom(payload: dict) -> str:
        raise RuntimeError("boom")

    registry.register("echo", boom)
    add_job(redis_client)

    consumer, internal_api = make_consumer(redis_client, registry)
    consumer.run_once()

    internal_api.complete.assert_not_called()
    internal_api.fail.assert_not_called()
    assert pending_count(redis_client) == 1


def test_claim_stale_redelivers_and_gives_up_after_max_attempts(
    redis_client: "redis.Redis", monkeypatch: pytest.MonkeyPatch
) -> None:
    # Claim anything idle at all, and don't block waiting for new entries
    # that will never arrive, instead of waiting out the real production
    # timeouts — redelivery is deterministic and fast in the test.
    monkeypatch.setattr("worker.consumer.CLAIM_MIN_IDLE_MS", 0)
    monkeypatch.setattr("worker.consumer.BLOCK_MS", 50)

    registry = HandlerRegistry()
    attempts = []

    def boom(payload: dict) -> str:
        attempts.append(1)
        raise RuntimeError("boom")

    registry.register("echo", boom)
    add_job(redis_client)

    consumer, internal_api = make_consumer(redis_client, registry)

    for _ in range(MAX_ATTEMPTS):
        consumer.run_once()

    assert len(attempts) == MAX_ATTEMPTS
    internal_api.complete.assert_not_called()
    internal_api.fail.assert_called_once()
    assert internal_api.fail.call_args[0][0] == "job-1"
    assert pending_count(redis_client) == 0
