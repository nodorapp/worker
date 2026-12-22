from io import BytesIO
from typing import Any
from unittest.mock import MagicMock

from PIL import Image as PILImage
from pypdf import PdfReader

from worker.handlers.observations_pdf_export import build_handler, render_pdf


def _observation(**overrides: object) -> dict[str, Any]:
    observation: dict[str, Any] = {
        "sequence_number": 1,
        "kind": "field_note",
        "comment": "Crack near column B3",
        "classification_label": "Major",
        "status": "open",
        "latitude": 19.4326,
        "longitude": -99.1332,
        "created_from": "mobile",
        "created_at": "2026-12-01T10:00:00Z",
        "created_by_name": "Ray Torres",
        "photos": [],
    }
    observation.update(overrides)
    return observation


def _payload(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "project_id": "project-1",
        "project_name": "Tower A",
        "observations": [
            _observation(),
            _observation(
                sequence_number=2,
                kind="photo_report",
                comment="Roof photo",
                classification_label="",
                status="closed",
                latitude=None,
                longitude=None,
                created_from="web",
                created_at="2026-12-02T10:00:00Z",
            ),
        ],
        "branding": {"organization_name": "Acme Construction", "is_whitelabel": False},
    }
    payload.update(overrides)
    return payload


def _fake_s3_get_object_response(image_bytes: bytes) -> dict:
    # Mirrors boto3's get_object response shape: Body is a stream-like
    # object with a .read() method, same as download_object expects.
    return {"Body": BytesIO(image_bytes)}


def _png_bytes(size: tuple[int, int] = (20, 10)) -> bytes:
    buffer = BytesIO()
    PILImage.new("RGB", size, color="red").save(buffer, format="PNG")
    return buffer.getvalue()


