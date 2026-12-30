"""The Prices page's one table (the owner, 2026-12-28): which items (the raid lists, item types, watch lists) against what
(their own usual price, the reference economy, a vendor, the weekly raid reset), the search and an opened row's facts.
Prices and names are invented or the game's own; a tmp history file, no network."""
from __future__ import annotations

from datetime import timedelta

import pytest
from test_people_web import TOKEN, as_user, member, w  # noqa: F401 — `w` is the fixture
from test_price_cycle import CUNNING, GRAVE_MOSS, LOTUS, OTHER, STOP, kept  # noqa: F401 — `kept` is the fixture
from test_prices import BAR, DREAMFOIL, EEL, GROMSBLOOD, NOW, PLAGUEBLOOM, TBC, VIAL, _reference, clock, keep, priced  # noqa: F401
from test_prices_web import market_on, now, tbc  # noqa: F401 — fixtures

from oibot_gm import price_history, price_table, prices
from oibot_gm.auctions import Price
from oibot_gm.registry import RegistryError

DAY = timedelta(days=1)
MCP = {"Authorization": f"Bearer {TOKEN}", "X-Requested-With": "oibot"}


def ids(d) -> list[int]:
    return [r["id"] for r in d["rows"]]


def week(reg, before: dict, today: dict):
    """Eight days at `before`, then `today`'s table for the last hour."""
    priced(reg, today, at=NOW)
    keep(reg, NOW - 8 * DAY, before)
    keep(reg, NOW - timedelta(hours=1), before)
    keep(reg, NOW, today)


def test_the_choices_come_from_the_version(reg, clock):
    sets = price_table.sets(reg)
    assert [s["id"] for s in sets][:3] == ["all", "raid-consumables", "raid-materials"] and price_table.first_set(reg) == "raid-consumables"
    assert {"raid-herbs", "leveling", "watching", "guild"} <= {s["id"] for s in sets} and len({s["id"] for s in sets}) == len(sets)
    assert [s["label"] for s in price_table.shows(reg)] == ["All", "Dropped", "Rising", "Cheap for Classic", "Below vendor", "Weekly flips"]


def test_a_version_without_the_data_has_no_such_choice(reg, clock, monkeypatch):
    monkeypatch.setattr(reg, "profile", TBC)
    assert price_table.first_set(reg) == "all" and [s["id"] for s in price_table.shows(reg)] == ["all", "dropped", "rising"]
    assert not {"raid-consumables", "leveling"} & {s["id"] for s in price_table.sets(reg)}


def test_dropped_and_rising_against_the_weeks_usual_price(reg, clock):
    before = {PLAGUEBLOOM: Price(1000, 40), DREAMFOIL: Price(1000, 40), GROMSBLOOD: Price(1000, 40), VIAL: Price(50, 90), EEL: Price(1000, 40)}
    week(reg, before, {PLAGUEBLOOM: Price(600, 40), DREAMFOIL: Price(1250, 40), GROMSBLOOD: Price(950, 40),
                       VIAL: Price(10, 90),       # under a silver: a few copper is noise
                       EEL: Price(300, 5)})       # one seller's listing
    d = price_table.view(reg, "all", "dropped")
    assert ids(d) == [PLAGUEBLOOM] and d["columns"]["change"] == "Against 7 day usual" and d["since_words"] == ""
    assert (d["rows"][0]["low_words"], d["rows"][0]["change_words"], d["rows"][0]["tone"]) == ("6s", "−40%", "cheap")
    d = price_table.view(reg, "all", "rising")
    assert ids(d) == [DREAMFOIL] and (d["rows"][0]["change_words"], d["rows"][0]["tone"]) == ("+25%", "dear")
    d = price_table.view(reg, "all")
    assert ids(d)[:3] == [PLAGUEBLOOM, GROMSBLOOD, DREAMFOIL], "the furthest under its usual first"
    assert set(ids(d)[3:]) == {VIAL, EEL}, "noise and thin listings after the rest"
    assert next(r for r in d["rows"] if r["id"] == GROMSBLOOD)["tone"] == "", "5% is no signal"
    d = price_table.view(reg, "raid-herbs", "rising", "720")
    assert d["columns"]["change"] == "Against 30 day usual" and d["since_words"].startswith("The bot has kept prices since ")


