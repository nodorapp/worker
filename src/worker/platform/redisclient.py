"""Redis Streams client (ADR-0044).

Phase 0 only needs a verified connection — the consumer-group read loop
(XREADGROUP against nodora:jobs:worker / nodora-worker) is Phase 1.
"""

from __future__ import annotations

import redis


def new(redis_url: str) -> redis.Redis:
    """Builds a Redis client and verifies it can reach the server.

    Mirrors internal/platform/redisclient.New on the Go side: fail at
    construction time with a clear error, rather than on the first real
    command.
    """
    client: redis.Redis = redis.Redis.from_url(redis_url)
    try:
        client.ping()
    except redis.RedisError as exc:
        client.close()
        raise ConnectionError(f"pinging redis: {exc}") from exc
    return client