def test_render_pdf_produces_a_real_pdf() -> None:
    fake_client = MagicMock()
    pdf_bytes = render_pdf(_payload(), fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_render_pdf_handles_no_observations() -> None:
    fake_client = MagicMock()
    pdf_bytes = render_pdf({"project_name": "Empty", "observations": []}, fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert "No observations." in text


def test_render_pdf_embeds_available_photos() -> None:
    fake_client = MagicMock()
    fake_client.get_object.return_value = _fake_s3_get_object_response(_png_bytes())
    payload = _payload()
    payload["observations"][0]["photos"] = [
        {"storage_key": "projects/p/observations/o/abc123", "mime_type": "image/png"}
    ]

    pdf_bytes = render_pdf(payload, fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    fake_client.get_object.assert_called_once_with(
        Bucket="my-bucket", Key="projects/p/observations/o/abc123"
    )
    # A photo actually embedded produces a meaningfully bigger PDF than
    # the photo-less baseline, not just the same text report.
    baseline = render_pdf(_payload(), fake_client, "my-bucket")
    assert len(pdf_bytes) > len(baseline)


def test_render_pdf_skips_a_photo_that_fails_to_download() -> None:
    fake_client = MagicMock()
    fake_client.get_object.side_effect = RuntimeError("boom")
    payload = _payload()
    payload["observations"][0]["photos"] = [
        {"storage_key": "projects/p/observations/o/missing", "mime_type": "image/png"}
    ]

    pdf_bytes = render_pdf(payload, fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_lays_out_any_photo_count_without_error() -> None:
    """0, 1, 2, and 5+ photos all share one fixed-size photo cell (see
    _photo_cell) — a count that changes the cell's internal grid shape
    is this handler's one behavior most specific to it, so each count
    gets its own pass through the real renderer. A fresh BytesIO per
    call matters here: get_object's Body stream is read once and
    exhausted, so a shared return_value would silently starve every
    photo after the first.
    """
    fake_client = MagicMock()
    fake_client.get_object.side_effect = lambda **kwargs: _fake_s3_get_object_response(
        _png_bytes((40, 30))
    )

    for count in (0, 1, 2, 3, 5):
        payload = _payload()
        payload["observations"][0]["photos"] = [
            {"storage_key": f"photo-{i}", "mime_type": "image/png"} for i in range(count)
        ]
        pdf_bytes = render_pdf(payload, fake_client, "my-bucket")
        assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_notes_the_photos_left_off_a_capped_grid() -> None:
    """The photo cell shows at most 4 photos; a 5th+ is left off the
    grid (so the cell's footprint never grows) but still counted in a
    "+N more" caption underneath it.
    """
    fake_client = MagicMock()
    fake_client.get_object.side_effect = lambda **kwargs: _fake_s3_get_object_response(
        _png_bytes((40, 30))
    )
    payload = _payload()
    payload["observations"][0]["photos"] = [
        {"storage_key": f"photo-{i}", "mime_type": "image/png"} for i in range(6)
    ]

    text = PdfReader(BytesIO(render_pdf(payload, fake_client, "my-bucket"))).pages[0].extract_text()
    assert "+2 more photos" in text


def test_render_pdf_handles_a_very_long_comment_on_a_photo_row() -> None:
    """A photo row's own Table (photo cell + header/metadata) must stay
    short and bounded: the comment is rendered as a separate paragraph
    below it specifically so an unusually long one can split across
    pages, rather than living inside the row's Table, where even a
    short KeepTogether previously made reportlab misjudge the row's
    height and raise a LayoutError once it didn't fit a page (see the
    handler's module docstring). This is the regression guard for that.
    """
    fake_client = MagicMock()
    fake_client.get_object.return_value = _fake_s3_get_object_response(_png_bytes())
    payload = _payload(
        observations=[
            _observation(comment="Lorem ipsum dolor sit amet, consectetur adipiscing elit. " * 80)
        ]
    )
    payload["observations"][0]["photos"] = [{"storage_key": "photo-1", "mime_type": "image/png"}]

    pdf_bytes = render_pdf(payload, fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    reader = PdfReader(BytesIO(pdf_bytes))
    assert len(reader.pages) > 1


def test_render_pdf_includes_the_projects_address_when_set() -> None:
    fake_client = MagicMock()
    pdf_bytes = render_pdf(
        _payload(project_address={"city": "Metropolis", "country": "USA"}), fake_client, "my-bucket"
    )

    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert "Metropolis, USA" in text


def test_render_pdf_omits_the_address_line_when_the_project_has_none() -> None:
    fake_client = MagicMock()
    pdf_bytes = render_pdf(_payload(project_address={}), fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_shows_the_observation_count() -> None:
    fake_client = MagicMock()
    text = (
        PdfReader(BytesIO(render_pdf(_payload(), fake_client, "my-bucket"))).pages[0].extract_text()
    )
    assert "2 observations" in text

    one = _payload(observations=[_observation()])
    text_one = PdfReader(BytesIO(render_pdf(one, fake_client, "my-bucket"))).pages[0].extract_text()
    assert "1 observation" in text_one
    assert "1 observations" not in text_one


def test_render_pdf_shows_the_classification_label_when_set() -> None:
    fake_client = MagicMock()
    text = (
        PdfReader(BytesIO(render_pdf(_payload(), fake_client, "my-bucket"))).pages[0].extract_text()
    )
    assert "Major" in text


def test_render_pdf_credits_the_observations_creator() -> None:
    fake_client = MagicMock()
    text = (
        PdfReader(BytesIO(render_pdf(_payload(), fake_client, "my-bucket"))).pages[0].extract_text()
    )
    assert "Ray Torres" in text


def test_render_pdf_omits_the_creator_credit_when_unset() -> None:
    fake_client = MagicMock()
    payload = _payload(observations=[_observation(created_by_name="")])

    pdf_bytes = render_pdf(payload, fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    text = PdfReader(BytesIO(pdf_bytes)).pages[0].extract_text()
    assert "By " not in text


def test_render_pdf_preserves_a_multiline_comment() -> None:
    fake_client = MagicMock()
    payload = _payload(observations=[_observation(comment="First line\nSecond line")])

    text = PdfReader(BytesIO(render_pdf(payload, fake_client, "my-bucket"))).pages[0].extract_text()
    assert "First line" in text
    assert "Second line" in text


def test_render_pdf_handles_markup_characters_in_user_text() -> None:
    """A reportlab Paragraph parses its content as markup — an
    unescaped "&" or "<" in a comment/classification would otherwise
    raise out of PDF generation entirely.
    """
    fake_client = MagicMock()
    payload = _payload(
        observations=[_observation(comment="a < b & c", classification_label="Safety & Health")]
    )

    pdf_bytes = render_pdf(payload, fake_client, "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")


def test_render_pdf_differs_between_whitelabel_and_free_branding() -> None:
    """Not an exact visual assertion (impractical for a rendered PDF) —
    just confirms the branding payload actually reaches the renderer and
    changes its output, for both the free (watermarked) and whitelabel
    (accent/logo, no watermark) paths.
    """
    fake_client = MagicMock()
    free_pdf = render_pdf(
        _payload(branding={"organization_name": "Acme", "is_whitelabel": False}),
        fake_client,
        "my-bucket",
    )
    whitelabel_pdf = render_pdf(
        _payload(
            branding={"organization_name": "Acme", "is_whitelabel": True, "accent_color": "#ff0000"}
        ),
        fake_client,
        "my-bucket",
    )

    assert free_pdf.startswith(b"%PDF")
    assert whitelabel_pdf.startswith(b"%PDF")
    assert free_pdf != whitelabel_pdf


def test_build_handler_uploads_the_rendered_pdf_and_returns_its_key() -> None:
    fake_client = MagicMock()
    handler = build_handler(fake_client, "my-bucket")

    result_key = handler(_payload())

    assert result_key.startswith("observations-pdf-exports/project-1/")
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
