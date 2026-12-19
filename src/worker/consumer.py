"""The Redis Streams consumer loop (ADR-0044): XREADGROUP against
`nodora:jobs:worker` / group `nodora-worker`, XAUTOCLAIM to pick up entries
left behind by a crashed consumer, dispatch by `job_type`, and the
complete/fail callback to Go.

A Stream entry is immutable once added, so the envelope's own `attempt`
field (always 0, as Go writes it) is not the retry counter here — Redis's
own per-entry delivery count is (see `_delivery_count`), queried via
XPENDING.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from typing import Any

import redis

from worker.envelope import JobEnvelope, parse_envelope
from worker.platform.internal_api import InternalAPIClient
from worker.registry import HandlerRegistry

logger = logging.getLogger(__name__)

STREAM_NAME = "nodora:jobs:worker"
GROUP_NAME = "nodora-worker"

# Starting points, not tuned numbers (ADR-0044) — cheap to revisit once a
# real job's failure modes are observed.
MAX_ATTEMPTS = 3
CLAIM_MIN_IDLE_MS = 60_000
BLOCK_MS = 5_000
BATCH_SIZE = 10


class Consumer:
    def __init__(
        self,
        redis_client: redis.Redis,
        registry: HandlerRegistry,
        internal_api: InternalAPIClient,
        consumer_name: str | None = None,
    ) -> None:
        self._redis = redis_client
        self._registry = registry
        self._internal_api = internal_api
        self._consumer_name = consumer_name or f"worker-{uuid.uuid4().hex[:8]}"

    def ensure_group(self) -> None:
        """Creates the consumer group (and the stream, if needed) the first
        time this runs; a no-op on every run after that.
        """
        try:
            self._redis.xgroup_create(STREAM_NAME, GROUP_NAME, id="0", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def run_forever(self) -> None:
        self.ensure_group()
        while True:
            self.run_once()

    def run_once(self) -> None:
        """One pass: reclaim anything stale, then read whatever's new.
        Exposed separately from run_forever so a test can drive exactly one
        pass without an infinite loop.
        """
        self._claim_stale()
        self._read_new()

    def _claim_stale(self) -> None:
        # redis-py's stubs type this as the generic ResponseT, not the
        # (cursor, claimed, deleted) tuple it actually returns.
        _cursor, claimed, _deleted = self._redis.xautoclaim(  # type: ignore[misc]
            STREAM_NAME,
            GROUP_NAME,
            self._consumer_name,
            min_idle_time=CLAIM_MIN_IDLE_MS,
            start_id="0-0",
            count=BATCH_SIZE,
        )
        for message_id, fields in claimed:
            self._handle(message_id, fields)

    def _read_new(self) -> None:
        try:
            # redis-py's stub return type here is a near-unreadable union
            # that doesn't match what decode_responses=True actually hands
            # back (a list of (stream, [(id, fields), ...]) pairs) — Any
            # sidesteps fighting the stub instead of the real behavior.
            response: Any = self._redis.xreadgroup(
                GROUP_NAME,
                self._consumer_name,
                {STREAM_NAME: ">"},
                count=BATCH_SIZE,
                block=BLOCK_MS,
            )
        except redis.TimeoutError:
            # redis-py ties its own socket read deadline to `block` and can
            # race the server right at that edge — functionally identical
            # to Redis itself returning nil because nothing new arrived.
            return
        for _stream, messages in response or []:
            for message_id, fields in messages:
                self._handle(message_id, fields)

    def _delivery_count(self, message_id: str) -> int:
        entries = self._redis.xpending_range(
            STREAM_NAME, GROUP_NAME, min=message_id, max=message_id, count=1
        )
        if not entries:
            return 1
        return int(entries[0]["times_delivered"])

    def _handle(self, message_id: str, fields: Mapping[str, str]) -> None:
        envelope = parse_envelope(fields)

        handler = self._registry.get(envelope.job_type)
        if handler is None:
            self._give_up(message_id, envelope, f"unknown job_type: {envelope.job_type!r}")
            return

        delivery_count = self._delivery_count(message_id)
        if delivery_count > MAX_ATTEMPTS:
            self._give_up(message_id, envelope, f"max attempts ({MAX_ATTEMPTS}) exceeded")
            return

        try:
            result_object_key = handler(envelope.payload)
        except Exception as exc:
            logger.warning("job %s failed (attempt %d): %s", envelope.job_id, delivery_count, exc)
            if delivery_count >= MAX_ATTEMPTS:
                self._give_up(message_id, envelope, str(exc))
            # Otherwise leave it unacked: the next XAUTOCLAIM pass redelivers
            # it once CLAIM_MIN_IDLE_MS has passed.
            return

        self._internal_api.complete(envelope.job_id, result_object_key)
        self._redis.xack(STREAM_NAME, GROUP_NAME, message_id)

    def _give_up(self, message_id: str, envelope: JobEnvelope, error_message: str) -> None:
        self._internal_api.fail(envelope.job_id, error_message)
        self._redis.xack(STREAM_NAME, GROUP_NAME, message_id)
