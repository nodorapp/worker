"""checklist_pdf_export: renders a filled checklist ("check report" in the
web console's user-facing naming) to PDF and uploads it — ADR-0044's first
real job_type. The payload shape below is this handler's own (the
envelope itself stays generic): built by nodora/api's
checklists.Service.ExportChecklistPDF, which embeds everything needed to
render, since this worker has no DB credentials of its own.

Uses the shared report design system (worker.pdf.report) for its page
frame (branded header, free-plan watermark, footer) — this handler only
builds its own content: the title/location/status block and the
Concept/Result/Comment table.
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

JOB_TYPE = "checklist_pdf_export"


def _result_icon(passes: bool | None) -> Any:
    """Maps a checklist item's tri-state Passes onto a shared status
    badge: a reader can now scan the whole Result column by color/shape
    instead of reading "Pass"/"Fail"/"Pending" one row at a time.
    """
    if passes is True:
        return status_icon("positive")
    if passes is False:
        return status_icon("negative")
    return status_icon("neutral")


def render_pdf(payload: dict[str, Any], storage_client: S3Client, bucket: str) -> bytes:
    """Builds the PDF: a title/location/status block, then a
    Concept/Result/Comment table of the checklist's items, wrapped in
    the shared branded report frame. `storage_client`/`bucket` are
    passed straight through to report.build_report, for a whitelabel
    org's own logo.
    """
    branding = Branding.from_payload(payload.get("branding", {}))
    styles = report.styles_for(branding)

    template_name = safe_paragraph_text(payload.get("template_name", ""))
    norm = safe_paragraph_text(payload.get("norm", ""))
    story: list[Any] = [Paragraph(f"{template_name} — {norm}", styles["Title"])]
    # The checklist's own ad-hoc location text (e.g. "Site A") and the
    # project's saved address are two different things, but a reader
    # doesn't need them on separate lines — combined onto one "Location:"
    # line, and the line itself is dropped rather than left as a bare,
    # empty label when neither is set.
    address = format_address(payload.get("project_address", {}))
    location = payload.get("location", "")
    location_line = " — ".join(safe_paragraph_text(part) for part in (location, address) if part)
    if location_line:
        story.append(Paragraph(f"Location: {location_line}", styles["Normal"]))
    story.extend(
        [
            Paragraph(
                f"Status: {'Finished' if payload.get('is_finished') else 'In progress'}",
                styles["Normal"],
            ),
            Spacer(1, 12),
        ]
    )

    # Concept/Comment are wrapped in Paragraph flowables, not passed as
    # plain strings — a Table cell holding a plain string never wraps to
    # the column width, it just overflows past the table's own border
    # for anything longer than the column (a real bug seen with a long
    # comment). A Paragraph wraps properly because it knows its own width.
    rows: list[list[Any]] = [["Concept", "Comment", "Result"]]
    for item in payload.get("items", []):
        rows.append(
            [
                Paragraph(safe_paragraph_text(item.get("concept", "")), styles["Normal"]),
                Paragraph(safe_paragraph_text(item.get("comment", "")), styles["Normal"]),
                _result_icon(item.get("passes")),
            ]
        )

    table = Table(rows, colWidths=[200, 220, 50])
    table.setStyle(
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
    story.append(table)

    return report.build_report(
        story,
        branding,
        title=payload.get("project_name", ""),
        subtitle="Check report",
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
        checklist_id = payload.get("checklist_id", "unknown")
        key = f"checklist-pdf-exports/{checklist_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
