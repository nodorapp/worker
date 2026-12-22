"""observations_pdf_export: renders a project's observation log (or a
selected subset of it — see nodora/api's ExportObservationsPDF) to PDF and
uploads it — mirrors checklist_pdf_export.py/minute_pdf_export.py. The
payload shape below is this handler's own (the envelope itself stays
generic): built by nodora/api's observations.Service.ExportObservationsPDF,
which embeds everything needed to render, since this worker has no DB
credentials of its own.

Each observation is a two-column row — a fixed-size photo (or small photo
grid) on the left, its header/metadata on the right — followed by its
comment as a full-width paragraph indented to the text column, and
divided from the next observation by a thin rule. Columns and rows read
as one aligned report, the way a real inspection log or photo log is
laid out, instead of a list of unrelated text-then-image blocks.

The left column is always the same fixed size, whether an observation
has one photo or several: one photo fills the whole box; two or more
share it as a small grid (up to 4 shown, "+N more" noted below the grid
for the rest). This keeps the row's visual weight equitable regardless
of how many photos an observation happens to have — a 1-photo and a
4-photo observation take up the same footprint, so no row reads as
oddly oversized next to its neighbors. Every photo is "contain"-fit
(scaled to fit its cell, never cropped) and centered. A photo-less
observation skips the column entirely rather than leaving it blank, so
the header/metadata and comment use the full row width instead of
leaving dead space.

The comment is never a cell in the row's own Table, even though it
reads as part of the same row: a reportlab Table row can't split across
a page no matter what's inside it — not even a plain Paragraph, which
normally splits fine as a top-level flowable — so an unusually long
comment inside a row cell would make the whole row taller than any
single page and raise a LayoutError, despite the row easily fitting a
fresh page on its own. Keeping the comment as a free-standing Paragraph
right after the row (indented via its own style to visually line up
under the text column) sidesteps that entirely: it splits across pages
like any other paragraph, and the row above it stays small and bounded
by the fixed photo box height. The header+metadata inside the row ARE
wrapped in KeepTogether when there's no photo (a top-level flowable,
safe); inside the row's Table they aren't, for the same reason — a
KeepTogether nested in a Table cell hits the identical LayoutError the
first time the row doesn't fit the remaining page space. Two short
lines have no real orphaning risk, so nothing is lost by leaving it out
there.
"""

from __future__ import annotations

import logging
import uuid
from io import BytesIO
from typing import TYPE_CHECKING, Any

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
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
_ROW_GUTTER = 36
_TEXT_TOP_MARGIN = 6
_UNBOUNDED = 1_000_000
_PHOTO_COL_WIDTH = 2.3 * inch
_PHOTO_BOX_HEIGHT = 2.3 * inch
_PHOTO_GRID_MAX = 4
_TEXT_COL_WIDTH = report.CONTENT_WIDTH - _PHOTO_COL_WIDTH - _ROW_GUTTER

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
    if o.get("created_by_name"):
        parts.append(f"By {o['created_by_name']}")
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


def _photo_grid_shape(count: int) -> tuple[int, int]:
    """cols, rows for up to _PHOTO_GRID_MAX photos sharing one fixed
    box: 1 photo fills it whole, 2 share it side by side, 3-4 share it
    as a 2x2 grid (a 3rd cell left blank). The box's overall footprint
    never changes, only how it's divided.
    """
    if count <= 1:
        return 1, 1
    if count == 2:
        return 2, 1
    return 2, 2


