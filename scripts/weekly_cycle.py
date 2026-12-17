"""Exploration (the owner, 2026-12-16): which auction items follow the weekly raid reset — cheap late in the lockout,
dear from the first raid night — and would have paid to buy before the reset and sell after it.

Reads one kept price history (price_history.py's SQLite file, opened READ-ONLY) and prints a report. Standard library
only, so it runs anywhere the file is:

    python scripts/weekly_cycle.py out/auctions/history/<house>.db --seed profiles/forever/raid_mats.yaml \
        --names out/auctions/items.json --score-from 2026-12-02

How it decides (all of it in `score`, PURE):
  1. each item's lowest price becomes one value per BUCKET (2 h): the time-weighted middle value, so a listing that
     undercuts for ten minutes doesn't count; a bucket mostly unlisted or unread holds nothing.
  2. the TREND is taken out: log price less its 7-day centred mean (any 7 days hold one whole week, so the mean
     carries no weekly shape). The last 3.5 days have no centred week: the trend there is carried on in a straight line
     from the last two that do (`edge`).
  3. a TRADE per reset: buy in the BUY window (the 48 h before the reset), sell in the SELL window (reset + 10 h to
     + 65 h: Tuesday evening to Thursday night for a Tuesday 7 AM reset). `swing` = the detrended gap, `net` = what
     the raw prices paid after the auction house's cut.
  4. an item is WEEKLY when every scored trade's swing is ≥ MIN_SWING and the windows do no better slid to another
     weekday (`shift`: the same trade moved by −3 … +3 days; a real reset pattern is best at 0); it is a FLIP when
     every scored trade also paid after the cut.
The feed has lowest price and quantity listed only — no sales, no depth — and two or three resets are a small sample:
the report is a list of candidates, never advice."""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BUCKET_H = 2
WEEK_H = 168
BUY = (-48, 0)  # hours from the reset
SELL = (10, 65)
CUT = 0.05  # the auction house's share of a sale (holdings.DEFAULT_CUT)
MIN_SWING = 0.08  # the detrended gap every scored trade must show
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

    @property
    def net(self) -> float | None:
        if not self.buy or self.sell is None:
            return None
        return self.sell * (1 - CUT) / self.buy - 1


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
          bucket_h: int = BUCKET_H) -> Result | None:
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
    if price < MIN_PRICE or qty < MIN_QTY:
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
        t = Trade(reset)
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
    done = res.scored
    if len(done) >= 2 and all(t.swing >= MIN_SWING for t in done):
        res.weekly = bool(shift) and shift.get(0, -1) >= max(shift.values()) - 0.02
        res.flip = res.weekly and all(t.net is not None and t.net > 0 for t in done)
    return res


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
        cur = con.execute("SELECT item, at, low, qty FROM changes WHERE at > ? AND at < ? ORDER BY item, at", (s, z))
        item, rows, seen = None, [], set()
        for i, at, low, qty in cur:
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


def last_at(db: Path) -> datetime:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    try:
        (t,) = con.execute("SELECT last_at FROM meta").fetchone()
        return datetime.fromtimestamp(t, UTC)
    finally:
        con.close()


_ROW = re.compile(r"\{id:\s*(\d+),\s*name:\s*(\"[^\"]*\"|[^}]*)\}")


def seed(path: Path) -> tuple[dict[int, str], dict[int, str]]:
    """raid_mats.yaml → ({id: 'consumable' | 'mat'}, {id: name}); read by pattern (no YAML library here)."""
    tags, names = {}, {}
    part = "consumable"
    for line in path.read_text().splitlines():
        if line.startswith("groups:"):
            part = "mat"
        m = _ROW.search(line)
        if m and not line.lstrip().startswith("#"):
            tags[int(m[1])] = part
            names[int(m[1])] = m[2].strip().strip('"')
    return tags, names


def load_names(path: Path) -> dict[int, str]:
    raw = json.loads(path.read_text())
    raw = raw.get("names", raw) if isinstance(raw, dict) else {}
    out = {}
    for k, v in raw.items():
        if str(k).isdigit():
            out[int(k)] = v if isinstance(v, str) else str((v or {}).get("name", k))
    return out


# ── the report ───────────────────────────────────────────────────────────────────────────────────────────────────────

def money(c: float) -> str:
    c = int(round(c))
    g, s, k = c // 10000, c // 100 % 100, c % 100
    return f"{g}g{s:02d}" if g else (f"{s}s{k:02d}" if s else f"{k}c")


def pct(v: float | None) -> str:
    return "   . " if v is None else f"{v * 100:+5.0f}"


def bin_label(b: int, reset_local: datetime) -> str:
    t = reset_local + timedelta(hours=b * PHASE_H)
    return f"{DAYS[t.weekday()]}{t.hour:02d}"


def line(r: Result, names: dict[int, str], reset_local: datetime) -> str:
    tr = " ".join(f"{pct(t.swing)}/{pct(t.net)}{'p' if t.partial else ' '}" for t in r.trades)
    best = max(r.shift, key=r.shift.get) if r.shift else 0
    how = f"{bin_label(r.best[0], reset_local)}>{bin_label(r.best[1], reset_local)}" if r.best else "?"
    rep = "  ." if r.repeat is None else f"{r.repeat:+.1f}"
    mark = ("F" if r.flip else "W" if r.weekly else "-") + ("e" if r.edge else " ")
    tag = {"consumable": "C", "mat": "M"}.get(next(iter(r.tags), ""), " ")
    return (f"{mark} {tag} {r.item:>6} {names.get(r.item, '?')[:30]:<30} {money(r.price):>7} {int(r.qty):>6} | {tr} | "
            f"shift {best:+d} rep {rep} {how}")


