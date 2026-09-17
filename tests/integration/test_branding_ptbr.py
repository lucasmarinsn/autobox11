"""AutoBox 11 identity and pt-BR base UI branding gates."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

FORBIDDEN_BRANDS = ("Turnfy Hub Oficina", "SyncChain", "RepairOS")
TEMPLATES_ROOT = Path(__file__).resolve().parents[2] / "app" / "templates"


def _assert_no_forbidden_brands(html: str, *, context: str) -> None:
    for brand in FORBIDDEN_BRANDS:
        assert brand not in html, f"{brand!r} ainda aparece em {context}"


def _assert_autobox_present(html: str, *, context: str) -> None:
    assert "AutoBox 11" in html, f"AutoBox 11 ausente em {context}"


@pytest.mark.integration
def test_login_page_is_autobox_ptbr(client):
    response = client.get("/auth/login")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert 'lang="pt-BR"' in html
    _assert_autobox_present(html, context="login")
    _assert_no_forbidden_brands(html, context="login")
    assert "Powered by Turnfy" in html
    assert "images/autobox11-logo.jpg" in html or "images/autobox11-logo.svg" in html or "AutoBox 11" in html


@pytest.mark.integration
def test_public_home_is_autobox_ptbr(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert 'lang="pt-BR"' in html
    _assert_autobox_present(html, context="home")
    _assert_no_forbidden_brands(html, context="home")
    assert "Powered by Turnfy" in html


@pytest.mark.integration
def test_authenticated_layout_is_autobox_ptbr(authenticated_session):
    response = authenticated_session.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert 'lang="pt-BR"' in html
    _assert_autobox_present(html, context="dashboard autenticado")
    _assert_no_forbidden_brands(html, context="dashboard autenticado")
    assert "Powered by Turnfy" in html
    assert "images/autobox11-logo.jpg" in html or "images/autobox11-logo.svg" in html


@pytest.mark.integration
def test_about_and_help_are_autobox_ptbr(client):
    for path in ("/about", "/help"):
        response = client.get(path)
        assert response.status_code == 200, path
        html = response.get_data(as_text=True)
        assert 'lang="pt-BR"' in html
        _assert_autobox_present(html, context=path)
        _assert_no_forbidden_brands(html, context=path)
        assert "Powered by Turnfy" in html


@pytest.mark.integration
def test_error_pages_are_autobox_ptbr(client):
    response = client.get("/rota-que-nao-existe-autobox")
    assert response.status_code == 404
    html = response.get_data(as_text=True)
    assert 'lang="pt-BR"' in html
    _assert_autobox_present(html, context="404")
    _assert_no_forbidden_brands(html, context="404")


@pytest.mark.integration
def test_templates_do_not_contain_forbidden_brands():
    offenders: list[str] = []
    for path in TEMPLATES_ROOT.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        for brand in FORBIDDEN_BRANDS:
            if brand in text:
                offenders.append(f"{path.relative_to(TEMPLATES_ROOT)}: {brand}")
    assert not offenders, "Marcas proibidas nos templates:\n" + "\n".join(offenders)


@pytest.mark.integration
def test_layout_declares_pt_br_and_powered_by_turnfy():
    layout = (TEMPLATES_ROOT / "base" / "layout.html").read_text(encoding="utf-8")
    assert 'lang="pt-BR"' in layout
    assert "AutoBox 11" in layout
    assert "Powered by Turnfy" in layout
    assert "images/autobox11-logo.jpg" in layout or "images/autobox11-logo.svg" in layout
    for brand in FORBIDDEN_BRANDS:
        assert brand not in layout


@pytest.mark.integration
def test_operate_tokens_define_focus_and_accent():
    css_path = Path(__file__).resolve().parents[2] / "app" / "static" / "css" / "operate.css"
    assert css_path.is_file(), "operate.css deve existir para tokens Operate"
    css = css_path.read_text(encoding="utf-8")
    assert "--accent" in css
    assert "#82C2D1" in css
    assert "#c2410c" not in css
    assert ":focus-visible" in css
    assert "tabular-nums" in css
    assert "prefers-reduced-motion" in css
    assert re.search(r"font-size:\s*16px", css) or "1rem" in css


@pytest.mark.integration
def test_logo_placeholder_exists():
    images = Path(__file__).resolve().parents[2] / "app" / "static" / "images"
    logo_jpg = images / "autobox11-logo.jpg"
    logo_svg = images / "autobox11-logo.svg"
    assert logo_jpg.is_file() or logo_svg.is_file()
    if logo_jpg.is_file():
        assert logo_jpg.stat().st_size > 0
    if logo_svg.is_file():
        content = logo_svg.read_text(encoding="utf-8")
        assert "AutoBox" in content
        assert "#82C2D1" in content


@pytest.mark.integration
def test_login_page_uses_brand_teal(client):
    response = client.get("/auth/login")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "autobox11-logo.jpg" in html or "autobox11-logo.svg" in html
    assert "login-bg" in html
    assert "#82C2D1" in html
