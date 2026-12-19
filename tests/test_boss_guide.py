"""The public raid guide (boss_guide.py over profiles/forever/boss_guide.yaml): the checked-in file validates, names
only the profile's classes, specs and roles, links only https, names no people; the page has a view per raid and
encounter, a plan by role, a positions diagram with its moves, the class filter, nothing in the data can inject HTML, and its CSP admits only its script."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

import pytest
import yaml
from test_web_multiguild import env  # noqa: F401 — a fixture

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
    assert 'class="role r-all"' in out and 'class="role r-tank"' in out and 'class="tipl"' in out
    assert 'data-c="Hunter"' in out and "Aspect of the Wild" in out
    assert out.count('<nav class="rail"') == len(g.raids), "a boss rail per raid"
    assert out.count('<details class="me">') == 1, "one class and spec pick on the page"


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
    body = out.replace(f"<script>{bg.THEME_JS}</script>", "").replace(f"<script>{bg.JS}</script>", "")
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


def without_positions() -> bg.Guide:
    g = guide().model_copy(deep=True)
    for r in g.raids:
        for e in r.encounters:
            e.positions = []
    return g


def with_positions() -> bg.Guide:
    g = without_positions()
    enc = g.raids[0].encounters[0]
    enc.positions = [bg.Diagram.model_validate({
        "title": "Phase 1 <b>", "width_yards": 60, "tag": "live", "sources": [{"name": "kill log", "url": "https://example.com/r/1"}],
        "marks": [{"kind": "boss", "x": 50, "y": 30, "facing": 0},
                  {"kind": "tank", "x": 50, "y": 22, "label": 'Main tank "><script>'},
                  {"kind": "ranged", "x": 50, "y": 70, "radius": 8},
                  {"kind": "marked", "x": 50, "y": 70, "to": [[85, 85]]},
                  {"kind": "hazard", "x": 20, "y": 50, "radius": 6}]})]
    return g


def test_an_encounter_with_positions_gets_a_diagram_with_its_moves():
    assert "<h3>Positions</h3>" not in page(without_positions()), "no diagram, no heading"
    html_ = page(with_positions())
    assert html_.count("<h3>Positions</h3>") == 1 and html_.count('<figure class="map">') == 1
    assert 'class="m m-boss"' in html_ and 'class="m m-hazard"' in html_
    assert "offset-path:path('M50 70 L85 85')" in html_, "the move is drawn and animated"
    assert "prefers-reduced-motion" in html_
    assert "<script>" not in html_.replace(f"<script>{bg.JS}</script>", "").replace(f"<script>{bg.THEME_JS}</script>", ""), "labels are escaped"
    assert "Phase 1 &lt;b&gt;" in html_
    art = PROFILE.icons["roles"]["tank"]
    assert f'<image href="/img/icon/{art}.jpg"' in html_, "role marks are the role icons"


def test_a_diagram_that_could_break_or_bloat_the_page_does_not_validate():
    ok = {"kind": "tank", "x": 1, "y": 1}
    for bad in ({"kind": "tank", "x": 120, "y": 5}, {"kind": "dragon", "x": 1, "y": 1}, {"kind": "tank", "x": 1, "y": 1, "to": [[1, 500]]},
                {**ok, "facing": float("inf")}, {**ok, "facing": float("nan")}, {**ok, "x": float("nan")}, {**ok, "radius": float("inf")},
                {**ok, "to": [[1, 1]] * 9}, {**ok, "label": "x" * 81}):
        with pytest.raises(ValueError):
            bg.Diagram.model_validate({"marks": [bad]})
    for bad in ({"width_yards": 0.5}, {"width_yards": 1000}, {"width_yards": float("inf")}, {"marks": [ok] * 41}, {"title": "x" * 81}):
        with pytest.raises(ValueError):
            bg.Diagram.model_validate({"marks": [ok], **bad})
    with pytest.raises(ValueError):
        bg.Encounter.model_validate({"id": "a", "name": "A", "positions": [{"marks": [ok]}] * 7})


def test_the_largest_diagram_the_model_allows_still_renders():
    g = without_positions()
    mark = {"kind": "add", "x": 96, "y": 96, "facing": -360, "radius": 200, "to": [[96, 96]] * 8, "label": "x" * 80}
    crowd = [{"kind": "ranged", "x": 96, "y": 96}] * 20
    g.raids[0].encounters[0].positions = [bg.Diagram.model_validate({"width_yards": w, "marks": [mark] * 20 + crowd}) for w in (20, 300)] * 3
    html_ = page(g)
    svgs = re.findall(r"<svg.*?</svg>", html_, flags=re.S)
    assert len(svgs) == 6 and not any(re.search(r"nan|inf", v) for v in svgs), "only finite numbers reach the drawing"


def test_two_groups_on_the_same_spot_are_drawn_side_by_side():
    d = bg.Diagram.model_validate({"marks": [{"kind": "boss", "x": 50, "y": 50}, {"kind": "healer", "x": 45.5, "y": 92.4},
                                             {"kind": "ranged", "x": 50, "y": 91.8}]})
    boss, a, b = bg.apart(d.marks)
    assert (boss.x, boss.y) == (50, 50) and abs(a.x - b.x) >= 7.5 and (a.y, b.y) == (92.4, 91.8)
    assert d.marks[1].x == 45.5, "the data is not changed"


PREP = """
raids:
- id: hs
  name: Hyjal Summit
  encounters:
  - {id: b1, name: Bandalar}
  - {id: b2, name: Ancient of Decay}
  - {id: b3, name: The Wild King}
  - {id: hs-prep-checklist, name: Raid prep checklist by spec, kind: other, tips: [{classes: [Druid], text: old}]}
  prep:
    specs:
    - class: Druid
      spec: Feral
      items:
      - {name: Thistle Tea, kind: potion}
      - {name: Seal of the Dawn, kind: trinket, bosses: [Ancient of Decay], swap: true}
      - {name: "<b>Sapper</b>", kind: engineering, bosses: [Bandalar, The Wild King]}
    - {class: Hunter, spec: BeastMastery, items: [{name: Haste Potion, kind: potion}]}
    notes: [{text: From the fastest kills., tag: live}]
