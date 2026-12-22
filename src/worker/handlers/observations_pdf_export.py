"""observations_pdf_export: renders a project's observation log (or a
selected subset of it — see nodora/api's ExportObservationsPDF) to PDF and
uploads it — mirrors checklist_pdf_export.py/minute_pdf_export.py. The
payload shape below is this handler's own (the envelope itself stays
generic): built by nodora/api's observations.Service.ExportObservationsPDF,
which embeds everything needed to render, since this worker has no DB
credentials of its own.

Each observation is its own section (header, metadata, comment, then its
photos), divided from the next by a thin rule, rather than a row in a
single summary table: a table cell can't hold more than one embedded
image cleanly, and a section per observation reads like an actual field
report. A section's header+metadata+comment are kept together across a
page break (KeepTogether) so a header never gets orphaned at the bottom
of a page with its content stranded on the next one; the photo grid is
left free to flow on its own, since splitting a long photo set across
pages reads naturally (the same way scrolling through them would) — and
since a reportlab Table cell can't itself split across a page the way a
top-level flowable can, nothing taller than one section's own text ever
gets held together, or it could overflow a page it would easily have
fit starting fresh.

Zero, one, or many photos is the normal range for an observation, not an
edge case, so the photo grid adapts instead of using one fixed thumbnail
size for every count: a single photo is shown large (nothing else is
competing for the width), two side by side at a medium size, three or
more as a standard thumbnail grid. Every photo is "contain"-fit (scaled
to fit within its cell, never cropped) and centered, so photos of
different aspect ratios still line up into a clean grid instead of
producing ragged row heights.
"""

from __future__ import annotations

import logging
import uuid
from io import BytesIO
from typing import TYPE_CHECKING, Any

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Image, KeepTogether, Paragraph, Spacer, Table, TableStyle

from worker.pdf import report
from worker.pdf.address import format_address
from worker.pdf.branding import Branding
from worker.pdf.text import safe_paragraph_text
from worker.platform.storage import download_object, upload_object
from worker.registry import JobHandler

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

JOB_TYPE = "observations_pdf_export"

_SECTION_GUTTER = 14
_PHOTO_GUTTER = 6

logger = logging.getLogger(__name__)


def _humanize(value: str) -> str:
    """ "photo_report" -> "Photo report", "mobile" -> "Mobile" — every
    raw enum value this payload carries (kind, status, created_from) is
    a lowercase snake_case string meant for code, not a reader.
    """
    return value.replace("_", " ").capitalize()


def _location(observation: dict[str, Any]) -> str:
    lat, lng = observation.get("latitude"), observation.get("longitude")
    if lat is None or lng is None:
        return ""
    return f"{lat:.5f}, {lng:.5f}"


def _accent_hex(color: colors.Color) -> str:
    return (
        f"#{round(color.red * 255):02x}{round(color.green * 255):02x}{round(color.blue * 255):02x}"
    )


def _header_paragraph(o: dict[str, Any], accent_hex: str, style: Any) -> Paragraph:
    text = f"#{o.get('sequence_number', '')} — {safe_paragraph_text(_humanize(o.get('kind', '')))}"
    classification = o.get("classification_label", "")
    if classification:
        text += f' <font color="{accent_hex}">· {safe_paragraph_text(classification)}</font>'
    return Paragraph(text, style)


def _meta_paragraph(o: dict[str, Any], style: Any) -> Paragraph:
    parts = []
    if o.get("status"):
        parts.append(_humanize(o["status"]))
    if o.get("created_from"):
        parts.append(_humanize(o["created_from"]))
    date = str(o.get("created_at", ""))[:10]
    if date:
        parts.append(date)
    location = _location(o)
    if location:
        parts.append(location)
    return Paragraph(safe_paragraph_text(" · ".join(parts)), style)


def _photo_layout(count: int) -> tuple[int, float, float]:
    """cols, box width, box height. Fewer, bigger photos read better than
    a cramped grid when there's only one or two of them; three or more
    falls back to a standard thumbnail grid.
    """
    if count == 1:
        return 1, report.CONTENT_WIDTH, 3.2 * inch
    if count == 2:
        cols, box_h = 2, 2.1 * inch
    else:
        cols, box_h = 3, 1.5 * inch
    box_w = (report.CONTENT_WIDTH - (cols - 1) * _PHOTO_GUTTER) / cols
    return cols, box_w, box_h


