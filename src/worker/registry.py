"""Handler registry: dispatch by `job_type` (ADR-0044's Phase 1 scope — the
dispatch structure itself, with no real PDF/image handler yet).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# A handler takes the envelope's decoded payload and returns the
# `result_object_key` to report back to Go on success. It signals failure
# by raising — the consumer loop decides whether that's worth retrying.
JobHandler = Callable[[dict[str, Any]], str]


@dataclass
class HandlerRegistry:
    _handlers: dict[str, JobHandler] = field(default_factory=dict)

    def register(self, job_type: str, handler: JobHandler) -> None:
        if job_type in self._handlers:
            raise ValueError(f"handler already registered for job_type {job_type!r}")
        self._handlers[job_type] = handler

    def get(self, job_type: str) -> JobHandler | None:
        return self._handlers.get(job_type)
