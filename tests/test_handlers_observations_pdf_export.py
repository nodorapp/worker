from io import BytesIO
from unittest.mock import MagicMock

from PIL import Image as PILImage

from worker.handlers.observations_pdf_export import build_handler, render_pdf


def _payload() -> dict:
    return {
        "project_id": "project-1",
        "project_name": "Tower A",
        "observations": [
            {
                "sequence_number": 1,
                "kind": "field_note",
                "comment": "Crack near column B3",
                "classification_label": "Major",
                "status": "open",
                "latitude": 19.4326,
                "longitude": -99.1332,
                "created_from": "mobile",
                "created_at": "2026-12-01T10:00:00Z",
                "photos": [],
            },
            {
                "sequence_number": 2,
                "kind": "photo_report",
                "comment": "Roof photo",
                "classification_label": "",
                "status": "closed",
                "latitude": None,
                "longitude": None,
                "created_from": "web",
                "created_at": "2026-12-02T10:00:00Z",
                "photos": [],
            },
        ],
    }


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
