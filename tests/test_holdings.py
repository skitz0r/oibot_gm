"""A member's holdings (spec 2026-12-05-holdings-design.md): the strict body, what they paid, the rows and totals.
A hand-built price table stands in for the auction house; every count, price and time is invented."""
from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_prices import BAR, DREAMFOIL, NOW, clock, priced  # noqa: F401 — clock: the fixture (a fake clock, auction out/ in tmp)

from oibot_gm import discord_auctions, holdings, prices
from oibot_gm.auctions import Price
from oibot_gm.holdings import Buy
from oibot_gm.registry import RegistryError


def body(**over):
    d = {"v": 1, "gold": 1129755, "characters": 2,
         "items": [{"id": DREAMFOIL, "bags": 30, "bank": 10, "mail": 0, "auctions": 0}],
         "buys": [{"id": DREAMFOIL, "qty": 10, "price": 400, "at": 200}, {"id": DREAMFOIL, "qty": 50, "price": 100, "at": 100}]}
    d.update(over)
    return d


def item(i, bags=1, bank=0, mail=0, auctions=0):
    return {"id": i, "bags": bags, "bank": bank, "mail": mail, "auctions": auctions}


# ------------------------------------------------------------------ the body


def test_parse_round_trips():
    h = holdings.parse(body(), read_at=5.0)
    assert h.items[0].qty == 40 and len(h.buys) == 2
    assert (h.gold, h.characters, h.read_at) == (1129755, 2, 5.0)
    stored = holdings.as_json(h)
    assert stored["read_at"] == 5.0
    assert holdings.parse(stored["body"], read_at=stored["read_at"]) == h


@pytest.mark.parametrize("bad", [
    {"extra": 1}, {"v": 2}, {"gold": -1}, {"gold": 1.5}, {"gold": True}, {"characters": 201},
    {"gold": holdings.MAX_COPPER + 1}, {"gold": "5"},
    {"items": [item(DREAMFOIL)] * 2},
    {"items": [{**item(DREAMFOIL), "name": "x"}]},
    {"items": [{"id": DREAMFOIL, "bags": 1, "bank": 0, "mail": 0}]},
    {"items": [item(0)]}, {"items": [item(holdings.MAX_ID + 1)]},
    {"items": [item(DREAMFOIL, bags=0)]}, {"items": [item(DREAMFOIL, bank=holdings.MAX_QTY + 1)]},
    {"items": [item(DREAMFOIL, mail=False)]}, {"items": ["x"]},
    {"buys": [{"id": DREAMFOIL, "qty": 0, "price": 1, "at": 1}]},
    {"buys": [{"id": DREAMFOIL, "qty": 1, "price": 1.0, "at": 1}]},
    {"buys": [{"id": DREAMFOIL, "qty": 1, "price": 1}]},
    {"buys": [{"id": DREAMFOIL, "qty": 1, "price": 1, "at": -1}]},
    {"items": "x"}, {"buys": {}}])
def test_parse_refuses(bad):
    with pytest.raises(RegistryError, match="couldn't read those holdings"):
        holdings.parse(body(**bad), read_at=0)


def test_parse_refuses_non_dict_and_too_many():
    for d in ([], None, "body", 1):
        with pytest.raises(RegistryError, match="couldn't read those holdings"):
            holdings.parse(d, read_at=0)
    missing = body()
    del missing["buys"]
    with pytest.raises(RegistryError):
        holdings.parse(missing, read_at=0)
    many = [item(i) for i in range(1, holdings.MAX_ITEMS + 2)]
    with pytest.raises(RegistryError):
        holdings.parse(body(items=many), read_at=0)
    assert len(holdings.parse(body(items=many[:-1]), read_at=0).items) == holdings.MAX_ITEMS
    buys = [{"id": DREAMFOIL, "qty": 1, "price": 1, "at": 1}] * (holdings.MAX_BUYS + 1)
    with pytest.raises(RegistryError):
        holdings.parse(body(buys=buys), read_at=0)


