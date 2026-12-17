"""Auction prices on the site (auction prices, spec §4.1, §4.4, §4.5): thin callers of prices / discord_auctions /
Registry — no rule lives here.

- `GET /api/prices/find?q=` (every member): the price search (prices.search) → {rows [{id, name, low_words, qty, words}],
  total, words (how recent the prices are, prices.status_sentence for this reader), more (prices.more_words when rows are
  left out, else ""), message (the answer in lines:
  prices.answer_lines — MCP's price_check reads it)}. 404 on a version with no auction houses. A row's `watching` = on the
  viewer's own watch list (always false from MCP).
- The viewer's own watch list (price watch §4.2, §4.3; the session's uid, never a parameter; every route 403 from MCP —
  C11 — and 404 where auctions.available is false, the gate /price uses): `GET /api/prices/watching` → {rows [{id, name, low_words, qty, words}] (names
  alone while prices are hidden), words, shown, max, empty (EMPTY_LIST_SITE, or EMPTY_LIST_HIDDEN while hidden: the
  search card is hidden then), registered}; `POST /api/prices/watch` {id, on} → {message,
  rows} (prices.watch / unwatch in a thread: one quiet commit whose SAVE_LISTENERS publish `member`, so the member's
  other tabs reload; a refusal 400); `GET /api/prices/history?id=&span=` → {id, name, spans, **prices.chart, sentences}
  for a watched item only (403 otherwise, C6; an unknown span 400), both history reads in one thread.
- The viewer's own holdings (holdings spec; the session's uid — no route takes a person — 403 from MCP, 404 where the
  watch list is; nothing logged, audited or put on an ops line): `GET /api/prices/holdings` → holdings_json {has,
  registered, shown, words, empty, read_words, heading, totals {net_words, gold_words, characters, items_words, gain_words,
  pct_words, up} | null, rows [... each with `by` (copper to sort on), `group` and `named`], groups (prices.watch_groups),
  worth_steps (holdings.worth_steps), remove_confirm}; `POST` the spec's JSON (x-requested-with marker, a registered
  member, one attempt a minute accepted or refused — holdings.attempt before the body is read —, the raw body capped at
  holdings.MAX_BODY before any parse) → {message, …GET}; `DELETE` → {message: REMOVED, …GET} (the read limit stays). A
  refusal 400 {error}; an unexpected failure 500 {error: holdings.NOT_KEPT / KEPT_NOT_SHOWN / NOT_SHOWN / NOT_REMOVED /
  REMOVED_NOT_SHOWN — what is true after it}, one fixed log line, never the global handler's traceback or owner report;
  a failing holdings line on the watch list leaves the rows without `hold`. Own watch list rows carry `hold` (hold_json); the guild's list never does.
- `GET /api/admin/market` (officers read) + `POST /api/admin/market` (owner): the guild's auction house.
  `{choices: true}` → the houses the owner may pick (discord_auctions.house_choices: a Blizzard read in a thread;
  `words` = why the list is empty, else "");
  `{house_id, ruleset_id, preview: true}` → the confirm sentences; `{house_id, ruleset_id, rev}` → picked (the ids are
  re-checked against the armory: discord_auctions.pick_house), then the first read of its prices in the background;
  `{clear: true, preview?, rev?}` → prices off. A stale rev 409; one audit line per write; from MCP a write needs the
  owner as actor (D8). 404 where auctions.available is false.
- `cost_json` = a recipe's cost to make for the Professions page's rows (api_professions.entry_json): null without prices
  to show and for a recipe with no reagents (never a zero cost).
- discord_auctions.PRICE_LISTENERS → publish("prices", guild): an open Professions page reloads after a check that brought news.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import auctions, crates, discord_auctions, holdings, price_cycle, prices, raid_mats
from .. import ops as ops_mod
from ..consequences import holdings_remove_sentences
from ..registry import WATCH_MAX, ConfigChanged, RegistryError

log = logging.getLogger(__name__)

FIND_LIMIT = 25  # items the price search returns; `total` counts every match
MARKET_ACTOR = ("Picking the guild's auction house is the owner's decision: from MCP it needs OIBOT_MCP_ACTOR set to the "
                "owner's Discord id.")
OWN_LIST = "A watch list is its member's own."  # every watch route refuses an MCP caller (price watch C11)


def _low(low: int | None) -> str:
    return auctions.money(low) if low is not None else prices.NONE_LISTED


def cost_json(reg, recipe) -> dict | None:
    """A recipe's cost to make (prices.recipe_cost) for a page: {lines [{id, name, quantity, unit_words, total_words (None
    when none listed)}], sentence, made_words}; None for no recipe, no reagents or no prices to show."""
    if recipe is None or not recipe.reagents:
        return None
    cost = prices.recipe_cost(reg, recipe)
    if cost is None:
        return None
    return {"lines": [{"id": c.id, "name": c.name, "quantity": c.quantity, "unit_words": _low(c.unit),
                       "total_words": auctions.money(c.total) if c.total is not None else None} for c in cost.lines],
            "sentence": prices.cost_sentence(cost), "made_words": prices.made_words(cost)}


def _m(copper: int | None) -> str | None:
    return auctions.money(copper) if copper is not None else None


def _gain(gain: int | None, pct: int | None) -> dict:
    """A return's words: {gain_words, pct_words, up} — null each with no return; up = True gain / False loss / None."""
    return {"gain_words": holdings.signed_money(gain) if gain is not None else None,
            "pct_words": holdings.pct_words(pct) if pct is not None else None,
            "up": None if not gain else gain > 0}


