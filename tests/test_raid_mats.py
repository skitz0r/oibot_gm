"""The Prices page's Raid mats pane (the owner, 2026-12-15): the version's raid_mats.yaml, the materials it walks to through
the recipe list, and the pane's figures against the kept price history. Prices are invented."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from test_prices import NOW, TBC, clock, keep, priced  # noqa: F401 — `clock` is the fixture
from test_prices_web import market_on, now, tbc  # noqa: F401 — fixtures
from test_people_web import as_user, member, w  # noqa: F401 — `w` is the fixture

from oibot_gm import raid_mats
from oibot_gm.auctions import Price
from oibot_gm.profiles import GameProfile

ROOT = Path(__file__).resolve().parents[1]
FOREVER = GameProfile.load(ROOT / "profiles" / "forever")
DREAMFOIL, GROMSBLOOD, BLACK_LOTUS, DARK_RUNE, ELEMENTAL_FIRE, HEART_OF_FIRE = 13463, 8846, 13468, 20520, 7068, 7077


def test_the_file_lists_exactly_what_its_consumables_are_made_from():
    rm = FOREVER.raid_mats
    made = {int(r.makes["id"]) for r in FOREVER.recipes.values() if r.makes}
    assert len(rm.consumables) >= 90 and set(rm.consumables) <= made, "every consumable is one the recipe list makes"
    vendor = {int(i) for i in FOREVER.auctions["prep"]["vendor_sold"]}
    walked = {i for i in raid_mats.uses(FOREVER) if i not in vendor}
    listed = [i for g in rm.groups if not g.bought for i, _n in g.items]
    assert len(listed) == len(set(listed)) and set(listed) == walked, "each material once, none missing, none extra"
    named = {int(x["id"]): x["name"] for r in FOREVER.recipes.values() for x in r.reagents}
    assert all(named[i] == n for g in rm.groups if not g.bought for i, n in g.items), "names as the recipe list spells them"
    assert [g.name for g in rm.groups] == ["Herbs", "Ore and stone", "Elemental", "Enchanting", "Cloth", "Meat and fish",
                                           "Other drops", "Runes and drinks"]
    assert [i for i, _n in next(g for g in rm.groups if g.bought).items] == [DARK_RUNE, 21151, 12820]
    assert TBC.raid_mats.groups == () and TBC.raid_mats.consumables == {}


def test_a_material_goes_into_what_reaches_it_through_crafted_steps_never_a_transmute():
    u = raid_mats.uses(FOREVER)
    assert "Flask of Supreme Power" in u[DREAMFOIL] and "Flask of the Titans" in u[BLACK_LOTUS]
    assert "Flask of the Titans" in u[13422], "Stonescale Eel, through Stonescale Oil"
    assert "Goblin Sapper Charge" in u[7912], "Solid Stone, through Solid Blasting Powder"
    assert ELEMENTAL_FIRE in u and HEART_OF_FIRE not in u, "only a transmute makes Elemental Fire: it is a material"
    assert u[DREAMFOIL] == sorted(u[DREAMFOIL], key=str.casefold)


def test_the_pane_shows_each_group_with_now_against_the_usual_and_30_day_lines(reg, clock):
    raid_mats.reset()
    start = NOW - timedelta(days=10)
    clock.t = start
    priced(reg, {DREAMFOIL: Price(low=2000, qty=3000), GROMSBLOOD: Price(low=3000, qty=1000)}, at=start)
    keep(reg, start, {DREAMFOIL: Price(low=2000, qty=3000), GROMSBLOOD: Price(low=3000, qty=1000)})
    clock.t = NOW
    table = {DREAMFOIL: Price(low=8000, qty=1500), GROMSBLOOD: Price(low=3000, qty=1000)}
    keep(reg, NOW - timedelta(hours=1), table)
    priced(reg, table, at=NOW)
    d = raid_mats.view(reg, now=NOW)
    assert d["ready"] is True and [g["name"] for g in d["groups"]][0] == "Herbs"
    herbs = {r["id"]: r for r in d["groups"][0]["rows"]}
    df = herbs[DREAMFOIL]
    assert (df["name"], df["low_words"], df["qty"], df["usual_words"], df["change_words"], df["up"]) == \
        ("Dreamfoil", "80s", 1500, "20s", "+300%", True), "the usual = the middle of the hourly lowest prices"
    assert (df["usual_qty"], df["qty_change_words"], df["qty_up"]) == (3000, "−50%", False)
    assert df["uses_words"] and len(df["uses_words"].split(", ")) <= raid_mats.NAMES
    pts = df["price"]["points"]
    assert pts[0][1] == 2000 and pts[-1][1] == 8000 and df["price"]["since"] == int(start.timestamp()), "a young history starts the line where it does"
    assert df["listed"]["points"][-1][1] == 1500 and df["listed"]["up"] is None
    gb = herbs[GROMSBLOOD]
    assert (gb["change_words"], gb["up"]) == ("0%", None)
    lotus = herbs[BLACK_LOTUS]
    assert (lotus["low"], lotus["low_words"], lotus["qty"], lotus["usual_words"], lotus["price"]) == (None, "", 0, "", None), "nothing listed, nothing kept"
    rune = next(g for g in d["groups"] if g["name"] == "Runes and drinks")["rows"][0]
    assert rune["id"] == DARK_RUNE and rune["uses_words"] == "", "bought ready-made: goes into nothing of its own"


def test_the_pane_is_empty_handed_while_prices_are_hidden(reg, clock):
    raid_mats.reset()
    assert raid_mats.view(reg) == {"ready": False, "groups": [], "none_words": raid_mats.NONE_WORDS}
    priced(reg, {DREAMFOIL: Price(low=2000, qty=3)}, at=NOW)
    d = raid_mats.view(reg)
    assert d["ready"] is True and raid_mats.view(reg) is d, "answered once per price table"
    assert raid_mats.view(SimpleNamespace(profile=TBC, key="tbc-none"))["groups"] == []


def test_raid_mats_route(w, market_on):
    raid_mats.reset()
    m = member(w)
    priced(w.reg, {DREAMFOIL: Price(low=2000, qty=3)}, at=now())
    r = w.c.get("/api/prices/raid-mats", headers=as_user(w, m.discord_id))
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["groups"][0]["rows"] if x["id"] == DREAMFOIL)
    assert (row["name"], row["low_words"], row["qty"]) == ("Dreamfoil", "20s", 3)


def test_raid_mats_on_tbc_is_404(tbc):
    m = member(tbc)
    assert tbc.c.get("/api/prices/raid-mats", headers=as_user(tbc, m.discord_id)).status_code == 404
