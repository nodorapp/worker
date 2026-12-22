from reportlab.graphics.shapes import Drawing

from worker.pdf.icons import status_icon


def test_status_icon_returns_a_drawing_for_every_status() -> None:
    for status in ("positive", "negative", "neutral"):
        d = status_icon(status)
        assert isinstance(d, Drawing)
        assert d.width > 0 and d.height > 0


def test_status_icon_contents_differ_by_status() -> None:
    # Not an exact visual assertion (impractical for vector shapes) —
    # confirms the three statuses don't all draw identically.
    rendered = {
        status: str(status_icon(status).contents) for status in ("positive", "negative", "neutral")
    }
    assert len(set(rendered.values())) == 3