def holdings_json(reg, h: holdings.Holdings | None, *, owner: bool, registered: bool) -> dict:
    """The member's holdings for the Prices page (holdings spec): rows and totals from ONE holdings.view, money as words
    (a missing figure null — the page prints a bare dash), the status sentence, the read time and the remove confirm.
    BLOCKING (the price table and names): callers use a thread."""
    shown = prices._shown(reg)
    base = {"registered": registered, "words": prices.status_sentence(reg, owner), "heading": holdings.heading(reg),
            "remove_confirm": holdings_remove_sentences()}
    if h is None:
        return {"has": False, "shown": shown, "empty": holdings.EMPTY, "read_words": "", "totals": None, "rows": [],
                "groups": [], "worth_steps": [], **base}
    rows, t = holdings.view(reg, h)
    groups, group_of = prices.watch_groups(reg)  # the watch list's own groups: the page's chips
    shown = t.items is not None  # the view's own read of whether prices show
    return {"has": True, "shown": shown, "empty": "", "read_words": holdings.read_words(reg, h),
            "totals": {"net_words": _m(t.net), "gold_words": auctions.money(t.gold), "characters": t.characters,
                       "items_words": _m(t.items), **_gain(t.gain, t.pct)},
            "rows": [{"id": r.id, "name": r.name, "qty": r.qty, "bags": r.bags, "bank": r.bank, "mail": r.mail,
                      "auctions": r.auctions, "bought": r.bought, "paid_words": _m(r.paid_each),
                      "paid_total_words": _m(r.paid_total),
                      "low_words": (_low(r.low) if shown else None), "listed": r.listed, "worth_words": _m(r.worth),
                      # what the page SORTS by (copper; never printed: the words above are): null = no figure
                      "by": {"paid": r.paid_each, "low": (r.low if shown else None), "worth": r.worth, "gain": r.gain},
                      # the page's chips and its Watch button (an item the bot can't name can't be watched)
                      "group": group_of(r.id), "named": r.name != prices.UNNAMED,
                      **_gain(r.gain, r.pct)} for r in rows],
            "groups": groups, "worth_steps": holdings.worth_steps(),
            **base}


def hold_json(r: holdings.Row) -> dict:
    """A watch list row's position line (the viewer's OWN list only): {qty, paid_words, worth_words, gain_words,
    pct_words, up}, null where there is no figure."""
    return {"qty": r.qty, "paid_words": _m(r.paid_each), "worth_words": _m(r.worth), **_gain(r.gain, r.pct)}


async def _read_capped(request: Request) -> bytes | None:
    """The raw body, at most holdings.MAX_BODY bytes: a Content-Length over it (or not a number) refuses unread, and a
    stream that runs past it stops there. None = refused."""
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > holdings.MAX_BODY:
                return None
        except ValueError:
            return None
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > holdings.MAX_BODY:
            return None
    return bytes(buf)