def test_the_refusal_never_echoes_input():
    with pytest.raises(RegistryError) as e:
        holdings.parse(body(items=[{**item(DREAMFOIL), "Thrallbank": 1}]), read_at=0)
    assert str(e.value) == holdings.BAD_BODY and "Thrallbank" not in str(e.value)


def test_buys_for_items_not_held_are_dropped():
    h = holdings.parse(body(buys=[{"id": BAR, "qty": 3, "price": 5, "at": 1}, {"id": DREAMFOIL, "qty": 1, "price": 7, "at": 2}]),
                       read_at=0)
    assert h.buys == (Buy(DREAMFOIL, 1, 7, 2),)


# ------------------------------------------------------------------ what you paid


def test_paid_walks_newest_first():
    assert holdings.paid([Buy(1, 10, 400, 200), Buy(1, 50, 100, 100)], 40) == (40, 175)  # 10×400 + 30×100 = 7000 / 40
    assert holdings.paid([Buy(1, 50, 100, 100), Buy(1, 10, 400, 200)], 40) == (40, 175), "order in the body never matters"
    assert holdings.paid([Buy(1, 10, 400, 200)], 40) == (10, 400)
    assert holdings.paid([], 40) is None
    assert holdings.paid([Buy(1, 2, 1, 2), Buy(1, 1, 2, 1)], 3) == (3, 1), "4 copper over 3 rounds to 1"


def test_rows_use_the_one_paid_each_rule(reg, clock, monkeypatch):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=212)})
    calls = []
    real = holdings.paid_each
    monkeypatch.setattr(holdings, "paid_each", lambda bought, copper: (calls.append((bought, copper)), real(bought, copper))[1])
    [r] = holdings.rows(reg, holdings.parse(body(), read_at=0))
    assert calls == [(40, 7000)] and (r.paid_each, r.paid_total) == (175, 7000), "paid_total stays exact"


def test_a_purchase_at_no_cost_has_no_paid_figure(reg, clock):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=212)})
    [r] = holdings.rows(reg, holdings.parse(body(buys=[{"id": DREAMFOIL, "qty": 10, "price": 0, "at": 1}]), read_at=0))
    assert (r.bought, r.paid_each, r.paid_total, r.gain, r.pct) == (10, None, None, None, None), "a dash, like the return"
    assert r.worth == 40000


# ------------------------------------------------------------------ rows and totals


def test_row_return_counts_only_bought_units(reg, clock):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=212)})
    h = holdings.parse(body(buys=[{"id": DREAMFOIL, "qty": 10, "price": 400, "at": 200}]), read_at=0)
    [r] = holdings.rows(reg, h)
    assert (r.name, r.qty, r.bags, r.bank, r.bought) == ("Dreamfoil", 40, 30, 10, 10)
    assert (r.paid_each, r.paid_total, r.low, r.listed) == (400, 4000, 1000, 212)
    assert r.worth == 40000, "worth counts every unit held"
    assert r.gain == 10 * 950 - 4000 == 5500, "the return counts only the units bought, after the cut"
    assert r.pct == 138


def test_rows_while_prices_hidden_have_no_prices(reg, clock):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=212)}, at=NOW - timedelta(hours=25))
    [r] = holdings.rows(reg, holdings.parse(body(), read_at=0))
    assert (r.qty, r.bought, r.paid_each, r.paid_total) == (40, 40, 175, 7000), "quantities and paid stay"
    assert (r.low, r.listed, r.worth, r.gain, r.pct) == (None, 0, None, None, None)
    t = holdings.totals(reg, holdings.parse(body(), read_at=0), [r])
    assert (t.gold, t.characters, t.items, t.net, t.gain, t.pct) == (1129755, 2, None, None, None, None)


def test_none_listed_has_no_worth_and_sorts_last(reg, clock):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=5), BAR: Price(low=50, qty=1)})
    h = holdings.parse(body(items=[item(900001, bags=3), item(BAR, bags=2), item(DREAMFOIL, bags=1), item(900002, bags=1)],
                            buys=[{"id": 900001, "qty": 3, "price": 9, "at": 1}]), read_at=0)
    rs = holdings.rows(reg, h)
    assert [r.id for r in rs] == [DREAMFOIL, BAR] + sorted([900001, 900002], key=lambda i: (prices.UNNAMED, i))
    unlisted = rs[2]
    assert (unlisted.name, unlisted.low, unlisted.listed, unlisted.worth, unlisted.gain, unlisted.pct) == (
        prices.UNNAMED, None, 0, None, None, None)
    assert unlisted.paid_total == 27, "paid stays when none are listed"


