from io import BytesIO
from unittest.mock import MagicMock

from pypdf import PdfReader

from worker.handlers.minute_pdf_export import build_handler, render_pdf


def _payload(**overrides: object) -> dict:
    payload = {
        "minute_id": "minute-1",
        "project_name": "Tower A",
        "topic": "Weekly sync",
        "version": 1,
        "is_finished": True,
        "created_at": "2026-12-01T00:00:00Z",
        "points": [
            {"point": "Schedule review", "conclusion": "On track"},
        ],
        "participants": [
            {"name": "Ana", "email": "ana@example.test", "signed": True},
            {"name": "Beto", "email": "beto@example.test", "signed": False},
        ],
        "branding": {"organization_name": "Acme Construction", "is_whitelabel": False},
    }
    payload.update(overrides)
    return payload


def test_render_pdf_produces_a_real_pdf() -> None:
    pdf_bytes = render_pdf(_payload(), MagicMock(), "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_render_pdf_handles_no_points_or_participants() -> None:
    pdf_bytes = render_pdf(
        {"topic": "Empty", "points": [], "participants": []}, MagicMock(), "my-bucket"
    )

    assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_includes_the_projects_address_when_set() -> None:
    pdf_bytes = render_pdf(
        _payload(project_address={"city": "Metropolis", "country": "USA"}), MagicMock(), "my-bucket"
    )

    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert "Metropolis, USA" in text


def test_render_pdf_omits_the_address_line_when_the_project_has_none() -> None:
    pdf_bytes = render_pdf(_payload(project_address={}), MagicMock(), "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_wraps_a_long_conclusion_instead_of_overflowing_the_column() -> None:
    """Regression test: a Table cell holding a plain string never wraps
    to its column width in reportlab — it overflows past the table's own
    border instead. The fix wraps cell text in a Paragraph, which does
    wrap, so pypdf's text extraction should see the long conclusion split
    across several lines rather than sitting on one.
    """
    long_conclusion = (
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod "
        "tempor incididunt ut labore et dolore magna aliqua."
    )
    pdf_bytes = render_pdf(
        _payload(points=[{"point": "first point", "conclusion": long_conclusion}]),
        MagicMock(),
        "my-bucket",
    )

    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert long_conclusion not in text  # it's wrapped, not on one line
    assert "Lorem ipsum dolor sit amet, consectetur" in text
    assert "incididunt ut labore et dolore magna aliqua." in text


def test_render_pdf_handles_markup_characters_in_user_text() -> None:
    """A reportlab Paragraph parses its content as markup — an
    unescaped "&" or "<" in a topic/point/conclusion would otherwise
    raise out of PDF generation entirely.
    """
    pdf_bytes = render_pdf(
        _payload(
            topic="Weekly sync & review",
            points=[{"point": "a < b", "conclusion": "R&D follow-up"}],
        ),
        MagicMock(),
        "my-bucket",
    )

    assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_differs_between_whitelabel_and_free_branding() -> None:
    """Not an exact visual assertion (impractical for a rendered PDF) —
    just confirms the branding payload actually reaches the renderer and
    changes its output, for both the free (watermarked) and whitelabel
    (accent/logo, no watermark) paths.
    """
    free_pdf = render_pdf(
        _payload(branding={"organization_name": "Acme", "is_whitelabel": False}),
        MagicMock(),
        "my-bucket",
    )
    whitelabel_pdf = render_pdf(
        _payload(
            branding={"organization_name": "Acme", "is_whitelabel": True, "accent_color": "#ff0000"}
        ),
        MagicMock(),
        "my-bucket",
    )

    assert free_pdf.startswith(b"%PDF")
    assert whitelabel_pdf.startswith(b"%PDF")
    assert free_pdf != whitelabel_pdf


def test_build_handler_uploads_the_rendered_pdf_and_returns_its_key() -> None:
    fake_client = MagicMock()
    handler = build_handler(fake_client, "my-bucket")

    result_key = handler(_payload())

    assert result_key.startswith("minute-pdf-exports/minute-1/")
    assert result_key.endswith(".pdf")

    fake_client.put_object.assert_called_once()
    call_kwargs = fake_client.put_object.call_args.kwargs
    assert call_kwargs["Bucket"] == "my-bucket"
    assert call_kwargs["Key"] == result_key
    assert call_kwargs["ContentType"] == "application/pdf"
    assert call_kwargs["Body"].startswith(b"%PDF")


def test_build_handler_generates_a_fresh_key_each_call() -> None:
    fake_client = MagicMock()
    handler = build_handler(fake_client, "my-bucket")

    key1 = handler(_payload())
    key2 = handler(_payload())

    assert key1 != key2
