"""Shared by every handler that shows a project's saved address in its
report header (checklist_pdf_export.py, minute_pdf_export.py) — one
formatting rule so they can never drift apart.
"""

from __future__ import annotations

from typing import Any


def format_address(address: dict[str, Any]) -> str:
    """Joins whichever of street/city/state/postal_code/country the
    project actually has set, in that order, skipping empty ones — a
    project's address is optional and often partial (e.g. city/country
    only), so this never prints stray ", ," for the fields it lacks.
    """
    parts = [
        address.get("street", ""),
        address.get("city", ""),
        address.get("state", ""),
        address.get("postal_code", ""),
        address.get("country", ""),
    ]
    return ", ".join(p for p in parts if p)