def test_sorting_and_showing_more(reg, clock):
    table = {PLAGUEBLOOM: Price(600, 40), DREAMFOIL: Price(1250, 10), GROMSBLOOD: Price(950, 90)}
    priced(reg, table)
    assert ids(price_table.view(reg, "all", sort="now", down=True)) == [DREAMFOIL, GROMSBLOOD, PLAGUEBLOOM]
    assert ids(price_table.view(reg, "all", sort="listed")) == [DREAMFOIL, PLAGUEBLOOM, GROMSBLOOD]
    d = price_table.view(reg, "all", sort="name", limit=2)
    assert ids(d) == [DREAMFOIL, GROMSBLOOD] and d["total"] == 3
    d = price_table.view(reg, "raid-herbs", sort="now", limit=500)
    assert ids(d)[0] == PLAGUEBLOOM and d["total"] > 3, "a raid list holds its unlisted items too, after the listed ones"
    assert d["rows"][-1]["low_words"] == "None listed" and d["rows"][-1]["listed_words"] == ""


def test_unknown_choices_are_refused_and_hidden_prices_show_no_rows(reg, clock):
    d = price_table.view(reg, "")
    assert d["ready"] is False and d["rows"] == [] and d["items"] == "raid-consumables"
    priced(reg, {PLAGUEBLOOM: Price(600, 40)})
    for kw, words in ((dict(which="nope"), price_table.NOT_A_SET), (dict(which="all", show="nope"), price_table.NOT_A_SHOW),
                      (dict(which="all", window="9"), price_table.NOT_A_WINDOW), (dict(which="all", sort="nope"), price_table.NOT_A_SORT)):
        with pytest.raises(RegistryError, match=words):
            price_table.view(reg, **kw)


def test_an_unlisted_item_names_its_last_price(reg, clock):
    week(reg, {PLAGUEBLOOM: Price(1751, 40)}, {VIAL: Price(100, 40)})
    [r] = price_table.rows(reg, [PLAGUEBLOOM])
    assert (r["low_words"], r["last_words"], r["change_words"]) == ("None listed", "Last 17s 51c, Fri 13 Nov", "")
    assert r["spark"]["points"][-1][1] is None


def test_cheap_for_classic_compares_with_what_most_materials_cost(reg, clock):
    mats = [940100 + i for i in range(24)]  # 24 materials at a tenth of their reference price: what most cost
    cheap, thin, rare, gear = 940201, 940202, 940203, 940204
    table = {i: Price(100, 50) for i in mats}
    table.update({cheap: Price(20, 300), thin: Price(20, 19), rare: Price(20, 300), gear: Price(20, 300), PLAGUEBLOOM: Price(40, 80)})
    priced(reg, table)
    prices.remember(reg, {**{i: f"Ore {i}" for i in mats}, cheap: "Deep Eel", thin: "Thin Reed", rare: "Rare Moss", gear: "Old Helm"}, set(),
                    {**{i: "Trade Goods" for i in mats}, cheap: "Trade Goods", thin: "Trade Goods", rare: "Trade Goods", gear: "Armor"})
    assert price_table.view(reg, "all", "classic")["none_words"] == "The bot hasn't read Classic prices yet. It reads them once a day."
    _reference(reg, [*[(i, 1000, 5.0) for i in mats], (cheap, 1000, 22.0), (thin, 1000, 5.0), (rare, 1000, 0.4), (gear, 1000, 5.0),
                     (PLAGUEBLOOM, 1000, 3.0)], at=NOW - timedelta(hours=2))
    d = price_table.view(reg, "all", "classic")
    assert [(r["id"], r["figure_words"]) for r in d["rows"]] == [(cheap, "5.0× cheaper than most"), (PLAGUEBLOOM, "2.5× cheaper than most")]
    assert d["columns"]["figure"] == "Against Classic"
    d = price_table.view(reg, "raid-consumables", "classic")
    assert d["none_words"] == "No raid consumable is far cheaper here than its Classic price suggests." and d["elsewhere"] == 2
    assert [price_table.gap_words(g) for g in (17.4, 1.0, 0.5)] == ["17× cheaper than most", "Like most", "2.0× dearer than most"]
    clock.t = NOW + 8 * DAY
    priced(reg, table, at=clock.t)
    assert "too old to compare" in price_table.view(reg, "all", "classic")["none_words"]