"""


def test_a_raid_with_prep_gets_a_prep_view_first_at_the_old_checklist_link():
    g = bg.Guide.model_validate(yaml.safe_load(PREP))
    out = page(g)
    view = out.split('id="hs-prep-checklist"', 1)[1].split("</article>", 1)[0]
    assert out.count('id="hs-prep-checklist"') == 1, "the old encounter gives way to the prep view, the link holds"
    assert ">Raid prep checklist by spec<" not in out
    side = out.split('<nav class="rail"', 1)[1].split("</nav>", 1)[0]
    assert side.index("Raid prep") < side.index("Bandalar"), "first in the raid's rail"
    assert 'data-k="Druid:Feral"' in view and 'data-k="Hunter:BeastMastery"' in view and "Beast Mastery Hunter" in view
    assert 'data-ps="Druid:Feral"' in out and 'data-ps="Hunter:BeastMastery"' in out, "the page's pick offers both specs"
    assert "Every boss" in view and "1 of 3" in view and "2 of 3" in view and 'class="swap"' in view
    grid = view.split('class="pgrid"', 1)[1].split("</table>", 1)[0]
    head, rows = grid.split("</thead>", 1)
    assert head.index("Bandalar") < head.index("Ancient of Decay") < head.index("The Wild King"), "bosses across in kill order"
    row = lambda name: rows.split(name, 1)[1].split("</tr>", 1)[0]
    assert row("Thistle Tea").count('class="dot"') == 3, "every boss: a dot in each column"
    seal = row("Seal of the Dawn").split("<td>")
    assert len(seal) == 4 and 'dot sw' in seal[2] and "dot" not in seal[1] + seal[3], "a swap's dot on its boss only"
    assert rows.index("Trinkets") < rows.index("Seal of the Dawn") < rows.index("Potions") < rows.index("Thistle Tea")
    assert "&lt;b&gt;Sapper&lt;/b&gt;" in view and "<b>Sapper</b>" not in view
    assert "From the fastest kills." in view


def test_a_raid_without_prep_keeps_its_encounters_as_they_were():
    g = bg.Guide.model_validate(yaml.safe_load(PREP))
    g.raids[0].prep = None
    out = page(g)
    assert ">Raid prep checklist by spec<" in out and 'class="view enc prep"' not in out


KIT = """
raids:
- id: r
  name: R
  encounters:
  - id: b
    name: B
    facts: {tanks: "2: 63% · 1: 32% of 250 kills", armor: "<i>odd</i> wording", healers: "4: 300% of 9 kills"}
    abilities: [{name: Thorns Aura, text: Hits melee., tag: live}, {name: Roots, text: A root.}]
    damage_taken: [{name: Melee, pct: 34}, {name: Thorns Aura, pct: 38}]
    tips:
    - {classes: [Druid], specs: [Feral], kind: gear, text: "Trinkets worn in the logs: **Blackhand's Breadth** (62% in the fastest kills, 2 of the top 3 parses); **<b>Seal</b>** (25% in the fastest kills, none of the top 3 parses, more than on other bosses); **Rune** (40% in the fastest kills, 7 of the top 10 parses). From 8 Feral Druids."}
    - {classes: [Druid], specs: [Feral], kind: consumable, text: free words, items: [{name: Thistle Tea, kills: 50, top: 3}]}
    - {classes: [Mage], specs: [Fire], kind: gear, text: "Wear **Eye of the Beast** if you have it."}
    - {roles: [melee], kind: consumable, text: Nature potions help.}
