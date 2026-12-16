"""The Prices page's Crates pane (the owner, 2026-12-16): the version's crates.yaml and the pane's figures. Prices are invented."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from test_prices import NOW, TBC, clock, priced  # noqa: F401 — `clock` is the fixture
from test_prices_web import market_on, now, tbc  # noqa: F401 — fixtures
from test_people_web import as_user, member, w  # noqa: F401 — `w` is the fixture

import yaml

from oibot_gm import crates
from oibot_gm.auctions import Price
from oibot_gm.profiles import GameProfile

ROOT = Path(__file__).resolve().parents[1]
FOREVER = GameProfile.load(ROOT / "profiles" / "forever")
JM_HERBS, JM_PARTS, ART_PARTS = 248686, 248707, 248713
BRUISEWEED, KINGSBLOOD, FRAMEWORK = 2453, 3356, 4382


def test_the_file_names_its_fills_as_the_game_data_does():
    cs = FOREVER.crates
    assert len(cs) == 30 and len({c.id for c in cs}) == 30
    assert FOREVER.crate_tiers == ("Apprentice", "Journeyman", "Expert", "Artisan")
    known = {int(x["id"]): x["name"] for r in FOREVER.recipes.values() for x in r.reagents}
    known.update({int(r.makes["id"]): r.makes["name"] for r in FOREVER.recipes.values() if r.makes})
    facts = yaml.safe_load((ROOT / "profiles" / "forever" / "item_facts.yaml").read_text()).get("items") or []
    for x in facts:
        known.setdefault(int(x["id"]), x["name"])
    assert all(known.get(f.id) == f.name for c in cs for f in c.fills), "every fill by the id the game data gives that name"
    jm = {c.id: c for c in cs}
    assert (jm[JM_HERBS].favor, jm[JM_HERBS].pays) == (10, 500) and (jm[JM_PARTS].favor, jm[JM_PARTS].pays) == (20, 1000)
    assert (jm[ART_PARTS].favor, jm[ART_PARTS].pays) == (None, None), "Artisan pay is not on record"
    assert FOREVER.crates_source["read"] and TBC.crates == ()


def test_a_row_prices_the_crate_its_cheapest_fill_and_the_cost_per_favor(reg, clock):
    crates.reset()
    priced(reg, {JM_HERBS: Price(low=2500, qty=190), BRUISEWEED: Price(low=70, qty=1453), KINGSBLOOD: Price(low=364, qty=3000),
                 JM_PARTS: Price(low=4000, qty=311), FRAMEWORK: Price(low=899, qty=1371), ART_PARTS: Price(low=7, qty=9)}, at=NOW)
    d = crates.view(reg)
    assert d["ready"] is True and d["source_words"].startswith("Unverified: copied by hand from the ")
    rows = {r["id"]: r for r in d["rows"]}
    h = rows[JM_HERBS]
    assert (h["name"], h["tier"], h["favor"], h["crate_words"], h["crate_qty"]) == ("Journeyman Herbs", "Journeyman", 10, "25s", 190)
    assert (h["fill"]["name"], h["fill"]["qty"], h["fill"]["cost_words"]) == ("Bruiseweed", 10, "7s")
    assert [f["name"] for f in h["fills"]][:2] == ["Bruiseweed", "Kingsblood"] and h["fills"][-1]["cost"] is None, "cheapest first, unlisted last"
    assert (h["pays_words"], h["net"], h["net_words"], h["per_favor_words"], h["gain"]) == ("5s", 2700, "27s", "2s 70c", False)
    p = rows[JM_PARTS]
    assert (p["fill"]["name"], p["net"], p["per_favor"]) == ("Bronze Framework", 4000 + 4 * 899 - 1000, round((4000 + 4 * 899 - 1000) / 20))
    a = rows[ART_PARTS]
    assert (a["favor"], a["pays_words"], a["net"], a["per_favor"]) == (None, "", None, None), "no fill listed, no pay on record"
    assert [r["id"] for r in d["rows"]][:2] == [JM_HERBS, JM_PARTS] and d["rows"][-1]["per_favor"] is None
    assert crates.view(reg) is d, "answered once per price table"


def test_a_crate_that_pays_more_than_it_costs_reads_as_a_gain(reg, clock):
    crates.reset()
    priced(reg, {JM_HERBS: Price(low=1, qty=5), BRUISEWEED: Price(low=10, qty=100)}, at=NOW)
    h = next(r for r in crates.view(reg)["rows"] if r["id"] == JM_HERBS)
    assert (h["net"], h["net_words"], h["gain"], h["per_favor_words"]) == (1 + 100 - 500, "\u22123s 99c", True, "\u221240c")


def test_the_pane_is_empty_handed_while_prices_are_hidden(reg, clock):
    crates.reset()
    d = crates.view(reg)
    assert (d["ready"], d["rows"], d["none_words"]) == (False, [], crates.NONE_WORDS)
    assert crates.view(SimpleNamespace(profile=TBC, key="tbc-none"))["rows"] == []


def test_crates_route(w, market_on):
    crates.reset()
    m = member(w)
    priced(w.reg, {JM_HERBS: Price(low=2500, qty=3), BRUISEWEED: Price(low=70, qty=40)}, at=now())
    r = w.c.get("/api/prices/crates", headers=as_user(w, m.discord_id))
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["rows"] if x["id"] == JM_HERBS)
    assert (row["name"], row["crate_words"], row["per_favor_words"]) == ("Journeyman Herbs", "25s", "2s 70c")


def test_crates_on_tbc_is_404(tbc):
    m = member(tbc)
    assert tbc.c.get("/api/prices/crates", headers=as_user(tbc, m.discord_id)).status_code == 404


def test_the_crates_and_writs_pages_carry_the_prices_status_line(w, market_on):
    """Writs and Crates are pages of their own (2026-12-16): each answer carries the Prices page's status line, so the
    page says how recent its prices are, and a page with no table says why."""
    from oibot_gm import prices

    crates.reset()
    m = member(w)
    priced(w.reg, {JM_HERBS: Price(low=2500, qty=3)}, at=now())
    for route in ("/api/prices/crates", "/api/prices/writs"):
        d = w.c.get(route, headers=as_user(w, m.discord_id)).json()
        assert d["ready"] and d["words"].startswith("Prices as of "), (route, d["words"])
    assert prices.page_status(w.reg, False) == d["words"]


def test_a_member_reads_why_while_prices_are_off(w, market_on):
    from oibot_gm import discord_auctions, prices

    crates.reset()
    m = member(w)
    assert discord_auctions.state(w.reg) == "off"
    assert prices.status_sentence(w.reg, False) == "", "the Prices page's own line says nothing to a member"
    for route in ("/api/prices/crates", "/api/prices/writs"):
        r = w.c.get(route, headers=as_user(w, m.discord_id))
        assert r.status_code == 200, r.text
        assert (r.json()["ready"], r.json()["words"]) == (False, discord_auctions.OFF_WORDS), route