def test_below_vendor_puts_the_biggest_gain_first(reg, clock):
    odd = 970001
    priced(reg, {PLAGUEBLOOM: Price(200, 50), odd: Price(40, 5), EEL: Price(199, 600)})
    prices.remember(reg, {odd: "Odd Bauble"}, set(), {odd: "Miscellaneous"}, {odd: (12, 0, 100)})
    d = price_table.view(reg, "all", "vendor")
    assert [(r["id"], r["figure_words"], r["second_words"]) for r in d["rows"]] == [(odd, "+60c", "1s"), (PLAGUEBLOOM, "+50c", "2s 50c")]
    assert (d["columns"]["figure"], d["columns"]["second"]) == ("Gain on each", "A vendor pays")


def test_leveling_materials_reach_a_high_level_consumable(reg, clock):
    found = price_table.leveling(reg)
    assert EEL in found, "level 45, into flasks through its oil"
    assert not {VIAL, GROMSBLOOD, BAR} & found, "a vendor sells it, or it is no leveling-zone material"
    priced(reg, {EEL: Price(199, 600), GROMSBLOOD: Price(900, 300)})
    assert ids(price_table.view(reg, "leveling")) == [EEL]


def test_search_puts_the_exact_name_then_the_names_that_start_with_it_first(reg, clock):
    priced(reg, {LOTUS: Price(130000, 40), 970002: Price(5, 900), 970003: Price(5, 900)})
    prices.remember(reg, {970002: "Dried Black Lotus", 970003: "Black Lotus Seed"}, set())
    d = price_table.search(reg, "  black lotus ")
    assert ids(d)[:3] == [LOTUS, 970003, 970002] and d["none_words"] == ""
    d = price_table.search(reg, "lotsu")
    assert d["rows"] == [] and d["none_words"] == "No item the bot has seen has “lotsu” in its name."
    d = price_table.search(reg, "a")
    assert len(d["rows"]) == price_table.FIND and d["more"].startswith("And ")


def test_an_opened_row_names_each_comparison_and_leaves_out_what_it_lacks(reg, clock):
    week(reg, {PLAGUEBLOOM: Price(1000, 40)}, {PLAGUEBLOOM: Price(600, 40)})
    f = price_table.facts(reg, PLAGUEBLOOM)
    by = {a["label"]: (a["words"], a["change_words"], a["tone"]) for a in f["against"]}
    assert by == {"Yesterday": ("10s", "−40%", "cheap"), "Usual over 7 days": ("10s", "−40%", "cheap"), "Usual over 30 days": ("10s", "−40%", "cheap"),
                  "A vendor pays": ("2s 50c", "", ""), "Usually listed": ("40", "", "")}
    assert f["uses_words"] and f["flip"] is None
    priced(reg, {}, at=NOW - 3 * DAY)
    assert price_table.facts(reg, PLAGUEBLOOM) == {"against": [], "uses_words": "", "flip": None}, "prices hidden"


def test_the_usual_prices_are_read_once_per_price_table(reg, clock, monkeypatch):
    week(reg, {PLAGUEBLOOM: Price(1000, 40)}, {PLAGUEBLOOM: Price(600, 40)})
    asked, real = [], price_history.usuals
    monkeypatch.setattr(price_history, "usuals", lambda key, items, *a: asked.append(list(items)) or real(key, items, *a))
    price_table.view(reg, "all")
    price_table.view(reg, "all", "dropped", "24")
    price_table.rows(reg, [PLAGUEBLOOM])
    assert asked == [[PLAGUEBLOOM]]


def test_a_broken_history_file_still_lists_the_prices(reg, clock):
    from oibot_gm import discord_auctions

    priced(reg, {PLAGUEBLOOM: Price(600, 40)})
    p = price_history.path(discord_auctions.history_key(reg))
    p.parent.mkdir(parents=True)
    p.write_bytes(b"this is not a database at all, not even close" * 40)
    [r] = price_table.view(reg, "all")["rows"]
    assert r["low_words"] == "6s" and r["change_words"] == "" and r["spark"] is None


