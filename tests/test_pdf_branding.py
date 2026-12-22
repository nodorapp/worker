from reportlab.lib.colors import HexColor

from worker.pdf.branding import DEFAULT_ACCENT, Branding


def test_from_payload_defaults_every_field() -> None:
    branding = Branding.from_payload({})

    assert branding == Branding(
        organization_name="", is_whitelabel=False, accent_color="", logo_storage_key=""
    )


def test_from_payload_reads_every_field() -> None:
    branding = Branding.from_payload(
        {
            "organization_name": "Acme Construction",
            "is_whitelabel": True,
            "accent_color": "#ff0000",
            "logo_storage_key": "organizations/org-1/logo/abc123",
        }
    )

    assert branding.organization_name == "Acme Construction"
    assert branding.is_whitelabel is True
    assert branding.accent_color == "#ff0000"
    assert branding.logo_storage_key == "organizations/org-1/logo/abc123"


def test_accent_uses_the_configured_color_when_whitelabel() -> None:
    branding = Branding(is_whitelabel=True, accent_color="#ff0000")

    assert branding.accent() == HexColor("#ff0000")


def test_accent_falls_back_to_default_when_not_whitelabel() -> None:
    # Even though accent_color is set, a non-whitelabel org never gets
    # its own branding applied — nodora/api is only supposed to send
    # accent_color when is_whitelabel is true, but this is a second,
    # independent guard against that ever slipping.
    branding = Branding(is_whitelabel=False, accent_color="#ff0000")

    assert branding.accent() == DEFAULT_ACCENT


def test_accent_falls_back_to_default_on_an_invalid_color_string() -> None:
    branding = Branding(is_whitelabel=True, accent_color="not-a-color")

    assert branding.accent() == DEFAULT_ACCENT


def test_accent_falls_back_to_default_when_whitelabel_but_no_color_set() -> None:
    branding = Branding(is_whitelabel=True, accent_color="")

    assert branding.accent() == DEFAULT_ACCENT
