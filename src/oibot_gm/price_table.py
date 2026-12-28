"""The Prices page's one table (the owner, 2026-12-28; before it Movers, Bargains, Prep, Raid mats and Weekly cycle each had
a card of its own): WHICH items (`sets`) against WHAT (`SHOWS`: their own usual price over a window, the version's
reference economy, a vendor's price, the weekly raid reset). One reader for all of it, every figure and sentence the
server's words, so the page composes none.

- `view` = the table: a set, a comparison, a window, an order, the first `limit` rows.
- `search` = the same rows for a typed name, the best match first; the set and the comparison don't apply.
- `rows` = the same rows for a list of ids (the watched items' cards).
- `facts` = an opened row: the price against each usual, the reference economy and a vendor; what it goes into; what the
  weekly flip paid.
- `weekdays` = the usual price by day of the week, for the raid sets.

BLOCKING (the price history file, the reference file, the weekly cycle): callers use a thread. An item's usual prices are
read once per price table and auction house (`_usuals`)."""
from __future__ import annotations

import logging
import statistics
import threading
from datetime import datetime, timedelta

from . import discord_auctions, price_cycle, price_history, price_reference, prices, raid_mats
from .auctions import money

log = logging.getLogger(__name__)

WINDOWS: dict[str, tuple[timedelta, str, str]] = {"24": (timedelta(hours=24), "24 hours", "24 hour"),
                                                  "168": (timedelta(days=7), "7 days", "7 day"),
                                                  "720": (timedelta(days=30), "30 days", "30 day")}
"""The table's comparison windows: the key a page sends → (how long, the switch's label, 'against its … usual')."""
WINDOW = "168"
SHOWS = (("all", "All"), ("dropped", "Dropped"), ("rising", "Rising"), ("classic", "Cheap for {ref}"), ("vendor", "Below vendor"),
         ("flips", "Weekly flips"))
SORTS = ("name", "now", "change", "figure", "listed")
PAGE = 25  # rows shown at first, and more with each "Show more"
MAX_ROWS = 2000
FIND = 25  # items a search shows
STEP = timedelta(hours=12)  # one point of a row's 30-day line
MIN_PCT = 10  # a price this far from its usual is tinted, and counts as dropped or rising
MIN_PRICE = 100  # copper: an item under one silver, usually or now, is neither (a few copper tripling is noise)
MIN_QTY = price_history.MOVE_MIN_QTY
READ_ITEMS = 500  # items whose history is read in one go
NAMES = 6  # items named under "Goes into"; the rest are counted

REF_MIN = 100  # copper: a material under one silver in the reference economy is not compared
REF_MIN_SOLD = 1.0  # … nor one that sells less than once a day there (its price there is one seller's)
REF_MIN_GAP = 2.0  # "Cheap for …" = at least this many times cheaper than most materials, against its reference price
REF_MIN_ITEMS = 20  # fewer materials compared than this is no "most"
REF_STALE = timedelta(days=7)  # a reference copy older than this is not compared

NOT_A_SET = "That isn't one of the item lists."
NOT_A_SHOW = "That isn't one of the comparisons."
NOT_A_WINDOW = "That isn't one of the windows."
NOT_A_SORT = "That isn't one of the columns."
NONE_LISTED = "None listed"
NO_WATCHED = "You aren't watching any items. Press the star beside an item to keep its price here."
NOTHING_LISTED = "Nothing is listed on the guild's auction house right now."

_USUALS: dict[tuple, tuple] = {}  # auction house → (the price table's time, {item: price_history.Usual | None})
_USUALS_LOCK = threading.Lock()
_GAPS: dict[str, tuple] = {}  # guild key → (what it was computed from, ({item: gap}, why there are none))
_LEVELING: dict[str, tuple] = {}  # guild key → (what it was computed from, {item})


def reset() -> None:
    _USUALS.clear()
    _GAPS.clear()
    _LEVELING.clear()


# ------------------------------------------------------------------ which items


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name.casefold())