def test_totals(reg, clock):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=5), BAR: Price(low=500, qty=1)})
    h = holdings.parse(body(items=[item(DREAMFOIL, bags=40), item(BAR, bags=4)],
                            buys=[{"id": DREAMFOIL, "qty": 10, "price": 400, "at": 200}]), read_at=0)
    rs = holdings.rows(reg, h)
    t = holdings.totals(reg, h, rs)
    assert t.items == 40000 + 2000
    assert t.net == 1129755 + 42000
    assert t.gain == 5500 and t.pct == 138, "only the row with a return counts towards the percent"
    none_bought = holdings.parse(body(buys=[]), read_at=0)
    t = holdings.totals(reg, none_bought, holdings.rows(reg, none_bought))
    assert (t.gain, t.pct) == (None, None) and t.items == 40000


def test_cut_reads_the_profile_and_defaults(reg):
    assert holdings.cut(reg) == 0.05
    assert holdings.cut(SimpleNamespace(profile=SimpleNamespace(auctions={"cut": 0.15}))) == 0.15
    assert holdings.cut(SimpleNamespace(profile=SimpleNamespace(auctions={}))) == holdings.DEFAULT_CUT
    assert holdings.cut(SimpleNamespace(profile=SimpleNamespace(auctions=None))) == holdings.DEFAULT_CUT


def test_cut_refuses_nonsense_profile_values():
    for bad in (1, 1.5, -0.1, "0.05", True, None, float("nan"), float("inf")):
        assert holdings.cut(SimpleNamespace(profile=SimpleNamespace(auctions={"cut": bad}))) == holdings.DEFAULT_CUT, bad
    assert holdings.cut(SimpleNamespace(profile=SimpleNamespace(auctions={"cut": 0}))) == 0.0


def test_rows_and_totals_share_one_decision(reg, clock, monkeypatch):
    priced(reg, {DREAMFOIL: Price(low=1000, qty=212)})
    h = holdings.parse(body(), read_at=0)
    reads = []
    real = prices._shown
    monkeypatch.setattr(prices, "_shown", lambda r: (reads.append(1), real(r))[1])
    rs, t = holdings.view(reg, h)
    assert len(reads) == 1, "one read of whether prices show"
    assert rs[0].low == 1000 and t.items == 40000
    hidden_rows = holdings.rows(reg, h, shown=False)
    assert holdings.totals(reg, h, hidden_rows, shown=False).items is None
    assert holdings.totals(reg, h, [], shown=True).items == 0
    assert holdings.totals(reg, h, holdings.rows(reg, h)).items == 40000, "the plain signatures still work"


# ------------------------------------------------------------------ keeping, removing, naming


ALICE, BOB = 7001, 7002


@pytest.fixture
def kept(clock):
    holdings.reset()
    yield
    holdings.reset()


def held(*ids, read_at=1.0):
    return holdings.parse(body(items=[item(i, bags=2) for i in ids], buys=[]), read_at=read_at)


def test_save_load_round_trip_and_mode(reg, kept):
    h = holdings.parse(body(), read_at=12.5)
    assert holdings.load(reg, ALICE) is None
    holdings.save(reg, ALICE, h)
    assert holdings.load(reg, ALICE) == h
    path = holdings.folder(reg) / f"{ALICE}.json"
    assert holdings.folder(reg) == discord_auctions.OUT.parent / "holdings" / reg.key
    assert path.stat().st_mode & 0o777 == 0o600
    assert holdings.folder(reg).stat().st_mode & 0o777 == 0o700
    assert [p.name for p in holdings.folder(reg).iterdir()] == [path.name], "written whole: no temp file left"


