"""The `echo` handler — not a real job. Its only purpose is proving the
plumbing end-to-end (ADR-0044, Phase 3 of the worker plan): enqueue from Go,
have the worker pick it up and call back, see the client poll into
`completed`. It does no PDF/image work and touches no storage.
"""

from __future__ import annotations

from typing import Any

JOB_TYPE = "echo"


def handle(payload: dict[str, Any]) -> str:
    """Echoes `payload["message"]` back as a fake result_object_key."""
    message = payload.get("message", "")
    return f"echo/{message}"
