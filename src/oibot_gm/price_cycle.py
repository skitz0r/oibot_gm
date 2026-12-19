"""The weekly raid-reset price cycle (the owner, 2026-12-16; the Prices page's Weekly cycle tab, 2026-12-17): which items get
cheap late in the lockout and dear from the first raid night, and what buying before a reset and selling after it made.

Two halves in one file:
- THE ANALYSIS, standard library only and importing nothing of the bot at the top, so scripts/weekly_cycle.py loads this
  file by path and runs it on a copy of a history file anywhere. It opens one price_history file READ-ONLY (its own SQL
  over `changes` / `unread` / `meta`). How it decides (all of it in `score`, PURE):
  1. each item's lowest price becomes one value per BUCKET (2 h): the time-weighted middle value, so a listing that
     undercuts for ten minutes doesn't count; a bucket mostly unlisted or unread holds nothing.
  2. the TREND is taken out: log price less its 7-day centred mean (any 7 days hold one whole week, so the mean
     carries no weekly shape). The last 3.5 days have no centred week: the trend there is carried on in a straight line
     from the last two that do (`edge`).
  3. a TRADE per reset: buy in the BUY window (the 48 h before the reset), sell in the SELL window (reset + 10 h to
     + 65 h: Tuesday evening to Thursday night for a Tuesday 7 AM reset). `swing` = the detrended gap, `net` = what
     the raw prices paid after the auction house's cut.
  4. an item is WEEKLY when every scored trade's swing is ≥ MIN_SWING (one in WEAK_EVERY may fall short) and the windows do no better slid to another
     weekday (`shift`: the same trade moved by −3 … +3 days; a real reset pattern is best at 0); it is a FLIP when
     every scored trade also paid after the cut.
  The feed has lowest price and quantity listed only (no sales, no depth): a list of candidates, never advice.
- THE TAB (`view`, BLOCKING: the route runs it in a thread): the last WEEKS resets of the guild's selected house, the raid
  consumables and their materials (raid_mats.yaml) judged, the week's shape for consumables / materials / everything, and
  the rows. The bot's own modules are imported inside the functions that need them."""

import math
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BUCKET_H = 2
READ_CHUNK = 20_000  # history rows per query: the file is locked only while one chunk is read
WEEK_H = 168
BUY = (-48, 0)  # hours from the reset
SELL = (10, 65)
CUT = 0.05  # the auction house's share of a sale (holdings.DEFAULT_CUT)
MIN_SWING = 0.08  # the detrended gap a scored trade must show
WEAK_EVERY = 4  # one scored trade in this many may swing under MIN_SWING (the owner, 2026-12-18: four resets, one soft)
MIN_COVER = 0.5  # of a window's buckets that must hold a price (the newest sell window: PARTIAL_COVER)
PARTIAL_COVER = 0.25
MIN_QTY = 50  # middle quantity listed
MIN_PRICE = 100  # copper
MIN_LISTED = 0.9  # of the scored span's buckets
SHIFTS = (-3, -2, -1, 0, 1, 2, 3)  # days
PHASE_H = 6  # the folded week's bin
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass
class Trade:
    reset: datetime
    buy: float | None = None  # raw middle price in the window, copper
    sell: float | None = None
    swing: float | None = None  # detrended, as a ratio − 1
    partial: bool = False  # the sell window isn't over yet
    cut: float = CUT

    @property
    def net(self) -> float | None:
        if not self.buy or self.sell is None:
            return None
        return self.sell * (1 - self.cut) / self.buy - 1


@dataclass
class Result:
    item: int
    price: float  # middle price over the scored span
    qty: float
    trades: list[Trade]
    shift: dict[int, float]  # days moved → mean detrended swing
    fold: list[float | None]  # mean detrended value per PHASE_H bin of the week, from the reset
    repeat: float | None  # how alike two weeks' folds are (correlation, −1 … 1)
    weekly: bool = False
    flip: bool = False
    edge: bool = False  # a scored trade leans on the carried-on trend
    best: tuple[int, int] | None = None  # the fold's own cheapest and dearest 24 h (bins)
    tags: set[str] = field(default_factory=set)

    @property
    def scored(self) -> list[Trade]:
        return [t for t in self.trades if t.swing is not None]

    @property
    def worst_net(self) -> float:
        nets = [t.net for t in self.scored if t.net is not None]
        return min(nets) if nets else float("-inf")

    @property
    def mean_swing(self) -> float:
        s = [t.swing for t in self.scored]
        return sum(s) / len(s) if s else float("-inf")


