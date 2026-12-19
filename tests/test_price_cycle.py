"""The Prices page's Weekly cycle tab (the owner, 2026-12-17): price_cycle.view over a kept history of invented prices that
follow the Tuesday 7 AM reset, and its route. The analysis itself is pinned by tests/test_weekly_cycle.py."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from test_prices import TBC, clock, priced  # noqa: F401 — `clock` is the fixture
from test_prices_web import market_on, now, tbc  # noqa: F401 — fixtures
from test_people_web import as_user, member, w  # noqa: F401 — `w` is the fixture

from oibot_gm import discord_auctions, price_cycle, price_history
from oibot_gm.auctions import Price

LA = ZoneInfo("America/Los_Angeles")
CUNNING, GRAVE_MOSS, LOTUS, OTHER = 250328, 3369, 13468, 999_001  # two that follow the reset, a flat one, a non-raid one
START = datetime(2026, 11, 1, 8, tzinfo=UTC)
STOP = datetime(2026, 12, 17, 2, tzinfo=UTC)  # Wed 16 Dec 6 PM in Los Angeles
RESET0 = datetime(2026, 11, 3, 15, tzinfo=UTC)  # Tue 3 Nov 7 AM PST


def raid_week(t: datetime) -> float:  # dear from Tuesday evening to Thursday night, cheapest the two days before the reset
    h = ((t - RESET0).total_seconds() / 3600) % 168
    return 1.25 if 10 <= h < 65 else (0.85 if h >= 120 else 1.0)


def table_at(t: datetime) -> dict[int, Price]:
    return {CUNNING: Price(low=round(20000 * raid_week(t)), qty=150), GRAVE_MOSS: Price(low=round(1200 * raid_week(t)), qty=1900),
            LOTUS: Price(low=130000, qty=400), OTHER: Price(low=round(900 * raid_week(t)), qty=300)}


@pytest.fixture
def kept(reg, clock):
    price_cycle.reset()
    clock.t = STOP
    priced(reg, table_at(STOP), at=STOP)
    key = discord_auctions.history_key(reg)
    t = START
    while t <= STOP:
        price_history.record(key, t, table_at(t))
        t += timedelta(hours=2)
    yield reg
    price_cycle.reset()


def test_the_tab_reads_four_resets_and_lists_what_paid_every_week(kept):
    d = price_cycle.view(kept)
    assert d["ready"] is True and d["none_words"] == ""
    assert [c["label"] for c in d["columns"]] == ["Tue 24 Nov", "Tue 1 Dec", "Tue 8 Dec", "Tue 15 Dec"]
    assert [c["so_far"] for c in d["columns"]] == [False, False, False, True], "the newest sell window runs to Thursday night"
    assert [r["id"] for r in d["every"]] == [GRAVE_MOSS, CUNNING] or [r["id"] for r in d["every"]] == [CUNNING, GRAVE_MOSS]
    assert d["some"] == [] and OTHER not in {r["id"] for r in d["every"]}, "only raid consumables and their materials are listed"
    c = next(r for r in d["every"] if r["id"] == CUNNING)
    assert (c["name"], c["kind"], c["low_words"], c["qty"]) == ("Elixir of Cunning", "consumable", "2g 50s", 150)
    assert all(m is not None and m["up"] is True for m in c["made"]) and len(c["made"]) == 4
    assert c["made"][0]["change_words"] == "+40%", "bought at 1g 70s, sold at 2g 50s, less the 5% cut"
    assert (c["trades"][0]["bought_words"], c["trades"][0]["sold_words"]) == ("1g 70s", "2g 50s")
    assert len(c["week"]) == price_cycle.BINS and c["cheapest_words"].split()[0] in ("Sun", "Mon", "Tue")
    assert next(r for r in d["every"] if r["id"] == GRAVE_MOSS)["kind"] == "material"


def test_the_week_names_the_cheapest_and_dearest_times_ahead_and_now(kept):
    w = price_cycle.view(kept)["week"]
    assert [s["key"] for s in w["series"]] == ["consumables", "materials", "everything"]
    assert all(len(s["values"]) == price_cycle.BINS for s in w["series"])
    assert w["from"] == int(datetime(2026, 12, 15, 15, tzinfo=UTC).timestamp()) and w["now_hours"] == 35.0
    assert 120 <= w["buy"]["from_hours"] and w["buy"]["to_hours"] <= 168, "the cheap stretch: the two days before the reset"
    assert 6 <= w["sell"]["from_hours"] and w["sell"]["to_hours"] <= 72
    assert w["cheapest"]["when_words"].startswith(("Sun 20 Dec", "Mon 21 Dec", "Tue 22 Dec")) and w["cheapest"]["up"] is False
    assert w["dearest"]["up"] is True and w["dearest"]["when_words"].startswith(("Wed 16 Dec", "Thu 17 Dec", "Tue 22 Dec")), "the next one ahead of now"
    assert w["now"]["when_words"] == "Wed 16 Dec 6:00 PM" and w["now"]["up"] is True
    assert [x["label"] for x in w["days"]] == ["Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Mon", "Tue"]
    assert w["days"][0] == {"from_hours": 0.0, "to_hours": 17.0, "label": "Tue"} and w["days"][-1]["to_hours"] == 168


def test_once_per_price_table_and_a_young_history_says_what_it_needs(kept, clock):
    d = price_cycle.view(kept)
    assert price_cycle.view(kept) is d, "answered once per price table"
    price_cycle.reset()
    key = discord_auctions.history_key(kept)
    price_history.path(key).unlink()
    t = STOP - timedelta(days=9)
    while t <= STOP:
        price_history.record(key, t, table_at(t))
        t += timedelta(hours=2)
    d = price_cycle.view(kept)
    assert (d["ready"], d["none_words"], d["every"], d["week"]) == (True, price_cycle.NEED_WORDS, [], None)


def test_nothing_while_prices_are_hidden(reg, clock):
    price_cycle.reset()
    assert price_cycle.view(reg)["ready"] is False


def test_weekly_route(w, market_on):
    price_cycle.reset()
    m = member(w)
    priced(w.reg, {CUNNING: Price(low=2000, qty=3)}, at=now())
    r = w.c.get("/api/prices/weekly", headers=as_user(w, m.discord_id))
    assert r.status_code == 200, r.text
    assert r.json()["ready"] is True and r.json()["none_words"] == price_cycle.NEED_WORDS, "no history kept yet"


def test_weekly_on_tbc_is_404(tbc):
    m = member(tbc)
    assert tbc.c.get("/api/prices/weekly", headers=as_user(tbc, m.discord_id)).status_code == 404
    assert price_cycle.reset_rule(type("R", (), {"profile": TBC})()) is None


def test_first_reads_at_once_work_it_out_once(kept, monkeypatch):
    import threading

    runs = []
    real = price_cycle._compute
    monkeypatch.setattr(price_cycle, "_compute", lambda *a: runs.append(1) or real(*a))
    out = []
    ts = [threading.Thread(target=lambda: out.append(price_cycle.view(kept))) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(runs) == 1 and all(o is out[0] for o in out), "one run, every reader the same answer"


def test_warm_works_it_out_before_anyone_reads(kept, monkeypatch):
    """The blank tab (the owner, 2026-12-18): the first read after a restart took ~10 s with nothing on screen. The
    scheduler's warm works it out in the background; a read that comes while it runs waits for it, it never runs twice."""
    import threading

    runs, gate = [], threading.Event()
    real = price_cycle._compute

    def slow(*a):
        runs.append(1)
        gate.wait(5)
        return real(*a)

    monkeypatch.setattr(price_cycle, "_compute", slow)
    price_cycle.warm(kept)
    out = []
    reader = threading.Thread(target=lambda: out.append(price_cycle.view(kept)))
    reader.start()
    gate.set()
    reader.join(10)
    assert out and out[0]["ready"] is True and len(runs) == 1, "the read waited for the warm's answer"
    assert price_cycle.view(kept) is out[0]


