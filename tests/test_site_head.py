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
