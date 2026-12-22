"""Branding inputs for the shared PDF design system (report.py) — built
by nodora/api's checklists.Service.ExportChecklistPDF (and, later, any
other export that adopts report.py) from the organization's settings
plus the whitelabel_reports plan feature (ADR-0010). AccentColor/
LogoStorageKey are only ever populated by the API when IsWhitelabel is
true: a Free-plan org's own saved branding simply never arrives here, so
there's no way for this module to apply it even by accident.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from reportlab.lib.colors import HexColor

#: The console's own light-mode --color-primary
#: (web/apps/console/packages/ui/src/tokens.css) — kept in sync by hand,
#: so a non-whitelabel (or logo-less whitelabel) report still looks
#: intentionally Nodora-branded, not arbitrarily colored.
DEFAULT_ACCENT = HexColor("#2a5fd9")


@dataclass(frozen=True)
class Branding:
    organization_name: str = ""
    is_whitelabel: bool = False
    accent_color: str = ""
    logo_storage_key: str = ""

    @classmethod
    def from_payload(cls, raw: dict[str, Any]) -> Branding:
        return cls(
            organization_name=raw.get("organization_name", ""),
            is_whitelabel=bool(raw.get("is_whitelabel", False)),
            accent_color=raw.get("accent_color", ""),
            logo_storage_key=raw.get("logo_storage_key", ""),
        )

    def accent(self) -> HexColor:
        if self.is_whitelabel and self.accent_color:
            try:
                return HexColor(self.accent_color)
            except ValueError:
                return DEFAULT_ACCENT
        return DEFAULT_ACCENT
