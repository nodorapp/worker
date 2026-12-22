"""Shared by every handler that puts free-form, user-entered text (a
concept, comment, point, conclusion, name, address, ...) inside a
reportlab Paragraph — Paragraph parses its content as a small XML-like
markup language, so a stray "&" or "<" in that text would otherwise
either render wrong or raise an exception out of PDF generation.
"""

from __future__ import annotations

from xml.sax.saxutils import escape


def safe_text(value: str) -> str:
    return escape(value)