"""


def test_a_specs_logged_items_are_kit_rows_and_other_tips_are_lines():
    out = page(bg.Guide.model_validate(yaml.safe_load(KIT)))
    kit = out.split('class="kit-s" data-k="Druid:Feral"', 1)[1].split('<ul class="tipl">', 1)[0]
    assert out.count('class="kit-s"') == 1, "one block per spec with logged items"
    row = lambda name: kit.split(name, 1)[1].split("</li>", 1)[0]
    assert "width:62%" in row("Blackhand&#x27;s Breadth") and "2/3" in row("Blackhand&#x27;s Breadth")
    assert "0/3" in row("&lt;b&gt;Seal&lt;/b&gt;") and 'class="swap"' in row("&lt;b&gt;Seal&lt;/b&gt;"), "read from the sentence, escaped"
    assert "7/10" in row("Rune"), "the sweep says how many top parses it read"
    assert "width:50%" in row("Thistle Tea") and "3/3" in row("Thistle Tea"), "the tip's own items win over its sentence"
    tips = out.split('<ul class="tipl">', 1)[1].split("</ul>", 1)[0]
    assert "Eye of the Beast" in tips and 'data-s="Mage:Fire"' in tips, "a sentence that is not the logs' shape stays a line"
    assert 'data-r="melee"' in tips and "Blackhand" not in tips


def test_a_logged_split_gets_a_bar_and_any_other_wording_prints_as_text():
    assert bg.split_of("2: 63% · 1: 32% of 250 kills") == ([("2", 63), ("1", 32)], "250 kills")
    assert bg.split_of("Sunder only 97% · both 3% of 30 kills") == ([("Sunder only", 97), ("both", 3)], "30 kills")
    assert bg.split_of("two tanks") is None and bg.split_of("4: 300% of 9 kills") is None
    out = page(bg.Guide.model_validate(yaml.safe_load(KIT)))
    assert '<i style="width:63%"></i><i style="width:32%"></i>' in out and "&lt;i&gt;odd&lt;/i&gt; wording" in out
    assert "width:300%" not in out and "4: 300% of 9 kills" in out


def test_damage_shares_and_abilities_are_one_list_biggest_first():
    out = page(bg.Guide.model_validate(yaml.safe_load(KIT)))
    ab = out.split('<div class="tl nt"><h3>Abilities</h3>', 1)[1].split('<div class="kit"', 1)[0]
    assert ab.index("Thorns Aura") < ab.index(">Melee<") < ab.index("Roots") and ab.count('class="tr ab"') == 3
    assert 'class="ln' not in ab and ">first<" not in ab, "no timeline, no axis"
    assert "What hits you" not in out and "<h3>Timeline</h3>" not in out


ABILITIES = """
raids:
- id: r
  name: R
  encounters:
  - id: b
    name: B
    strategy:
      all: ["Run from Storm Leap, then Storm Leap again.", "Melee cleave. [Leap](https://example.com/Wail) notes."]
      tank: ["Swap on Savage Guidance; watch Wail and Dream."]
    abilities:
    - {name: Storm Leap, text: Jumps.}
    - {name: Savage Guidance / Lunar Guidance, text: Helpers.}
    - {name: Unstable Dream (on players), text: Sleep.}
    - {name: Quiet Aura, text: Always on.}
    damage_taken: [{name: Melee, pct: 50}, {name: Storm Leap, pct: 20}]
    timeline:
      length: 100
      casts:
      - {name: Lunar Guidance, at: [30]}
      - {name: Savage Guidance, at: [10]}
      - {name: Storm Leap, at: [40]}
      - {name: Unstable Dream, at: [70]}
      - {name: Wail, at: [5, 95]}
"""


def test_abilities_casts_and_shares_are_one_row_per_ability_and_plan_steps_jump_to_them():
    enc = bg.Guide.model_validate(yaml.safe_load(ABILITIES)).raids[0].encounters[0]
    rows = bg.ability_rows(enc)
    assert [r.name for r in rows] == ["Melee", "Storm Leap", "Wail", "Savage Guidance / Lunar Guidance", "Unstable Dream (on players)",
                                      "Quiet Aura"], "biggest share, then first cast, then the file's order"
    by = {r.name: r for r in rows}
    assert by["Savage Guidance / Lunar Guidance"].at == [10, 30] and by["Unstable Dream (on players)"].at == [70]
    assert by["Storm Leap"].pct == 20 and by["Storm Leap"].at == [40] and by["Wail"].text == ""
    out = page(bg.Guide.model_validate(yaml.safe_load(ABILITIES)))
    plan = out.split("<h3>Plan</h3>", 1)[1].split("<h3>Abilities</h3>", 1)[0]
    jump = '<a class="ab" href="#b" data-ab="{}">'
    assert plan.count(jump.format(by["Storm Leap"].id)) == 1, "the first mention in a step, once"
    assert jump.format(by["Savage Guidance / Lunar Guidance"].id) + "Savage Guidance</a>" in plan
    assert jump.format(by["Wail"].id) + "Wail</a>" in plan and jump.format(by["Unstable Dream (on players)"].id) not in plan
    assert ">Melee</a>" not in plan and 'href="https://example.com/Wail"' in plan and "Leap</a> notes" in plan
    ab = out.split("<h3>Abilities</h3>", 1)[1].split("</article>", 1)[0]
    assert ab.count('class="tr ab"') == 6 and f'id="{by["Wail"].id}"' in ab
    assert ab.count('<span class="ln off">') == 2 and ">damage<" in ab and ">0:05<" in ab


def test_elixirs_and_weapon_items_get_their_own_blocks_on_the_packing_list():
    data = yaml.safe_load(PREP)
    data["raids"][0]["prep"]["specs"][0]["items"] += [{"name": "Elixir of the Mongoose", "kind": "elixir"},
                                                      {"name": "Dense Sharpening Stone", "kind": "weapon", "bosses": ["Bandalar"]}]
    view = page(bg.Guide.model_validate(data)).split('id="hs-prep-checklist"', 1)[1].split("</article>", 1)[0]
    assert "<h4>Elixirs and flasks</h4>" in view and "<h4>Weapon stones and oils</h4>" in view
    assert view.index("<h4>Potions</h4>") < view.index("<h4>Elixirs and flasks</h4>") < view.index("<h4>Weapon stones and oils</h4>")
    assert view.count("Elixir of the Mongoose") >= 2, "on the boss grid and the packing list"


TIMELINE = """
raids:
- id: r
  name: R
  encounters:
  - id: b
    name: B
    timeline:
      length: 100
      casts: [{name: "<b>Slash</b>", at: [10, 50]}, {name: Never cast}]
      cooldowns:
      - {class: Mage, spec: Arcane, name: Arcane Power, kills: 80, parses: [{length: 200, at: [4, 100]}, {length: 100, at: [3]}]}
      - {class: Priest, spec: Discipline, name: Power Infusion, on: ["Mage:Arcane"], parses: [{length: 100, at: [60]}]}
      - {class: Mage, spec: Fire, name: Combustion, parses: [{length: 100}]}
      tag: live
  - {id: c, name: C}