def basket(results: list[Result]) -> list[float | None]:
    bins = WEEK_H // PHASE_H
    out = []
    for b in range(bins):
        vals = [r.fold[b] for r in results if r.fold[b] is not None]
        out.append(statistics.median(vals) if len(vals) >= 3 else None)
    return out


def main() -> None:
    global MIN_QTY, MIN_PRICE
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db", type=Path)
    ap.add_argument("--seed", type=Path, help="raid_mats.yaml: tags consumables and their materials")
    ap.add_argument("--names", type=Path, help="a JSON {item id: name}")
    ap.add_argument("--score-from", help="YYYY-MM-DD: only trades bought from this day decide (default: 15 days back)")
    ap.add_argument("--reset", default="Tue 07:00", help="the weekly reset, in --tz")
    ap.add_argument("--tz", default="America/Los_Angeles")
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--min-qty", type=int, default=MIN_QTY)
    ap.add_argument("--min-price", type=int, default=MIN_PRICE)
    ap.add_argument("--json", type=Path, help="also write every judged item here")
    a = ap.parse_args()
    MIN_QTY, MIN_PRICE = a.min_qty, a.min_price
    tz = ZoneInfo(a.tz)
    stop = last_at(a.db)
    stop = stop.replace(minute=0, second=0, microsecond=0) - timedelta(hours=stop.hour % BUCKET_H)
    score_from = (datetime.fromisoformat(a.score_from).replace(tzinfo=tz) if a.score_from
                  else stop - timedelta(days=15)).astimezone(UTC)
    start = score_from - timedelta(days=8)  # a centred week needs 3.5 days before the first bucket it judges
    start = start.replace(minute=0, second=0, microsecond=0) - timedelta(hours=start.hour % BUCKET_H)
    day, clock = a.reset.split()
    resets = resets_between(start, stop, DAYS.index(day), int(clock.split(":")[0]), tz)
    tags, names = seed(a.seed) if a.seed else ({}, {})
    if a.names and a.names.exists():
        names = {**load_names(a.names), **names}

    results: list[Result] = []
    for item, prices, qtys in read(a.db, start, stop):
        r = score(item, prices, qtys, start, resets, score_from)
        if r:
            if item in tags:
                r.tags.add(tags[item])
            results.append(r)
    reset_local = resets[0].astimezone(tz)
    counted = [r for r in resets if r + timedelta(hours=BUY[0]) >= score_from]
    print(f"history to {stop.astimezone(tz):%a %d %b %H:%M} {a.tz}; scored from {score_from.astimezone(tz):%a %d %b}; "
          f"resets scored: {', '.join(f'{r.astimezone(tz):%a %d %b}' for r in counted)}")
    print(f"judged {len(results)} items (middle quantity >= {MIN_QTY}, price >= {MIN_PRICE}c, listed >= 90%); "
          f"weekly {sum(r.weekly for r in results)}, flips {sum(r.flip for r in results)}; "
          f"seed judged {sum(bool(r.tags) for r in results)} of {len(tags)}")
    print("columns: mark (F flip, W weekly, e leans on carried trend) tag id name price qty | per reset detrended "
          "swing% / net% after cut (p = sell window not over) | best day shift, week-to-week likeness, fold's own buy>sell")
    key = lambda r: (r.flip, r.weekly, r.worst_net if r.flip else r.mean_swing)  # noqa: E731
    seeded = sorted((r for r in results if r.tags), key=key, reverse=True)
    print(f"\n== raid consumables and their materials ({len(seeded)}) ==")
    for r in seeded:
        print(line(r, names, reset_local))
    rest = sorted((r for r in results if not r.tags and r.weekly), key=key, reverse=True)
    print(f"\n== every other weekly item (top {a.top} of {len(rest)}) ==")
    for r in rest[:a.top]:
        print(line(r, names, reset_local))
    print(f"\n== the folded week: middle detrended % per {PHASE_H} h from the reset ==")
    print(" " * 12 + " ".join(f"{bin_label(b, reset_local):>5}" for b in range(WEEK_H // PHASE_H)))
    for label, group in (("consumables", [r for r in results if "consumable" in r.tags]),
                         ("materials", [r for r in results if "mat" in r.tags]),
                         ("all items", results)):
        print(f"{label:<12}" + " ".join("    ." if v is None else f"{(math.exp(v) - 1) * 100:+5.1f}" for v in basket(group)))
    shifts = {d: statistics.median(r.shift[d] for r in seeded if d in r.shift) for d in SHIFTS
              if any(d in r.shift for r in seeded)}
    print("seed items, middle swing by day shift: " + " ".join(f"{d:+d}d {v * 100:+.0f}%" for d, v in shifts.items()))
    if a.json:
        a.json.write_text(json.dumps([{
            "item": r.item, "name": names.get(r.item), "tags": sorted(r.tags), "price": r.price, "qty": r.qty,
            "weekly": r.weekly, "flip": r.flip, "edge": r.edge, "repeat": r.repeat, "shift": r.shift, "fold": r.fold,
            "trades": [{"reset": t.reset.isoformat(), "buy": t.buy, "sell": t.sell, "swing": t.swing, "net": t.net,
                        "partial": t.partial} for t in r.trades]} for r in results]))


if __name__ == "__main__":
    main()