def weighted_median(pairs: list[tuple[float, float]]) -> float:
    """The value at half the weight: (value, weight) pairs."""
    pairs = sorted(pairs)
    half = sum(w for _, w in pairs) / 2
    run = 0.0
    for v, w in pairs:
        run += w
        if run >= half:
            return v
    return pairs[-1][0]


def bucketed(rows, carried, start: int, stop: int, unread=(), bucket_s: int = BUCKET_H * 3600):
    """One item's (at, low, qty) change rows → ([price | None], [qty | None]) per bucket of [start, stop).
    `carried` = (low, qty) standing at `start` or None. A bucket listed or read for under half its length holds None."""
    n = (stop - start) // bucket_s
    segs: list[list[tuple[float, float, float]]] = [[] for _ in range(n)]
    cur = carried
    at = start
    for t, low, qty in list(rows) + [(stop, None, None)]:
        t = min(max(t, start), stop)
        if cur and cur[0] is not None and t > at:
            b = (at - start) // bucket_s
            while at < t:
                edge = min(t, start + (b + 1) * bucket_s)
                segs[b].append((cur[0], cur[1] or 0, edge - at))
                at = edge
                b += 1
        at = t
        cur = (low, qty)
    lost = [0] * n
    for a, z in unread:
        a, z = max(a, start), min(z, stop)
        b = (a - start) // bucket_s if a < z else n
        while a < z and b < n:
            edge = min(z, start + (b + 1) * bucket_s)
            lost[b] += edge - a
            a = edge
            b += 1
    prices: list[float | None] = []
    qtys: list[float | None] = []
    for b in range(n):
        held = sum(w for _, _, w in segs[b])
        if held < bucket_s / 2 or lost[b] > bucket_s / 2:
            prices.append(None)
            qtys.append(None)
            continue
        prices.append(weighted_median([(p, w) for p, _, w in segs[b]]))
        qtys.append(sum(q * w for _, q, w in segs[b]) / held)
    return prices, qtys


def trend(logs: list[float | None], week: int) -> tuple[list[float | None], int]:
    """Each bucket's 7-day centred mean of the log price (None with under 70 % of the week held) and the index from which
    it is carried on in a straight line (len(logs) when nothing is)."""
    n = len(logs)
    half = week // 2
    pre = [0.0]
    cnt = [0]
    for v in logs:
        pre.append(pre[-1] + (v or 0.0))
        cnt.append(cnt[-1] + (v is not None))
    out: list[float | None] = [None] * n
    last = None
    for i in range(half, n - half + 1):
        a, z = i - half, i + half
        if i < n and cnt[z] - cnt[a] >= 0.7 * week:
            out[i] = (pre[z] - pre[a]) / (cnt[z] - cnt[a])
            last = i
    edge = n
    if last is not None and last < n - 1:
        back = last - half
        slope = (out[last] - out[back]) / half if back >= 0 and out[back] is not None else 0.0
        edge = last + 1
        for i in range(edge, n):
            out[i] = out[last] + slope * (i - last)
    return out, edge


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return (sum(vals) / len(vals), len(vals)) if vals else (None, 0)


def _corr(a: list[float | None], b: list[float | None]) -> float | None:
    xs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if len(xs) < 8:
        return None
    mx = sum(x for x, _ in xs) / len(xs)
    my = sum(y for _, y in xs) / len(xs)
    sx = math.sqrt(sum((x - mx) ** 2 for x, _ in xs))
    sy = math.sqrt(sum((y - my) ** 2 for _, y in xs))
    if not sx or not sy:
        return None
    return sum((x - mx) * (y - my) for x, y in xs) / (sx * sy)