def _photo_cell(
    storage_client: S3Client, bucket: str, photos: list[dict[str, Any]], style: Any
) -> list[Any] | None:
    """Downloads and sizes up to _PHOTO_GRID_MAX photos for embedding,
    then arranges them into a grid that always fills the same fixed box
    (see _photo_grid_shape), each photo centered and contain-fit within
    its cell. Any photo beyond that cap is left off the grid but counted
    in a "+N more" caption, so the box's footprint never grows with the
    count. Best-effort throughout: a photo that fails to download or
    decode is skipped (logged, not raised) — never let one bad asset
    fail the whole export job.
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

    shown, remaining = decoded[:_PHOTO_GRID_MAX], decoded[_PHOTO_GRID_MAX:]
    cols, rows_n = _photo_grid_shape(len(shown))
    box_w = (_PHOTO_COL_WIDTH - (cols - 1) * _PHOTO_GUTTER) / cols
    box_h = (_PHOTO_BOX_HEIGHT - (rows_n - 1) * _PHOTO_GUTTER) / rows_n

    flowables: list[Any] = []
    for data, width_px, height_px in shown:
        scale = min(box_w / width_px, box_h / height_px)
        flowables.append(Image(BytesIO(data), width=width_px * scale, height=height_px * scale))
    flowables += [""] * (cols * rows_n - len(flowables))
    grid_rows = [flowables[i : i + cols] for i in range(0, len(flowables), cols)]

    grid = Table(grid_rows, colWidths=[box_w] * cols, rowHeights=[box_h] * rows_n)
    grid.setStyle(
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
    cell: list[Any] = [grid]
    if remaining:
        cell.append(Spacer(1, 2))
        label = f"+{len(remaining)} more photo{'' if len(remaining) == 1 else 's'}"
        cell.append(Paragraph(label, style))
    return cell


def _observation_section(
    o: dict[str, Any],
    accent_hex: str,
    styles: dict[str, Any],
    storage_client: S3Client,
    bucket: str,
) -> list[Any]:
    """One observation's flowables: a two-column row (fixed-size photo
    cell on the left, header/metadata on the right) when it has photos,
    or just the header/metadata when it doesn't, followed in both cases
    by the comment as a full-width paragraph below — see the module
    docstring for why the comment is never inside the row's own Table.
    """
    comment = o.get("comment", "")
    comment_text = safe_paragraph_text(comment) if comment else "—"
    header = _header_paragraph(o, accent_hex, styles["Heading3"])
    meta = _meta_paragraph(o, styles["Muted"])

    photo_cell = _photo_cell(storage_client, bucket, o.get("photos", []), styles["Muted"])
    if photo_cell is None:
        comment_paragraph = Paragraph(comment_text, styles["Normal"])
        return [KeepTogether([header, meta]), Spacer(1, 4), comment_paragraph]

    # The comment is deliberately NOT a cell in the row's own Table
    # below: a Table row can never split across a page, so an unusually
    # long comment inside one would make the whole row too tall for any
    # page and raise a LayoutError, even though the row (photo cell
    # included) easily fits a fresh page on its own. Rendered as a
    # free-standing Paragraph instead — indented to align under the text
    # column, not the photo — it keeps the same visual column alignment
    # while still splitting across pages like any other paragraph.
    indented = ParagraphStyle(
        "ReportObservationComment",
        parent=styles["Normal"],
        leftIndent=_PHOTO_COL_WIDTH + _ROW_GUTTER,
    )
    comment_paragraph = Paragraph(comment_text, indented)

    text_cell: list[Any] = [header, meta]
    # A dedicated empty spacer column, not padding on the photo column:
    # a cell's RIGHTPADDING only insets its own content, it doesn't push
    # the next column over — Table column boundaries come from colWidths
    # alone. That gave header/meta a gutter that silently did nothing
    # (they stayed flush against the photo) while the comment below,
    # positioned via its own leftIndent rather than a Table column,
    # moved correctly — the exact mismatch this spacer column fixes.
    row = Table(
        [[photo_cell, "", text_cell]],
        colWidths=[_PHOTO_COL_WIDTH, _ROW_GUTTER, _TEXT_COL_WIDTH],
    )
    row.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )

    # The row's own height is set by whichever cell is taller — almost
    # always the fixed-size photo cell, not the two-line header/meta
    # text beside it. Left alone, the comment below would start only
    # after the row's full (photo) height, leaving a tall dead gap under
    # the short text column instead of continuing right beneath it. A
    # negative Spacer pulls the comment back up by exactly that gap, so
    # it starts _TEXT_TOP_MARGIN below the text column (beside the
    # remaining photo height, like a real two-column layout) and simply
    # continues past the row's bottom on its own once it runs longer
    # than the photo is tall — never overlapping the header/meta above
    # it, since the pulled-up position can't go above their own height.
    _, text_height = text_cell[0].wrap(_TEXT_COL_WIDTH, _UNBOUNDED)
    text_height += text_cell[1].wrap(_TEXT_COL_WIDTH, _UNBOUNDED)[1]
    _, row_height = row.wrap(report.CONTENT_WIDTH, _UNBOUNDED)
    gap_spacer = Spacer(1, _TEXT_TOP_MARGIN - (row_height - text_height))

    # Pulling the comment up like that makes the FRAME's cursor land at
    # text_height + _TEXT_TOP_MARGIN + comment_height after it — by
    # construction, regardless of the photo's own height (the pulled-up
    # amount exactly cancels row_height out of that sum). When the photo
    # is taller than the text + comment together (the common case for a
    # short note), that cursor position is still above the photo's own
    # bottom edge, so the next observation's divider would get drawn
    # over the still-visible rest of the image. A trailing Spacer tops
    # the cursor back up to the photo's bottom whenever it would
    # otherwise land short of it — a no-op (0) once the comment alone
    # already runs past the photo, which keeps splitting across pages
    # exactly as before.
    _, comment_height = comment_paragraph.wrap(report.CONTENT_WIDTH, _UNBOUNDED)
    reserved = text_height + _TEXT_TOP_MARGIN + comment_height
    trailing_spacer = Spacer(1, max(0.0, row_height - reserved))
    return [row, gap_spacer, comment_paragraph, trailing_spacer]


def render_pdf(payload: dict[str, Any], storage_client: S3Client, bucket: str) -> bytes:
    """Builds the PDF: a title/address block, then one row per
    observation (photo cell, header/metadata/comment), wrapped in the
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