"""


def test_a_boss_with_a_timeline_shows_its_casts_and_each_specs_cooldowns_on_one_axis():
    g = bg.Guide.model_validate(yaml.safe_load(TIMELINE))
    out = page(g)
    assert out.count('<div class="tl"') == 1 and "<h3>Abilities</h3>" in out, "no timeline and no ability, no section"
    tl = out.split('<div class="tl"', 1)[1].split('<div class="kit"', 1)[0].split("</article>", 1)[0]
    assert "&lt;b&gt;Slash&lt;/b&gt;" in tl and "Never cast" not in tl
    assert 'class=b style="left:10.0%"' in tl and 'class=b style="left:50.0%"' in tl, "a cast sits at its share of the kill"
    mine = tl.split('class="tl-s" data-k="Mage:Arcane"', 1)[1].split('class="tl-s"', 1)[0]
    assert 'style="left:2.0%"' in mine and 'style="left:50.0%"' in mine and 'style="left:3.0%"' in mine, "each use is scaled by its own kill"
    assert ">80%<" in mine and ">pull<" in mine
    assert 'data-k="Mage:Fire"' not in tl, "a cooldown nobody pressed draws no row"
    raid = tl.split(">Raid<", 1)[1]
    assert "Power Infusion" in raid and ">1:00<" in raid, "a cooldown cast on somebody else shows for every reader"


def test_a_long_timeline_is_drawn_short_and_never_rejects_the_guide():
    d = yaml.safe_load(TIMELINE)
    tl = d["raids"][0]["encounters"][0]["timeline"]
    tl["casts"] = [{"name": f"Cast {i}", "at": list(range(100))} for i in range(40)]
    tl["cooldowns"] = [{"class": "Mage", "spec": "Arcane", "name": f"CD {i}", "parses": [{"length": 100, "at": [500]}]} for i in range(40)]
    out = page(bg.Guide.model_validate(d))
    assert out.count('class="tr ab"') == bg.TL_ROWS and out.count("CD ") == bg.TL_ROWS
    assert out.count("class=b ") == bg.TL_ROWS * bg.TL_MARKS and "left:500" not in out and 'style="left:100.0%"' in out


def test_a_timeline_that_does_not_read_is_left_out_and_the_guide_stays():
    d = yaml.safe_load(TIMELINE)
    tl = d["raids"][0]["encounters"][0]["timeline"]
    tl["length"] = 132.5
    tl["casts"][0]["at"] = [1.5, 9000]
    g = bg.Guide.model_validate(d)
    out = page(g)
    assert g.raids[0].encounters[0].timeline and 'style="left:100.0%"' in out, "fractions read, a mark past the kill sits at its end"
    d["raids"][0]["encounters"][0]["timeline"] = {"length": "soon", "casts": "none"}
    g = bg.Guide.model_validate(d)
    assert g.raids[0].encounters[0].timeline is None and '<div class="tl"' not in page(g)


def test_the_first_use_never_runs_past_the_kill():
    d = yaml.safe_load(TIMELINE)
    tl = d["raids"][0]["encounters"][0]["timeline"]
    tl["cooldowns"] = [{"class": "Mage", "spec": "Arcane", "name": "Late", "kills": 140, "parses": [{"length": 1, "at": [7200]}]}]
    out = page(bg.Guide.model_validate(d))
    row = out.split("Late", 1)[1].split("</div>", 1)[0]
    assert f">{bg.clock(tl['length'])}<" in row and ">100%<" in row


def test_a_guide_past_the_limit_is_refused_whole_never_cut_short(tmp_path, monkeypatch):
    text = (ROOT / "profiles" / "forever" / bg.FILE).read_text(encoding="utf-8")
    assert bg.whole(text) == text
    monkeypatch.setattr(bg, "GUIDE_MAX", len(text) - 1)
    (tmp_path / bg.FILE).write_text(text, encoding="utf-8")
    assert bg.from_file(tmp_path) is None


def a_replay(**over) -> dict:
    """Two seconds of a kill at 2 frames a second: the boss, an add, a tank and a dead ranged player."""
    frames = 5
    rp = {"source": "https://forever.warcraftlogs.com/reports/abc#fight=1", "length": 2, "hz": 2, "box": [-20, -20, 20, 20],
          "actors": [{"k": "boss"}, {"k": "add", "w": [0.5, 1.5]}, {"k": "tank", "c": "Warrior", "s": "Protection"},
                     {"k": "ranged", "c": "Mage", "s": "Frost", "d": 1.2}],
          "tracks": [[0, 0] * frames, [10, 10] * frames, [0, 4] * frames, [0, 30] * frames],
          "casts": [{"t": 0.5, "n": "Shadow <b>Vent"}, {"t": 1.5, "n": "Shadow <b>Vent"}]}
    rp.update(over)
    return rp


def test_a_boss_with_a_replay_shows_it_in_place_of_the_logged_still():
    g = with_positions()
    enc = g.raids[0].encounters[0]
    hand = bg.Diagram.model_validate({"title": "Hand drawn", "marks": [{"kind": "boss", "x": 50, "y": 50}]})
    enc.positions = [*enc.positions, hand]
    classes = {c: sorted({s["role"] for s in specs.values()}) for c, specs in PROFILE.classes.items()}
    html_ = bg.page(g, PROFILE.icons, classes, replays={enc.id: bg.Replay.model_validate(a_replay())},
                    replay_url="/strats/replay/{id}.json?game=forever")
    view = html_.split(f'id="{enc.id}"', 1)[1].split('<article class="view', 1)[0]
    assert f'data-src="/strats/replay/{enc.id}.json?game=forever"' in view and '<div class="rp"' in view
    assert view.count("<h3>Positions</h3>") == 2, "the replay, and the hand-drawn diagram under it"
    assert "Phase 1" not in view and "Hand drawn" in view, "the logged still gives way; a hand-drawn one stays"
    assert "Shadow &lt;b&gt;Vent" in view and "<b>Vent" not in view, "cast names are escaped"
    assert view.count('class="dd"') == 1 and ">Deaths<" in view, "the dead player is on the Deaths row of Abilities"
    assert view.index('<div class="rp"') < view.index('<div class="tl" data-rp'), "the map sits above Abilities, its time line"
    assert 'class="rpl"' not in view and view.count("Shadow &lt;b&gt;Vent") == 1, "the replay's casts are Abilities rows, listed once"
    tl = view.split('<div class="tl" data-rp', 1)[1]
    assert ".tl[data-rp] .ln{cursor:pointer;touch-action:pan-y" in bg.CSS and "touch-action:none" not in bg.CSS, \
        "a swipe down a phone that starts on a lane scrolls the page; only a sideways drag moves the replay"
    assert tl.count("class=b ") == 2, "a mark per cast of the replayed kill"
    art = PROFILE.icons["roles"]["tank"]
    assert f'/img/icon/{art}.jpg' in view.split('class="rpk"', 1)[1].split("</span></div>", 1)[0], "the key is the role icon and a count"
    other = html_.split(f'id="{g.raids[0].encounters[1].id}"', 1)[1].split('<article class="view', 1)[0]
    assert '<div class="rp"' not in other, "a boss without a replay has none"


def test_a_replay_that_does_not_read_is_left_out_and_the_rest_stay():
    import json

    good = a_replay()
    file = {"good": good, "short": a_replay(tracks=[[0, 0]] * 4), "off-box": a_replay(tracks=[[0, 0] * 5] * 3 + [[999, 0] * 5]),
            "not-https": a_replay(source="http://x"), "Bad Id": good, "few-tracks": a_replay(tracks=[[0, 0] * 5])}
    got = bg.parse_replays(json.dumps(file))
    assert set(got) == {"good"}


def test_a_replay_carries_no_names():
    rp = a_replay()
    rp["actors"][2]["name"] = "Somebody"
    out = bg.Replay.model_validate(rp).model_dump_json(exclude_none=True)
    assert "Somebody" not in out and "name" not in out


def test_the_page_may_fetch_its_replays_from_its_own_site_only():
    assert "connect-src 'self'" in bg.CSP and "connect-src *" not in bg.CSP


def test_dark_is_a_switch_the_reader_presses_and_light_is_what_everyone_else_sees():
    out = page()
    assert "<html lang=\"en\"><head>" in out and "data-theme" not in out.split("<body>", 1)[0].split("<style>", 1)[0], "light until pressed"
    assert out.count(bg.THEME_BUTTON) == 2 and 'class="thm" aria-pressed="false"' in bg.THEME_BUTTON, "the top bar's, and the pick panel's for a phone"
    assert f"<script>{bg.THEME_JS}</script></head>" in out, "the pick is applied before the page paints"
    import base64
    import hashlib
    digest = base64.b64encode(hashlib.sha256(bg.THEME_JS.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in bg.CSP and "script-src 'unsafe-inline'" not in bg.CSP and bg.CSP.count("'sha256-") == 2
    assert ":root[data-theme=dark]{color-scheme:dark;" in bg.CSS and "prefers-color-scheme" not in bg.CSS, "never from the device's setting"
    dark = bg.CSS.split(":root[data-theme=dark]{", 1)[1].split("}", 1)[0]
    assert "--mark" not in dark and "--onmark" not in dark, "the highlighter and the ink on it are the same in both"
    assert "guide.theme" in bg.JS and "guide.theme" in bg.THEME_JS


def test_the_replay_map_takes_its_colours_from_the_theme():
    draw = bg.JS.split("const draw=()=>", 1)[1].split("const load=()=>", 1)[0]
    import re
    assert not re.search(r"'#[0-9A-Fa-f]{6}'", draw), "no fixed colour on the map: it redraws in the theme's"
    assert "style=\"fill:var(--c-tank)\"" in bg.replay(bg.Encounter(id="b", name="B"), bg.Replay.model_validate(a_replay()), "/x", {})


def test_a_replay_with_more_kills_lets_the_reader_pick_among_the_three_fastest():
    g = with_positions()
    enc = g.raids[0].encounters[0]
    second = a_replay(length=3, tracks=[[0, 0] * 7] * 4, casts=[{"t": 2.5, "n": "Late Slam"}],
                      source="https://forever.warcraftlogs.com/reports/def#fight=2")
    third = a_replay(length=4, tracks=[[0, 0] * 9] * 4, source="https://forever.warcraftlogs.com/reports/ghi#fight=3")
    rp = bg.Replay.model_validate(a_replay(more=[second, third]))
    classes = {c: sorted({s["role"] for s in specs.values()}) for c, specs in PROFILE.classes.items()}
    html_ = bg.page(g, PROFILE.icons, classes, replays={enc.id: rp}, replay_url="/strats/replay/{id}.json?game=forever")
    view = html_.split(f'id="{enc.id}"', 1)[1].split('<article class="view', 1)[0]
    assert f'data-src="/strats/replay/{enc.id}.json?game=forever&amp;kill=2"' in view, "each pick fetches its own kill"
    assert ">Fastest 0:02</button>" in view and ">2nd 0:03</button>" in view and ">3rd 0:04</button>" in view
    assert view.count('<p class="rpc"') == 3 and "3rd fastest logged kill, 0:04" in view and "reports/ghi" in view
    tl = view.split('<div class="tl" data-rp', 1)[1]
    assert "Late Slam" in tl and tl.count('data-kv="1" hidden') >= 3, "a cast only the 2nd kill has is a row; its lanes wait for the pick"
    assert 'data-steps="' in tl
    one = bg.Replay.model_validate(a_replay())
    assert 'class="rpv"' not in bg.replay(enc, one, "/x", {}), "one kill: nothing to pick"
    import json
    assert json.loads(bg.kill_json(rp, 0))["length"] == 2 and "more" not in bg.kill_json(rp, 0)
    assert json.loads(bg.kill_json(rp, 2))["source"].endswith("ghi#fight=3") and bg.kill_json(rp, 3) is None and bg.kill_json(rp, -1) is None


def test_a_replay_file_from_before_more_kills_still_reads():
    import json
    got = bg.parse_replays(json.dumps({"a": a_replay(), "b": a_replay(more=[a_replay(length=3, tracks=[[0, 0] * 7] * 4)])}))
    assert len(got["a"].kills) == 1 and len(got["b"].kills) == 2


# ---------------------------------------------------------------- the picked spec, fetched (production-readiness audit)

def parts(g: bg.Guide | None = None) -> tuple[str, dict[str, str]]:
    classes = {c: sorted({s["role"] for s in specs.values()}) for c, specs in PROFILE.classes.items()}
    return bg.page_parts(g or guide(), PROFILE.icons, classes)


SPECCED = ("PREP", "TIMELINE", "KIT")  # the guides above that hold spec blocks (the checked-in one has few)


@pytest.mark.parametrize("src", SPECCED)
def test_the_served_page_holds_no_specs_blocks_and_each_spec_fetches_its_own(src):
    g = bg.Guide.model_validate(yaml.safe_load(globals()[src]))
    full = page(g)
    pg, frags = parts(g)
    assert frags, "the guide has spec blocks to cut"
    for cls in ('class="kit-s"', 'class="tl-s"', 'class="spec"'):
        assert cls not in pg, f"{cls}: no spec's copy in the served page"
    assert 'data-specs="/strats/spec/{sk}.html"' in pg and "<!--" not in pg and "<!--" not in full
    for sk, frag in frags.items():
        assert re.fullmatch(r"(<div data-slot=\"[^\"]+\">.*?</div>)+", frag, re.S), sk
        assert all(f'data-k="{sk}"' in b for b in re.findall(r'<(?:div|section) class="(?:kit-s|tl-s|spec)"[^>]*>', frag)), "only its own blocks"
        for name in re.findall(r'<div data-slot="([^"]+)">', frag):
            assert f'<div data-slot="{name}"></div>' in pg, "every block has its place in the page"


@pytest.mark.parametrize("src", SPECCED)
def test_every_spec_put_back_is_the_whole_page(src):
    """Nothing is lost in the cut: each slot refilled with every spec's blocks, in the page's order, is page()."""
    g = bg.Guide.model_validate(yaml.safe_load(globals()[src]))
    full = page(g)
    pg, frags = parts(g)
    pg = pg.replace(' data-specs="/strats/spec/{sk}.html"', "")
    fill: dict[str, list[tuple[int, str]]] = {}
    for frag in frags.values():
        for name, block in re.findall(r'<div data-slot="([^"]+)">(.*?)</div>(?=<div data-slot=|$)', frag, re.S):
            fill.setdefault(name, []).append((full.index(block), block))
    for name, blocks in fill.items():
        pg = pg.replace(f'<div data-slot="{name}"></div>', "".join(b for _, b in sorted(blocks)))
    assert pg == full


def test_a_spec_comes_from_its_own_route_and_an_unknown_one_is_refused(reg, rs, env, monkeypatch, tmp_path):  # noqa: F811
    from fastapi.testclient import TestClient
    from test_mcp import FakeBot

    from oibot_gm.web import app as web

    g = bg.Guide.model_validate(yaml.safe_load(PREP))
    monkeypatch.delenv("OIBOT_BOSS_NOTES_URL", raising=False)
    monkeypatch.setattr(bg, "games", lambda: [ROOT / "profiles" / "forever"])

    async def current(_root):
        return g
    monkeypatch.setattr(bg, "current", current)
    c = TestClient(web.create_app(FakeBot(reg, rs)), follow_redirects=False)
    pg = c.get("/strats")
    assert pg.status_code == 200 and 'class="spec"' not in pg.text and "data-specs=" in pg.text
    _, frags = parts(g)
    sk = max(frags, key=lambda k: len(frags[k]))
    r = c.get("/strats/spec/" + sk.replace(":", "%3A") + ".html")
    assert r.status_code == 200 and f'data-k="{sk}"' in r.text and "public" in r.headers["cache-control"]
    assert r.headers["content-security-policy"] == bg.CSP
    assert c.get("/strats/spec/Warrior%3ANope.html").status_code == 404
    assert c.get("/strats/spec/Nope%3AArms.html").status_code == 404


def test_prep_rules_put_shared_cooldowns_on_one_row_and_add_hand_rows():
    """Jon, 2026-12-15: Dark and Demonic Rune share a cooldown, so one row; Hunters in Hyjal bring Mageblood and Minor Force."""
    data = yaml.safe_load(PREP)
    data["raids"][0]["prep"]["specs"][0]["items"] += [
        {"name": "Demonic Rune", "kind": "rune", "bosses": ["Bandalar"], "swap": True},
        {"name": "Dark Rune", "kind": "rune", "bosses": ["Ancient of Decay"]}]
    rules = bg.PrepRules.model_validate({
        "one_row": [["Dark Rune", "Demonic Rune"], ["Mageblood Elixir", "Greater Mageblood Elixir", "Lesser Mageblood Elixir"]],
        "add": [{"raid": "hs", "class": "Hunter", "items": [{"name": "Mageblood Elixir", "kind": "elixir"},
                                                          {"name": "Haste Potion", "kind": "potion"}]}]})
    src = bg.Guide.model_validate(data)
    g = bg.apply_prep_rules(src, rules, {"Hunter": ["BeastMastery", "Survival"]})
    feral, bm, sv = g.raids[0].prep.specs
    runes = [i for i in feral.items if i.kind == "rune"]
    assert len(runes) == 1 and runes[0].words == "Dark Rune or Demonic Rune"
    assert runes[0].bosses == ["Bandalar", "Ancient of Decay"] and not runes[0].swap, "both bosses, a swap only if each was"
    assert [i.name for i in bm.items] == ["Haste Potion", "Mageblood Elixir"], "a row the logs already have is not doubled"
    assert (sv.cls, sv.spec) == ("Hunter", "Survival") and [i.name for i in sv.items] == ["Mageblood Elixir", "Haste Potion"]
    assert sv.items[0].words == "Mageblood Elixir, Greater or Lesser"
    assert len(src.raids[0].prep.specs[0].items) == 5, "the source guide is not changed"
    view = page(g).split('id="hs-prep-checklist"', 1)[1].split("</article>", 1)[0]
    assert view.count("Dark Rune or Demonic Rune") >= 2 and ">Demonic Rune<" not in view


def test_the_profiles_prep_rules_read_and_are_kept_per_guide():
    root = Path(bg.__file__).resolve().parents[2] / "profiles" / "forever"
    rules = bg.prep_rules(root)
    assert ["Dark Rune", "Demonic Rune"] in rules.one_row and any(a.raid == "hyjal-summit" for a in rules.add)
    g = bg.Guide.model_validate(yaml.safe_load(PREP.replace("id: hs\n", "id: hyjal-summit\n").replace("hs-prep", "hyjal-summit-prep")))
    out = bg.with_prep_rules(g, root)
    assert out is bg.with_prep_rules(g, root), "the same source gives the same object (the page cache checks identity)"
    hunters = [s for s in out.raids[0].prep.specs if s.cls == "Hunter"]
    assert {s.spec for s in hunters} == {"BeastMastery", "Marksmanship", "Survival"}
    assert all({"Mageblood Elixir", "Elixir of Minor Force"} <= {i.name for i in s.items} for s in hunters)


def test_prep_rules_rename_name_readers_and_keep_boss_rows_to_raids_that_have_the_boss():
    """Jon, 2026-12-15: fill the prep lists from Forever's consumable guides. A weapon enchant's label reads as its stone,
    a row can go on every raid and a named list of specs, and a boss row only lands where that boss is."""
    data = yaml.safe_load(PREP)
    data["raids"][0]["prep"]["specs"][0]["items"] += [{"name": "Critical +2%", "kind": "weapon"},
                                                      {"name": "Elemental Sharpening Stone", "kind": "weapon"}]
    data["raids"].append({"id": "ony", "name": "Onyxia's Lair", "encounters": [{"id": "o1", "name": "Onyxia"}],
                          "prep": {"specs": [{"class": "Druid", "spec": "Feral", "items": []}]}})
    data["raids"].append({"id": "bare", "name": "No prep", "encounters": [{"id": "x1", "name": "The Wild King"}]})
    rules = bg.PrepRules.model_validate({
        "rename": {"Critical +2%": "Elemental Sharpening Stone"},
        "readers": {"cats": ["Druid Feral"], "melee": ["cats", "Rogue"]},
        "one_row": [["Juju Power", "Elixir of Greater Strength"]],
        "add": [{"who": ["melee"], "items": [{"name": "Swiftstrike Steak", "kind": "food"},
                                             {"name": "Elixir of Greater Strength", "kind": "elixir"}]},
                {"items": [{"name": "Powerful Anti-Venom", "kind": "protection", "bosses": ["The Wild King", "Nobody"]}]}]})
    g = bg.apply_prep_rules(bg.Guide.model_validate(data), rules, {"Druid": ["Feral"], "Rogue": ["Combat"], "Hunter": ["BeastMastery"]})
    hs, ony, bare = g.raids
    feral = next(s for s in hs.prep.specs if s.spec == "Feral")
    names = [i.name for i in feral.items]
    assert names.count("Elemental Sharpening Stone") == 1 and "Critical +2%" not in names, "renamed, and not doubled"
    assert "Swiftstrike Steak" in names and "Juju Power or Elixir of Greater Strength" in {i.words for i in feral.items}
    assert next(i for i in feral.items if i.name == "Powerful Anti-Venom").bosses == ["The Wild King"]
    assert any(s.cls == "Rogue" for s in hs.prep.specs) and not any(s.cls == "Hunter" and s.items[-1].kind == "food" for s in hs.prep.specs)
    bm = next(s for s in hs.prep.specs if s.cls == "Hunter")
    assert "Powerful Anti-Venom" in {i.name for i in bm.items}, "no class or who = every class"
    ofer = ony.prep.specs[0]
    assert "Swiftstrike Steak" in {i.name for i in ofer.items} and "Powerful Anti-Venom" not in {i.name for i in ofer.items}
    assert bare.prep is None, "an every-raid row starts no prep list"
    view = page(g).split('id="hs-prep-checklist"', 1)[1].split("</article>", 1)[0]
    assert ">Food<" in view and "Swiftstrike Steak" in view


def test_the_profiles_prep_rules_name_real_readers_and_bosses():
    root = Path(bg.__file__).resolve().parents[2] / "profiles" / "forever"
    rules = bg.prep_rules(root)
    classes = {c: list(s) for c, s in bg.profile_of(root).classes.items()}
    for a in rules.add:
        got = a.readers(classes, rules.readers)
        assert got and all(sp in classes.get(c, []) for c, sp in got), a.who


TYPES = {
    "encounters": {"Bandalar": [{"name": "Bandalar, Summit Guardian", "npc": 249790, "type": "Humanoid"}],
                   "Ancient of Decay": [{"name": "Ancient of Decay", "npc": 250076, "type": "Undead"}],
                   "The Wild King": [{"name": "Vaelorian", "type": "Humanoid"}, {"name": "Basaltus", "type": "Giant"}]},
    "types": {"Undead": [{"name": "Seal of the Dawn", "item": 13209, "kind": "trinket", "effect": "+78 Attack Power against Undead.",
                          "who": ["Druid Feral"]},
                         {"name": "Holy <b>Water</b>", "kind": "gear", "effect": "Hurts <i>Undead</i>."}],
              "Humanoid": [{"name": "Royal Seal of Eldre'Thalas", "item": 18465, "kind": "trinket", "effect": "+45 Attack Power against Humanoids.",
                            "who": ["Rogue"]}]},
}


def test_creature_types_fill_the_type_fact_the_against_list_and_the_prep_swap_rows():
    """Jon, 2026-12-19: Wowhead lists each boss's creature type; show it and what is worth bringing against it."""
    src = bg.Guide.model_validate(yaml.safe_load(PREP))
    ct = bg.CreatureTypes.model_validate(TYPES)
    g = bg.apply_creature_types(src, ct, {"Druid": ["Feral", "Guardian"], "Rogue": ["Combat", "Subtlety"]})
    assert not src.raids[0].encounters[0].enemies, "the source guide is not changed"
    b1, b2, b3 = g.raids[0].encounters[:3]
    assert b1.facts["creature_type"] == "Humanoid" and b3.facts["creature_type"] == "Vaelorian Humanoid, Basaltus Giant"
    seal = next(a for a in b2.against if a.name == "Seal of the Dawn")
    assert seal.type == "Undead" and seal.specs == ["Druid:Feral"]
    assert next(a for a in b2.against if a.name.startswith("Holy")).specs == [], "no who = everyone"
    feral = next(s for s in g.raids[0].prep.specs if s.spec == "Feral")
    row = next(i for i in feral.items if i.name == "Seal of the Dawn")
    assert row.bosses == ["Ancient of Decay"], "a row the logs already give keeps its place and is not doubled"
    assert [i.name for i in feral.items].count("Seal of the Dawn") == 1
    assert not any(i.name.startswith("Holy") for s in g.raids[0].prep.specs for i in s.items), "gear stays off the prep list"
    rogues = [s for s in g.raids[0].prep.specs if s.cls == "Rogue"]
    assert {s.spec for s in rogues} == {"Combat", "Subtlety"}
    assert all(next(i for i in s.items if i.name == "Royal Seal of Eldre'Thalas").bosses == ["Bandalar", "The Wild King"] for s in rogues)
    out = page(g)
    view = out.split('id="b2"', 1)[1].split("</article>", 1)[0]
    assert "<dt>Type</dt><dd>Undead</dd>" in view and ">Against Undead</h4>" in view
    assert 'data-s="Druid:Feral"' in view and "https://www.wowhead.com/forever/item=13209" in view
    assert "<b>Water</b>" not in view and "Holy &lt;b&gt;Water&lt;/b&gt;" in view, "item text is escaped"
    giant = out.split('id="b3"', 1)[1].split("</article>", 1)[0]
    assert ">Against Humanoid</h4>" in giant and ">Against Giant<" not in giant, "a type with nothing to bring shows no list"


def test_the_profiles_creature_types_name_real_bosses_readers_and_kinds():
    root = ROOT / "profiles" / "forever"
    ct = bg.creature_types(root)
    names = {e.name for r in guide().raids for e in r.encounters}
    assert ct.encounters and set(ct.encounters) <= names, set(ct.encounters) - names
    classes = {c: list(s) for c, s in PROFILE.classes.items()}
    readers = bg.prep_rules(root).readers
    for t, items in ct.types.items():
        assert t in {e.type for es in ct.encounters.values() for e in es}, t
        for it in items:
            assert it.kind in bg.PREP_KINDS_OK | {"gear"} and it.effect.endswith("."), it.name
            got = bg.PrepAdd(who=it.who).readers(classes, readers)
            assert got and all(sp in classes.get(c, []) for c, sp in got), it.who
    g = guide()
    out = bg.with_creature_types(g, root)
    assert out is bg.with_creature_types(g, root), "the same source gives the same object (the page cache checks identity)"