def score(item: int, prices, qtys, start: datetime, resets: list[datetime], score_from: datetime,
          bucket_h: int = BUCKET_H, *, cut: float = CUT, min_qty: float | None = None,
          min_price: float | None = None) -> Result | None:
    """Judge one item's bucketed prices (bucket 0 starts at `start`). `resets` = every reset inside the span;
    only trades whose BUY window opens at or after `score_from` decide weekly / flip. None = too thin to judge."""
    n = len(prices)
    per = lambda h: int(round(h / bucket_h))  # noqa: E731
    idx = lambda t: int((t - start).total_seconds() // (bucket_h * 3600))  # noqa: E731
    first = max(0, idx(score_from))
    span = prices[first:]
    held = [p for p in span if p is not None]
    if not span or len(held) < MIN_LISTED * len(span):
        return None
    price = statistics.median(held)
    qty = statistics.median(q for q in qtys[first:] if q is not None)
    if price < (MIN_PRICE if min_price is None else min_price) or qty < (MIN_QTY if min_qty is None else min_qty):
        return None
    logs = [math.log(p) if p else None for p in prices]
    base, edge_at = trend(logs, per(WEEK_H))
    resid = [(v - b) if v is not None and b is not None else None for v, b in zip(logs, base)]

    def window(reset: datetime, hours: tuple[int, int], shift_days: int = 0):
        a = idx(reset) + per(hours[0] + 24 * shift_days)
        z = idx(reset) + per(hours[1] + 24 * shift_days)
        want = z - a
        a, z = max(a, 0), min(z, n)
        return a, z, want

    def trade(reset: datetime, shift_days: int = 0) -> tuple[Trade, bool]:
        t = Trade(reset, cut=cut)
        ba, bz, bwant = window(reset, BUY, shift_days)
        sa, sz, swant = window(reset, SELL, shift_days)
        if bz <= ba or sz <= sa:
            return t, False
        buy_r, nb = _mean(resid[ba:bz])
        sell_r, ns = _mean(resid[sa:sz])
        t.partial = sz - sa < swant
        if nb < MIN_COVER * bwant or ns < (PARTIAL_COVER if t.partial else MIN_COVER) * swant:
            return t, False
        t.buy = statistics.median(p for p in prices[ba:bz] if p is not None)
        t.sell = statistics.median(p for p in prices[sa:sz] if p is not None)
        t.swing = math.exp(sell_r - buy_r) - 1
        return t, sz > edge_at

    counted = [r for r in resets if r + timedelta(hours=BUY[0]) >= score_from]
    trades, edge = [], False
    for r in counted:
        t, e = trade(r)
        trades.append(t)
        edge = edge or (e and t.swing is not None)
    shift = {}
    for d in SHIFTS:
        got = [trade(r, d)[0].swing for r in counted]
        got = [g for g in got if g is not None]
        if got:
            shift[d] = sum(got) / len(got)

    bins = WEEK_H // PHASE_H
    weeks: dict[int, list[list[float]]] = {}
    r0 = idx(resets[0]) if resets else 0
    for i in range(first, n):
        if resid[i] is None:
            continue
        k, off = divmod(i - r0, per(WEEK_H))
        weeks.setdefault(k, [[] for _ in range(bins)])[off * bucket_h // PHASE_H].append(resid[i])
    folds = {k: [_mean(b)[0] for b in w] for k, w in weeks.items()}
    fold = [_mean([f[b] for f in folds.values()])[0] for b in range(bins)]
    full = sorted(k for k, f in folds.items() if sum(v is not None for v in f) >= 0.8 * bins)
    repeat = _corr(folds[full[-2]], folds[full[-1]]) if len(full) >= 2 else None

    res = Result(item, price, qty, trades, shift, fold, repeat, edge=edge)
    day = 24 // PHASE_H
    if all(v is not None for v in fold):
        means = [sum(fold[(b + j) % bins] for j in range(day)) / day for b in range(bins)]
        lo = min(range(bins), key=means.__getitem__)
        hi = max(range(1, 4 * day + 1), key=lambda j: means[(lo + j) % bins])  # sold within four days of the buy
        res.best = (lo, (lo + hi) % bins)
    res.weekly, res.flip = judge(res.scored, shift)
    return res


def judge(done: list[Trade], shift: dict[int, float]) -> tuple[bool, bool]:
    """(weekly, flip) of an item's scored trades (PURE). Weekly: at least two, each swung ≥ MIN_SWING but WEAK_EVERY's
    allowance (one soft reset in four, the owner 2026-12-18), and no other weekday did better (`shift`). Flip: weekly, and
    every trade paid after the cut, the soft one too."""
    weak = sum(t.swing < MIN_SWING for t in done)
    if len(done) < 2 or weak > len(done) // WEAK_EVERY:
        return False, False
    weekly = bool(shift) and shift.get(0, -1) >= max(shift.values()) - 0.02
    return weekly, weekly and all(t.net is not None and t.net > 0 for t in done)


# ── reading ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def resets_between(start: datetime, stop: datetime, weekday: int, hour: int, tz: ZoneInfo) -> list[datetime]:
    t = start.astimezone(tz).replace(hour=hour, minute=0, second=0, microsecond=0)
    while t.weekday() != weekday or t < start:
        t += timedelta(days=1)
    out = []
    while t < stop:
        out.append(t.astimezone(UTC))
        t = (t + timedelta(days=7)).replace(hour=hour)
    return out


def read(db: Path, start: datetime, stop: datetime):
    """Yield (item, prices, qtys) for every item with a row, from a history file opened read-only."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    try:
        s, z = int(start.timestamp()), int(stop.timestamp())
        unread = con.execute("SELECT start, stop FROM unread WHERE stop > ? AND start < ?", (s, z)).fetchall()
        carried = {i: (low, qty) for i, _, low, qty in
                   con.execute("SELECT item, MAX(at), low, qty FROM changes WHERE at <= ? GROUP BY item", (s,))}
        item, rows, seen = None, [], set()
        for i, at, low, qty in _changes(con, s, z):
            if i != item:
                if item is not None:
                    yield item, *bucketed(rows, carried.get(item), s, z, unread)
                    seen.add(item)
                item, rows = i, []
            rows.append((at, low, qty))
        if item is not None:
            yield item, *bucketed(rows, carried.get(item), s, z, unread)
            seen.add(item)
        for i, c in carried.items():
            if i not in seen and c[0] is not None:
                yield i, *bucketed([], c, s, z, unread)
    finally:
        con.close()


def _changes(con: sqlite3.Connection, s: int, z: int):
    """Every change with s < at < z, by item then time, READ_CHUNK rows per query. Each query is read whole before a
    row is handed on, so the file is share-locked only while a chunk is read: a record or the fold writing the same
    file (5 s busy wait) never waits on the seconds the caller spends working rows out (the startup fold, 2026-12-19)."""
    after = (-1, 0)
    while True:
        chunk = con.execute("SELECT item, at, low, qty FROM changes WHERE (item, at) > (?, ?) AND +at > ? AND +at < ?"
                            " ORDER BY item, at LIMIT ?", (*after, s, z, READ_CHUNK)).fetchall()  # +at: walk the key in order
        yield from chunk
        if len(chunk) < READ_CHUNK:
            return
        after = chunk[-1][:2]


def last_at(db: Path) -> datetime:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    try:
        (t,) = con.execute("SELECT last_at FROM meta").fetchone()
        return datetime.fromtimestamp(t, UTC)
    finally:
        con.close()



def basket(results: list[Result], least: int = 3) -> list[float | None]:
    """The middle of the items' folded weeks, bin by bin (None where fewer than `least` hold a value)."""
    bins = WEEK_H // PHASE_H
    out = []
    for b in range(bins):
        vals = [r.fold[b] for r in results if r.fold[b] is not None]
        out.append(statistics.median(vals) if len(vals) >= least else None)
    return out




def first_at(db: Path) -> datetime:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    try:
        (t,) = con.execute("SELECT first_at FROM meta").fetchone()
        return datetime.fromtimestamp(t, UTC)
    finally:
        con.close()


def floor_bucket(t: datetime) -> datetime:
    t = t.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    return t - timedelta(hours=t.hour % BUCKET_H)


# ── the tab ──────────────────────────────────────────────────────────────────────────────────────────────────────────

WEEKS = 4  # the resets the tab judges: the newest whose sell window has begun and up to three before it
BINS = WEEK_H // PHASE_H  # the week's shape: one value per 6 h from the reset
BAND = 24 // PHASE_H  # the chart's Buy and Sell bands: the cheapest and the dearest 24 h of the consumables' week
NEED_WORDS = "Weekly prices need two raid resets of kept prices first."
NO_RESET_WORDS = "This game version has no weekly reset on record."
GROUPS = (("consumables", "Raid consumables"), ("materials", "Their materials"), ("everything", "Everything listed"))

_VIEW: dict[str, tuple] = {}  # guild key -> (stamp, answer)
_BUSY: set[str] = set()  # guild keys being worked out in the background
_FIRST: dict = {}  # guild key -> the lock a first read (nothing answered yet) works it out under
_LOCK = __import__("threading").Lock()


def reset_rule(reg) -> tuple[int, int, ZoneInfo] | None:
    """(weekday Mon = 0, hour, zone) of the weekly reset in the guild's region (integrations.yaml `auctions.weekly_reset`,
    'Tue 07:00 America/Los_Angeles'); None when the version names none."""
    a = reg.profile.auctions or {}
    region = str((reg.profile.armory or {}).get("region") or "us")
    rule = (a.get("weekly_reset") or {}).get(region)
    if not rule:
        return None
    day, clock, zone = str(rule).split()
    return DAYS.index(day), int(clock.split(":")[0]), ZoneInfo(zone)


def _pct(v: float | None) -> float | None:
    return None if v is None else round((math.exp(v) - 1) * 100, 1)


def _words(ratio: float) -> tuple[str, bool | None]:
    from .prices import _change_words

    p = round(ratio * 100)
    return _change_words(p), (None if p == 0 else p > 0)


def _days(last: datetime, tz: ZoneInfo) -> list[dict]:
    """The week's calendar days in the guild's zone: [{from_hours, to_hours, label 'Tue'}] from the reset, cut at a week."""
    local = last.astimezone(tz)
    out, a = [], 0.0
    d = local.date()
    while a < WEEK_H:
        d += timedelta(days=1)
        z = min(WEEK_H, (datetime(d.year, d.month, d.day, tzinfo=tz) - local).total_seconds() / 3600)
        out.append({"from_hours": round(a, 2), "to_hours": round(z, 2), "label": DAYS[(d.weekday() - 1) % 7]})
        a = z
    return out


def _band(vals: list[float | None], dear: bool) -> int | None:
    """The bin that starts the cheapest (dearest) BAND bins of the week; None with a gap."""
    if any(v is None for v in vals):
        return None
    means = [sum(vals[(b + j) % BINS] for j in range(BAND)) / BAND for b in range(BINS)]
    return (max if dear else min)(range(BINS), key=means.__getitem__)


def _compute(reg, key, db: Path, cut: float) -> dict:
    from . import discord_auctions, prices
    from .auctions import money
    from .constants import fmt12

    rule = reset_rule(reg)
    out = {"ready": True, "none_words": "", "week": None, "columns": [], "every": [], "some": []}
    if rule is None:
        return {**out, "none_words": NO_RESET_WORDS}
    weekday, hour, tz = rule
    stop = floor_bucket(last_at(db))
    kept = first_at(db)
    half = timedelta(hours=WEEK_H / 2)
    # a reset counts once its sell window has begun and its buy window has a centred week before it
    usable = [r for r in resets_between(kept, stop, weekday, hour, tz)
              if r + timedelta(hours=BUY[0]) - half >= kept and r + timedelta(hours=SELL[0]) <= stop]
    counted = usable[-WEEKS:]
    if len(counted) < 2:
        return {**out, "none_words": NEED_WORDS}
    score_from = counted[0] + timedelta(hours=BUY[0])
    start = floor_bucket(score_from - timedelta(days=8))
    resets = resets_between(start, stop, weekday, hour, tz)
    rm = reg.profile.raid_mats
    consumables = set(rm.consumables)
    materials = {i for g in rm.groups for i, _n in g.items} - consumables
    results: list[Result] = []
    for item, ps, qs in read(db, start, stop):
        r = score(item, ps, qs, start, resets, score_from, cut=cut)
        if r is not None:
            results.append(r)
    seeded = [r for r in results if r.item in consumables or r.item in materials]
    shape = {"consumables": basket([r for r in results if r.item in consumables], 1),
             "materials": basket([r for r in results if r.item in materials], 1), "everything": basket(results, 1)}
    main = shape["consumables"] if all(v is not None for v in shape["consumables"]) else shape["materials"]

    last = max(r for r in resets if r <= stop)  # the reset the week is read from
    now_h = (stop - last).total_seconds() / 3600

    def next_at(b: int) -> datetime:
        t = last + timedelta(hours=b * PHASE_H)
        return t + timedelta(days=7) if t < stop else t

    def tile(b: int | None) -> dict | None:
        if b is None or main[b] is None:
            return None
        words, up = _words(math.exp(main[b]) - 1)
        return {"when_words": reg.local12(next_at(b)), "change_words": words, "up": up}

    vals = [v for v in main if v is not None]
    lo = min(range(BINS), key=lambda b: main[b] if main[b] is not None else math.inf) if vals else None
    hi = max(range(BINS), key=lambda b: main[b] if main[b] is not None else -math.inf) if vals else None
    nb = int(now_h // PHASE_H) % BINS
    now_words, now_up = _words(math.exp(main[nb]) - 1) if main[nb] is not None else ("", None)
    buy, sell = _band(main, False), _band(main, True)
    out["week"] = {
        "from": int(last.timestamp()), "bin_hours": PHASE_H, "now_hours": round(now_h, 1),
        "days": _days(last, tz),
        "series": [{"key": k, "label": lab, "values": [_pct(v) for v in shape[k]]} for k, lab in GROUPS],
        "buy": None if buy is None else {"from_hours": buy * PHASE_H, "to_hours": (buy + BAND) * PHASE_H},
        "sell": None if sell is None else {"from_hours": sell * PHASE_H, "to_hours": (sell + BAND) * PHASE_H},
        "cheapest": tile(lo), "dearest": tile(hi),
        "now": {"when_words": reg.local12(stop), "change_words": now_words, "up": now_up},
        "resets_words": f"{len(counted)} resets read",
    }
    out["columns"] = [{"at": int(r.timestamp()), "label": reg.day_label(r.astimezone(tz).date().isoformat()),
                       "so_far": r + timedelta(hours=SELL[1]) > stop} for r in counted]

    t = discord_auctions.table(reg)
    known = prices.names(reg)
    names = {**{i: n for g in rm.groups for i, n in g.items}, **rm.consumables}

    def clock(b: int) -> str:
        return fmt12(last + timedelta(hours=b * PHASE_H), "%a %I:%M %p")

    def row(r: Result) -> dict:
        p = t.prices.get(r.item) if t else None
        by = {tr.reset: tr for tr in r.trades}
        made, trades = [], []
        for c in counted:
            tr = by.get(c)
            if tr is None or tr.swing is None or tr.net is None:
                made.append(None)
                continue
            words, up = _words(tr.net)
            made.append({"change_words": words, "up": up})
            trades.append({"label": reg.day_label(c.astimezone(tz).date().isoformat()), "so_far": tr.partial,
                           "bought_words": money(round(tr.buy)), "sold_words": money(round(tr.sell)),
                           "change_words": words, "up": up})
        return {"id": r.item, "name": known.get(r.item, names.get(r.item, str(r.item))),
                "kind": "consumable" if r.item in consumables else "material",
                "low_words": money(p.low) if p and p.low is not None else "", "qty": p.qty if p else 0,
                "made": made, "trades": trades, "week": [_pct(v) for v in r.fold],
                "cheapest_words": clock(r.best[0]) if r.best else "", "dearest_words": clock(r.best[1]) if r.best else ""}

    every = sorted((r for r in seeded if r.flip), key=lambda r: r.worst_net, reverse=True)
    some = sorted((r for r in seeded if r.weekly and not r.flip), key=lambda r: r.mean_swing, reverse=True)
    out["every"] = [row(r) for r in every]
    out["some"] = [row(r) for r in some]
    return out


def view(reg, *, wait: bool = True) -> dict:
    """The Weekly cycle tab: {ready, none_words, week, columns, every, some}.
    week = {from (the reset the week is read from, epoch s), bin_hours, now_hours, days [{from_hours, to_hours, label}]
    (each calendar day in the guild's zone), series [{key consumables | materials | everything, label, values [BINS % against the trend,
    None = a gap]}], buy / sell ({from_hours, to_hours} of the consumables' cheapest / dearest 24 h, or None), cheapest /
    dearest / now ({when_words, change_words, up}), resets_words} or None; columns = the judged resets [{at, label,
    so_far}] oldest first; every = raid consumables and materials whose every judged reset paid after the cut (best worst
    week first), some = those that swing every week but lost after the cut at least once; a row {id, name, kind
    consumable | material, low_words / qty (now), made [{change_words, up} | None per column], trades [{label, so_far,
    bought_words, sold_words, change_words, up}], week [BINS %], cheapest_words / dearest_words (its own, 'Sat 1:00 AM')}.
    Not ready while prices are hidden. Worked out at most once per price table: a newer table answers the last one at
    once and works the new one out in the background (`wait` False never waits for the first either)."""
    from . import discord_auctions, holdings, price_history, prices

    empty = {"ready": False, "none_words": "", "week": None, "columns": [], "every": [], "some": []}
    t = discord_auctions.table(reg)
    key = discord_auctions.history_key(reg)
    if t is None or key is None or not prices._shown(reg):
        return empty
    db = price_history.path(key)
    if not db.exists():
        return {**empty, "ready": True, "none_words": NEED_WORDS}
    stamp = (t.at, str(db))
    hit = _VIEW.get(reg.key)
    if hit is not None and hit[0] == stamp:
        return hit[1]

    def work() -> dict:
        with _LOCK:
            first = _FIRST.setdefault(reg.key, __import__("threading").Lock())
        with first:  # one working out at a time per guild: a read that waits takes the answer a running one leaves
            done = _VIEW.get(reg.key)
            if done is not None and done[0] == stamp:
                return done[1]
            try:
                ans = _compute(reg, key, db, holdings.cut(reg))
            except (sqlite3.Error, OSError, TypeError, ValueError):
                __import__("logging").getLogger(__name__).warning("weekly cycle: history unreadable", exc_info=True)
                ans = {**empty, "ready": True, "none_words": NEED_WORDS}
            _VIEW[reg.key] = (stamp, ans)
            return ans

    if hit is None and wait:  # several first reads after a restart work it out once (or wait for `warm`'s)
        return work()
    with _LOCK:
        if reg.key in _BUSY:
            return hit[1] if hit else empty
        _BUSY.add(reg.key)

    def background() -> None:
        try:
            work()
        finally:
            with _LOCK:
                _BUSY.discard(reg.key)

    __import__("threading").Thread(target=background, name="weekly-cycle", daemon=True).start()
    return hit[1] if hit else empty


def warm(reg) -> None:
    """auctions_tick's hook, every minute: work the tab out in the background whenever its price table is new (after a
    restart too), so the first person to open it does not wait the ten seconds it takes. Never blocks."""
    try:
        view(reg, wait=False)
    except Exception:  # noqa: BLE001 — a warm only logs; the tab's own read reports
        __import__("logging").getLogger(__name__).warning("weekly cycle: warm failed", exc_info=True)


def reset() -> None:
    _VIEW.clear()
