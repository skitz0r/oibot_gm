"""The Prices page's Raid mats pane (the owner, 2026-12-15): every material raid consumables are made from, grouped as the
version's raid_mats.yaml lists them, with its lowest price and how many are listed now, both against the usual over the
last 30 days, and a line of each over those 30 days. Reads only: the price table and the kept price history.

BLOCKING (reads the history file): callers run `view` in a thread."""
from __future__ import annotations

import logging
import statistics
from datetime import datetime, timedelta

from . import discord_auctions, price_history, prices
from .auctions import money

log = logging.getLogger(__name__)

DAYS = 30  # the usual and the lines cover the last 30 days
STEP = timedelta(hours=6)  # one point of a line per 6 hours (120 over 30 days)
SAMPLE = timedelta(hours=1)  # the usual = the middle of the hourly values
DEPTH = 4  # crafted steps walked from a consumable down to what it is made of
NAMES = 3  # consumables named under a material
NONE_WORDS = "This game version has no raid mats on record."

_USES: dict[int, dict[int, list[str]]] = {}  # id(profile) -> {material id: consumable names}
_VIEW: dict[str, tuple] = {}  # guild key -> (stamp, answer)


def _transmute(r) -> bool:
    return "transmut" in (r.category or "").casefold() or r.name.casefold().startswith("transmute")


def uses(profile) -> dict[int, list[str]]:
    """{material id: the raid_mats.yaml consumables it goes into, A to Z}: each consumable's recipe in the version's
    recipe list, walked through every reagent another recipe makes (never a transmute: an item only a transmute makes is
    a material of its own) down to what no recipe makes. Worked out once per profile."""
    hit = _USES.get(id(profile))
    if hit is not None:
        return hit
    making: dict[int, list] = {}
    for r in profile.recipes.values():
        if r.makes and not _transmute(r):
            making.setdefault(int(r.makes["id"]), []).append(r)
    out: dict[int, set[str]] = {}

    def walk(item: int, top: str, depth: int, seen: frozenset) -> None:
        rs = making.get(item) if depth < DEPTH else None
        if not rs or item in seen:
            out.setdefault(item, set()).add(top)
            return
        for r in rs:
            for x in r.reagents:
                walk(int(x["id"]), top, depth + 1, seen | {item})

    for cid, name in profile.raid_mats.consumables.items():
        for r in making.get(cid, ()):
            for x in r.reagents:
                walk(int(x["id"]), name, 1, frozenset({cid}))
    done = {k: sorted(v, key=str.casefold) for k, v in out.items()}
    _USES[id(profile)] = done
    return done


def _sampled(pts: list, since: datetime, until: datetime, step: timedelta, field: str) -> list[tuple[int, int | None]]:
    """The value in effect at since, since + step, … until (carried forward from the kept changes; None = nothing
    listed or not read then)."""
    out, i, cur, t = [], 0, None, since
    while t <= until:
        while i < len(pts) and pts[i].at <= t:
            cur = None if pts[i].unread else getattr(pts[i], field)
            i += 1
        out.append((int(t.timestamp()), cur))
        t += step
    return out


def _change(now: int | None, usual: float | None) -> tuple[str, bool | None]:
    if now is None or not usual:
        return "", None
    pct = round((now - usual) * 100 / usual)
    return prices._change_words(pct), (None if pct == 0 else pct > 0)


def _row(key, item: int, name: str, low: int | None, qty: int, goes: list[str], since: datetime, until: datetime) -> dict:
    row = {"id": item, "name": name, "low": low, "low_words": money(low) if low is not None else "", "qty": qty,
           "usual": None, "usual_words": "", "change_words": "", "up": None,
           "usual_qty": None, "qty_change_words": "", "qty_up": None,
           "uses_words": ", ".join(goes[:NAMES]), "price": None, "listed": None}
    if key is None:
        return row
    try:
        pts = price_history.points(key, item, since, until)
    except price_history.HistoryError:
        log.warning("price history unreadable for %s", key, exc_info=True)
        return row
    if not pts:
        return row
    lows = [v for _t, v in _sampled(pts, since, until, SAMPLE, "low") if v is not None]
    qtys = [v for _t, v in _sampled(pts, since, until, SAMPLE, "qty") if v is not None]
    usual = statistics.median(lows) if lows else None
    usual_qty = statistics.median(qtys) if qtys else None
    row["usual"] = round(usual) if usual is not None else None
    row["usual_words"] = money(round(usual)) if usual is not None else ""
    row["change_words"], row["up"] = _change(low, usual)
    row["usual_qty"] = round(usual_qty) if usual_qty is not None else None
    row["qty_change_words"], row["qty_up"] = _change(qty if low is not None else None, usual_qty)
    a, b = int(since.timestamp()), int(until.timestamp())
    if lows:
        row["price"] = {"since": a, "until": b, "points": [[t, v] for t, v in _sampled(pts, since, until, STEP, "low")],
                        "change_words": row["change_words"], "up": row["up"]}
    if qtys:
        row["listed"] = {"since": a, "until": b, "points": [[t, v] for t, v in _sampled(pts, since, until, STEP, "qty")],
                         "change_words": row["qty_change_words"], "up": None}
    return row


def view(reg, *, now: datetime | None = None) -> dict:
    """The pane: {ready, groups [{name, rows}], none_words}. A row {id, name (the bot's name for the item, else the
    file's), low / low_words / qty (now; None / "" / 0 = none listed), usual / usual_words (the middle of the hourly
    lowest prices over the last DAYS days; None / "" = no history), change_words / up (now against the usual: '+12%',
    up True risen / False fallen / None neither or no figure), usual_qty / qty_change_words / qty_up (the same for how
    many are listed), uses_words (the first NAMES consumables it goes into, "" for one bought ready-made), price / listed
    (a PriceSpark-shaped line of the lowest price / how many were listed over the DAYS days, one point per STEP; None =
    nothing to draw)}. Not ready (no groups) while prices are hidden. Answered once per price table."""
    rm = reg.profile.raid_mats
    out = {"ready": False, "groups": [], "none_words": NONE_WORDS}
    t = discord_auctions.table(reg)
    if t is None or not prices._shown(reg):
        return out
    known = prices.names(reg)
    stamp = (t.at, id(t.prices), id(rm), len(known))
    hit = _VIEW.get(reg.key)
    if hit is not None and hit[0] == stamp and now is None:
        return hit[1]
    until = now or discord_auctions._now()
    since = until - timedelta(days=DAYS)
    key = discord_auctions.history_key(reg)
    if key is not None:
        try:
            kept = price_history.kept_since(key)
        except price_history.HistoryError:
            kept = None
        if kept is not None and kept > since:
            since = min(kept, until)
    goes = uses(reg.profile)
    groups = []
    for g in rm.groups:
        rows = []
        for item, name in g.items:
            p = t.prices.get(item)
            rows.append(_row(key, item, known.get(item, name), p.low if p else None, p.qty if p else 0,
                             [] if g.bought else goes.get(item, []), since, until))
        groups.append({"name": g.name, "rows": rows})
    out = {"ready": True, "groups": groups, "none_words": NONE_WORDS}
    if now is None:
        _VIEW[reg.key] = (stamp, out)
    return out


def reset() -> None:
    _USES.clear()
    _VIEW.clear()


__all__ = ["view", "uses", "reset", "NONE_WORDS", "DAYS", "STEP"]
