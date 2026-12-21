from unittest.mock import MagicMock

from worker.handlers.checklist_pdf_export import build_handler, render_pdf


def _payload() -> dict:
    return {
        "checklist_id": "checklist-1",
        "project_name": "Tower A",
        "location": "Site A",
        "template_name": "Structural",
        "norm": "NOM-001",
        "version": 1,
        "is_finished": True,
        "created_at": "2026-12-01T00:00:00Z",
        "items": [
            {"concept": "foundations", "passes": True, "comment": "looks good"},
            {"concept": "roof", "passes": False, "comment": "cracked"},
            {"concept": "walls", "passes": None, "comment": ""},
        ],
    }


def test_render_pdf_produces_a_real_pdf() -> None:
    pdf_bytes = render_pdf(_payload())

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_render_pdf_handles_no_items() -> None:
    pdf_bytes = render_pdf({"template_name": "Empty", "items": []})

    assert pdf_bytes.startswith(b"%PDF")


def test_build_handler_uploads_the_rendered_pdf_and_returns_its_key() -> None:
    fake_client = MagicMock()
    handler = build_handler(fake_client, "my-bucket")

    result_key = handler(_payload())

    assert result_key.startswith("checklist-pdf-exports/checklist-1/")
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