def sets(reg) -> list[dict]:
    """The Items menu: [{id, name, group}], `group` = the heading it stands under. The raid lists come from the version's
    raid_mats.yaml, the item types from Blizzard's item classes; a version without one has no such entries."""
    out = [{"id": "all", "name": "Everything", "group": ""}]
    rm = reg.profile.raid_mats
    if rm.consumables:
        out.append({"id": "raid-consumables", "name": "Raid consumables", "group": "Raids"})
    if rm.groups:
        out.append({"id": "raid-materials", "name": "Raid materials", "group": "Raids"})
        out += [{"id": f"raid-{_slug(g.name)}", "name": g.name, "group": "Raid materials"} for g in rm.groups]
    out += [{"id": f"type-{g['id']}", "name": g["name"], "group": "Item types"} for g in prices.watch_groups(reg)[0] if g["id"] != "all"]
    if (reg.profile.auctions or {}).get("prep"):
        out.append({"id": "leveling", "name": "Leveling materials", "group": "Item types"})
    return [*out, {"id": "watching", "name": "Your watch list", "group": "Watched"}, {"id": "guild", "name": "Guild watch list", "group": "Watched"}]


def first_set(reg) -> str:
    return "raid-consumables" if reg.profile.raid_mats.consumables else "all"


_NOBODY = {"raid-consumables": "No raid consumable", "raid-materials": "No raid material", "leveling": "No leveling material",
           "watching": "Nothing you watch", "guild": "Nothing the guild watches", "all": "No item"}


def _items(reg, which: str, uid: int | None) -> list[int]:
    """The set's item ids, in its own order (a watch list newest first, the guild's most watched first). A raid list and
    a watch list hold their items listed or not; the others hold what is listed now."""
    rm = reg.profile.raid_mats
    if which == "raid-consumables":
        return [int(i) for i in rm.consumables]
    if which == "raid-materials":
        return list(dict.fromkeys(int(i) for g in rm.groups for i, _n in g.items))
    if which == "watching":
        return [int(i) for i in reg.watching(uid)] if uid is not None else []
    if which == "guild":
        return [p.id for p, _n in prices.guild_watch(reg)]
    for g in rm.groups:
        if which == f"raid-{_slug(g.name)}":
            return [int(i) for i, _n in g.items]
    t, known = discord_auctions.table(reg), prices.names(reg)
    if which == "leveling":
        return [i for i in t.prices if i in leveling(reg)]
    if which == "all":
        return [i for i in t.prices if i in known]
    _groups, of = prices.watch_groups(reg)
    return [i for i in t.prices if i in known and of(i) == which.removeprefix("type-")]