def test_weekly_flips_and_the_weekday_bars(kept):  # noqa: F811
    prices.remember(kept, {OTHER: "Odd Bauble"}, set())
    d = price_table.view(kept, "all", "flips")
    assert set(ids(d)) == {CUNNING, GRAVE_MOSS, OTHER}, "every item is judged; the flat one makes nothing"
    assert set(ids(price_table.view(kept, "raid-consumables", "flips"))) == {CUNNING}
    assert d["columns"]["figure"] == "Buy Sun–Mon, sell Tue–Thu" and d["columns"]["second"] == "Weeks it paid"
    assert all(r["figure_words"].startswith("+") and r["second_words"] == "4 of 4 weeks" for r in d["rows"])
    f = price_table.facts(kept, CUNNING)["flip"]
    assert f["label"] == "Weekly flip, buy Sun–Mon and sell Tue–Thu" and f["words"].startswith("Paid 4 of 4 weeks, usually +")
    assert price_table.facts(kept, OTHER)["flip"]["words"].startswith("Paid 4 of 4 weeks, usually +")
    bars = price_table.weekdays(kept, "raid-consumables")
    assert bars["name"] == "Raid consumables" and [x["label"] for x in bars["days"]] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert {x["mark"] for x in bars["days"]} == {"", "cheapest", "dearest"} and [x["label"] for x in bars["days"] if x["today"]] == ["Wed"]
    assert next(x["label"] for x in bars["days"] if x["mark"] == "dearest") in ("Wed", "Thu")
    assert next(x["label"] for x in bars["days"] if x["mark"] == "cheapest") in ("Sun", "Mon")
    assert price_table.weekdays(kept, "all")["days"] == []


def test_the_routes(w, market_on):  # noqa: F811
    a, b = member(w, 0), member(w, 1)
    ha = as_user(w, a.discord_id)
    assert w.c.get("/api/prices/table", headers=ha).json()["ready"] is False
    priced(w.reg, {PLAGUEBLOOM: Price(1500, 40), BAR: Price(489998, 30)}, at=now())
    assert w.c.get("/api/prices/table?items=watching", headers=ha).json()["none_words"] == price_table.NO_WATCHED
    assert w.c.get("/api/prices/table?items=guild", headers=ha).json()["none_words"] == prices.GUILD_WATCH_EMPTY
    assert w.c.post("/api/prices/watch", json={"id": PLAGUEBLOOM, "on": True}, headers=ha).status_code == 200
    assert ids(w.c.get("/api/prices/table?items=watching", headers=ha).json()) == [PLAGUEBLOOM]
    hb = as_user(w, b.discord_id)
    assert ids(w.c.get("/api/prices/table?items=watching", headers=hb).json()) == [], "another member's list never shows"
    g = w.c.get("/api/prices/table?items=guild", headers=hb)
    assert ids(g.json()) == [PLAGUEBLOOM] and g.json()["rows"][0]["watchers_words"] == "1 member watching"
    assert str(a.discord_id) not in g.text and a.main.label not in g.text, "how many, never who"
    r = w.c.get("/api/prices/table?items=all&sort=now&down=true&limit=1", headers=hb).json()
    assert ids(r) == [BAR] and r["total"] == 2
    assert w.c.get("/api/prices/table?window=9", headers=hb).status_code == 400
    assert ids(w.c.get("/api/prices/search?q=plaguebloom", headers=hb).json())[0] == PLAGUEBLOOM
    assert w.c.get("/api/prices/weekdays?items=raid-consumables", headers=hb).json()["days"] == []
    d = w.c.get(f"/api/prices/history?id={PLAGUEBLOOM}&span=30", headers=hb).json()
    assert {"against", "uses_words", "flip", "note_words"} <= set(d)
    for which in ("watching", "guild"):
        assert w.c.get(f"/api/prices/table?items={which}", headers=MCP).status_code == 403


def test_the_routes_are_absent_without_auction_houses(tbc):  # noqa: F811
    h = as_user(tbc, member(tbc).discord_id)
    for path in ("table", "search?q=a", "weekdays?items=all"):
        assert tbc.c.get(f"/api/prices/{path}", headers=h).status_code == 404, path
