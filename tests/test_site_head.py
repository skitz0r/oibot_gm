"""The site's head (site_head.py; production-readiness audit, 2026-12-14): every page a visitor opens carries the site's
icon and a title that names the page and the site; pages people share carry link-preview tags; the icons answer at the
root; an address with no page is a page that says so, never raw JSON; the API map is not published."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_mcp import FakeBot
from test_web_multiguild import env  # noqa: F401 — a fixture

from oibot_gm.site_head import ICON_DIR, ICON_FILES, ICON_LINKS, SITE_NAME
from oibot_gm.web import app as web

FRONT = "https://front.example"
ON_FRONT = {"host": "front.example"}
PAGE = {"accept": "text/html,application/xhtml+xml"}


@pytest.fixture
def c(reg, rs, env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OIBOT_WEB_FRONT", FRONT)
    monkeypatch.delenv("OIBOT_BOSS_NOTES_URL", raising=False)
    return TestClient(web.create_app(FakeBot(reg, rs)), follow_redirects=False)


def test_every_public_page_has_the_icon_and_a_named_title(c):
    for path, host in (("/", ON_FRONT), ("/strats", {}), ("/guild", ON_FRONT), ("/guild", {}), ("/schedule", {})):
        r = c.get(path, headers=host)
        assert ICON_LINKS in r.text, path
        assert f" · {SITE_NAME}</title>" in r.text, path
    assert ICON_LINKS in web.MOBILE_LOGIN_PAGE and ICON_LINKS in web.CONFIRM_PAGE


def test_shared_pages_carry_link_previews(c):
    guide = c.get("/", headers=ON_FRONT).text
    assert 'property="og:title"' in guide and 'property="og:description"' in guide
    assert f'property="og:site_name" content="{SITE_NAME}"' in c.get("/guild", headers=ON_FRONT).text


def test_the_icons_answer_at_the_root(c):
    for name, kind in ICON_FILES.items():
        r = c.get("/" + name)
        assert r.status_code == 200 and r.headers["content-type"].startswith(kind) and r.content == (ICON_DIR / name).read_bytes()
        assert "max-age" in r.headers["cache-control"]
    assert c.get("/apple-touch-icon-precomposed.png").status_code == 200


def test_an_address_with_no_page_is_a_page(c):
    r = c.get("/no-such-page", headers={**PAGE, **ON_FRONT})
    assert r.status_code == 404 and r.headers["content-type"].startswith("text/html")
    assert "Page not found" in r.text and 'class="sb"' in r.text, "the front address wears the site bar"
    assert c.get("/no-such-page", headers=PAGE).status_code == 404
    assert c.get("/no-such-page").json() == {"detail": "Not Found"}, "a tool keeps its JSON"
    assert c.get("/api/no-such-thing", headers=PAGE).headers["content-type"].startswith("application/json")


def test_the_api_map_is_not_published(c):
    assert c.get("/openapi.json").status_code == 404


def test_the_fonts_come_from_the_site_and_no_page_calls_google(c):
    css = c.get("/fonts/fonts.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    files = __import__("re").findall(r"/fonts/([\w.-]+\.woff2)", css.text)
    assert files and all(c.get("/fonts/" + f).headers["cache-control"].endswith("immutable") for f in set(files))
    assert c.get("/fonts/..%2Fsite%2Fog.png").status_code == 404 and c.get("/fonts/nope.woff2").status_code == 404
    for path, host in (("/", ON_FRONT), ("/strats", {}), ("/guild", ON_FRONT), ("/guild", {}), ("/schedule", {})):
        t = c.get(path, headers=host).text
        assert "googleapis" not in t and "gstatic" not in t and '"/fonts/fonts.css"' in t, path


def test_a_shared_page_previews_with_the_banner_at_its_own_address(c):
    front = c.get("/", headers=ON_FRONT).text
    assert f'<meta property="og:image" content="{FRONT}/og.png">' in front and 'content="summary_large_image"' in front
    strats = c.get("/strats").text
    assert f'<meta property="og:image" content="{web.web_config()[1]}/og.png">' in strats, "the old address names its own"
    assert c.get("/og.png").headers["content-type"] == "image/png"


def test_cloudflare_analytics_may_count_a_guide_visit_and_nothing_else_loads(c):
    from oibot_gm import boss_guide as bg

    assert "script-src" in bg.CSP and "https://static.cloudflareinsights.com" in bg.CSP and "connect-src 'self' https://cloudflareinsights.com" in bg.CSP
    assert "'unsafe-inline'" not in bg.CSP.split("script-src", 1)[1].split(";", 1)[0]


def test_the_guild_homepage_on_the_front_links_the_guide_at_its_own_address(c):
    t = c.get("/guild", headers=ON_FRONT).text
    assert 'href="/strats"' not in t