def leveling(reg) -> set[int]:
    """The materials from levelling zones that end up in high-level consumables: a recipe's reagent of the materials
    group, of an item level inside the profile's `auctions.prep.material_levels`, that no vendor sells (`vendor_sold`)
    and that — directly or through what is crafted from it — goes into an `end_classes` item of level `end_level` or
    more. No list of "the right" consumables: the recipe list and Blizzard's item levels decide."""
    cfg = (reg.profile.auctions or {}).get("prep") or {}
    if not cfg:
        return set()
    stamp = (prices._GEN, len(prices.names(reg)), len(prices.kinds(reg)), len(prices.levels(reg)))
    hit = _LEVELING.get(reg.key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    classes = prices.kinds(reg)
    _rows, materials, group_of = prices._grouper(reg)
    lo, hi = (int(x) for x in cfg["material_levels"])
    end_level, end_classes = int(cfg["end_level"]), {str(c) for c in cfg.get("end_classes") or []}
    vendor_sold = {int(i) for i in (cfg.get("vendor_sold") or {})}
    used_by: dict[int, set[int]] = {}
    for r in reg.profile.recipes.values():
        if r.makes:
            for x in r.reagents:
                used_by.setdefault(int(x["id"]), set()).add(int(r.makes["id"]))

    def is_end(item: int) -> bool:
        held = reg.profile.item_facts.get(item)
        cls = held[3] if held is not None else (classes.get(item) or "")
        f = prices.item_fact(reg, item)
        return cls in end_classes and f is not None and max(f[0], f[1]) >= end_level

    def reaches(item: int) -> bool:
        seen, todo = {item}, [item]
        while todo:
            for made in used_by.get(todo.pop(), ()):
                if made not in seen:
                    if is_end(made):
                        return True
                    seen.add(made)
                    todo.append(made)
        return False

    out = set()
    for item in used_by:
        f = prices.item_fact(reg, item)
        if (f is not None and item not in vendor_sold and lo <= f[0] <= hi and materials is not None
                and group_of(item) == materials and reaches(item)):
            out.add(item)
    _LEVELING[reg.key] = (stamp, out)
    return out


# ------------------------------------------------------------------ against what


def reference_name(reg) -> str:
    return str(((reg.profile.auctions or {}).get("reference") or {}).get("name") or "")


def _gaps(reg, now: datetime) -> tuple[dict[int, float], str]:
    """Each compared material's gap: how many times cheaper it is here than most materials are, against the version's
    reference economy (integrations.yaml `auctions.reference`; for forever, TradeSkillMaster's Classic region values,
    read daily — price_reference). A new economy holds less coin, so nearly everything is cheaper here: an item's ratio
    (its lowest price here ÷ its price there) says something only against the MIDDLE ratio. Compared: the materials
    group, named, ≥ MIN_QTY listed here, ≥ REF_MIN there and selling ≥ REF_MIN_SOLD a day there. → (the gaps, a sentence
    when there are none to compare). Worked out once per price table and reference copy."""
    name = reference_name(reg)
    dest = discord_auctions.reference_path(reg)
    t = discord_auctions.table(reg)
    if not name or dest is None or t is None:
        return {}, ""
    ref = price_reference.load(dest)
    if ref is None:
        return {}, f"The bot hasn't read {name} prices yet. It reads them once a day."
    if now - ref.read_at > REF_STALE:
        return {}, f"The bot's {name} prices are too old to compare. It last read them {reg.local12(ref.read_at)}."
    known = prices.names(reg)
    stamp = (t.at, id(t.prices), ref.read_at, prices._GEN, len(known), len(prices.kinds(reg)))
    hit = _GAPS.get(reg.key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    _rows, materials, group_of = prices._grouper(reg)
    ratios = {}
    for item, p in t.prices.items():
        there = ref.values.get(item)
        if (there is not None and item in known and p.qty >= MIN_QTY and p.low > 0 and there[0] >= REF_MIN and there[1] >= REF_MIN_SOLD
                and materials is not None and group_of(item) == materials):
            ratios[item] = p.low / there[0]
    if len(ratios) < REF_MIN_ITEMS:
        out = ({}, f"Too few materials are listed here to compare with {name} yet.")
    else:
        typical = statistics.median(ratios.values())
        out = ({i: typical / r for i, r in ratios.items()}, "")
    _GAPS[reg.key] = (stamp, out)
    return out


def _times(gap: float) -> str:
    return f"{gap:.0f}×" if gap >= 10 else f"{gap:.1f}×"


def gap_words(gap: float) -> str:
    """'5.1× cheaper than most' / '1.8× dearer than most' / 'Like most'."""
    if gap >= 1.1:
        return f"{_times(gap)} cheaper than most"
    return f"{_times(1 / gap)} dearer than most" if gap <= 1 / 1.1 else "Like most"


def flip_days(reg) -> tuple[str, str] | None:
    """The weekly flip's buying and selling days in the guild's region, 'Sun–Mon' and 'Tue–Thu' (price_cycle's windows
    around the version's raid reset); None when the version has no weekly reset."""
    rule = price_cycle.reset_rule(reg)
    if rule is None:
        return None

    def days(hours: tuple[int, int]) -> str:
        first = rule[0] * 24 + rule[1] + hours[0]
        last = rule[0] * 24 + rule[1] + hours[1] - 8  # a window that ends in the small hours or at the reset ended the day before
        a, z = (price_cycle.DAYS[(h // 24) % 7] for h in (first, last))
        return a if a == z else f"{a}–{z}"

    return days(price_cycle.BUY), days(price_cycle.SELL)


def _usuals(reg, ids, now: datetime) -> dict:
    """{item: price_history.Usual} of the items that have a kept history: each read once per price table and auction house
    (a page's reloads and the next guild on the house read nothing). {} when the file can't be read."""
    key, t = discord_auctions.history_key(reg), discord_auctions.table(reg)
    if key is None or t is None:
        return {}
    ids = list(dict.fromkeys(ids))
    out: dict = {}
    for at in range(0, len(ids), READ_ITEMS):  # the lock goes between two parts: a short list never waits for all of Everything
        some = ids[at:at + READ_ITEMS]
        with _USUALS_LOCK:
            hit = _USUALS.get(key)
            if hit is None or hit[0] < t.at:
                hit = _USUALS[key] = (t.at, {})
            kept = hit[1]
            ask = [i for i in some if i not in kept]
            if ask:
                try:
                    got = price_history.usuals(key, ask, [w[0] for w in WINDOWS.values()], STEP, now)
                except price_history.HistoryError:
                    log.warning("price history unreadable for %s", key, exc_info=True)
                    return out
                kept.update({i: got.get(i) for i in ask})
            out.update({i: kept[i] for i in some if kept.get(i) is not None})
    return out


# ------------------------------------------------------------------ a row


def _change(low: int | None, usual: int | None) -> dict:
    """The price now against a usual one: {change_words '−40%' | '', tone 'cheap' | 'dear' | ''} — a tone from MIN_PCT on."""
    if low is None or not usual:
        return {"change_words": "", "tone": ""}
    pct = prices._pct(usual, low)
    return {"change_words": prices._change_words(pct), "tone": "" if abs(pct) < MIN_PCT else "cheap" if pct < 0 else "dear"}


def _name(reg, item: int) -> str:
    rm = reg.profile.raid_mats
    return prices.names(reg).get(item) or rm.consumables.get(item) or prices.UNNAMED


def _row(reg, item: int, usual, window: str) -> dict:
    p = discord_auctions.price_of(reg, item)
    low, qty = (p.low, p.qty) if p else (None, 0)
    row = {"id": item, "name": _name(reg, item), "low_words": money(low) if low is not None else NONE_LISTED, "qty": qty,
           "listed_words": f"{qty:,}" if qty else "", "last_words": "", "spark": None, "figure_words": "", "second_words": "",
           "watchers_words": "", **_change(low, usual.prices[list(WINDOWS).index(window)] if usual else None)}
    if usual is not None:
        if low is None and usual.last is not None:
            row["last_words"] = f"Last {money(usual.last[0])}, {reg.local12(usual.last[1], '%a %d %b')}"
        line = [[t, v] for t, v in usual.line]
        if any(v is not None for _t, v in line):
            line[-1][1] = low  # the line ends at what the row prints
            row["spark"] = {"since": line[0][0], "until": line[-1][0], "points": line}
    return row


def rows(reg, ids, window: str = WINDOW, *, now: datetime | None = None) -> list[dict]:
    """The table's rows for these items, in this order: {id, name, low_words ('None listed'), qty, listed_words, last_words
    (nothing listed now: 'Last 17g 51s, Mon 14 Dec'), change_words / tone (against its usual over the window), spark (its
    lowest price over 30 days, a PriceSpark), figure_words / second_words (the comparison's own columns), watchers_words}.
    While prices are hidden: names alone."""
    ids = list(ids)
    if not prices._shown(reg):
        return [{"id": i, "name": _name(reg, i), "low_words": "", "qty": 0, "listed_words": "", "last_words": "", "change_words": "",
                 "tone": "", "spark": None, "figure_words": "", "second_words": "", "watchers_words": ""} for i in ids]
    known = _usuals(reg, ids, now or discord_auctions._now())
    return [_row(reg, i, known.get(i), window) for i in ids]


# ------------------------------------------------------------------ the table


def _none_words(reg, which: str, show: str, window: str) -> str:
    """What an empty list says: the item list and the comparison by name."""
    who = _NOBODY.get(which) or f"Nothing in {next(s['name'] for s in sets(reg) if s['id'] == which)}"
    if show in ("dropped", "rising"):
        return f"{who} is {MIN_PCT}% or more {'under' if show == 'dropped' else 'over'} its {WINDOWS[window][2]} price."
    if show == "classic":
        return f"{who} is far cheaper here than its {reference_name(reg)} price suggests."
    if show == "vendor":
        return f"{who} is listed for less than a vendor pays."
    if show == "flips":
        return f"{who} usually makes money when bought before the raid reset and sold after it."
    return {"watching": NO_WATCHED, "guild": prices.GUILD_WATCH_EMPTY}.get(which, NOTHING_LISTED)


def shows(reg) -> list[dict]:
    """The Show row's choices on this version: no reference economy, no vendor prices or no weekly reset, no such choice."""
    has = {"classic": bool(reference_name(reg)), "vendor": bool((reg.profile.auctions or {}).get("prep")),
           "flips": bool(reg.profile.raid_mats.consumables) and price_cycle.reset_rule(reg) is not None}
    return [{"id": k, "label": label.format(ref=reference_name(reg))} for k, label in SHOWS if has.get(k, True)]


def view(reg, which: str, show: str = "all", window: str = WINDOW, *, uid: int | None = None, sort: str = "", down: bool = False,
         limit: int = PAGE, now: datetime | None = None) -> dict:
    """The table: {ready (prices show), sets, shows, windows, items / show / window (what it answers), columns {change |
    figure, second: headings}, sort / down (the order it is in; "" = the watch lists' own), rows (the first `limit`),
    total, none_words (why it is empty), elsewhere (how many Everything has when this list has none), since_words (the
    kept history is younger than the window)}. `which` "" = first_set. A figure's order puts items nobody lists, and for
    the usual price thin or penny listings (MIN_QTY, MIN_PRICE), after the rest: one seller's wishful price tops nothing.
    Refusals (an unknown choice) are RegistryError."""
    from .registry import RegistryError

    which = which or first_set(reg)
    choices, comparisons = sets(reg), shows(reg)
    if which not in {s["id"] for s in choices}:
        raise RegistryError(NOT_A_SET)
    if show not in {s["id"] for s in comparisons}:
        raise RegistryError(NOT_A_SHOW)
    if window not in WINDOWS:
        raise RegistryError(NOT_A_WINDOW)
    if sort and sort not in SORTS:
        raise RegistryError(NOT_A_SORT)
    change = f"Against {WINDOWS[window][2]} usual"
    ref, flip = reference_name(reg), flip_days(reg)
    columns = {"classic": {"figure": f"Against {ref}", "second": ""}, "vendor": {"figure": "Gain on each", "second": "A vendor pays"},
               "flips": {"figure": f"Buy {flip[0]}, sell {flip[1]}" if flip else "", "second": "Weeks it paid"}}.get(show, {"figure": "", "second": ""})
    out = {"ready": False, "sets": choices, "shows": comparisons, "windows": [{"id": k, "label": w[1]} for k, w in WINDOWS.items()],
           "items": which, "show": show, "window": window, "columns": {"change": change, **columns}, "sort": sort, "down": bool(down),
           "rows": [], "total": 0, "page": PAGE, "none_words": "", "elsewhere": 0, "since_words": ""}
    if not prices._shown(reg):
        return out
    now = now or discord_auctions._now()
    out["ready"] = True
    ids = _items(reg, which, uid)
    t = discord_auctions.table(reg)
    price = {i: t.prices[i].low for i in ids if i in t.prices}
    at = list(WINDOWS).index(window)
    figure: dict[int, float] = {}  # what the comparison's column sorts by
    words: dict[int, tuple[str, str]] = {}

    def compared(among) -> list[int]:
        """The items of `among` this comparison lists, with their figures."""
        if show == "classic":
            gaps, _why = _gaps(reg, now)
            got = [i for i in among if gaps.get(i, 0) >= REF_MIN_GAP]
            figure.update({i: gaps[i] for i in got})
            words.update({i: (gap_words(gaps[i]), "") for i in got})
            return got
        if show == "vendor":
            got = []
            for i in among:
                f, p = prices.item_fact(reg, i), t.prices.get(i)
                if f is not None and p is not None and p.low > 0 and f[2] > p.low:
                    got.append(i)
                    figure[i] = f[2] - p.low
                    words[i] = (f"+{money(f[2] - p.low)}", money(f[2]))
            return got
        if show == "flips":
            flips = price_cycle.view(reg)["flips"]
            got = [i for i in among if i in flips and flips[i].weekly and flips[i].usual > 0]
            figure.update({i: flips[i].usual for i in got})
            words.update({i: (prices._change_words(round(flips[i].usual * 100)), flips[i].paid_words) for i in got})
            return got
        return list(among)

    ids = compared(ids)
    moved: dict[int, int] = {}  # each item's change in percent, of those listed enough to say something
    if show in ("all", "dropped", "rising"):
        usual = _usuals(reg, ids, now)
        for i, u in usual.items():
            low, was = price.get(i), u.prices[at]
            if low is not None and was and t.prices[i].qty >= MIN_QTY and min(low, was) >= MIN_PRICE:
                moved[i] = prices._pct(was, low)
        if show != "all":
            ids = [i for i in ids if i in moved and (moved[i] <= -MIN_PCT if show == "dropped" else moved[i] >= MIN_PCT)]
    if not sort and which not in ("watching", "guild") or not sort and show != "all":
        sort, down = ("figure", True) if show in ("classic", "vendor", "flips") else ("change", show == "rising")
    if sort:
        named = {i: _name(reg, i).casefold() for i in ids}
        by = {"name": named, "now": price, "change": moved, "figure": figure, "listed": {i: t.prices[i].qty for i in price}}[sort]
        have, rest = [i for i in ids if i in by], [i for i in ids if i not in by]
        have.sort(key=lambda i: named[i])
        have.sort(key=lambda i: by[i], reverse=down)
        ids = [*have, *sorted(rest, key=lambda i: (i not in price, named[i]))]
    out.update(sort=sort, down=bool(down), total=len(ids), rows=rows(reg, ids[:max(1, min(int(limit), MAX_ROWS))], window, now=now))
    for r in out["rows"]:
        r["figure_words"], r["second_words"] = words.get(r["id"], ("", ""))
    if which == "guild":
        count = {p.id: n for p, n in prices.guild_watch(reg)}
        for r in out["rows"]:
            r["watchers_words"] = prices.watchers_words(count[r["id"]])
    kept = _kept_since(reg)
    if show in ("all", "dropped", "rising") and (kept is None or kept > now - WINDOWS[window][0]):
        out["since_words"] = f"The bot has kept prices since {reg.local12(kept)}." if kept is not None else prices.NO_HISTORY_YET
    if not ids:
        why = _gaps(reg, now)[1] if show == "classic" else price_cycle.view(reg)["none_words"] if show == "flips" else ""
        out["none_words"] = why or _none_words(reg, which, show, window)
        if show in ("classic", "vendor", "flips") and which != "all" and not why:
            out["elsewhere"] = len(compared(_items(reg, "all", uid)))
    return out


def _kept_since(reg) -> datetime | None:
    key = discord_auctions.history_key(reg)
    try:
        return price_history.kept_since(key) if key is not None else None
    except price_history.HistoryError:
        return None


def search(reg, text: str, *, now: datetime | None = None) -> dict:
    """The page's search: {q, rows, more ('And 3 more items match.'), none_words}, the best match first — the whole name,
    then a name that starts with what was typed, then the rest; listed items before the others each time (prices.search)."""
    typed = " ".join(str(text or "").casefold().split())
    found, total = prices.search(reg, typed, limit=100_000)

    def rank(p) -> int:
        name = p.name.casefold()
        return 0 if name == typed else 1 if name.startswith(typed) else 2

    found = sorted(found, key=rank)[:FIND]
    return {"q": text, "rows": rows(reg, [p.id for p in found], now=now),
            "more": prices.more_words(total - len(found)) if total > len(found) else "",
            "none_words": f"No item the bot has seen has “{str(text).strip()}” in its name." if typed and not found else ""}


# ------------------------------------------------------------------ an opened row


def facts(reg, item: int, *, now: datetime | None = None) -> dict:
    """An opened row's facts: {against [{label, words, change_words, tone}], uses_words (what it goes into, names alone),
    flip {label, words} | None}. A line without a figure is left out, never a dash. {} while prices are hidden."""
    if not prices._shown(reg):
        return {"against": [], "uses_words": "", "flip": None}
    now = now or discord_auctions._now()
    p = discord_auctions.price_of(reg, item)
    low = p.low if p else None
    u = _usuals(reg, [item], now).get(item)
    against = []
    if u is not None:
        for label, was in (("Yesterday", u.day_ago), ("Usual over 7 days", u.prices[1]), ("Usual over 30 days", u.prices[2])):
            if was:
                against.append({"label": label, "words": money(was), **_change(low, was)})
    gap = _gaps(reg, now)[0].get(item)
    if gap:
        against.append({"label": reference_name(reg), "words": gap_words(gap), "change_words": "", "tone": ""})
    fact = prices.item_fact(reg, item)
    if fact is not None and fact[2]:
        against.append({"label": "A vendor pays", "words": money(fact[2]), "change_words": "", "tone": ""})
    if u is not None and u.qty:
        against.append({"label": "Usually listed", "words": f"{u.qty:,}", "change_words": "", "tone": ""})
    goes = raid_mats.uses(reg.profile).get(item) or prices._uses(reg).get(item) or []
    more = len(goes) - NAMES
    days, flip = flip_days(reg), price_cycle.view(reg, wait=False)["flips"].get(item)
    return {"against": against, "uses_words": ", ".join(goes[:NAMES]) + (f" and {more} more" if more > 0 else ""),
            "flip": {"label": f"Weekly flip, buy {days[0]} and sell {days[1]}",
                     "words": f"Paid {flip.paid_words}, usually {prices._change_words(round(flip.usual * 100))}"} if flip and days else None}


# ------------------------------------------------------------------ the week


def weekdays(reg, which: str) -> dict:
    """The usual price by day of the week of a raid set (its consumables or its materials): {name, days [{label 'Mon', words
    '−11%', pct, mark 'cheapest' | 'dearest' | '', today}] Monday first}; no days for another set, or without two resets of
    kept prices. Each day = the mean of the week's 6-hour steps that fall on it, in the guild's region's zone, against the
    items' own trend (price_cycle)."""
    raid = {f"raid-{_slug(g.name)}" for g in reg.profile.raid_mats.groups} | {"raid-materials"}
    key = "consumables" if which == "raid-consumables" else "materials" if which in raid else ""
    out = {"name": {"consumables": "Raid consumables", "materials": "Raid materials"}.get(key, ""), "days": []}
    week = price_cycle.view(reg)["week"] if key else None
    if not week:
        return out
    values = next(s["values"] for s in week["series"] if s["key"] == key)
    if any(v is None for v in values):
        return out
    zone = price_cycle.reset_rule(reg)[2]
    first = datetime.fromtimestamp(week["from"], zone)
    by: dict[int, list[float]] = {}
    for i, v in enumerate(values):
        by.setdefault((first + timedelta(hours=(i + 0.5) * week["bin_hours"])).weekday(), []).append(v)
    means = [sum(by[d]) / len(by[d]) for d in range(7)]
    today = datetime.fromtimestamp(week["now"], zone).weekday()
    marks = {min(range(7), key=means.__getitem__): "cheapest", max(range(7), key=means.__getitem__): "dearest"}
    out["days"] = [{"label": price_cycle.DAYS[d], "words": prices._change_words(round(means[d])), "pct": round(means[d], 1),
                    "mark": marks.get(d, ""), "today": d == today} for d in range(7)]
    return out


__all__ = ["view", "search", "rows", "facts", "weekdays", "sets", "shows", "leveling", "flip_days", "reset", "WINDOWS", "WINDOW", "SHOWS", "PAGE",
           "NOT_A_SET", "NOT_A_SHOW", "NOT_A_WINDOW", "NOT_A_SORT", "NONE_LISTED", "NO_WATCHED"]