def _accept(reg, uid: int, raw: bytes) -> holdings.Holdings:
    """json → holdings.parse → holdings.save (BLOCKING). Not JSON (or nested past the parser) → BAD_BODY; a refusal is a
    RegistryError carrying its sentence, never the input."""
    try:
        d = json.loads(raw)
    except (ValueError, RecursionError):
        raise RegistryError(holdings.BAD_BODY) from None
    h = holdings.parse(d, read_at=time.time())
    holdings.save(reg, uid, h)
    return h


def prices_meta(reg, owner: bool) -> dict:
    """/api/meta's `prices`: on (a house is picked on a version with auction houses), state, words for this reader, and
    `market` = the owner's picker is available here (the Config page shows the auction house card)."""
    state = discord_auctions.state(reg)
    return {"on": state != "off", "state": state, "words": prices.status_sentence(reg, owner), "market": auctions.available(reg)}


def install_prices_api(app: FastAPI, bot, *, who, body, need_owner, publish=None) -> None:
    def prices_updated(guild_key: str) -> None:
        if publish is not None:
            publish("prices", guild_key)  # a new price table: an open Professions page reloads

    hooks = discord_auctions.PRICE_LISTENERS
    hooks[:] = [f for f in hooks if getattr(f, "__name__", "") != prices_updated.__name__] + [prices_updated]  # one per process, the newest app wins

    @app.get("/api/prices/find")
    async def prices_find(request: Request, q: str = ""):
        """Every member: the items whose name holds every typed word, listed ones first; at most FIND_LIMIT rows."""
        v = await who(request)
        reg = v.reg
        if not reg.profile.auctions:
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        shown, total = prices.search(reg, q, FIND_LIMIT)
        owner = bool(v.owner)
        mine = set() if v.via == "mcp" else set(reg.watching(v.uid))  # a watch list is its member's own: never through MCP (C11)
        return {"q": q, "rows": [{"id": p.id, "name": p.name, "low_words": _low(p.low), "qty": p.qty, "words": prices.price_words(p),
                                  "watching": p.id in mine} for p in shown],
                "total": total, "words": prices.status_sentence(reg, owner),
                "more": prices.more_words(total - len(shown)) if shown and total > len(shown) else "",
                "message": "\n".join(prices.answer_lines(reg, shown, total, owner)) if q.strip() else ""}

    # ---- the member's own watch list and a watched item's history (price watch §4.2, §4.3): the session's own uid only
    def own_list(v) -> None:
        if not auctions.available(v.reg):  # the one gate Discord's /price uses too (the profile's `auctions:` and the keys)
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        if v.via == "mcp":
            raise HTTPException(403, OWN_LIST)

    def shown_now(reg) -> bool:
        return discord_auctions.state(reg) in ("fresh", "stale")

    def watch_rows(reg, uid: int, window: str = "24") -> list[dict]:
        """The viewer's OWN list (never the guild's: guild_rows). `window` = one of Movers' windows: how far back each row's
        small line and change go (unknown → RegistryError). Each row's `group` = Movers' item group (the list's item-type
        choice, 2026-11-15); a row whose item the viewer holds gains `hold` (hold_json, from their own kept read)."""
        if str(window) not in prices.WINDOWS:
            raise RegistryError(prices.NOT_A_WINDOW)
        _groups, group_of = prices.watch_groups(reg)
        watched = prices.watch_list(reg, uid)
        try:
            kept = holdings.load(reg, uid)
            held = ({r.id: hold_json(r) for r in holdings.view(reg, holdings.only(kept, (p.id for p in watched)))[0]}
                    if kept is not None else {})  # only the watched items are priced
        except Exception:  # noqa: BLE001 — the list shows without its holdings lines; nothing about them is logged
            log.error("holdings line failed")
            held = {}
        if not shown_now(reg):  # prices hidden (C16): the names alone
            rows = [{"id": p.id, "name": p.name, "low_words": "", "qty": 0, "words": "", "group": group_of(p.id)}
                    for p in watched]
        else:
            rows = [{"id": p.id, "name": p.name, "low_words": _low(p.low), "qty": p.qty, "words": prices.price_words(p),
                     "group": group_of(p.id),
                     "spark": prices.spark(reg, p.id, window=window)}  # the row's small line (BLOCKING: a history read each — callers use a thread)
                    for p in watched]
        for row in rows:
            if row["id"] in held:
                row["hold"] = held[row["id"]]
        return rows

    @app.get("/api/prices/watching")
    async def prices_watching(request: Request, window: str = "24"):
        """The viewer's own watch list, newest first: rows priced while prices show, else names alone (`shown` false)."""
        v = await who(request)
        own_list(v)
        reg = v.reg
        m = reg.members.get(v.uid)
        shown = shown_now(reg)
        checked, again = discord_auctions.checked_words(reg)
        try:
            rows = await asyncio.to_thread(watch_rows, reg, v.uid, window)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"rows": rows, "words": prices.status_sentence(reg, bool(v.owner)),
                "checked": checked, "again_in": again,
                # the list's choices (2026-11-15), Movers' own: how far back the small lines go, and the item groups
                "window": str(window), "windows": [{"id": k, "label": w[1]} for k, w in prices.WINDOWS.items()],
                "groups": prices.watch_groups(reg)[0],
                "shown": shown, "max": WATCH_MAX, "empty": prices.EMPTY_LIST_SITE if shown else prices.EMPTY_LIST_HIDDEN,
                "registered": m is not None and not m.test,
                "shared": reg.watch_shared(v.uid)}  # the member's own choice: their items count on the guild's list

    # ---- the member's own holdings (holdings spec): the session's uid only — no route takes a person — 403 from MCP and
    # 404 where the watch list is (own_list); nothing about them is logged, audited or written to an ops line
    def own_holdings(v) -> None:
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        if v.via == "mcp":
            raise HTTPException(403, holdings.OWN_HOLDINGS)

    def registered(reg, uid: int) -> bool:
        m = reg.members.get(uid)
        return m is not None and not m.test

    def read_mine(v) -> dict:
        return holdings_json(v.reg, holdings.load(v.reg, v.uid), owner=bool(v.owner), registered=registered(v.reg, v.uid))

    async def marked(request: Request):
        """body()'s marker and identity check without reading the body (a holdings post reads its own, capped)."""
        if request.headers.get("x-requested-with") != "oibot":
            raise HTTPException(403, "Missing request marker.")
        v = await who(request)
        own_holdings(v)
        return v

    def broke(what: str, sentence: str) -> JSONResponse:
        """An unexpected failure on a holdings route: a fixed log line (no identifier, no exception text, no traceback)
        and a fixed sentence — never the global handler, which logs the exception and tells the owner its text."""
        log.error("holdings %s failed", what)
        return JSONResponse({"error": sentence}, status_code=500)

    @app.get("/api/prices/holdings")
    async def prices_holdings(request: Request):
        """The viewer's own holdings: rows, totals and words (holdings_json); nothing kept → the empty state."""
        v = await who(request)
        own_holdings(v)
        try:
            return await asyncio.to_thread(read_mine, v)
        except Exception:  # noqa: BLE001 — see broke
            return broke("show", holdings.NOT_SHOWN)

    @app.post("/api/prices/holdings")
    async def prices_holdings_read(request: Request):
        """A read of the viewer's TSM file: the spec's JSON body, at most holdings.MAX_BODY bytes, checked whole and kept
        in place of the last read. {message, …the GET payload}; any refusal 400 {error} and nothing kept."""
        v = await marked(request)
        if not registered(v.reg, v.uid):
            return JSONResponse({"error": holdings.REGISTER_FIRST}, status_code=400)
        try:
            holdings.attempt(v.reg, v.uid)  # one read a minute, accepted or refused, before the body is read
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        try:
            raw = await _read_capped(request)
        except Exception:  # noqa: BLE001 — a dropped connection mid-read: quiet like every other failure here
            return broke("read", holdings.NOT_KEPT)
        if raw is None:
            return JSONResponse({"error": holdings.BAD_BODY}, status_code=400)
        try:
            h = await asyncio.to_thread(_accept, v.reg, v.uid, raw)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        except Exception:  # noqa: BLE001 — see broke: the body must reach no log and no DM
            return broke("read", holdings.NOT_KEPT)
        try:
            return {"message": holdings.read_message(len(h.items)), **await asyncio.to_thread(read_mine, v)}
        except Exception:  # noqa: BLE001 — kept, so the sentence says so
            return broke("show", holdings.KEPT_NOT_SHOWN)

    @app.delete("/api/prices/holdings")
    async def prices_holdings_remove(request: Request):
        """Remove my holdings: the viewer's kept read goes (the page showed `remove_confirm` first). {message, …the empty
        GET payload}; removing when nothing is kept says the same."""
        v = await marked(request)
        try:
            await asyncio.to_thread(holdings.remove, v.reg, v.uid)  # the one read a minute stays (remove's default)
        except Exception:  # noqa: BLE001 — see broke
            return broke("remove", holdings.NOT_REMOVED)
        try:
            return {"message": holdings.REMOVED, **await asyncio.to_thread(read_mine, v)}
        except Exception:  # noqa: BLE001 — removed, so the sentence says so
            return broke("show", holdings.REMOVED_NOT_SHOWN)

    def guild_rows(reg, window: str) -> list[dict]:
        """The guild's list: watch_rows' row + `watchers` / `watchers_words` — a count, never who, and never anyone's
        holdings (no `hold`; it reads no kept file) (BLOCKING, as watch_rows)."""
        if str(window) not in prices.WINDOWS:
            raise RegistryError(prices.NOT_A_WINDOW)
        _groups, group_of = prices.watch_groups(reg)
        shown = shown_now(reg)
        out = []
        for p, n in prices.guild_watch(reg):
            row = {"id": p.id, "name": p.name, "low_words": _low(p.low) if shown else "", "qty": p.qty if shown else 0,
                   "words": prices.price_words(p) if shown else "", "group": group_of(p.id),
                   "watchers": n, "watchers_words": prices.watchers_words(n)}
            if shown:
                row["spark"] = prices.spark(reg, p.id, window=window)
            out.append(row)
        return out

    @app.get("/api/prices/guild-watching")
    async def prices_guild_watching(request: Request, window: str = "24"):
        """Every member (the owner, 2026-11-15; site only, 403 from MCP as the other watch routes): the items the
        guild's members watch and how many watch each, the most watched first — never who watches what."""
        v = await who(request)
        own_list(v)
        reg = v.reg
        try:
            rows = await asyncio.to_thread(guild_rows, reg, window)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"rows": rows, "window": str(window), "shown": shown_now(reg), "empty": prices.GUILD_WATCH_EMPTY}

    @app.post("/api/prices/watch/share")
    async def prices_watch_share(request: Request):
        """`{on}` → the viewer's own items count on the guild's list (true) or are hidden from it (false). The sentence
        and the choice; a refusal 400 (no record). One quiet commit whose SAVE_LISTENERS publish `member`."""
        v, d = await body(request)
        own_list(v)
        on = d.get("on")
        if not isinstance(on, bool):
            return JSONResponse({"error": prices.NO_MATCH}, status_code=400)
        try:
            message = await asyncio.to_thread(prices.share_watch, v.reg, v.uid, on)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": message, "shared": v.reg.watch_shared(v.uid)}

    @app.post("/api/prices/watch")
    async def prices_watch(request: Request):
        """`{id, on: true}` → watch the item; `{id, on: false}` → stop. The sentence and the fresh list; a refusal 400."""
        v, d = await body(request)
        own_list(v)
        item, on = d.get("id"), d.get("on")
        if isinstance(item, bool) or not isinstance(item, int) or not isinstance(on, bool):
            return JSONResponse({"error": prices.NO_MATCH}, status_code=400)
        window = str(d.get("window") or "24")  # the list's time choice, so the fresh rows keep it
        if window not in prices.WINDOWS:
            return JSONResponse({"error": prices.NOT_A_WINDOW}, status_code=400)
        verb = prices.watch if on else prices.unwatch
        try:
            message = await asyncio.to_thread(verb, v.reg, v.uid, item)  # one quiet commit (C14); SAVE_LISTENERS → `member`
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": message, "rows": await asyncio.to_thread(watch_rows, v.reg, v.uid, window)}

    @app.get("/api/prices/history")
    async def prices_history(request: Request, id: str = "", span: str = "1"):  # noqa: A002 — the page's own word
        """An item's chart over one span and its history sentences (C5) — any item the bot can name, watched or not
        (the owner's decision 2026-11-14, replacing C6), and an item on the viewer's own list the bot can't name yet."""
        v = await who(request)
        own_list(v)
        reg = v.reg
        try:
            item = int(id)
        except ValueError:
            return JSONResponse({"error": prices.NO_MATCH}, status_code=400)
        if item not in prices.names(reg) and not prices.is_watching(reg, v.uid, item):
            return JSONResponse({"error": prices.NO_MATCH}, status_code=400)
        try:
            chart, sentences = await asyncio.to_thread(lambda: (prices.chart(reg, item, span), prices.history_sentences(reg, item)))
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"id": item, "name": prices.names(reg).get(item) or prices.UNNAMED,
                "spans": [{"id": k, "label": label} for k, (_days, label) in prices.SPANS.items()], **chart, "sentences": sentences,
                "used_in": prices.used_in_words(reg, item)}  # the recipes it is a reagent of, in one sentence ("" = none)

    @app.get("/api/prices/movers")
    async def prices_movers(request: Request, window: str = "24"):
        """Every member (an experiment, site only): the items whose lowest price now is well off their usual price over
        the window — dips and risers (prices.movers; one history read in a thread). An unknown window 400."""
        v = await who(request)
        reg = v.reg
        if not auctions.available(reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        try:
            return await asyncio.to_thread(prices.movers, reg, window)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    @app.get("/api/prices/bargains")
    async def prices_bargains(request: Request):
        """Every member (an experiment, site only): the materials far cheaper here than most, against the version's
        reference prices (prices.bargains; the kept file read in a thread). 404 without auction houses."""
        v = await who(request)
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        return await asyncio.to_thread(prices.bargains, v.reg)

    @app.get("/api/prices/prep")
    async def prices_prep(request: Request):
        """Every member (an experiment, site only): levelling-zone materials that end up in high-level consumables, and
        what is listed below a vendor's price (prices.prep, in a thread). 404 without auction houses."""
        v = await who(request)
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        return await asyncio.to_thread(prices.prep, v.reg)

    @app.get("/api/prices/writs")
    async def prices_writs(request: Request):
        """Every member (site only): each Craftsman's Writ with its price, the asked-for item's price and both together
        (prices.writs, in a thread). 404 without auction houses."""
        v = await who(request)
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        return {**await asyncio.to_thread(prices.writs, v.reg), "words": prices.page_status(v.reg, bool(v.owner))}  # a copy: the answer is cached

    @app.get("/api/prices/raid-mats")
    async def prices_raid_mats(request: Request):
        """Every member (site only): the materials raid consumables are made from, grouped, each with its price and how
        many are listed against the last 30 days (raid_mats.view, in a thread). 404 without auction houses."""
        v = await who(request)
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        return await asyncio.to_thread(raid_mats.view, v.reg)

    @app.get("/api/prices/weekly")
    async def prices_weekly(request: Request):
        """Every member (site only): the weekly raid-reset price cycle (price_cycle.view, in a thread: the first read of a
        price table works it out, a later table is worked out in the background). 404 without auction houses."""
        v = await who(request)
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        return await asyncio.to_thread(price_cycle.view, v.reg)

    @app.get("/api/prices/crates")
    async def prices_crates(request: Request):
        """Every member (site only): each Merchant's Favor crate with its price, its fills priced, what it pays and its
        cost per Favor (crates.view, in a thread). 404 without auction houses."""
        v = await who(request)
        if not auctions.available(v.reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)
        return {**await asyncio.to_thread(crates.view, v.reg), "words": prices.page_status(v.reg, bool(v.owner))}  # a copy: the answer is cached

    # ---- the guild's auction house: officers read, the owner picks / clears
    def market_state(v) -> dict:
        from ..consequences import market_clear_consequence

        reg = v.reg
        m = reg.config.market
        selected = None if m is None else {"house_id": m.house_id, "ruleset_id": m.ruleset_id, "name": m.name, "faction": m.faction,
                                           "picked_by": m.picked_by, "picked_label": reg.local12(m.picked_at, "%a %d %b %Y")}
        return {"selected": selected, "words": reg.market_words(), "clear_sentences": market_clear_consequence(reg) if m is not None else [],
                "prices": prices.status_sentence(reg, bool(v.owner)), "rev": reg.config_rev("settings"), "owner": bool(v.owner)}

    def market_or_404(reg) -> None:
        if not auctions.available(reg):
            raise HTTPException(404, auctions.NO_AUCTIONS_WORDS)

    def choice_json(reg, c: discord_auctions.Choice) -> dict:
        return {"house_id": c.house.id, "name": c.house.name, "listings": c.listings, "listings_words": prices.listings_words(c.listings),
                "samples": [{"id": i, "name": name, "low_words": words} for i, name, words in prices.sample_rows(reg, c)]}

    @app.get("/api/admin/market")
    async def market_get(request: Request):
        """Officers read, the owner edits: the auction house the guild's prices come from (or what is missing)."""
        v = await who(request)
        if not (v.officer or v.owner):
            raise HTTPException(403, "Officers only.")
        market_or_404(v.reg)
        return market_state(v)

    @app.post("/api/admin/market")
    async def market_set(request: Request):
        """Owner: `{choices: true}` → the houses to pick from; `{house_id, ruleset_id, preview: true}` → the sentences;
        `{house_id, ruleset_id, rev}` → picked; `{clear: true, preview?, rev?}` → prices off. One audit line per write."""
        from ..armory import ArmoryError
        from ..consequences import market_clear_consequence, market_consequence
        from .api_armory import armory_error_response

        v, d = await body(request)
        need_owner(v)  # the owner (or a host superuser): owner rights come from the id, not the officer roles
        reg = v.reg
        market_or_404(reg)
        preview = bool(d.get("preview"))
        writes = not preview and not d.get("choices")
        if writes and v.via == "mcp" and not getattr(v, "actor", None):
            raise HTTPException(403, MARKET_ACTOR)
        rev = d.get("rev") or None
        if d.get("choices"):
            try:
                got = await discord_auctions.house_choices(bot, reg)
            except ArmoryError as e:
                return armory_error_response(e)  # down / keys refused → 503, as the guild link answers
            except RegistryError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            ruleset = got[0].ruleset_id if got else None
            return {"choices": [choice_json(reg, c) for c in got], "ruleset_id": ruleset, "words": prices.choices_words(got)}
        if d.get("clear"):
            if preview:
                if reg.config.market is None:
                    return JSONResponse({"error": "No auction house is picked for this guild."}, status_code=400)
                return {"preview": True, "sentences": market_clear_consequence(reg), "rev": reg.config_rev("settings")}
            old = reg.config.market
            try:
                await asyncio.to_thread(lambda: reg.clear_market(v.name, by_id=v.uid, rev=rev))
            except ConfigChanged as e:
                return JSONResponse({"error": str(e)}, status_code=409)
            except RegistryError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            await ops_mod.audited(bot.ops, reg, v.name, f"turned prices off (the auction house was the {old.name})", via=v.via, by_id=v.uid)
            return {"message": "Prices are off.", **market_state(v)}
        try:
            house_id, ruleset_id = int(d.get("house_id")), int(d.get("ruleset_id"))
        except (TypeError, ValueError):
            return JSONResponse({"error": discord_auctions.NOT_A_CHOICE}, status_code=400)
        try:
            house = await discord_auctions.pick_house(bot, reg, house_id, ruleset_id)
        except ArmoryError as e:
            return armory_error_response(e)
        except discord_auctions.HousesChanged as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        if preview:
            return {"preview": True, "sentences": market_consequence(reg, house), "rev": reg.config_rev("settings")}
        before = reg.config.market
        try:
            said = await asyncio.to_thread(lambda: reg.set_market(house, ruleset_id, v.name, by_id=v.uid, rev=rev))
        except ConfigChanged as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        if reg.config.market is before:  # the house already picked: nothing was written, nothing to audit or read
            return {"message": said[:1].upper() + said[1:] + ".", **market_state(v)}
        await ops_mod.audited(bot.ops, reg, v.name, f"picked the {house.name} as the guild's auction house", via=v.via, by_id=v.uid)
        await discord_auctions.refresh_soon(bot, reg)
        return {"message": said[:1].upper() + said[1:] + ".", **market_state(v)}
