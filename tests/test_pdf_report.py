from io import BytesIO
from unittest.mock import MagicMock

from PIL import Image as PILImage
from pypdf import PdfReader
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph

from worker.pdf.branding import Branding
from worker.pdf.report import build_report

_styles = getSampleStyleSheet()


def _story() -> list:
    return [Paragraph("hello", _styles["Normal"])]


def _build(
    branding: Branding, storage_client: MagicMock | None = None, title: str = "Tower A"
) -> bytes:
    return build_report(
        _story(),
        branding,
        title=title,
        subtitle="Check report",
        storage_client=storage_client or MagicMock(),
        bucket="my-bucket",
    )


def test_build_report_produces_a_real_pdf() -> None:
    pdf_bytes = _build(Branding())

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_free_plan_shows_the_watermark_and_the_nodora_wordmark() -> None:
    pdf_bytes = _build(Branding(is_whitelabel=False))

    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert "NODORA — FREE PLAN" in text
    assert "Nodora" in text


def test_whitelabel_hides_the_watermark_and_shows_the_organization_name() -> None:
    branding = Branding(organization_name="Acme Construction", is_whitelabel=True)
    pdf_bytes = _build(branding)

    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert "NODORA — FREE PLAN" not in text
    assert "Acme Construction" in text


def _fake_s3_get_object_response(image_bytes: bytes) -> dict:
    # Mirrors boto3's get_object response shape: Body is a stream-like
    # object with a .read() method, same as download_object expects.
    return {"Body": BytesIO(image_bytes)}


def _png_bytes(size: tuple[int, int] = (40, 20)) -> bytes:
    buffer = BytesIO()
    PILImage.new("RGB", size, color="blue").save(buffer, format="PNG")
    return buffer.getvalue()


def test_whitelabel_embeds_the_fetched_logo() -> None:
    branding = Branding(
        organization_name="Acme",
        is_whitelabel=True,
        logo_storage_key="organizations/org-1/logo/abc",
    )
    fake_client = MagicMock()
    fake_client.get_object.return_value = _fake_s3_get_object_response(_png_bytes())

    pdf_bytes = _build(branding, fake_client)

    fake_client.get_object.assert_called_once_with(
        Bucket="my-bucket", Key="organizations/org-1/logo/abc"
    )
    xobjects = PdfReader(BytesIO(pdf_bytes)).pages[0]["/Resources"].get("/XObject")  # type: ignore[attr-defined]
    assert xobjects is not None
    assert any(obj.get_object().get("/Subtype") == "/Image" for obj in xobjects.values())


def test_a_failed_logo_fetch_does_not_raise() -> None:
    branding = Branding(
        organization_name="Acme",
        is_whitelabel=True,
        logo_storage_key="organizations/org-1/logo/abc",
    )
    fake_client = MagicMock()
    fake_client.get_object.side_effect = RuntimeError("boom")

    pdf_bytes = _build(branding, fake_client)

    assert pdf_bytes.startswith(b"%PDF")
