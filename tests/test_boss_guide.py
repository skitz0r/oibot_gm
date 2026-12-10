"""The public raid guide (boss_guide.py over profiles/forever/boss_guide.yaml): the checked-in file validates, names
only the profile's classes, specs and roles, links only https, names no people; the page has a view per raid and
encounter, a plan by role, the class filter, nothing in the data can inject HTML, and its CSP admits only its script."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

import yaml

from oibot_gm import boss_guide as bg
from oibot_gm.profiles import GameProfile

ROOT = Path(__file__).resolve().parents[1]
PROFILE = GameProfile.load(ROOT / "profiles" / "forever")


def guide() -> bg.Guide:
    g = bg.from_file(ROOT / "profiles" / "forever")
    assert g is not None
    return g


def page(g: bg.Guide | None = None) -> str:
    classes = {c: sorted({s["role"] for s in specs.values()}) for c, specs in PROFILE.classes.items()}
    return bg.page(g or guide(), PROFILE.icons, classes)


def test_the_checked_in_guide_validates_against_the_profile():
    g = guide()
    assert {r.id for r in g.raids} >= {"hyjal-summit", "barrow-deeps", "onyxias-lair"}
    ids = [e.id for r in g.raids for e in r.encounters]
    assert len(ids) == len(set(ids)) and all(re.fullmatch(r"[a-z0-9-]+", i) for i in ids), "encounter ids are unique anchors"
    for r in g.raids:
        for e in r.encounters:
            assert set(e.strategy) <= {"all", "tank", "healer", "dps"}, e.id
            for t in e.tips:
                assert set(t.classes) <= set(PROFILE.classes), (e.id, t.classes)
                for s in t.specs:
                    assert any(s in PROFILE.classes[c] for c in (t.classes or PROFILE.classes)), (e.id, s)
                assert set(t.roles) <= set(bg.ROLES) and t.kind in bg.KINDS, (e.id, t.roles, t.kind)
    assert sum(len(e.tips) for r in g.raids for e in r.encounters) > 100


def test_links_are_https_and_no_people_are_named():
    text = (ROOT / "profiles" / "forever" / bg.FILE).read_text()
    urls = re.findall(r"\]\(([^)]+)\)|url: (\S+)", text)
    assert all((a or b).startswith("https://") for a, b in urls)
    assert not re.search(r"\bJon\b", text), "the guide is public: no people's names"


def test_the_page_has_a_view_per_raid_and_encounter_and_the_plan_by_role():
    g = guide()
    out = page(g)
    for r in g.raids:
        assert f'id="{r.id}"' in out and all(f'id="{e.id}"' in out for e in r.encounters)
    assert out.count('class="view ') == len(g.raids) + sum(len(r.encounters) for r in g.raids)
    assert 'class="role r-all"' in out and 'class="role r-tank"' in out and 'class="tips"' in out
    assert 'data-c="Hunter"' in out and "Aspect of the Wild" in out
    assert '<select aria-label="Encounter">' in out, "the phone's picker"


def test_nothing_in_the_data_can_inject_html():
    bad = yaml.safe_load("""
raids:
- id: x
  name: "<b>X</b>"
  encounters:
  - id: y
    name: "<script>alert(1)</script>"
    summary: "[bad](javascript:alert(1)) and **ok**"
    tips: [{classes: [Hunter], kind: buff, text: "<img src=x onerror=alert(1)>", sources: [{name: s, url: "javascript:alert(1)"}]}]
""")
    out = page(bg.Guide.model_validate(bad))
    body = out.split("<script>", 1)[0] + out.rsplit("</script>", 1)[1]
    assert "<script>alert" not in body and "<img src=x" not in body and 'href="javascript' not in out
    assert "&lt;b&gt;X&lt;/b&gt;" in out and "<b>ok</b>" in out


def test_the_csp_admits_exactly_the_pages_script():
    digest = base64.b64encode(hashlib.sha256(bg.JS.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in bg.CSP and f"<script>{bg.JS}</script>" in page()


def test_the_guide_url_sits_beside_the_notes_url_for_its_own_game_only(monkeypatch):
    monkeypatch.setenv(bg.URL_ENV, "https://raw.example.com/o/r/raid-notes/profiles/forever/boss_notes.md")
    assert bg.remote_url(ROOT / "profiles" / "forever") == "https://raw.example.com/o/r/raid-notes/profiles/forever/boss_guide.yaml"
    assert bg.remote_url(ROOT / "profiles" / "tbc") is None, "a Forever URL never feeds a TBC guild"
    from oibot_gm import boss_notes

    assert not boss_notes.has_notes(ROOT / "profiles" / "tbc")
    monkeypatch.setenv(bg.URL_ENV, "")
    assert bg.remote_url(ROOT / "profiles" / "forever") is None
