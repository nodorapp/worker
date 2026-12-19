"""Runtime configuration, loaded from environment variables (see .env.example).

Mirrors the Go backend's internal/platform/config naming for the variables
the two services share (REDIS_URL, SPACES_*) — this worker points at the
same Redis instance and the same Spaces bucket as nodora/api (ADR-0044).
"""

from __future__ import annotations

import os
from dataclasses import dataclass


class ConfigError(Exception):
    """Raised when a required environment variable is missing."""


@dataclass(frozen=True)
class Config:
    redis_url: str

    spaces_key: str
    spaces_secret: str
    spaces_bucket: str
    spaces_region: str

    # The Go API's internal-network base URL and the service-to-service
    # secret this worker sends as X-Internal-Secret on the status callback
    # (ADR-0044). Deliberately separate from nodora/api's own public
    # API_BASE_URL — that one's for links handed to end users; this one's
    # for a call Go's own internal-only endpoints expect, never from a
    # browser or the mobile app.
    internal_api_base_url: str
    internal_api_secret: str


def _require(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise ConfigError(f"{name} is required")
    return value


def load() -> Config:
    """Reads configuration from the process environment.

    Every field is required: nothing in this worker can run without Redis,
    Spaces, and the Go API's internal callback all reachable, so failing at
    startup is preferable to a runtime failure on the first job.
    """
    return Config(
        redis_url=_require("REDIS_URL"),
        spaces_key=_require("SPACES_KEY"),
        spaces_secret=_require("SPACES_SECRET"),
        spaces_bucket=_require("SPACES_BUCKET"),
        spaces_region=_require("SPACES_REGION"),
        internal_api_base_url=_require("INTERNAL_API_BASE_URL"),
        internal_api_secret=_require("INTERNAL_API_SECRET"),
    )
