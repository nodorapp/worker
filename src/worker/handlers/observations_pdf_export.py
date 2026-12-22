"""observations_pdf_export: renders a project's observation log (or a
selected subset of it — see nodora/api's ExportObservationsPDF) to PDF and
uploads it — mirrors checklist_pdf_export.py/minute_pdf_export.py. The
payload shape below is this handler's own (the envelope itself stays
generic): built by nodora/api's observations.Service.ExportObservationsPDF,
which embeds everything needed to render, since this worker has no DB
credentials of its own.

Laid out as one section per observation (header line, comment, details,
then its photos) rather than a single summary table: a table cell can't
hold more than one embedded image cleanly, and a section per observation
reads like an actual field report.
"""

from __future__ import annotations

import logging
import uuid
from io import BytesIO
from typing import TYPE_CHECKING, Any

from PIL import Image as PILImage
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from worker.platform.storage import download_object, upload_object
from worker.registry import JobHandler

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

JOB_TYPE = "observations_pdf_export"

_PHOTO_WIDTH = 1.8 * inch
_PHOTOS_PER_ROW = 3

logger = logging.getLogger(__name__)


def _location(observation: dict[str, Any]) -> str:
    lat, lng = observation.get("latitude"), observation.get("longitude")
    if lat is None or lng is None:
        return ""
    return f"{lat}, {lng}"


def _photo_flowables(
    storage_client: S3Client, bucket: str, photos: list[dict[str, Any]]
) -> list[Image]:
    """Downloads and sizes each photo for embedding. Best-effort: a photo
    that fails to download or decode is skipped (logged, not raised) —
    never let one bad asset fail the whole export job, the same posture
    nodora/api's classificationLabels/trackUsage already take.
    """
    flowables = []
    for photo in photos:
        key = photo.get("storage_key", "")
        try:
            data = download_object(storage_client, bucket, key)
            width_px, height_px = PILImage.open(BytesIO(data)).size
            height = _PHOTO_WIDTH * height_px / width_px
            flowables.append(Image(BytesIO(data), width=_PHOTO_WIDTH, height=height))
        except Exception:
            logger.warning(
                "skipping observation photo %r: failed to download or decode", key, exc_info=True
            )
    return flowables


def _photo_rows(photo_flowables: list[Image]) -> Table | None:
    """Arranges embedded photos a few per row (reportlab flowables don't
    auto-wrap), as a borderless Table. None if there's nothing to show.
    """
    if not photo_flowables:
        return None
    rows = [
        photo_flowables[i : i + _PHOTOS_PER_ROW]
        for i in range(0, len(photo_flowables), _PHOTOS_PER_ROW)
    ]
    table = Table(rows)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


def render_pdf(payload: dict[str, Any], storage_client: S3Client, bucket: str) -> bytes:
    """Builds the PDF: a title/project header, then one section per
    observation (sequence/kind/classification/status, comment, location/
    source/date, and its embedded photos).
    """
    styles = getSampleStyleSheet()
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)

    story: list[Any] = [
        Paragraph("Observation log", styles["Title"]),
        Paragraph(f"Project: {payload.get('project_name', '')}", styles["Normal"]),
        Spacer(1, 16),
    ]

    for o in payload.get("observations", []):
        header = f"#{o.get('sequence_number', '')} — {o.get('kind', '')}"
        classification = o.get("classification_label", "")
        if classification != "":
            header += f" — {classification}"
        story.append(Paragraph(header, styles["Heading3"]))

        comment = o.get("comment", "")
        story.append(Paragraph(comment if comment != "" else "—", styles["Normal"]))

        details = (
            f"Status: {o.get('status', '')} · Location: {_location(o) or '—'} · "
            f"Source: {o.get('created_from', '')} · Date: {str(o.get('created_at', ''))[:10]}"
        )
        story.append(Paragraph(details, styles["Normal"]))

        photo_table = _photo_rows(_photo_flowables(storage_client, bucket, o.get("photos", [])))
        if photo_table is not None:
            story.append(Spacer(1, 6))
            story.append(photo_table)

        story.append(Spacer(1, 14))

    if not payload.get("observations"):
        story.append(Paragraph("No observations.", styles["Normal"]))

    doc.build(story)
    return buffer.getvalue()


def build_handler(storage_client: S3Client, bucket: str) -> JobHandler:
    """Binds the Spaces client/bucket (main.build_consumer's job, not this
    module's own global state) into a plain `payload -> result_object_key`
    callable the HandlerRegistry can register directly.
    """

    def handle(payload: dict[str, Any]) -> str:
        pdf_bytes = render_pdf(payload, storage_client, bucket)
        project_id = payload.get("project_id", "unknown")
        key = f"observations-pdf-exports/{project_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
