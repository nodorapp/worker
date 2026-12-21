from unittest.mock import MagicMock

from worker.handlers.minute_pdf_export import build_handler, render_pdf


def _payload() -> dict:
    return {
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
    }


def test_render_pdf_produces_a_real_pdf() -> None:
    pdf_bytes = render_pdf(_payload())

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_render_pdf_handles_no_points_or_participants() -> None:
    pdf_bytes = render_pdf({"topic": "Empty", "points": [], "participants": []})

    assert pdf_bytes.startswith(b"%PDF")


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
