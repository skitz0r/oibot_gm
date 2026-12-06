"""A member's holdings (spec 2026-12-05-holdings-design.md): the strict body, what they paid, the rows and totals.
A hand-built price table stands in for the auction house; every count, price and time is invented."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_prices import BAR, DREAMFOIL, NOW, clock, priced  # noqa: F401 — clock: the fixture (a fake clock, auction out/ in tmp)

from oibot_gm import holdings, prices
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
