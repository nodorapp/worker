"""minute_pdf_export: renders a meeting minute to PDF and uploads it —
ADR-0044's second real job_type, mirroring checklist_pdf_export.py. The
payload shape below is this handler's own (the envelope itself stays
generic): built by nodora/api's minutes.Service.ExportMinutePDF, which
embeds everything needed to render, since this worker has no DB
credentials of its own.

Uses the shared report design system (worker.pdf.report) for its page
frame (branded header, free-plan watermark, footer) — this handler only
builds its own content: the title/address/status block, the
Point/Conclusion table, and the Name/Email/Signed table.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from reportlab.lib import colors
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from worker.pdf import report
from worker.pdf.address import format_address
from worker.pdf.branding import Branding
from worker.pdf.icons import status_icon
from worker.pdf.text import safe_paragraph_text
from worker.platform.storage import upload_object
from worker.registry import JobHandler

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

JOB_TYPE = "minute_pdf_export"


def render_pdf(payload: dict[str, Any], storage_client: S3Client, bucket: str) -> bytes:
    """Builds the PDF: a title/address/status block, a Point/Conclusion
    table, then a Name/Email/Signed table, wrapped in the shared branded
    report frame. `storage_client`/`bucket` are passed straight through
    to report.build_report, for a whitelabel org's own logo.
    """
    branding = Branding.from_payload(payload.get("branding", {}))
    styles = report.styles_for(branding)

    story: list[Any] = [Paragraph(safe_paragraph_text(payload.get("topic", "")), styles["Title"])]
    address = format_address(payload.get("project_address", {}))
    if address:
        story.append(Paragraph(f"Address: {safe_paragraph_text(address)}", styles["Normal"]))
    story.extend(
        [
            Paragraph(
                f"Status: {'Finished' if payload.get('is_finished') else 'Draft'}", styles["Normal"]
            ),
            Spacer(1, 12),
        ]
    )

    # Point/Conclusion are wrapped in Paragraph flowables, not passed as
    # plain strings — a Table cell holding a plain string never wraps to
    # the column width, it just overflows past the table's own border
    # for anything longer than the column (a real bug seen with a long
    # conclusion). A Paragraph wraps properly because it knows its own width.
    point_rows: list[list[Any]] = [["Point", "Conclusion"]]
    for point in payload.get("points", []):
        point_rows.append(
            [
                Paragraph(safe_paragraph_text(point.get("point", "")), styles["Normal"]),
                Paragraph(safe_paragraph_text(point.get("conclusion", "")), styles["Normal"]),
            ]
        )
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
    story.append(Paragraph("Participants", styles["Heading3"]))

    participant_rows: list[list[Any]] = [["Name", "Email", "Signed"]]
    for participant in payload.get("participants", []):
        signed_icon = status_icon("positive" if participant.get("signed") else "neutral")
        participant_rows.append(
            [
                Paragraph(safe_paragraph_text(participant.get("name", "")), styles["Normal"]),
                Paragraph(safe_paragraph_text(participant.get("email", "")), styles["Normal"]),
                signed_icon,
            ]
        )
    participants_table = Table(participant_rows, colWidths=[180, 200, 50])
    participants_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (-1, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (-1, 1), (-1, -1), 6),
            ]
        )
    )
    story.append(participants_table)

    return report.build_report(
        story,
        branding,
        title=payload.get("project_name", ""),
        subtitle="Meeting minutes",
        storage_client=storage_client,
        bucket=bucket,
    )


def build_handler(storage_client: S3Client, bucket: str) -> JobHandler:
    """Binds the Spaces client/bucket (main.build_consumer's job, not this
    module's own global state) into a plain `payload -> result_object_key`
    callable the HandlerRegistry can register directly.
    """

    def handle(payload: dict[str, Any]) -> str:
        pdf_bytes = render_pdf(payload, storage_client, bucket)
        minute_id = payload.get("minute_id", "unknown")
        key = f"minute-pdf-exports/{minute_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