def _photo_grid(
    storage_client: S3Client, bucket: str, photos: list[dict[str, Any]]
) -> Table | None:
    """Downloads and sizes each photo for embedding, then arranges them
    into a grid of fixed-size cells with each photo centered and
    contain-fit within its cell. Best-effort throughout: a photo that
    fails to download or decode is skipped (logged, not raised) — never
    let one bad asset fail the whole export job.
    """
    decoded: list[tuple[bytes, int, int]] = []
    for photo in photos:
        key = photo.get("storage_key", "")
        try:
            data = download_object(storage_client, bucket, key)
            width_px, height_px = PILImage.open(BytesIO(data)).size
            decoded.append((data, width_px, height_px))
        except Exception:
            logger.warning(
                "skipping observation photo %r: failed to download or decode", key, exc_info=True
            )
    if not decoded:
        return None

    cols, box_w, box_h = _photo_layout(len(decoded))
    flowables: list[Any] = []
    for data, width_px, height_px in decoded:
        scale = min(box_w / width_px, box_h / height_px)
        flowables.append(Image(BytesIO(data), width=width_px * scale, height=height_px * scale))
    rows = [flowables[i : i + cols] for i in range(0, len(flowables), cols)]
    if rows:
        rows[-1] = rows[-1] + [""] * (cols - len(rows[-1]))

    table = Table(rows, colWidths=[box_w] * cols, rowHeights=[box_h] * len(rows))
    table.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), _PHOTO_GUTTER / 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), _PHOTO_GUTTER / 2),
                ("LEFTPADDING", (0, 0), (-1, -1), _PHOTO_GUTTER / 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), _PHOTO_GUTTER / 2),
            ]
        )
    )
    return table


def _observation_section(
    o: dict[str, Any],
    accent_hex: str,
    styles: dict[str, Any],
    storage_client: S3Client,
    bucket: str,
) -> list[Any]:
    """One observation's flowables: header+metadata+comment kept
    together (see the module docstring for why that's a KeepTogether and
    not, say, a Table cell), followed by its photo grid, free to flow on
    its own.
    """
    comment = o.get("comment", "")
    section: list[Any] = [
        KeepTogether(
            [
                _header_paragraph(o, accent_hex, styles["Heading3"]),
                _meta_paragraph(o, styles["Muted"]),
                Spacer(1, 4),
                Paragraph(safe_paragraph_text(comment) if comment else "—", styles["Normal"]),
            ]
        )
    ]
    photo_grid = _photo_grid(storage_client, bucket, o.get("photos", []))
    if photo_grid is not None:
        section.append(Spacer(1, 8))
        section.append(photo_grid)
    return section


def render_pdf(payload: dict[str, Any], storage_client: S3Client, bucket: str) -> bytes:
    """Builds the PDF: a title/address block, then one section per
    observation (header, metadata, comment, photo grid), wrapped in the
    shared branded report frame. `storage_client`/`bucket` are used both
    for a whitelabel org's own logo and for downloading each observation's
    photos.
    """
    branding = Branding.from_payload(payload.get("branding", {}))
    styles = report.styles_for(branding)
    accent_hex = _accent_hex(branding.accent())

    observations = payload.get("observations", [])
    story: list[Any] = []
    address = format_address(payload.get("project_address", {}))
    if address:
        story.append(Paragraph(safe_paragraph_text(address), styles["Muted"]))
    story.append(
        Paragraph(
            f"{len(observations)} observation{'' if len(observations) == 1 else 's'}",
            styles["Muted"],
        )
    )
    story.append(Spacer(1, 12))

    for i, o in enumerate(observations):
        if i > 0:
            story.append(Spacer(1, _SECTION_GUTTER))
            story.append(HRFlowable(width="100%", thickness=0.75, color=colors.lightgrey))
            story.append(Spacer(1, _SECTION_GUTTER))
        story.extend(_observation_section(o, accent_hex, styles, storage_client, bucket))

    if not observations:
        story.append(Paragraph("No observations.", styles["Normal"]))

    return report.build_report(
        story,
        branding,
        title=payload.get("project_name", ""),
        subtitle="Observation log",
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
        project_id = payload.get("project_id", "unknown")
        key = f"observations-pdf-exports/{project_id}/{uuid.uuid4().hex}.pdf"
        upload_object(storage_client, bucket, key, pdf_bytes, "application/pdf")
        return key

    return handle
