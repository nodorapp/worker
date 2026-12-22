"""Reusable report design system: one shared page frame for every PDF
export this worker renders — a branded running header, a free-plan
watermark, consistent typography, a page-number footer — so a new
export type gets a professional look for free and a design tweak (new
accent default, watermark wording, header layout) happens once, here,
instead of in every handler.

Each handler still owns its own content: checklist_pdf_export.py's
items table, observations_pdf_export.py's per-observation sections.
This module only owns the frame around that content — call styles_for()
for paragraph styles and build_report() instead of SimpleDocTemplate
directly.
"""

from __future__ import annotations

import logging
from io import BytesIO
from typing import TYPE_CHECKING, Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import SimpleDocTemplate

from worker.pdf.branding import Branding
from worker.platform.storage import download_object

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

logger = logging.getLogger(__name__)

_PAGE_SIZE = letter
_MARGIN = 0.75 * inch
_HEADER_HEIGHT = 0.6 * inch
_LOGO_MAX_WIDTH = 1.6 * inch
_LOGO_MAX_HEIGHT = 0.38 * inch

# Public: the width a handler's own content has to work with between the
# left/right margins — for sizing a full-width table or card without
# hardcoding the page size/margins a second time in every handler.
CONTENT_WIDTH = _PAGE_SIZE[0] - 2 * _MARGIN


def styles_for(branding: Branding) -> dict[str, ParagraphStyle]:
    """Title/Heading3 colored with the organization's accent (or the
    default), Normal/Muted left plain — handlers use these instead of
    calling getSampleStyleSheet() directly, so an accent or type-scale
    change happens once, here.
    """
    base = getSampleStyleSheet()
    accent = branding.accent()
    return {
        "Title": ParagraphStyle("ReportTitle", parent=base["Title"], textColor=accent),
        "Heading3": ParagraphStyle("ReportHeading3", parent=base["Heading3"], textColor=accent),
        "Normal": base["Normal"],
        "Muted": ParagraphStyle(
            "ReportMuted", parent=base["Normal"], textColor=colors.grey, fontSize=9
        ),
    }


def _fetch_logo(branding: Branding, storage_client: S3Client, bucket: str) -> ImageReader | None:
    """Best-effort: a missing/broken logo never fails the export — same
    posture observations_pdf_export.py's own photo downloads take —
    it just means no logo gets drawn. Reads directly off Spaces with
    this worker's own credentials (worker.platform.storage), the same
    way an observation photo gets embedded — no presigned URL involved,
    since there's no third party here to protect one from.
    """
    if not branding.is_whitelabel or not branding.logo_storage_key:
        return None
    try:
        data = download_object(storage_client, bucket, branding.logo_storage_key)
        return ImageReader(BytesIO(data))
    except Exception:
        logger.warning(
            "skipping org logo %r: failed to download or decode",
            branding.logo_storage_key,
            exc_info=True,
        )
        return None


def _draw_header(
    canvas: Canvas,
    doc: SimpleDocTemplate,
    branding: Branding,
    accent: colors.Color,
    logo: ImageReader | None,
    title: str,
    subtitle: str,
) -> None:
    width, height = _PAGE_SIZE
    left, right = doc.leftMargin, width - doc.rightMargin
    header_top = height - _MARGIN

    canvas.saveState()

    text_left = left
    if logo is not None:
        logo_w, logo_h = logo.getSize()
        scale = min(_LOGO_MAX_WIDTH / logo_w, _LOGO_MAX_HEIGHT / logo_h, 1.0)
        draw_w, draw_h = logo_w * scale, logo_h * scale
        canvas.drawImage(logo, left, header_top - draw_h, width=draw_w, height=draw_h, mask="auto")
        text_left = left + draw_w + 0.15 * inch

    wordmark = (
        branding.organization_name
        if branding.is_whitelabel and branding.organization_name
        else "Nodora"
    )
    canvas.setFont("Helvetica-Bold", 11)
    canvas.setFillColor(colors.black)
    canvas.drawString(text_left, header_top - 12, wordmark)

    canvas.setFont("Helvetica-Bold", 11)
    canvas.setFillColor(colors.black)
    canvas.drawRightString(right, header_top - 12, title)
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(colors.grey)
    canvas.drawRightString(right, header_top - 26, subtitle)

    canvas.setStrokeColor(accent)
    canvas.setLineWidth(1.5)
    canvas.line(left, header_top - 36, right, header_top - 36)
    canvas.restoreState()


def _draw_footer(canvas: Canvas, doc: SimpleDocTemplate) -> None:
    width = _PAGE_SIZE[0]
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawString(doc.leftMargin, 0.5 * inch, "Generated by Nodora")
    canvas.drawRightString(width - doc.rightMargin, 0.5 * inch, f"Page {doc.page}")
    canvas.restoreState()


def _draw_watermark(canvas: Canvas) -> None:
    width, height = _PAGE_SIZE
    canvas.saveState()
    canvas.translate(width / 2, height / 2)
    canvas.rotate(45)
    canvas.setFont("Helvetica-Bold", 54)
    canvas.setFillColor(colors.grey, alpha=0.15)
    canvas.drawCentredString(0, 0, "NODORA — FREE PLAN")
    canvas.restoreState()


def build_report(
    story: list[Any],
    branding: Branding,
    *,
    title: str,
    subtitle: str,
    storage_client: S3Client,
    bucket: str,
) -> bytes:
    """Builds the full PDF: `story` (the handler's own content
    flowables) as the body, wrapped in the shared frame described at
    the top of this module. `title`/`subtitle` (e.g. a project name and
    "Check report") appear in the running header on every page, not
    just a paragraph on page one. `storage_client`/`bucket` are only
    used for a whitelabel org's own logo (see _fetch_logo).
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=_PAGE_SIZE,
        topMargin=_MARGIN + _HEADER_HEIGHT,
        bottomMargin=_MARGIN,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
    )
    accent = branding.accent()
    logo = _fetch_logo(branding, storage_client, bucket)

    def on_page(canvas: Canvas, doc: SimpleDocTemplate) -> None:
        _draw_header(canvas, doc, branding, accent, logo, title, subtitle)
        _draw_footer(canvas, doc)
        if not branding.is_whitelabel:
            _draw_watermark(canvas)

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buffer.getvalue()
