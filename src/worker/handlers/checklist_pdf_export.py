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

from reportlab.graphics.shapes import Circle, Drawing, Line
from reportlab.lib import colors
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from worker.pdf import report
from worker.pdf.branding import Branding
from worker.platform.storage import upload_object
from worker.registry import JobHandler

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

JOB_TYPE = "checklist_pdf_export"


def _format_address(address: dict[str, Any]) -> str:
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


_ICON_SIZE = 16
_PASS_COLOR = colors.HexColor("#1a8a3e")
_FAIL_COLOR = colors.HexColor("#c0392b")
_PENDING_COLOR = colors.HexColor("#9a9a9a")


def _result_icon(passes: bool | None) -> Drawing:
    """A small colored badge standing in for the Pass/Fail/Pending words a
    reader previously had to read one row at a time — a glance at the
    color (and shape, so it still reads for colorblind readers) now
    tells the story down the whole column at once.
    """
    d = Drawing(_ICON_SIZE, _ICON_SIZE)
    cx = cy = _ICON_SIZE / 2
    r = _ICON_SIZE / 2 - 1
    if passes is True:
        d.add(Circle(cx, cy, r, fillColor=_PASS_COLOR, strokeColor=None))
        d.add(Line(cx - 3.5, cy, cx - 1, cy - 2.5, strokeColor=colors.white, strokeWidth=1.6))
        d.add(Line(cx - 1, cy - 2.5, cx + 4, cy + 3.5, strokeColor=colors.white, strokeWidth=1.6))
    elif passes is False:
        d.add(Circle(cx, cy, r, fillColor=_FAIL_COLOR, strokeColor=None))
        d.add(Line(cx - 3, cy - 3, cx + 3, cy + 3, strokeColor=colors.white, strokeWidth=1.6))
        d.add(Line(cx - 3, cy + 3, cx + 3, cy - 3, strokeColor=colors.white, strokeWidth=1.6))
    else:
        d.add(Circle(cx, cy, r, fillColor=_PENDING_COLOR, strokeColor=None))
        d.add(Line(cx - 3, cy, cx + 3, cy, strokeColor=colors.white, strokeWidth=1.6))
    return d


def render_pdf(payload: dict[str, Any], storage_client: S3Client, bucket: str) -> bytes:
    """Builds the PDF: a title/location/status block, then a
    Concept/Result/Comment table of the checklist's items, wrapped in
    the shared branded report frame. `storage_client`/`bucket` are
    passed straight through to report.build_report, for a whitelabel
    org's own logo.
    """
    branding = Branding.from_payload(payload.get("branding", {}))
    styles = report.styles_for(branding)

    story: list[Any] = [
        Paragraph(
            f"{payload.get('template_name', '')} — {payload.get('norm', '')}", styles["Title"]
        ),
    ]
    # The checklist's own ad-hoc location text (e.g. "Site A") and the
    # project's saved address are two different things, but a reader
    # doesn't need them on separate lines — combined onto one "Location:"
    # line, and the line itself is dropped rather than left as a bare,
    # empty label when neither is set.
    address = _format_address(payload.get("project_address", {}))
    location = payload.get("location", "")
    location_line = " — ".join(part for part in (location, address) if part)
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

    rows: list[list[Any]] = [["Concept", "Comment", "Result"]]
    for item in payload.get("items", []):
        rows.append(
            [item.get("concept", ""), item.get("comment", ""), _result_icon(item.get("passes"))]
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
