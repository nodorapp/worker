"""minute_pdf_export: renders a meeting minute to PDF and uploads it —
ADR-0044's second real job_type, mirroring checklist_pdf_export.py. The
payload shape below is this handler's own (the envelope itself stays
generic): built by nodora/api's minutes.Service.ExportMinutePDF, which
embeds everything needed to render, since this worker has no DB
credentials of its own.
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

JOB_TYPE = "minute_pdf_export"


def render_pdf(payload: dict[str, Any]) -> bytes:
    """Builds the PDF: a title/project/status header, a Point/Conclusion
    table, then a Participant/Signed table.
    """
    styles = getSampleStyleSheet()
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    story = [
        Paragraph(payload.get("topic", ""), styles["Title"]),
        Paragraph(f"Project: {payload.get('project_name', '')}", styles["Normal"]),
        Paragraph(
            f"Status: {'Finished' if payload.get('is_finished') else 'Draft'}", styles["Normal"]
        ),
        Spacer(1, 12),
    ]

    point_rows: list[list[str]] = [["Point", "Conclusion"]]
    for point in payload.get("points", []):
        point_rows.append([point.get("point", ""), point.get("conclusion", "")])
    points_table = Table(point_rows, colWidths=[250, 220])
    points_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(points_table)
    story.append(Spacer(1, 16))
    story.append(Paragraph("Participants", styles["Heading2"]))

    participant_rows: list[list[str]] = [["Name", "Email", "Signed"]]
    for participant in payload.get("participants", []):
        signed = "Yes" if participant.get("signed") else "No"
        participant_rows.append([participant.get("name", ""), participant.get("email", ""), signed])
    participants_table = Table(participant_rows, colWidths=[180, 200, 90])
    participants_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(participants_table)

    doc.build(story)
    return buffer.getvalue()


def build_handler(storage_client: S3Client, bucket: str) -> JobHandler:
    """Binds the Spaces client/bucket (main.build_consumer's job, not this
    module's own global state) into a plain `payload -> result_object_key`
    callable the HandlerRegistry can register directly.
    """

    def handle(payload: dict[str, Any]) -> str:
        pdf_bytes = render_pdf(payload)
        minute_id = payload.get("minute_id", "unknown")
        key = f"minute-pdf-exports/{minute_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
