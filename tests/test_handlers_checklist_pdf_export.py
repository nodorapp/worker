from unittest.mock import MagicMock

from worker.handlers.checklist_pdf_export import build_handler, render_pdf


def _payload(**overrides: object) -> dict:
    payload = {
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
        "branding": {"organization_name": "Acme Construction", "is_whitelabel": False},
    }
    payload.update(overrides)
    return payload


def test_render_pdf_produces_a_real_pdf() -> None:
    pdf_bytes = render_pdf(_payload(), MagicMock(), "my-bucket")

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_render_pdf_handles_no_items() -> None:
    pdf_bytes = render_pdf({"template_name": "Empty", "items": []}, MagicMock(), "my-bucket")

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
