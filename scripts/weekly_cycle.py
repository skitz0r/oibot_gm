"""Exploration (the owner, 2026-12-16): which auction items follow the weekly raid reset — cheap late in the lockout,
dear from the first raid night — and would have paid to buy before the reset and sell after it.

Reads one kept price history (price_history.py's SQLite file, opened READ-ONLY) and prints a report. Standard library
only, so it runs anywhere the file is:

    python scripts/weekly_cycle.py out/auctions/history/<house>.db --seed profiles/forever/raid_mats.yaml \
        --names out/auctions/items.json --score-from 2026-12-02

The analysis is src/oibot_gm/price_cycle.py's (the Prices page's Weekly cycle tab reads the same), loaded here by path:
that file imports nothing of the bot at the top, so the script still needs only the standard library and this checkout.
How it decides (all of it in `score`, PURE):
  1. each item's lowest price becomes one value per BUCKET (2 h): the time-weighted middle value, so a listing that
     undercuts for ten minutes doesn't count; a bucket mostly unlisted or unread holds nothing.
  2. the TREND is taken out: log price less its 7-day centred mean (any 7 days hold one whole week, so the mean
     carries no weekly shape). The last 3.5 days have no centred week: the trend there is carried on in a straight line
     from the last two that do (`edge`).
  3. a TRADE per reset: buy in the BUY window (the 48 h before the reset), sell in the SELL window (reset + 10 h to
     + 65 h: Tuesday evening to Thursday night for a Tuesday 7 AM reset). `swing` = the detrended gap, `net` = what
     the raw prices paid after the auction house's cut.
  4. an item is WEEKLY when every scored trade's swing is ≥ MIN_SWING (one in four may fall short) and the windows do no better slid to another
     weekday (`shift`: the same trade moved by −3 … +3 days; a real reset pattern is best at 0); it is a FLIP when
     every scored trade also paid after the cut.
The feed has lowest price and quantity listed only — no sales, no depth — and two or three resets are a small sample:
the report is a list of candidates, never advice."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import statistics
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

_spec = importlib.util.spec_from_file_location("price_cycle", Path(__file__).resolve().parents[1] / "src" / "oibot_gm" / "price_cycle.py")
_pc = importlib.util.module_from_spec(_spec)
sys.modules["price_cycle"] = _pc  # dataclasses look the module up by name
_spec.loader.exec_module(_pc)
BUCKET_H, WEEK_H, BUY, SELL, CUT, MIN_SWING = _pc.BUCKET_H, _pc.WEEK_H, _pc.BUY, _pc.SELL, _pc.CUT, _pc.MIN_SWING
MIN_COVER, PARTIAL_COVER, MIN_QTY, MIN_PRICE, MIN_LISTED = _pc.MIN_COVER, _pc.PARTIAL_COVER, _pc.MIN_QTY, _pc.MIN_PRICE, _pc.MIN_LISTED
SHIFTS, PHASE_H, DAYS = _pc.SHIFTS, _pc.PHASE_H, _pc.DAYS
Trade, Result, weighted_median, bucketed, trend, score = _pc.Trade, _pc.Result, _pc.weighted_median, _pc.bucketed, _pc.trend, _pc.score
resets_between, read, last_at, basket = _pc.resets_between, _pc.read, _pc.last_at, _pc.basket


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
        r = score(item, prices, qtys, start, resets, score_from, min_qty=MIN_QTY, min_price=MIN_PRICE)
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
