"""The Prices page's Crates pane (the owner, 2026-12-16): the version's crates.yaml and each Waylaid Crate priced from the
table — the crate, its cheapest fill with enough listed, the reward and what one Favor costs. Prices are invented."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from test_prices import NOW, TBC, clock, priced  # noqa: F401 — `clock` is the fixture
from test_prices_web import market_on, now, tbc  # noqa: F401 — fixtures
from test_people_web import as_user, member, w  # noqa: F401 — `w` is the fixture

from oibot_gm import crates, prices
from oibot_gm.auctions import Price
from oibot_gm.profiles import GameProfile

ROOT = Path(__file__).resolve().parents[1]
FOREVER = GameProfile.load(ROOT / "profiles" / "forever")
J_HERBS, J_PARTS, A_PARTS = 248686, 248707, 248713
BRUISEWEED, KINGSBLOOD, FRAMEWORK, GIZMO = 2453, 3356, 4382, 4375


def test_the_file_names_every_fill_as_the_recipe_list_does():
    named = {}
    for r in FOREVER.recipes.values():
        if r.makes:
            named[int(r.makes["id"])] = r.makes["name"]
        for x in r.reagents:
            named[int(x["id"])] = x["name"]
    cs = FOREVER.crates
    assert len(cs) == 30 and len({c.id for c in cs}) == 30
    assert all(named.get(f.id) == f.name for c in cs for f in c.fills), "ids and names as the recipe list gives them"
    assert all(c.tier in crates.CRATE_TIERS and c.fills for c in cs)
    assert [c.favor for c in cs if c.tier == "Artisan"] == [None] * 8, "no Artisan Favor on record"
    assert set(FOREVER.crates_source) == {"fills", "rewards"} and TBC.crates == ()


def test_a_crate_costs_its_price_and_its_cheapest_fill_with_enough_listed(reg, clock):
    crates.reset()
    clock.t = NOW
    priced(reg, {J_HERBS: Price(low=2500, qty=190), BRUISEWEED: Price(low=70, qty=5), KINGSBLOOD: Price(low=364, qty=3181),
                 J_PARTS: Price(low=4000, qty=311), FRAMEWORK: Price(low=899, qty=1371), GIZMO: Price(low=1254, qty=1185),
                 A_PARTS: Price(low=7, qty=1360)}, at=NOW)
    d = crates.view(reg)
    assert d["ready"] is True and d["source_words"].startswith("Unverified:") and d["tiers"] == list(crates.CRATE_TIERS)
    by = {r["id"]: r for r in d["rows"]}
    herbs = by[J_HERBS]
    assert herbs["fills"][0]["id"] == KINGSBLOOD and herbs["best_id"] == KINGSBLOOD, "5 Bruiseweed listed can't fill a crate of 10"
    bw = next(f for f in herbs["fills"] if f["id"] == BRUISEWEED)
    assert (bw["cost_words"], bw["short"], bw["listed"]) == ("7s", True, 5)
    assert (herbs["crate_words"], herbs["fill_words"], herbs["total_words"], herbs["reward_words"]) == ("25s", "36s 40c", "61s 40c", "10 Favor · 5s")
    assert herbs["per_favor"] == round((6140 - 500) / 10) and herbs["per_favor_words"] == "5s 64c"
    parts = by[J_PARTS]
    assert (parts["best_id"], parts["total"], parts["per_favor"]) == (FRAMEWORK, 4000 + 4 * 899, round((4000 + 3596 - 1000) / 20))
    assert [r["id"] for r in d["rows"][:2]] == [J_PARTS, J_HERBS], "the cheapest Favor first"
    assert by[A_PARTS]["per_favor"] is None and by[A_PARTS]["reward_words"] == "" and by[A_PARTS]["total"] is None
    assert (by[248690]["total"], by[248690]["reward_words"]) == (None, "15 Favor"), "nothing listed: no total; no silver on record"
    assert crates.view(reg) is d, "answered once per price table"


def test_reward_words():
    assert crates.reward_words(10, 500) == "10 Favor · 5s"
    assert crates.reward_words(15, None) == "15 Favor"
    assert crates.reward_words(None, None) == ""


def test_the_pane_is_empty_handed_while_prices_are_hidden(reg, clock):
    crates.reset()
    d = crates.view(reg)
    assert (d["ready"], d["rows"], d["none_words"]) == (False, [], crates.NONE_WORDS)
    assert crates.view(SimpleNamespace(profile=TBC, key="tbc-none"))["rows"] == []


def test_crates_route(w, market_on):
    crates.reset()
    m = member(w)
    priced(w.reg, {J_HERBS: Price(low=2500, qty=190), BRUISEWEED: Price(low=70, qty=1453)}, at=now())
    r = w.c.get("/api/prices/crates", headers=as_user(w, m.discord_id))
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["rows"] if x["id"] == J_HERBS)
    assert (row["name"], row["total_words"], row["per_favor_words"]) == ("Journeyman Herbs", "32s", "2s 70c")


def test_crates_on_tbc_is_404(tbc):
    m = member(tbc)
    assert tbc.c.get("/api/prices/crates", headers=as_user(tbc, m.discord_id)).status_code == 404
