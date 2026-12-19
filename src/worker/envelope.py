"""The job envelope (ADR-0044) — the Stream entry's fields, as Go writes them
at enqueue time and this worker reads them back via XREADGROUP/XAUTOCLAIM.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class JobEnvelope:
    job_id: str
    job_type: str
    idempotency_key: str
    payload: dict[str, Any]
    enqueued_at: str
    # The envelope's own `attempt` field, as Go wrote it at enqueue time
    # (always 0 — Go never rewrites a Stream entry). It is not the retry
    # counter the consumer loop acts on; that comes from Redis's own
    # per-entry delivery count (see consumer.Consumer._delivery_count),
    # since a Stream entry is immutable once added.
    attempt: int


def parse_envelope(fields: Mapping[str, str]) -> JobEnvelope:
    return JobEnvelope(
        job_id=fields["job_id"],
        job_type=fields["job_type"],
        idempotency_key=fields["idempotency_key"],
        payload=json.loads(fields["payload"]),
        enqueued_at=fields["enqueued_at"],
        attempt=int(fields["attempt"]),
    )
