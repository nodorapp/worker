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


def _require(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise ConfigError(f"{name} is required")
    return value


def load() -> Config:
    """Reads configuration from the process environment.

    Every field is required: Phase 0 has no handler that can run without
    Redis or Spaces reachable, so failing at startup is preferable to a
    runtime failure on the first job.
    """
    return Config(
        redis_url=_require("REDIS_URL"),
        spaces_key=_require("SPACES_KEY"),
        spaces_secret=_require("SPACES_SECRET"),
        spaces_bucket=_require("SPACES_BUCKET"),
        spaces_region=_require("SPACES_REGION"),
    )
