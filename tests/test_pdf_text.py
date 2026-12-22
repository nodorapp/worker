from worker.pdf.text import safe_paragraph_text, safe_text


def test_safe_text_escapes_markup_characters() -> None:
    assert safe_text("Walls & Foundations") == "Walls &amp; Foundations"
    assert safe_text("a < b") == "a &lt; b"
    assert safe_text("plain text") == "plain text"


def test_safe_paragraph_text_converts_newlines_to_br_tags() -> None:
    assert safe_paragraph_text("line one\nline two") == "line one<br/>line two"
    assert safe_paragraph_text("a < b\nc & d") == "a &lt; b<br/>c &amp; d"
