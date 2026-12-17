"""The front address (OIBOT_WEB_FRONT; the owner, 2026-12-13): the same site answers on a second address where the raid
guide is the front page and the guild homepage is /guild, while OIBOT_WEB_URL's address stays exactly as it was. A login
returns to the address it started on. Unset, no address behaves differently."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from test_mcp import FakeBot
from test_web_multiguild import env  # noqa: F401 — a fixture

from oibot_gm import boss_guide
from oibot_gm.web import app as web

FRONT = "https://front.example"
ON_FRONT = {"host": "front.example"}
DESKTOP = {"user-agent": "Mozilla/5.0 (Macintosh)"}


def client(reg, rs) -> TestClient:
    return TestClient(web.create_app(FakeBot(reg, rs)), follow_redirects=False)


@pytest.fixture
def front(monkeypatch, env):  # noqa: F811
    monkeypatch.setenv("OIBOT_WEB_FRONT", FRONT)
    monkeypatch.delenv("OIBOT_BOSS_NOTES_URL", raising=False)


def test_on_the_front_address_the_guide_is_the_front_page(reg, rs, front):
    c = client(reg, rs)
    r = c.get("/", headers=ON_FRONT)
    assert r.status_code == 200 and r.headers["content-security-policy"] == boss_guide.CSP
    assert boss_guide.SITE_BAR in r.text and boss_guide.SITE_WHO in r.text and 'class="raids"' in r.text, "the site bar"
    assert ">Home</a>" not in r.text and 'class="upd"' not in r.text and "<span>Updated " in r.text, "Updated sits under the page"
    assert "set-cookie" not in r.headers and "public" in r.headers["cache-control"], "the same page for every visitor"
    s = c.get("/strats", headers=ON_FRONT)
    assert s.status_code == 301 and s.headers["location"] == "/"
    assert c.get("/strats?game=forever", headers=ON_FRONT).headers["location"] == "/?game=forever"
    g = c.get("/guild", headers=ON_FRONT)
    assert g.status_code == 200 and "Log in with Discord" in g.text


def test_the_old_address_is_exactly_as_it_was(reg, rs, front):
    c = client(reg, rs)
    home = c.get("/")
    assert home.status_code == 200 and "Log in with Discord" in home.text and 'class="raids"' not in home.text
    s = c.get("/strats")
    assert s.status_code == 200 and '<a class="home" href="/">Home</a>' in s.text
    assert c.get("/guild").text == home.text, "/guild is the homepage on every address"


def test_with_no_front_address_set_a_host_changes_nothing(reg, rs, env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("OIBOT_WEB_FRONT", raising=False)
    c = client(reg, rs)
    assert "Log in with Discord" in c.get("/", headers=ON_FRONT).text
    assert c.get("/strats", headers=ON_FRONT).status_code == 200


@pytest.mark.parametrize("raw", ["front.example", "ftp://front.example", "https://front.example/app", "https://front.example?x=1", ""])
def test_only_a_bare_origin_is_a_front_address(raw, monkeypatch):
    monkeypatch.setenv("OIBOT_WEB_FRONT", raw)
    assert web.front_url() is None
    monkeypatch.setenv("OIBOT_WEB_FRONT", FRONT + "/")
    assert web.front_url() == FRONT


def test_a_login_returns_to_the_address_it_started_on(reg, rs, front, monkeypatch):
    monkeypatch.setenv("DISCORD_CLIENT_ID", "1")
    c = client(reg, rs)
    there = parse_qs(urlsplit(c.get("/auth/login", headers={**ON_FRONT, **DESKTOP}).headers["location"]).query)["redirect_uri"][0]
    here = parse_qs(urlsplit(c.get("/auth/login", headers=DESKTOP).headers["location"]).query)["redirect_uri"][0]
    assert there == FRONT + "/auth/callback" and here == "http://127.0.0.1:8788/auth/callback"


def test_whoami_names_the_signed_in_person_and_nobody_else(reg, rs, front):
    import time

    from itsdangerous import URLSafeSerializer
    from test_web_multiguild import SECRET

    c = client(reg, rs)
    r = c.get("/auth/whoami", headers=ON_FRONT)
    assert r.json() == {"name": None} and r.headers["cache-control"] == "no-store"
    c.cookies.set(web.COOKIE, URLSafeSerializer(SECRET, salt="session").dumps({"uid": "5", "name": "Dana", "iat": time.time()}))
    assert c.get("/auth/whoami", headers=ON_FRONT).json() == {"name": "Dana"}
    c.cookies.set(web.COOKIE, "forged")
    assert c.get("/auth/whoami").json() == {"name": None}


def test_the_app_is_told_which_address_it_is_on(reg, rs, front, monkeypatch):
    from test_mcp import TOKEN

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    c, auth = client(reg, rs), {"Authorization": f"Bearer {TOKEN}"}
    assert c.get("/api/meta", headers={**auth, **ON_FRONT}).json()["front"] is True
    assert c.get("/api/meta", headers=auth).json()["front"] is False


def test_the_guide_on_the_old_address_has_no_site_bar(reg, rs, front):
    t = client(reg, rs).get("/strats").text
    assert boss_guide.SITE_BAR not in t and boss_guide.SITE_WHO not in t and 'class="upd"' in t


def test_the_guild_homepage_and_the_schedule_wear_the_site_bar_on_the_front_address_only(reg, rs, front):
    reg.set_schedule("fri", {"kind": "weekly", "slots": "Fri 20:00", "name": "Fridays"}, "t", raid="barrow_deeps")
    c = client(reg, rs)
    for path in ("/guild", "/schedule", "/schedule?g=nope"):
        there, here = c.get(path, headers=ON_FRONT).text, c.get(path).text
        assert web.SITE_DRESS_BAR in there and web.SITE_DRESS_CSS in there, path
        assert web.SITE_DRESS_BAR not in here and "guide.theme" not in here, f"{path}: the old address is as it was"
        assert there.replace(web.SITE_DRESS_FONTS, "").replace(web.SITE_DRESS_CSS, "").replace(web.SITE_DRESS_BAR + f"<script>{web.SITE_DRESS_JS}</script>", "").replace(
            'href="/guild">Guild homepage</a>', 'href="/">Home</a>').replace('<a class="plain" href="/">Raid guide', '<a class="plain" href="/strats">Raid guide') == here, f"{path}: the same page under the dress"
    assert 'href="/guild">Guild homepage</a>' in c.get("/schedule", headers=ON_FRONT).text, "Home there is the guide, so the link names the guild homepage"


def test_a_page_that_is_not_the_shared_card_page_is_left_alone():
    assert web.site_dress("<html><body>x</body></html>") == "<html><body>x</body></html>"


def test_the_site_bar_is_one_bar_on_the_guide_the_app_and_the_card_pages():
    """The owner, 2026-12-13: the top bar must not differ between the strats and the guild pages. Its three homes keep the
    same edge (24px in, edge to edge), the same Dark switch (the word stays, pressed = filled) and the same dark hairline."""
    from pathlib import Path

    skin = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "skin.css").read_text()
    app_tsx = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "App.tsx").read_text()
    assert ".top.site .in{max-width:none;padding:0 24px}" in boss_guide.CSS and "padding:0 24px" in web.SITE_DRESS_CSS and ".sitebar{" in skin and "padding:0 24px}" in skin
    icon = " i{width:11px;height:11px;border-radius:50%;border:1px solid currentColor;background:linear-gradient(90deg,currentColor 50%,transparent 50%)}"
    pressed = "[aria-pressed=true]{background:#fff;color:#000;border-color:#fff}"
    assert ".thm" + icon in boss_guide.CSS and ".sb .thm" + icon in web.SITE_DRESS_CSS and ".sitebar .thm" + icon in skin
    assert ".thm" + pressed in boss_guide.CSS and ".sb .thm" + pressed in web.SITE_DRESS_CSS and ".sitebar .thm" + pressed in skin
    assert "'Light'" not in web.SITE_DRESS_JS and '"Light"' not in app_tsx, "the switch reads Dark in both states, as the guide's does"
    for css in (boss_guide.CSS, web.SITE_DRESS_CSS, skin):
        assert "box-shadow:0 1px 0 var(--hair)" in css


OLD = {"host": "old.example"}


@pytest.fixture
def moved(front, monkeypatch):
    monkeypatch.setenv("OIBOT_WEB_OLD", "https://old.example")


@pytest.mark.parametrize(("path", "to"), [("/", "/"), ("/strats", "/"), ("/strats?game=forever", "/?game=forever"), ("/schedule?g=demo", "/schedule?g=demo"),
                                          ("/guild", "/guild"), ("/app", "/app"), ("/app/events/abc?g=demo", "/app/events/abc?g=demo")])
def test_a_page_on_the_old_address_goes_to_the_same_page_on_the_front_one(reg, rs, moved, path, to):
    r = client(reg, rs).get(path, headers=OLD)
    assert r.status_code == 302 and r.headers["location"] == FRONT + to


@pytest.mark.parametrize("path", ["/healthz", "/auth/whoami", "/api/public", "/img/role/tank.png", "/app/assets/nope.js", "/strats/replay/x.json"])
def test_what_is_not_a_page_never_moves(reg, rs, moved, path):
    r = client(reg, rs).get(path, headers=OLD)
    assert not r.headers.get("location", "").startswith(FRONT), f"{path}: a tool or a file, answered where it was asked"


def test_only_the_old_address_moves_and_only_a_read(reg, rs, moved):
    c = client(reg, rs)
    assert c.get("/schedule").status_code != 302 and c.get("/", headers=ON_FRONT).status_code == 200
    assert c.post("/app", headers=OLD).status_code != 302


def test_no_front_address_no_move(reg, rs, env, monkeypatch):  # noqa: F811
    monkeypatch.delenv("OIBOT_WEB_FRONT", raising=False)
    monkeypatch.setenv("OIBOT_WEB_OLD", "https://old.example")
    assert client(reg, rs).get("/", headers=OLD).status_code == 200


def test_the_old_address_named_as_the_front_one_moves_nothing(reg, rs, front, monkeypatch):
    monkeypatch.setenv("OIBOT_WEB_OLD", FRONT)
    assert client(reg, rs).get("/", headers=ON_FRONT).status_code == 200


def test_after_the_move_the_old_address_still_answers_behind_the_host_check(reg, rs, moved, monkeypatch):
    """The live setting: the links' address IS the front one (https, so only named hosts are answered) and the old
    address is named beside it. Its pages move; its tools and files reply where they were asked."""
    monkeypatch.setenv("OIBOT_WEB_URL", FRONT)
    c = client(reg, rs)
    for path, to in (("/", "/"), ("/strats", "/"), ("/guild", "/guild"), ("/app/me", "/app/me")):
        r = c.get(path, headers=OLD)
        assert r.status_code == 302 and r.headers["location"] == FRONT + to, path
    assert c.get("/healthz", headers=OLD).status_code == 200
    for path in ("/api/public", "/auth/whoami", "/api/meta"):
        assert c.get(path, headers=OLD).status_code != 400, f"{path}: the old address is a named host"
    assert c.get("/", headers=ON_FRONT).status_code == 200
    assert c.get("/", headers={"host": "stray.example"}).status_code == 400


def test_the_app_page_comes_with_the_site_bar_on_the_front_address_only(reg, rs, front, monkeypatch):
    """Strats → Guild is a move between two pages: the app's page already holds the bar and the reader's look, so the
    bar never leaves the screen while the app starts. The usual address gets the built file untouched."""
    from test_mcp import TOKEN

    from oibot_gm.web import api

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    c, h = client(reg, rs), {"Authorization": f"Bearer {TOKEN}", "X-Oibot-Guild": reg.key}
    on = c.get("/app/me", headers={**h, **ON_FRONT})
    assert on.status_code == 200 and api.FRONT_HEAD in on.text and api.FRONT_ROOT in on.text
    assert on.text.index(api.FRONT_HEAD) < on.text.index("stylesheet"), "the look is chosen before anything paints"
    assert on.headers["cache-control"] == "no-cache"
    off = c.get("/app/me", headers=h)
    assert off.status_code == 200 and "data-front" not in off.text and "sitebar" not in off.text
    assert api.front_shell("<p>not the app's page</p>") == "<p>not the app's page</p>"


def test_the_three_bars_share_one_name_for_the_move_between_pages():
    from pathlib import Path

    skin = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "skin.css").read_text()
    for css in (boss_guide.CSS, web.SITE_DRESS_CSS, skin):
        assert "@media(prefers-reduced-motion:no-preference){@view-transition{navigation:auto}}" in css
        assert "view-transition-name:sitebar" in css
    assert "g.href='/app/me'" in boss_guide.JS, "a signed-in reader's Guild link skips the homepage's redirect"


def test_the_front_address_has_no_rail_and_every_page_is_in_an_area():
    """The owner, 2026-12-14 (option A): on the front address the guild wears the guide's frame — its areas in the site bar,
    an area's pages in the strip, one centred sheet — and no left rail. The areas ARE the rail's own lists (its top list
    and Help, Tools, each officers' section), so a page added to the rail is in the bar too."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "frontend" / "src"
    app = (src / "App.tsx").read_text()
    skin = (src / "skin.css").read_text()
    areas = app[app.index("const areas = ["):]
    areas = areas[:areas.index("];")]
    for part in ('pages: [...nav, HELP]', "pages: tools", "pages: [BOT]", "OFFICER_SECTIONS.map((sec) => ({ label: sec.label === \"Guild\" ? \"Members\" : sec.label, pages: sec.items }))"):
        assert part in areas, part
    assert "navbar={front ? undefined :" in app and "{!front && <AppShell.Navbar" in app
    assert 'className="areas"' in app and 'className="strip"' in app and 'className={front ? "sheet"' in app
    assert ".sitebar .areas a.on{background:var(--sheet);color:var(--ink)}" in skin and "border-bottom:3px solid var(--ink)" in skin
    from oibot_gm.web import api

    assert 'class="sp"' not in api.FRONT_ROOT, "no menu button on the front address, so no room kept for one"
