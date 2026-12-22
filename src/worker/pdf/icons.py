"""Small colored status badges, drawn as vector shapes rather than text
or font glyphs (a checkmark/cross character isn't in Helvetica's
WinAnsi encoding, so it would render as a missing-glyph box in some
viewers) — shared by every handler with a pass/fail-style table column
(checklist_pdf_export.py's Result, minute_pdf_export.py's Signed), so a
reader can scan a whole column by color and shape instead of reading
each row's word.
"""

from __future__ import annotations

from typing import Literal

from reportlab.graphics.shapes import Circle, Drawing, Line
from reportlab.lib import colors

Status = Literal["positive", "negative", "neutral"]

_SIZE = 16
_COLORS: dict[Status, colors.Color] = {
    "positive": colors.HexColor("#1a8a3e"),
    "negative": colors.HexColor("#c0392b"),
    "neutral": colors.HexColor("#9a9a9a"),
}


def status_icon(status: Status) -> Drawing:
    """A filled circle with a white check (positive), cross (negative),
    or dash (neutral) — the shape, not just the color, carries the
    meaning, so it still reads for colorblind viewers.
    """
    d = Drawing(_SIZE, _SIZE)
    cx = cy = _SIZE / 2
    r = _SIZE / 2 - 1
    d.add(Circle(cx, cy, r, fillColor=_COLORS[status], strokeColor=None))
    if status == "positive":
        d.add(Line(cx - 3.5, cy, cx - 1, cy - 2.5, strokeColor=colors.white, strokeWidth=1.6))
        d.add(Line(cx - 1, cy - 2.5, cx + 4, cy + 3.5, strokeColor=colors.white, strokeWidth=1.6))
    elif status == "negative":
        d.add(Line(cx - 3, cy - 3, cx + 3, cy + 3, strokeColor=colors.white, strokeWidth=1.6))
        d.add(Line(cx - 3, cy + 3, cx + 3, cy - 3, strokeColor=colors.white, strokeWidth=1.6))
    else:
        d.add(Line(cx - 3, cy, cx + 3, cy, strokeColor=colors.white, strokeWidth=1.6))
    return d
