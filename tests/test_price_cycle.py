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
    assert (d["ready"], d["none_words"], d["flips"], d["week"]) == (True, price_cycle.NEED_WORDS, {}, None)


def test_nothing_while_prices_are_hidden(reg, clock):
    price_cycle.reset()
    assert price_cycle.view(reg)["ready"] is False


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


def test_an_item_off_the_raid_lists_needs_a_dependable_price():
    """The owner, 2026-12-30: every item is judged, but a Craftsman's Writ at 14 silver one week and 29 copper the next is no flip."""
    def result(price, *buys):
        at = datetime(2026, 12, 1, tzinfo=UTC)
        return price_cycle.Result(OTHER, price, 100, [price_cycle.Trade(at, buy=b, sell=b * 2, swing=0.4) for b in buys], {}, [], None)

    assert price_cycle.dependable(result(26900, 24450, 26900, 15020, 25011)), "Frostmaul E'ko's four weeks"
    assert not price_cycle.dependable(result(1399, 8899, 7130, 130, 147)), "a writ whose price fell apart"
    assert not price_cycle.dependable(result(200, 199, 296, 198, 94)), "worth a few copper"
    assert not price_cycle.dependable(result(900)), "no reset it could be bought before"


def test_only_a_raid_item_may_be_cheap(reg, clock):
    price_cycle.reset()
    clock.t = STOP
    penny = lambda t: {GRAVE_MOSS: Price(low=round(300 * raid_week(t)), qty=300), OTHER: Price(low=round(300 * raid_week(t)), qty=300)}  # noqa: E731
    priced(reg, penny(STOP), at=STOP)
    t = START
    while t <= STOP:
        price_history.record(discord_auctions.history_key(reg), t, penny(t))
        t += timedelta(hours=2)
    assert set(price_cycle.view(reg)["flips"]) == {GRAVE_MOSS}
    price_cycle.reset()