def test_one_soft_reset_in_four_still_counts():
    """The owner, 2026-12-18: four resets judged, one may swing under MIN_SWING; it lists as made money only if it paid."""
    T = price_cycle.Trade
    at = datetime(2026, 12, 1, tzinfo=UTC)

    def tr(swing, buy=100.0, sell=130.0):
        t = T(at, buy=buy, sell=sell)
        t.swing = swing
        return t

    flat = {0: 0.3, -1: 0.1}
    strong = [tr(0.4), tr(0.3), tr(0.5)]
    assert price_cycle.judge([*strong, tr(0.04)], flat) == (True, True), "one soft reset that still paid"
    assert price_cycle.judge([*strong, tr(0.04, sell=101.0)], flat) == (True, False), "soft and lost: Lost money some weeks"
    assert price_cycle.judge([*strong[:2], tr(0.04), tr(0.02)], flat) == (False, False), "two soft in four"
    assert price_cycle.judge([strong[0], tr(0.04)], flat) == (False, False), "two resets allow none"
    assert price_cycle.judge([*strong, tr(0.4)], {0: 0.1, -1: 0.3}) == (False, False), "another weekday did better"


def test_reading_the_history_never_holds_the_lock_a_writer_needs(kept, monkeypatch):
    """The startup fold (2026-12-19): the tab worked out for seconds over an open read, the fold's COMMIT waited 5 s and
    failed with "database is locked". Now each chunk is read whole first, so a writer gets in between two items."""
    import sqlite3

    key = discord_auctions.history_key(kept)
    db = price_history.path(key)
    whole = list(price_cycle.read(db, START, STOP))
    monkeypatch.setattr(price_cycle, "READ_CHUNK", 7)  # chunks that end inside an item
    rows = price_cycle.read(db, START, STOP)
    first = next(rows)
    con = sqlite3.connect(db, timeout=0.05, isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE meta SET last_at = last_at")
        con.execute("COMMIT")  # "database is locked" while the read held its share lock
    finally:
        con.close()
    assert [first, *rows] == whole
