"""The public boss notes (GET /strats, boss_notes.py): the sweep's Markdown read in its fixed shape (raids, bosses, the
Plan first, Type next, tagged facts, the sources table), rendered with nothing in the file able to inject HTML, served
with no login under a CSP that admits only the page's own script."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

import pytest
from conftest import GUILD
from fastapi.testclient import TestClient
from test_mcp import FakeBot
from test_web_multiguild import env  # noqa: F401 — a fixture

from oibot_gm import boss_notes as bn
from oibot_gm.web import app as web

ROOT = Path(__file__).resolve().parents[1]

SAMPLE = """# Raid notes

Tags: **[live]** seen.

Last sweep: Wed 9 Dec, 11:25 PM PT

---

## Hyjal Summit (20-player, 2 bosses)

Order is not fixed. **[confirmed]** ([timesaver](https://timesaver.gg/x))

### Bandalar
- **Plan.** Tank him facing away. *(sourced: [umbral](https://umbralmarket.com/b))*
- **Type:** unknown yet.
- Thorns Aura 38%. **[live]** ([timesaver](https://timesaver.gg/x))
- Guess. **[pre-launch]**

### Old Gloomlurker
- **Plan.** Drag him out of the fog.
  Second line of the plan bullet.
- <script>alert(1)</script> and [bad](javascript:alert(1)) **[reported]**

## Onyxia's Lair (40-player, 1 boss)

- Deep Breath kills. **[reported]**

## Sources already read

| When (PT) | Source |
|---|---|
| 9 Dec 4:25 PM | https://www.wowhead.com/forever/guide · https://timesaver.gg/y |
| still to read | https://example.com/later |
"""


def test_the_file_reads_in_its_fixed_shape():
    n = bn.parse(SAMPLE)
    assert n.title == "Raid notes" and n.updated == "Wed 9 Dec, 11:25 PM PT"
    assert [r.name for r in n.raids] == ["Hyjal Summit (20-player, 2 bosses)", "Onyxia's Lair (40-player, 1 boss)"]
    hy, ony = n.raids
    assert [b.name for b in hy.bosses] == ["Bandalar", "Old Gloomlurker"] and hy.notes[0].startswith("Order is not fixed")
    band, gloom = hy.bosses
    assert band.plan[0].startswith("Tank him") and band.kind == ["unknown yet."] and len(band.facts) == 2
    assert gloom.plan == ["Drag him out of the fog. Second line of the plan bullet."], "a bullet's continuation joins it"
    assert ony.bosses == [] and ony.notes == ["- Deep Breath kills. **[reported]**"]
    assert n.sources == [("9 Dec 4:25 PM", "https://www.wowhead.com/forever/guide · https://timesaver.gg/y")], "only dated rows"
    assert bn.tag_counts(hy) == {"live": 1, "confirmed": 1, "reported": 1, "pre-launch": 1}


def test_nothing_in_the_file_can_inject_html():
    out = bn.page(bn.parse(SAMPLE))
    assert "<script>alert" not in out and "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "[bad](javascript:alert(1))" in out, "a non-http(s) link stays plain text"
    hrefs = re.findall(r'href="([^"]+)"', out)
    assert hrefs and all(h.startswith(("https://", "#", "/")) for h in hrefs), hrefs
    assert '<a href="https://umbralmarket.com/b" rel="noopener nofollow">umbral</a>' in out
    assert '<span class="tag live"' in out and "**" not in out


def test_the_page_has_raid_and_boss_navigation():
    out = bn.page(bn.parse(SAMPLE))
    side = out.split("<aside", 1)[1].split("</aside>", 1)[0]
    assert 'href="#hyjal-summit-20-player-2-bosses"' in side and 'href="#bandalar"' in side and 'href="#old-gloomlurker"' in side
    assert 'id="bandalar"' in out and 'class="plan"' in out and "Updated Wed 9 Dec, 11:25 PM PT" in out
    assert '<nav class="mbar"' in out, "the phone's raid bar"


def test_the_csp_admits_exactly_the_pages_script():
    digest = base64.b64encode(hashlib.sha256(bn.JS.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in bn.CSP and "style-src 'unsafe-inline' 'self'; font-src 'self';" in bn.CSP and "googleapis" not in bn.CSP and "script-src 'unsafe-inline'" not in bn.CSP
    assert f"<script>{bn.JS}</script>" in bn.page(bn.parse(SAMPLE))


def test_the_checked_in_notes_parse():
    n = bn.from_file(ROOT / "profiles" / "forever")
    assert n is not None and len(n.raids) >= 2 and all(r.bosses or r.notes for r in n.raids)
    assert any(b.plan for r in n.raids for b in r.bosses)


@pytest.fixture
def client(reg, rs, env):  # noqa: F811
    return TestClient(web.create_app(FakeBot(reg, rs)), follow_redirects=False)


def test_strats_is_public_and_belongs_to_no_guild(client, reg):
    client.cookies.clear()
    r = client.get("/strats")
    assert r.status_code == 200 and "Content-Security-Policy" in r.headers and 'class="view enc"' in r.text, "the guide wins over the notes"
    assert reg.config.name not in r.text, "the page names no server"
    assert client.get(f"/strats?g={GUILD}").text == r.text and client.get("/strats?g=nope").status_code == 200, "an old ?g= is ignored"
    assert client.get("/strats?game=forever").status_code == 200 and client.get("/strats?game=nope").status_code == 404
    assert 'href="/strats"' in client.get("/schedule").text, "the public schedule links the guide"


def test_with_no_guide_the_notes_page_shows(client, monkeypatch):
    from oibot_gm import boss_guide

    monkeypatch.setattr(boss_guide, "from_file", lambda root: None)
    monkeypatch.delenv(bn.URL_ENV, raising=False)
    r = client.get("/strats")
    assert r.status_code == 200 and 'class="boss"' in r.text


def test_a_game_with_no_notes_is_a_404(client, tmp_path, monkeypatch):
    from oibot_gm import boss_guide

    monkeypatch.setattr(boss_guide, "from_file", lambda root: None)
    monkeypatch.setattr(bn, "from_file", lambda root: None)
    monkeypatch.delenv(bn.URL_ENV, raising=False)
    r = client.get("/strats")
    assert r.status_code == 404 and "No boss notes here" in r.text


def test_the_page_needs_no_guild_at_all(duo, env):  # noqa: F811
    """Several guilds (each with its own copy of the game profile), or none listed: the same page."""
    from test_web_multiguild import WebBot, client_for, default_members

    c = client_for(WebBot(duo, default_members()))
    c.cookies.clear()
    r = c.get("/strats")
    assert r.status_code == 200 and 'class="view enc"' in r.text
    for g in (duo.a, duo.b):
        assert g.config.name not in r.text


def test_a_boss_replay_is_served_beside_the_guide(client, tmp_path, monkeypatch):
    import json

    from test_boss_guide import a_replay

    from oibot_gm import boss_guide

    monkeypatch.delenv(bn.URL_ENV, raising=False)
    (tmp_path / boss_guide.REPLAYS).write_text(json.dumps({"kathris-the-haunted": a_replay(more=[a_replay(length=3, tracks=[[0, 0] * 7] * 4)])}))
    monkeypatch.setattr(boss_guide, "replays_from_file", lambda root: boss_guide.parse_replays((tmp_path / boss_guide.REPLAYS).read_text()))
    r = client.get("/strats/replay/kathris-the-haunted.json")
    assert r.status_code == 200 and r.json()["hz"] == 2 and len(r.json()["tracks"]) == 4
    assert client.get("/strats/replay/nobody.json").status_code == 404
    assert "more" not in r.json() and client.get("/strats/replay/kathris-the-haunted.json?kill=1").json()["length"] == 3
    assert client.get("/strats/replay/kathris-the-haunted.json?kill=2").status_code == 404
    assert client.get("/strats/replay/kathris-the-haunted.json?game=nope").status_code == 404
    page = client.get("/strats").text
    assert 'data-src="/strats/replay/kathris-the-haunted.json"' in page