def test_a_second_attempt_inside_a_minute_is_refused(reg, kept):
    holdings.attempt(reg, ALICE)
    holdings.save(reg, ALICE, held(DREAMFOIL))
    with pytest.raises(RegistryError) as e:
        holdings.attempt(reg, ALICE)
    assert str(e.value) == holdings.TOO_SOON
    assert [i.id for i in holdings.load(reg, ALICE).items] == [DREAMFOIL], "the first file stays"
    holdings.attempt(reg, BOB)  # another member is not held back
    holdings._LAST[(reg.key, ALICE)] -= holdings.READ_EVERY + 1  # a minute later
    holdings.attempt(reg, ALICE)
    holdings.save(reg, ALICE, held(BAR))
    assert [i.id for i in holdings.load(reg, ALICE).items] == [BAR]


def test_an_attempt_counts_whether_or_not_anything_is_kept(reg, kept):
    holdings.attempt(reg, ALICE)  # the read that followed was refused: nothing saved
    assert holdings.load(reg, ALICE) is None
    with pytest.raises(RegistryError, match="less than a minute"):
        holdings.attempt(reg, ALICE)


def test_remove(reg, kept):
    holdings.save(reg, ALICE, held(DREAMFOIL))
    assert holdings.remove(reg, ALICE) is True
    assert holdings.load(reg, ALICE) is None
    assert holdings.remove(reg, ALICE) is False


def test_a_damaged_file_loads_as_nothing(reg, kept):
    holdings.folder(reg).mkdir(parents=True)
    (holdings.folder(reg) / f"{ALICE}.json").write_text("{not json", encoding="utf-8")
    assert holdings.load(reg, ALICE) is None
    (holdings.folder(reg) / f"{ALICE}.json").write_text('{"body": {"v": 9}, "read_at": 1}', encoding="utf-8")
    assert holdings.load(reg, ALICE) is None


def test_the_kept_file_carries_the_game_version(reg, kept):
    holdings.save(reg, ALICE, held(DREAMFOIL))
    stored = json.loads((holdings.folder(reg) / f"{ALICE}.json").read_text(encoding="utf-8"))
    assert stored["version"] == reg.profile.name and set(stored) == {"body", "read_at", "version"}
    assert holdings.load(reg, ALICE) is not None


def _stored(folder_, uid, ids, version):
    folder_.mkdir(parents=True, exist_ok=True)
    d = {"body": {"items": [{"id": i} for i in ids]}, "read_at": 1}
    if version is not None:
        d["version"] = version
    (folder_ / f"{uid}.json").write_text(json.dumps(d), encoding="utf-8")


def test_held_ids_for_version_unions_every_guild_of_the_version(reg, kept, monkeypatch):
    v = reg.profile.name
    assert holdings.held_ids_for_version(v) == set()
    holdings.save(reg, ALICE, held(DREAMFOIL, 900001))
    holdings.save(reg, BOB, held(900001, 900002))
    root = holdings.folder(reg).parent
    _stored(root / "another-guild", 1, [900003], v)
    _stored(root / "another-guild", 2, [900004], "some-other-version")
    _stored(root / "another-guild", 3, [900005], None)  # no version: skipped
    _stored(root / "another-guild", 4, [900006, "x", True, 1.5], v)  # only whole ids count
    (root / "another-guild" / "5.json").write_text("{not json", encoding="utf-8")
    with monkeypatch.context() as m:
        m.setattr(holdings, "parse", lambda *a, **k: pytest.fail("the ids are read without a full parse"))
        assert holdings.held_ids_for_version(v) == {DREAMFOIL, 900001, 900002, 900003, 900006}
        assert holdings.held_ids_for_version("some-other-version") == {900004}
    holdings.remove(reg, BOB)
    assert holdings.held_ids_for_version(v) == {DREAMFOIL, 900001, 900003, 900006}


