"""A member's holdings on the site (spec 2026-12-05-holdings-design.md): read mine, post a read, remove mine — the
session's own uid only, 403 from MCP, 404 where the other price routes are — and the position line on the member's OWN
watch list, never the guild's. Fixtures from test_prices_web; every count, price and gold figure is invented."""
from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from conftest import OWNER
from test_people_web import as_user, member, w  # noqa: F401 — `w` is the fixture
from test_prices_web import BAR, DREAMFOIL, MCP, PLAGUEBLOOM, market_on, now, tbc  # noqa: F401 — fixtures

from oibot_gm import consequences as cq
from oibot_gm import holdings, prices
from oibot_gm.auctions import Price

ROUTE = "/api/prices/holdings"
UNLISTED = 900_123  # held, bought, never named or listed
GOLD = 1234567


@pytest.fixture(autouse=True)
def fresh():
    holdings.reset()
    yield
    holdings.reset()


def body(**over):
    d = {"v": 1, "gold": GOLD, "characters": 3,
         "items": [{"id": PLAGUEBLOOM, "bags": 30, "bank": 10, "mail": 0, "auctions": 0},
                   {"id": BAR, "bags": 0, "bank": 2, "mail": 0, "auctions": 0},
                   {"id": UNLISTED, "bags": 0, "bank": 0, "mail": 5, "auctions": 0}],
         "buys": [{"id": PLAGUEBLOOM, "qty": 10, "price": 1000, "at": 1_700_000_000},
                  {"id": BAR, "qty": 2, "price": 600000, "at": 1_700_000_100},
                  {"id": UNLISTED, "qty": 5, "price": 200, "at": 1_700_000_200}]}
    d.update(over)
    return d


def table():
    return {PLAGUEBLOOM: Price(low=1500, qty=4), BAR: Price(low=489998, qty=30), DREAMFOIL: Price(low=4099, qty=200)}


def test_nothing_kept_reads_the_empty_state(w, market_on):
    m = member(w)
    priced(w, table())
    d = w.c.get(ROUTE, headers=as_user(w, m.discord_id)).json()
    assert d == {"has": False, "registered": True, "shown": True, "words": prices.status_sentence(w.reg, False),
                 "empty": holdings.EMPTY, "read_words": "", "heading": "Return after the 5% cut", "totals": None, "rows": [],
                 "groups": [], "worth_steps": [], "remove_confirm": cq.holdings_remove_sentences()}
    assert holdings.EMPTY == "No TSM file has been read yet. Drop TradeSkillMaster.lua here to list what you hold."


def priced(w, t, at=None):
    from test_prices import priced as price_it

    price_it(w.reg, t, at=at or now())


