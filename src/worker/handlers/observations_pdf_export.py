"""observations_pdf_export: renders a project's observation log to PDF and
uploads it — mirrors checklist_pdf_export.py/minute_pdf_export.py. The
payload shape below is this handler's own (the envelope itself stays
generic): built by nodora/api's observations.Service.ExportObservationsPDF,
which embeds everything needed to render, since this worker has no DB
credentials of its own. Photos aren't embedded (see that method's own
comment) — this is a text report: sequence, kind, comment, classification,
status, location, source, and date, one row per observation.
"""

from __future__ import annotations

import uuid
from io import BytesIO
from typing import TYPE_CHECKING, Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from worker.platform.storage import upload_object
from worker.registry import JobHandler

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

JOB_TYPE = "observations_pdf_export"


def _location(observation: dict[str, Any]) -> str:
    lat, lng = observation.get("latitude"), observation.get("longitude")
    if lat is None or lng is None:
        return ""
    return f"{lat}, {lng}"


def render_pdf(payload: dict[str, Any]) -> bytes:
    """Builds the PDF: a title/project header, then a table of every
    observation (sequence, kind, classification, status, comment,
    location, source, date).
    """
    styles = getSampleStyleSheet()
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    story = [
        Paragraph("Observation log", styles["Title"]),
        Paragraph(f"Project: {payload.get('project_name', '')}", styles["Normal"]),
        Spacer(1, 12),
    ]

    rows: list[list[str]] = [
        ["#", "Kind", "Classification", "Status", "Comment", "Location", "Source", "Date"]
    ]
    for o in payload.get("observations", []):
        rows.append(
            [
                str(o.get("sequence_number", "")),
                o.get("kind", ""),
                o.get("classification_label", ""),
                o.get("status", ""),
                o.get("comment", ""),
                _location(o),
                o.get("created_from", ""),
                str(o.get("created_at", ""))[:10],
            ]
        )
    table = Table(rows, colWidths=[20, 55, 65, 45, 140, 75, 45, 65])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(table)

    doc.build(story)
    return buffer.getvalue()


def build_handler(storage_client: S3Client, bucket: str) -> JobHandler:
    """Binds the Spaces client/bucket (main.build_consumer's job, not this
    module's own global state) into a plain `payload -> result_object_key`
    callable the HandlerRegistry can register directly.
    """

    def handle(payload: dict[str, Any]) -> str:
        pdf_bytes = render_pdf(payload)
        project_id = payload.get("project_id", "unknown")
        key = f"observations-pdf-exports/{project_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
