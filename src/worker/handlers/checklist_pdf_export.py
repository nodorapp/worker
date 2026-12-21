"""checklist_pdf_export: renders a filled checklist ("check report" in the
web console's user-facing naming) to PDF and uploads it — ADR-0044's first
real job_type. The payload shape below is this handler's own (the
envelope itself stays generic): built by nodora/api's
checklists.Service.ExportChecklistPDF, which embeds everything needed to
render, since this worker has no DB credentials of its own.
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

JOB_TYPE = "checklist_pdf_export"


def render_pdf(payload: dict[str, Any]) -> bytes:
    """Builds the PDF: a title/project/location/status header, then a
    Concept/Result/Comment table of the checklist's items.
    """
    styles = getSampleStyleSheet()
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    story = [
        Paragraph(
            f"{payload.get('template_name', '')} — {payload.get('norm', '')}", styles["Title"]
        ),
        Paragraph(f"Project: {payload.get('project_name', '')}", styles["Normal"]),
        Paragraph(f"Location: {payload.get('location', '')}", styles["Normal"]),
        Paragraph(
            f"Status: {'Finished' if payload.get('is_finished') else 'In progress'}",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    rows: list[list[str]] = [["Concept", "Result", "Comment"]]
    for item in payload.get("items", []):
        passes = item.get("passes")
        result = "Pass" if passes is True else "Fail" if passes is False else "Pending"
        rows.append([item.get("concept", ""), result, item.get("comment", "")])

    table = Table(rows, colWidths=[220, 70, 180])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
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
        checklist_id = payload.get("checklist_id", "unknown")
        key = f"checklist-pdf-exports/{checklist_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