def test_post_then_get_shows_rows_and_totals(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    r = w.c.post(ROUTE, json=body(), headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d.pop("message") == "Read 3 items from your TSM file."
    assert d == w.c.get(ROUTE, headers=h).json(), "the post answers what a read shows"
    assert d["has"] is True and d["empty"] == "" and d["shown"] is True
    assert d["read_words"] == holdings.read_words(w.reg, holdings.load(w.reg, m.discord_id))
    assert d["read_words"].startswith("TSM file read ")
    assert ":" in d["read_words"] and d["read_words"].endswith(("AM", "PM")), "12-hour clock"
    assert d["totals"] == {"net_words": "227g 45s 63c", "gold_words": "123g 45s 67c", "characters": 3,
                           "items_words": "103g 99s 96c", "gain_words": "−26g 47s 54c", "pct_words": "−22%", "up": False}
    assert [x["id"] for x in d["rows"]] == [BAR, PLAGUEBLOOM, UNLISTED], "the most worth first, the unlisted last"
    bar, bloom, unlisted = d["rows"]
    assert bar == {"id": BAR, "name": "Arcanite Bar", "qty": 2, "bags": 0, "bank": 2, "mail": 0, "auctions": 0, "bought": 2,
                   "paid_words": "60g", "paid_total_words": "120g", "low_words": "48g 99s 98c", "listed": 30,
                   "worth_words": "97g 99s 96c", "gain_words": "−26g 90s 4c", "pct_words": "−22%", "up": False,
                   "by": {"paid": 600000, "low": 489998, "worth": 979996, "gain": -269004}, "group": bar["group"], "named": True}
    assert bloom == {"id": PLAGUEBLOOM, "name": "Plaguebloom", "qty": 40, "bags": 30, "bank": 10, "mail": 0, "auctions": 0,
                     "bought": 10, "paid_words": "10s", "paid_total_words": "1g", "low_words": "15s", "listed": 4,
                     "worth_words": "6g", "gain_words": "+42s 50c", "pct_words": "+42%", "up": True,
                     "by": {"paid": 1000, "low": 1500, "worth": 60000, "gain": 4250}, "group": bloom["group"], "named": True}
    assert unlisted == {"id": UNLISTED, "name": prices.UNNAMED, "qty": 5, "bags": 0, "bank": 0, "mail": 5, "auctions": 0,
                        "bought": 5, "paid_words": "2s", "paid_total_words": "10s", "low_words": prices.NONE_LISTED,
                        "listed": 0, "worth_words": None, "gain_words": None, "pct_words": None, "up": None,
                        "by": {"paid": 200, "low": None, "worth": None, "gain": None}, "group": "other", "named": False}


def test_the_payload_carries_the_groups_and_the_worth_choices(w, market_on):
    """The page's chips are the watch list's own groups, each row in one of them; the worth choices are the server's words."""
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    d = w.c.post(ROUTE, json=body(), headers=h).json()
    assert d["groups"] == prices.watch_groups(w.reg)[0] and d["groups"][0]["id"] == "all"
    ids = {g["id"] for g in d["groups"]}
    assert all(r["group"] in ids for r in d["rows"])
    assert d["worth_steps"] == [{"min": 0, "label": "Any worth"}, {"min": 10000, "label": "1g or more"},
                                {"min": 100000, "label": "10g or more"}, {"min": 500000, "label": "50g or more"}]


def test_a_row_with_nothing_bought_has_no_paid_figure(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    r = w.c.post(ROUTE, json=body(buys=[]), headers=h)
    bar = next(x for x in r.json()["rows"] if x["id"] == BAR)
    assert (bar["bought"], bar["paid_words"], bar["paid_total_words"], bar["gain_words"], bar["up"]) == (0, None, None, None, None)
    assert bar["worth_words"] == "97g 99s 96c"
    t = r.json()["totals"]
    assert (t["gain_words"], t["pct_words"], t["up"]) == (None, None, None)


def test_a_body_over_the_cap_is_refused_unread_and_nothing_kept(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    big = b'{"v": 1, "pad": "' + b"x" * 2_000_000 + b'"}'
    r = w.c.post(ROUTE, content=big, headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": holdings.BAD_BODY}
    assert holdings.load(w.reg, m.discord_id) is None

    def chunks():  # no Content-Length: the stream is cut at the cap
        for _ in range(40):
            yield b"x" * 65536

    holdings.reset()  # each post below is its own minute: the one-read-a-minute rule is test_a_refused_read_counts
    r = w.c.post(ROUTE, content=chunks(), headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": holdings.BAD_BODY}
    assert holdings.load(w.reg, m.discord_id) is None
    holdings.reset()
    r = w.c.post(ROUTE, content=b"{}", headers={**h, "Content-Type": "application/json", "Content-Length": "lots"})
    assert r.status_code == 400


def test_a_refused_read_counts_toward_the_one_minute_limit(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    r = w.c.post(ROUTE, content=b"not json", headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json() == {"error": holdings.BAD_BODY}
    r = w.c.post(ROUTE, json=body(), headers=h)
    assert r.status_code == 400 and r.json() == {"error": holdings.TOO_SOON}, "a refused read is an attempt too"
    assert holdings.load(w.reg, m.discord_id) is None
    other = member(w, 1)
    assert w.c.post(ROUTE, json=body(), headers=as_user(w, other.discord_id)).status_code == 200, "another member is not held back"
    holdings._LAST[(w.reg.key, m.discord_id)] -= holdings.READ_EVERY + 1  # a minute later
    assert w.c.post(ROUTE, json=body(), headers=as_user(w, m.discord_id)).status_code == 200


def test_too_soon_is_refused_before_the_body_is_read(w, market_on, monkeypatch):
    from oibot_gm.web import api_prices

    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    assert w.c.post(ROUTE, json=body(), headers=h).status_code == 200
    monkeypatch.setattr(api_prices, "_read_capped", lambda *a: pytest.fail("the body is not read when too soon"))
    r = w.c.post(ROUTE, json=body(gold=1), headers=h)
    assert r.status_code == 400 and r.json() == {"error": holdings.TOO_SOON}


def quiet(caplog, *secrets):
    """No log record carries an exception's text, a traceback or anything about the read."""
    text = "\n".join(r.getMessage() for r in caplog.records)
    for secret in ("disk", str(GOLD), "Plaguebloom", "OSError", *secrets):  # (the access log names every request's uid)
        assert secret not in text, secret
    assert all(not r.exc_info for r in caplog.records), "no traceback logged"
    return text


def boom(*a, **k):
    raise OSError(f"disk full writing {GOLD} Plaguebloom")


@pytest.fixture
def no_report(monkeypatch, caplog):
    from oibot_gm import configops

    monkeypatch.setattr(configops, "report_error", lambda *a, **k: pytest.fail("no error report carries holdings"))
    caplog.set_level(logging.DEBUG)


def test_an_unexpected_failure_is_not_kept_and_reaches_no_log(w, market_on, monkeypatch, caplog, no_report):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    monkeypatch.setattr(holdings, "save", boom)
    before = list(w.bot.ops.lines)
    r = w.c.post(ROUTE, json=body(), headers=h)
    assert r.status_code == 500 and r.json() == {"error": holdings.NOT_KEPT}
    assert holdings.NOT_KEPT == ("Something went wrong and this read of your TSM file was not kept. "
                                 "Your holdings are as they were before.")
    assert "disk" not in r.text and str(GOLD) not in r.text
    assert "holdings read failed" in quiet(caplog)
    assert w.bot.ops.lines == before, "no ops error line"


def test_a_kept_read_that_cannot_be_shown_says_it_was_kept(w, market_on, monkeypatch, caplog, no_report):
    from oibot_gm.web import api_prices

    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    monkeypatch.setattr(api_prices, "holdings_json", boom)
    r = w.c.post(ROUTE, json=body(), headers=h)
    assert r.status_code == 500 and r.json() == {"error": holdings.KEPT_NOT_SHOWN}
    assert holdings.load(w.reg, m.discord_id).gold == GOLD, "the read was kept, as the sentence says"
    quiet(caplog)


def test_get_and_delete_fail_quietly(w, market_on, monkeypatch, caplog, no_report):
    from oibot_gm.web import api_prices

    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    assert w.c.post(ROUTE, json=body(), headers=h).status_code == 200
    with monkeypatch.context() as mp:
        mp.setattr(api_prices, "holdings_json", boom)
        r = w.c.get(ROUTE, headers=h)
        assert r.status_code == 500 and r.json() == {"error": holdings.NOT_SHOWN}
        assert holdings.NOT_SHOWN == "Something went wrong and your holdings can't be shown right now. Nothing was changed."
        r = w.c.delete(ROUTE, headers=h)
        assert r.status_code == 500 and r.json() == {"error": holdings.REMOVED_NOT_SHOWN}, "removed, then the read-back failed"
        assert holdings.load(w.reg, m.discord_id) is None
    holdings.reset()
    assert w.c.post(ROUTE, json=body(), headers=h).status_code == 200
    with monkeypatch.context() as mp:
        mp.setattr(holdings, "remove", boom)
        r = w.c.delete(ROUTE, headers=h)
        assert r.status_code == 500 and r.json() == {"error": holdings.NOT_REMOVED}
        assert holdings.load(w.reg, m.discord_id) is not None
    quiet(caplog)
    assert w.bot.ops.lines == [x for x in w.bot.ops.lines if "error" not in str(x).lower()], "no ops error line"


def test_a_failing_holdings_line_never_breaks_the_watch_list(w, market_on, monkeypatch, caplog, no_report):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    assert w.c.post("/api/prices/watch", json={"id": PLAGUEBLOOM, "on": True}, headers=h).status_code == 200
    assert w.c.post(ROUTE, json=body(), headers=h).status_code == 200
    monkeypatch.setattr(holdings, "view", boom)
    r = w.c.get("/api/prices/watching", headers=h)
    assert r.status_code == 200
    [row] = r.json()["rows"]
    assert row["id"] == PLAGUEBLOOM and "hold" not in row
    quiet(caplog)


def test_not_json_is_refused(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    for raw in (b"not json", b"\xff\xfe", b"[" * 100_000):
        holdings.reset()  # each its own minute
        r = w.c.post(ROUTE, content=raw, headers={**h, "Content-Type": "application/json"})
        assert r.status_code == 400 and r.json() == {"error": holdings.BAD_BODY}, raw[:10]


def test_a_bad_body_is_refused_whole(w, market_on):
    """Valid JSON in the wrong shape: 400 with the one sentence, and nothing is kept."""
    m = member(w)
    h = as_user(w, m.discord_id)
    for bad in (body(extra=1), body(gold=-1), body(v=2), [1, 2], "x", body(items=[{"id": 13463, "bags": 1, "bank": 0, "mail": 0, "auctions": 0, "name": "x"}])):
        holdings.reset()  # each its own minute
        r = w.c.post(ROUTE, json=bad, headers=h)
        assert r.status_code == 400 and r.json() == {"error": holdings.BAD_BODY}, bad
        assert holdings.load(w.reg, m.discord_id) is None


def test_a_second_read_inside_a_minute_is_refused(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    assert w.c.post(ROUTE, json=body(), headers=h).status_code == 200
    r = w.c.post(ROUTE, json=body(gold=1), headers=h)
    assert r.status_code == 400 and r.json() == {"error": holdings.TOO_SOON}
    assert holdings.load(w.reg, m.discord_id).gold == GOLD, "the kept read untouched"


def test_the_request_marker_is_needed(w, market_on):
    m = member(w)
    as_user(w, m.discord_id)
    assert w.c.post(ROUTE, json=body()).status_code == 403
    assert w.c.delete(ROUTE).status_code == 403
    assert holdings.load(w.reg, m.discord_id) is None


def test_an_unregistered_server_member_reads_nothing_and_keeps_nothing(w, market_on):
    from test_prices_web import stranger

    u = stranger(w)
    h = as_user(w, u)
    d = w.c.get(ROUTE, headers=h).json()
    assert d["has"] is False and d["registered"] is False
    r = w.c.post(ROUTE, json=body(), headers=h)
    assert r.status_code == 400 and r.json() == {"error": holdings.REGISTER_FIRST}
    assert holdings.load(w.reg, u) is None


def test_mcp_is_refused_on_all_three(w, market_on):
    w.reg.add_character(OWNER, "Owner", "Ownerin", "Priest", "Holy", None, True)
    priced(w, table())
    holdings.save(w.reg, OWNER, holdings.parse(body(), read_at=1.0))  # the token's owner holds things on the site
    for method in ("get", "post", "delete"):
        kw = {"json": body()} if method == "post" else {}
        r = getattr(w.c, method)(ROUTE, headers=MCP, **kw)
        assert r.status_code == 403 and r.json()["error"] == holdings.OWN_HOLDINGS, method
        assert "123g" not in r.text
    assert holdings.load(w.reg, OWNER).gold == GOLD, "MCP removed nothing"


def test_another_member_never_reads_yours(w, market_on):
    a, b = member(w, 0), member(w, 1)
    priced(w, table())
    assert w.c.post(ROUTE, json=body(), headers=as_user(w, a.discord_id)).status_code == 200
    hb = as_user(w, b.discord_id)
    for q in ("", f"?uid={a.discord_id}", f"?member={a.discord_id}", f"?discord_id={a.discord_id}"):
        r = w.c.get(ROUTE + q, headers=hb)
        assert r.json()["has"] is False and r.json()["rows"] == [] and "123g" not in r.text, q
    r = w.c.request("DELETE", ROUTE, json={"uid": a.discord_id, "member": a.discord_id}, headers=hb)
    assert r.status_code == 200 and holdings.load(w.reg, a.discord_id) is not None, "B's remove never touches A's"
    owner = as_user(w, OWNER)
    assert w.c.get(ROUTE + f"?uid={a.discord_id}", headers=owner).json()["has"] is False, "nor the owner"


def test_no_holdings_route_takes_a_person(w, market_on):
    routes = [r for r in w.c.app.routes if getattr(r, "path", "").startswith(ROUTE)]
    assert {m for r in routes for m in r.methods} >= {"GET", "POST", "DELETE"}
    for r in routes:
        assert "{" not in r.path, r.path
        assert not r.dependant.query_params and not r.dependant.path_params, r.path


def test_remove_then_read_is_empty(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    w.c.post(ROUTE, json=body(), headers=h)
    r = w.c.delete(ROUTE, headers=h)
    assert r.status_code == 200
    d = r.json()
    assert d.pop("message") == holdings.REMOVED == "Your holdings were removed."
    assert d == w.c.get(ROUTE, headers=h).json() and d["has"] is False and d["empty"] == holdings.EMPTY
    assert holdings.load(w.reg, m.discord_id) is None
    assert w.c.delete(ROUTE, headers=h).json()["message"] == holdings.REMOVED, "removing twice says the same"


def test_remove_then_read_inside_a_minute_is_still_too_soon(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    assert w.c.post(ROUTE, json=body(), headers=h).status_code == 200
    assert w.c.delete(ROUTE, headers=h).status_code == 200
    r = w.c.post(ROUTE, json=body(), headers=h)
    assert r.status_code == 400 and r.json() == {"error": holdings.TOO_SOON}, "Remove is no way around the limit"
    assert holdings.load(w.reg, m.discord_id) is None


def test_prices_hidden_lists_quantities_and_paid_only(w, market_on):
    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table(), at=now() - timedelta(hours=30))  # a day old: not shown (C16)
    d = w.c.post(ROUTE, json=body(), headers=h).json()
    assert d["shown"] is False and d["words"] == prices.status_sentence(w.reg, False)
    assert d["totals"] == {"net_words": None, "gold_words": "123g 45s 67c", "characters": 3, "items_words": None,
                           "gain_words": None, "pct_words": None, "up": None}
    for row in d["rows"]:
        assert (row["low_words"], row["worth_words"], row["gain_words"], row["pct_words"], row["up"], row["listed"]) == (
            None, None, None, None, None, 0), row
    bloom = next(x for x in d["rows"] if x["id"] == PLAGUEBLOOM)
    assert (bloom["qty"], bloom["paid_words"], bloom["paid_total_words"]) == (40, "10s", "1g")


def test_own_watch_list_rows_carry_what_you_hold_and_the_guilds_never(w, market_on):
    a, b = member(w, 0), member(w, 1)
    priced(w, table())
    ha = as_user(w, a.discord_id)
    for i in (DREAMFOIL, PLAGUEBLOOM, BAR):
        assert w.c.post("/api/prices/watch", json={"id": i, "on": True}, headers=ha).status_code == 200
    w.c.post(ROUTE, json=body(buys=[b for b in body()["buys"] if b["id"] != BAR]), headers=ha)
    rows = {r["id"]: r for r in w.c.get("/api/prices/watching", headers=ha).json()["rows"]}
    assert "hold" not in rows[DREAMFOIL], "not held: no position line"
    assert rows[PLAGUEBLOOM]["hold"] == {"qty": 40, "paid_words": "10s", "worth_words": "6g", "gain_words": "+42s 50c",
                                         "pct_words": "+42%", "up": True}
    assert rows[BAR]["hold"] == {"qty": 2, "paid_words": None, "worth_words": "97g 99s 96c", "gain_words": None,
                                 "pct_words": None, "up": None}
    r = w.c.post("/api/prices/watch", json={"id": DREAMFOIL, "on": False}, headers=ha)
    assert {x["id"]: x["hold"]["qty"] for x in r.json()["rows"]} == {BAR: 2, PLAGUEBLOOM: 40}, "the fresh list keeps it"
    for who in (a, b):
        g = w.c.get("/api/prices/table?items=guild", headers=as_user(w, who.discord_id))
        assert g.json()["rows"] and all("hold" not in x for x in g.json()["rows"]), who
        assert "6g" not in g.text and "42s 50c" not in g.text
    hb = as_user(w, b.discord_id)
    w.c.post("/api/prices/watch", json={"id": PLAGUEBLOOM, "on": True}, headers=hb)
    [row] = w.c.get("/api/prices/watching", headers=hb).json()["rows"]
    assert "hold" not in row, "B holds nothing: A's holdings never reach B's list"
    priced(w, table(), at=now() - timedelta(hours=30))
    rows = {r["id"]: r for r in w.c.get("/api/prices/watching", headers=as_user(w, a.discord_id)).json()["rows"]}
    assert rows[PLAGUEBLOOM]["hold"] == {"qty": 40, "paid_words": "10s", "worth_words": None, "gain_words": None,
                                         "pct_words": None, "up": None}, "prices hidden: quantities and paid only"


def test_the_watch_list_prices_only_the_held_items_it_shows(w, market_on, monkeypatch):
    from oibot_gm import discord_auctions

    a = member(w)
    priced(w, table())
    ha = as_user(w, a.discord_id)
    assert w.c.post("/api/prices/watch", json={"id": PLAGUEBLOOM, "on": True}, headers=ha).status_code == 200
    assert w.c.post(ROUTE, json=body(), headers=ha).status_code == 200
    asked = []
    real = discord_auctions.price_of
    monkeypatch.setattr(discord_auctions, "price_of", lambda reg, i: (asked.append(i), real(reg, i))[1])
    [row] = w.c.get("/api/prices/watching", headers=ha).json()["rows"]
    assert row["hold"] == {"qty": 40, "paid_words": "10s", "worth_words": "6g", "gain_words": "+42s 50c",
                           "pct_words": "+42%", "up": True}
    assert BAR not in asked and UNLISTED not in asked, "held but not watched: never priced on the watch list"


def test_404_where_the_price_routes_are(tbc):
    w = tbc
    h = as_user(w, OWNER)
    for method in ("get", "post", "delete"):
        kw = {"json": body()} if method == "post" else {}
        r = getattr(w.c, method)(ROUTE, headers=h, **kw)
        assert r.status_code == 404 and r.json()["error"] == "This game version has no auction houses.", method


def test_holdings_never_reach_a_log_or_ops_line(w, market_on, caplog):
    from oibot_gm import inbox

    m = member(w)
    h = as_user(w, m.discord_id)
    priced(w, table())
    before = list(w.bot.ops.lines)
    caplog.set_level(logging.DEBUG)
    w.c.get(ROUTE, headers=h)
    w.c.post(ROUTE, json=body(), headers=h)
    w.c.post(ROUTE, json=body(), headers=h)  # refused: too soon
    w.c.get("/api/prices/watching", headers=h)
    w.c.delete(ROUTE, headers=h)
    assert w.bot.ops.lines == before, "no ops line"
    assert inbox.notices_of(w.reg, m.discord_id) == []
    text = "\n".join(r.getMessage() for r in caplog.records)
    for secret in (str(GOLD), "123g", str(PLAGUEBLOOM), str(UNLISTED), "Plaguebloom"):
        assert secret not in text, secret


def test_the_read_time_and_heading_words(w, market_on, monkeypatch):
    from datetime import datetime

    t = datetime(2026, 12, 5, 15, 25, tzinfo=w.reg.tz)
    h = holdings.parse(body(), read_at=t.timestamp())
    assert holdings.read_words(w.reg, h) == "TSM file read Sat 5 Dec 3:25 PM"
    assert holdings.heading(w.reg) == "Return after the 5% cut"
    monkeypatch.setitem(w.reg.profile.auctions, "cut", 0.025)
    assert holdings.heading(w.reg) == "Return after the 2.5% cut"


def test_the_words():
    assert holdings.TOO_SOON == "Your TSM file was tried less than a minute ago. Try again in a minute."
    assert holdings.read_message(1) == "Read 1 item from your TSM file."
    assert holdings.read_message(34) == "Read 34 items from your TSM file."
    assert cq.holdings_remove_sentences() == ["The site forgets what you hold and what you paid.",
                                              "You can read your TSM file again once a minute has passed since your last try."]
