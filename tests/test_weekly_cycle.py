"""scripts/weekly_cycle.py: the weekly-reset price pattern finder (exploration, the owner 2026-12-16)."""
import importlib.util
import math
import random
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_spec = importlib.util.spec_from_file_location("weekly_cycle", Path(__file__).parents[1] / "scripts" / "weekly_cycle.py")
wc = importlib.util.module_from_spec(_spec)
sys.modules["weekly_cycle"] = wc  # dataclasses look the module up by name
_spec.loader.exec_module(wc)

TZ = ZoneInfo("America/Los_Angeles")
START = datetime(2026, 11, 20, 8, tzinfo=UTC)
STOP = datetime(2026, 12, 17, 2, tzinfo=UTC)  # Wed 16 Dec 6 PM in Los Angeles
FROM = datetime(2026, 12, 2, 8, tzinfo=UTC)
RESETS = wc.resets_between(START, STOP, 1, 7, TZ)


def phase(t: datetime) -> float:
    """Hours since the Tuesday 7 AM reset."""
    return ((t - RESETS[0]).total_seconds() / 3600) % 168


def raid_week(t):  # dear from Tuesday evening to Thursday night, cheapest the two days before the reset
    h = phase(t)
    return 1.25 if 10 <= h < 65 else (0.85 if h >= 120 else 1.0)


def saturday_week(t):  # the same shape four days later: a weekend pattern, not the reset's
    return raid_week(t - timedelta(days=4))


SHAPES = {
    1: lambda t: 1000 * raid_week(t),
    2: lambda t: 1000 * math.exp(-0.03 * (t - START).total_seconds() / 86400),  # only falling, 3 % a day
    3: lambda t: 1000.0,
    4: lambda t: 1000 * saturday_week(t),
    5: lambda t: 1000 * raid_week(t) * math.exp(0.02 * (t - START).total_seconds() / 86400),  # the week on a rise
    6: lambda t: 1000 * (1.04 if 10 <= phase(t) < 65 else 1.0),  # a week too small to pay the cut
}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    p = tmp_path_factory.mktemp("wc") / "h.db"
    con = sqlite3.connect(p)
    con.executescript("""CREATE TABLE meta (one INTEGER PRIMARY KEY, first_at INTEGER, last_at INTEGER);
        CREATE TABLE changes (item INTEGER, at INTEGER, low INTEGER, high INTEGER, qty INTEGER, PRIMARY KEY (item, at));
        CREATE TABLE unread (start INTEGER PRIMARY KEY, stop INTEGER);""")
    rng = random.Random(7)
    t = START - timedelta(hours=1)
    while t < STOP:
        for item, shape in SHAPES.items():
            low = int(shape(t) * rng.uniform(0.97, 1.03))
            if rng.random() < 0.02:
                low //= 3  # somebody undercuts hard for one read
            con.execute("INSERT INTO changes VALUES (?,?,?,?,?)", (item, int(t.timestamp()), low, low, 500))
        t += timedelta(minutes=20)
    con.execute("INSERT INTO changes VALUES (7,?,1000,1000,3)", (int(START.timestamp()) - 60,))  # three listed: too thin
    con.execute("INSERT INTO meta VALUES (1,?,?)", (int(START.timestamp()), int(STOP.timestamp())))
    con.commit()
    con.close()
    return p


@pytest.fixture(scope="module")
def judged(db):
    out = {}
    for item, prices, qtys in wc.read(db, START, STOP):
        out[item] = wc.score(item, prices, qtys, START, RESETS, FROM)
    return out


def test_the_reset_week_is_found_and_pays(judged):
    r = judged[1]
    assert r.weekly and r.flip
    assert [t.reset.astimezone(TZ).strftime("%a %d %b") for t in r.scored] == ["Tue 08 Dec", "Tue 15 Dec"]
    for t in r.scored:
        assert 0.35 < t.swing < 0.6  # 1.25 / 0.85
        assert 0.3 < t.net < 0.5  # less the 5 % cut
    assert r.scored[-1].partial  # Wednesday evening: the sell window isn't over
    assert max(r.shift, key=r.shift.get) == 0
    assert r.repeat > 0.8


def test_a_falling_price_is_not_a_week(judged):
    r = judged[2]
    assert not r.weekly and not r.flip
    assert all(abs(t.swing) < 0.04 for t in r.scored)  # the trend is taken out
    assert all(t.net < 0 for t in r.scored)  # and the raw trade lost


def test_a_flat_price_is_not_a_week(judged):
    assert not judged[3].weekly


def test_a_weekend_pattern_is_not_the_resets(judged):
    r = judged[4]
    assert not r.weekly
    assert max(r.shift, key=r.shift.get) != 0


def test_the_week_shows_through_a_rise(judged):
    r = judged[5]
    assert r.weekly and r.flip
    assert all(0.3 < t.swing < 0.65 for t in r.scored)


def test_a_small_week_is_not_weekly(judged):
    r = judged[6]
    assert not r.weekly and not r.flip
    assert all(t.net < 0 for t in r.scored)


def test_thin_items_are_not_judged(judged):
    assert judged[7] is None


def test_one_read_undercut_does_not_move_a_bucket():
    s = 0
    rows = [(600, 300, 500), (1200, 1000, 500)]  # ten minutes at a third of the price
    prices, qtys = wc.bucketed(rows, (1000, 500), s, 7200)
    assert prices == [1000] and qtys == [500]


def test_unlisted_and_unread_buckets_hold_nothing():
    rows = [(0, 1000, 10), (7200, None, 0), (14400, 900, 5)]
    prices, _ = wc.bucketed(rows, None, 0, 28800, unread=[(21600, 28800)])
    assert prices == [1000, None, 900, None]


def test_resets_are_tuesdays_at_seven_local():
    assert [r.astimezone(TZ).strftime("%a %d %b %H") for r in RESETS] == [
        "Tue 24 Nov 07", "Tue 01 Dec 07", "Tue 08 Dec 07", "Tue 15 Dec 07"]


def test_seed_reads_the_raid_mats_file():
    tags, names = wc.seed(Path(__file__).parents[1] / "profiles" / "forever" / "raid_mats.yaml")
    assert tags[13452] == "consumable" and names[13452] == "Elixir of the Mongoose"
    assert tags[13468] == "mat" and names[8836] == "Arthas' Tears"
