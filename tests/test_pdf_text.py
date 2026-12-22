from worker.pdf.text import safe_text


def test_safe_text_escapes_markup_characters() -> None:
    assert safe_text("Walls & Foundations") == "Walls &amp; Foundations"
    assert safe_text("a < b") == "a &lt; b"
    assert safe_text("plain text") == "plain text"