def test_name_items_reads_the_unnamed_ids_off_the_loop(reg, kept, monkeypatch):
    import threading
    priced(reg, {800001: Price(low=5, qty=3)})
    where = {}
    real_unnamed, real_unkinded = prices.unnamed, prices.unkinded
    monkeypatch.setattr(prices, "unnamed", lambda *a: (where.__setitem__("unnamed", threading.current_thread()), real_unnamed(*a))[1])
    monkeypatch.setattr(prices, "unkinded", lambda *a: (where.__setitem__("unkinded", threading.current_thread()), real_unkinded(*a))[1])
    monkeypatch.setattr(discord_auctions, "_client", lambda r: SimpleNamespace(item_facts=lambda i: (f"Cog {i}", "Trade Goods")))
    asyncio.run(discord_auctions.name_items(SimpleNamespace(), reg))
    assert where["unnamed"] is not threading.main_thread() and where["unkinded"] is not threading.main_thread()


def test_removing_keeps_the_one_read_a_minute(reg, kept):
    holdings.attempt(reg, ALICE)
    holdings.save(reg, ALICE, held(DREAMFOIL))
    holdings.remove(reg, ALICE)
    with pytest.raises(RegistryError):
        holdings.attempt(reg, ALICE)  # Remove then Read is not a way around the limit
    holdings.remove(reg, ALICE, forget_limit=True)  # leaving the server or the record removed
    holdings.attempt(reg, ALICE)
    holdings.save(reg, ALICE, held(BAR))
    assert [i.id for i in holdings.load(reg, ALICE).items] == [BAR]


def test_remove_clears_stranded_temp_files(reg, kept):
    holdings.save(reg, ALICE, held(DREAMFOIL))
    d = holdings.folder(reg)
    old, fresh = d / ".holdings-old.tmp", d / ".holdings-new.tmp"
    old.write_text("x", encoding="utf-8")
    fresh.write_text("x", encoding="utf-8")
    then = time.time() - 120
    os.utime(old, (then, then))
    assert holdings.remove(reg, ALICE) is True
    assert not old.exists() and fresh.exists(), "a fresh one may be a save in progress"


def test_a_failed_removal_never_fails_leaving(reg, kept, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr(holdings, "remove", boom)
    m, _c = reg.add_character(9102, "User9102", "Thirdname", "Mage", "Frost", None, True)
    assert reg.member_left(m.discord_id).left_at
    assert reg.remove_record(m.discord_id, "Jon") == f"{m.display_name}'s record removed"


def test_unnamed_includes_held_ids_and_skips_gone(reg, kept):
    priced(reg, {800001: Price(low=5, qty=3)})
    holdings.save(reg, ALICE, held(DREAMFOIL, 900002, 900001, 900003))
    prices.remember(reg, {}, {900003})
    assert prices.unnamed(reg, {800001: Price(low=5, qty=3)}, 10) == [800001, 900001, 900002], \
        "listed first, then held by id; named (Dreamfoil) and unnameable (900003) skipped"
    assert prices.unnamed(reg, {800001: Price(low=5, qty=3)}, 2) == [800001, 900001]


def test_leaving_removes_their_holdings(reg, kept):
    m, _c = reg.add_character(9100, "User9100", "Realname", "Mage", "Frost", None, True)
    holdings.save(reg, m.discord_id, held(DREAMFOIL))
    reg.member_left(m.discord_id, False)  # not left: nothing happens
    assert holdings.load(reg, m.discord_id) is not None
    reg.member_left(m.discord_id)
    assert holdings.load(reg, m.discord_id) is None
    holdings.save(reg, m.discord_id, held(DREAMFOIL))
    reg.member_left(m.discord_id, False)  # coming back keeps what is there
    assert holdings.load(reg, m.discord_id) is not None


def test_leaving_forgets_the_one_read_a_minute(reg, kept):
    m, _c = reg.add_character(9103, "User9103", "Fourthname", "Mage", "Frost", None, True)
    holdings.attempt(reg, m.discord_id)
    reg.member_left(m.discord_id)
    holdings.attempt(reg, m.discord_id)  # their kept read and its limit go together


def test_removing_the_record_removes_their_holdings(reg, kept):
    m, _c = reg.add_character(9101, "User9101", "Othername", "Mage", "Frost", None, True)
    reg.member_left(m.discord_id)
    holdings.save(reg, m.discord_id, held(DREAMFOIL))
    reg.remove_record(m.discord_id, "Jon")
    assert holdings.load(reg, m.discord_id) is None
