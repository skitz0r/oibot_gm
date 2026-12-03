"""The game-icon route's stand-in with no CDN (a scratch server): the generated badge shows the profile's own `abbr` when
the page sends it (?abbr=SA, the event card's Assignments), else letters from the file name; a bad abbr is ignored."""
from __future__ import annotations

from fastapi.testclient import TestClient
from test_member_inbox_web import WebNightBot

from oibot_gm import render
from oibot_gm.web import app as web


def test_no_cdn_badge_takes_the_abbr_the_page_sends(reg, rs, tmp_path, monkeypatch):
    drawn: list[str] = []
    real = render.buff_badge_png
    monkeypatch.setattr(render, "buff_badge_png", lambda label, *a, **k: drawn.append(label) or real(label, *a, **k))
    c = TestClient(web.create_app(WebNightBot(reg, rs), icon_dir=tmp_path, icon_cdn=None))
    assert c.get("/img/icon/ability_warrior_sunder.jpg?abbr=SA").status_code == 200
    assert c.get("/img/icon/ability_warrior_sunder.jpg").status_code == 200
    assert c.get("/img/icon/ability_warrior_sunder.jpg?abbr=<b>x</b>").status_code == 200
    assert drawn == ["SA", "SU"], drawn  # the third is the name's letters again, already drawn
