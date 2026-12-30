"""The daily price agent's arithmetic (the owner, 2026-12-29: a paper trial of weekly buy and sell calls). Standard library
only, READ-ONLY on the price history, no bot import: runs by path on the machine that keeps the prices.

  price_agent.py --root <checkout> --calls '<json list>'  → one JSON object per line: the market, each open call's score, then
  the candidates to buy next, the patterns whose buying day is still to come, and what is dear to sell.

For a buying day and a holding time of 1-6 days it takes every past week's real trade: that weekday's middle lowest price,
sold at the later day's, less the auction house's cut. `score` = the mean of those with two empty weeks added, so two good
weeks never outrank four. `tested` = how many weeks paid on the holding time the OTHER weeks would have picked. The feed has
lowest price and quantity listed only: no sales, no depth. The agent judges; this file never says buy.
A call: {id, item, limit (gold), units, buy_from, buy_by, sell_on (dates)}: filled at the first two hours in its buying days whose
lowest price is at or under the limit, sold at sell_on's middle lowest price. A sell call: {id, item, side "sell", price (gold when
made), check_on (date)}: right when check_on's middle lowest price is under it."""
import argparse
import importlib.util
import json
import math
import re
import statistics as st
import sys
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

CUT, MIN_QTY, MIN_PRICE = 0.05, 60, 2000  # copper
TZ = ZoneInfo("America/Los_Angeles")

a = argparse.ArgumentParser()
a.add_argument("--root", type=Path, required=True)
a.add_argument("--db", default="out/auctions/history/dynamic-forever-us-2-114.db")
a.add_argument("--calls", default="[]")
a.add_argument("--top", type=int, default=28)
a.add_argument("--look", default="", help="item ids to print whatever they score, comma separated")
a.add_argument("--hold", default="", help="item ids the owner holds: what waiting has done from this weekday, by days waited")
o = a.parse_args()
spec = importlib.util.spec_from_file_location("price_cycle", o.root / "src/oibot_gm/price_cycle.py")
pc = importlib.util.module_from_spec(spec)
sys.modules["price_cycle"] = pc
spec.loader.exec_module(pc)


def say(**kw) -> None:
    print(json.dumps(kw, ensure_ascii=False, separators=(",", ":")))


def item_names() -> dict[int, str]:
    out: dict[int, str] = {}
    for f in (o.root / "profiles/forever").rglob("*.yaml"):
        for i, n in re.findall(r"\bid: (\d+), name: (\"[^\"]+\"|'(?:[^']|'')+'|[^,}\n]+)", f.read_text()):
            out.setdefault(int(i), n.strip("\"' ").replace("''", "'"))

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                n = v if isinstance(v, str) else v.get("name") if isinstance(v, dict) else v[0] if isinstance(v, list) and v else None
                if str(k).isdigit() and isinstance(n, str):
                    out[int(k)] = n
                elif not str(k).isdigit():
                    walk(v)
    p = o.root / "out/auctions/items.json"
    if p.exists():
        walk(json.loads(p.read_text()))
    return out


db = o.root / o.db
names = item_names()
raid = {int(i) for i in re.findall(r"\bid: (\d+)", (o.root / "profiles/forever/raid_mats.yaml").read_text())}
last = pc.last_at(db)
stop, start = pc.floor_bucket(last), pc.floor_bucket(pc.first_at(db))
n = int((stop - start).total_seconds() // (pc.BUCKET_H * 3600))
clock = [(start + timedelta(hours=pc.BUCKET_H * i)).astimezone(TZ).date() for i in range(n)]
at = {}
for k, d in enumerate(clock):
    at.setdefault(d, []).append(k)
here = last.astimezone(TZ)
today = here.date()
buy_day = today if here.hour < 18 else today + timedelta(days=1)  # an evening run speaks of tomorrow
data = {i: (p, q) for i, p, q in pc.read(db, start, stop)}


def daily(i: int) -> dict[date, float]:
    p = data[i][0]
    out = {}
    for d, ks in at.items():
        v = [p[k] for k in ks if p[k]]
        if len(v) >= 6 or d == today and len(v) >= 2:
            out[d] = st.median(v)
    return out


days = {i: daily(i) for i in data}
g = lambda c: None if c is None else round(c / 10000, 2)  # noqa: E731


def now(i: int) -> tuple[float | None, int]:
    p, q = data[i]
    k = next((k for k in range(n - 1, max(n - 4, -1), -1) if p[k]), None)
    return (None, 0) if k is None else (p[k], round(q[k]))


def listed(i: int) -> float:
    v = [x for x in data[i][1][-84:] if x]
    return st.median(v) if v else 0


def nets(i: int, weekday: int, hold: int) -> list[tuple[date, float]]:
    ps = days[i]
    return [(d, ps[d + timedelta(days=hold)] * (1 - CUT) / p - 1) for d, p in sorted(ps.items())
            if d.weekday() == weekday and d + timedelta(days=hold) in ps and d + timedelta(days=hold) < today]


def score(v: list[float]) -> float:
    return sum(min(x, 1.0) for x in v) / (len(v) + 2)


def best(i: int, weekday: int):
    """(score, hold, trades, weeks that paid on the hold the other weeks pick) of the best holding time, or None."""
    all_ = {h: nets(i, weekday, h) for h in range(1, 7)}
    all_ = {h: v[-5:] for h, v in all_.items() if len(v) >= 2}
    if not all_:
        return None
    h = max(all_, key=lambda x: score([y for _, y in all_[x]]))
    tested = 0
    for d, _ in all_[h]:
        rest = {k: [y for e, y in v if e != d] for k, v in all_.items()}
        pick = max((k for k in rest if rest[k]), key=lambda k: score(rest[k]))
        tested += dict(all_[pick]).get(d, -1) > 0
    return score([y for _, y in all_[h]]), h, all_[h], tested


def row(i: int, weekday: int, b) -> dict:
    low, qty = now(i)
    same = [p for d, p in days[i].items() if d.weekday() == weekday and d < today][-4:]
    s, h, tr, tested = b
    return {"id": i, "name": names.get(i, str(i)), "raid": i in raid, "now": g(low), "listed": qty, "usually_listed": round(listed(i)),
            "usual_on_day": g(st.median(same)) if same else None, "buy": pc.DAYS[weekday], "sell": pc.DAYS[(weekday + h) % 7], "hold": h,
            "score": round(s, 2), "paid": f"{sum(x > 0 for _, x in tr)}/{len(tr)}", "tested": f"{tested}/{len(tr)}",
            "trades": [f"{d:%d %b} {x:+.0%}" for d, x in tr],
            "days": " ".join(f"{d.day}:{g(p)}" for d, p in sorted(days[i].items())[-22:])}


ok = [i for i in data if now(i)[0] and now(i)[0] >= MIN_PRICE and listed(i) >= MIN_QTY and len(days[i]) >= 12]
shape = {}
for lbl, pool in (("raid", [i for i in ok if i in raid]), ("other", [i for i in ok if i not in raid])):
    # the middle item's price each of the last 15 days, against its own middle over them
    span = [today - timedelta(days=k) for k in range(15, -1, -1)]
    rel = {d: [days[i][d] / st.median([days[i][x] for x in span if x in days[i]]) for i in pool if d in days[i]] for d in span}
    shape[lbl] = " ".join(f"{d:%a}{d.day}:{st.median(v) - 1:+.0%}" for d, v in rel.items() if v)
sat = []
for w in range(1, 6):
    s = today - timedelta(days=(today.weekday() - 5) % 7 + 7 * w)
    v = [days[i][s + timedelta(days=4)] * (1 - CUT) / days[i][s] - 1 for i in ok if i in raid and s in days[i] and s + timedelta(days=4) in days[i]
         and s + timedelta(days=4) < today]
    if v:
        sat.append(f"{s:%d %b}: middle {st.median(v):+.0%}, paid {sum(x > 0 for x in v)}/{len(v)}")
say(kind="market", read=here.strftime("%a %d %b %I:%M %p"), today=str(today), buy_day=str(buy_day), buy_weekday=pc.DAYS[buy_day.weekday()], judged=len(ok),
    prices_since=str(min(clock)), index=shape, raid_items_sat_to_wed=sat)

for c in json.loads(o.calls):
    i = int(c["item"])
    if i not in data:
        say(kind="call", id=c["id"], state="no prices")
        continue
    if c.get("side") == "sell":
        check = date.fromisoformat(c["check_on"])
        px = days[i].get(check) if today > check else None
        say(kind="call", id=c["id"], name=names.get(i, str(i)), now=g(now(i)[0]), made_at=c["price"], check_on=c["check_on"], then=g(px),
            state="waiting" if today <= check else "no price that day" if px is None else "right" if px < c["price"] * 10000 else "wrong",
            moved=f"{px / c['price'] / 10000 - 1:+.0%}" if px else None)
        continue
    f, z = date.fromisoformat(c["buy_from"]), date.fromisoformat(c["buy_by"])
    p, q = data[i]
    # a day's hours before the call was made don't count: `after` = "HH" on buy_from
    fill = next((k for k in range(n) if f <= clock[k] <= z and p[k] and p[k] <= c["limit"] * 10000 and (q[k] or 0) >= c["units"]
                 and (start + timedelta(hours=pc.BUCKET_H * k)).timestamp() >= c.get("made", 0)), None)
    sell = date.fromisoformat(c["sell_on"])
    low = now(i)[0]
    out = {"kind": "call", "id": c["id"], "name": names.get(i, str(i)), "now": g(low), "listed": now(i)[1]}
    if fill is None:
        out["state"] = "missed: never at the limit" if today > z else "waiting to buy"
    else:
        out.update(bought=g(p[fill]), bought_on=str(clock[fill]))
        end = days[i].get(sell) if today > sell else None
        px = end or low
        out["state"] = "sold" if end else "no price on the sell day" if today > sell else "holding"
        if px:
            out.update(sold_or_now=g(px), net=f"{px * (1 - CUT) / p[fill] - 1:+.0%}", profit_gold=round((px * (1 - CUT) - p[fill]) * c["units"] / 10000, 1))
            peak = max((v, d) for d, v in days[i].items() if clock[fill] <= d) if any(d >= clock[fill] for d in days[i]) else None
            if peak:
                out.update(best_day=str(peak[1]), best_price=g(peak[0]))
    say(**out)

per = {w: {i: b for i in ok if (b := best(i, w))} for w in range(7)}
wd = buy_day.weekday()
good = lambda b: b[0] >= 0.04 and b[3] * 2 >= len(b[2]) and sum(x > 0 for _, x in b[2]) * 3 >= 2 * len(b[2])  # noqa: E731
picks = sorted((i for i, b in per[wd].items() if good(b)), key=lambda i: -per[wd][i][0])
say(kind="buy_next", weekday=pc.DAYS[wd], found=len(picks), of=len(per[wd]))
for i in picks[:o.top]:
    say(**row(i, wd, per[wd][i]))
later = []
for i in ok:
    w, b = max(((w, per[w][i]) for w in range(7) if i in per[w]), key=lambda x: x[1][0], default=(None, None))
    if b and w != wd and good(b) and len(b[2]) >= 3:
        later.append((b[0], i, w, b))
later.sort(reverse=True)
say(kind="buy_later_this_week", found=len(later))
for _, i, w, b in later[:o.top]:
    r = row(i, w, b)
    r.pop("days")
    say(**r)
dear = []
for i in ok:  # dear today against its last four weeks, and usually lower over the next days
    low = now(i)[0]
    v = [p for d, p in days[i].items() if today - timedelta(days=28) <= d < today]
    nxt = [min(days[i][d + timedelta(days=k)] for k in (2, 3, 4) if d + timedelta(days=k) in days[i]) / p - 1 for d, p in days[i].items()
           if d.weekday() == wd and any(d + timedelta(days=k) in days[i] for k in (2, 3, 4)) and d < today]
    if len(v) >= 12 and len(nxt) >= 2 and low >= 1.15 * st.median(v) and st.median(nxt) <= -0.1:
        dear.append((st.median(nxt), i, low / st.median(v) - 1, nxt))
dear.sort()
say(kind="sell_now", found=len(dear))
for m, i, over, nxt in dear[:20]:
    say(id=i, name=names.get(i, str(i)), raid=i in raid, now=g(now(i)[0]), listed=now(i)[1], over_usual=f"{over:+.0%}", then_falls=f"{m:+.0%}", weeks=len(nxt))
for i in [int(x) for x in o.look.split(",") if x]:
    if i in data and (b := best(i, wd)):
        say(kind="look", **row(i, wd, b))
for i in [int(x) for x in o.hold.split(",") if x]:
    if i not in data:
        say(kind="hold", id=i, state="no prices")
        continue
    low, qty = now(i)
    wait = {}
    for h in range(1, 8):  # each past week: the price h days after buy_day's weekday, against that day's
        v = [(d, days[i][d + timedelta(days=h)] / p - 1) for d, p in sorted(days[i].items()) if d.weekday() == wd and d < today
             and days[i].get(d + timedelta(days=h)) and d + timedelta(days=h) < today]
        wait[f"+{h} {pc.DAYS[(wd + h) % 7]}"] = " ".join(f"{x:+.0%}" for _, x in v[-6:])
    qs = {d: st.median([data[i][1][k] for k in ks if data[i][1][k]] or [0]) for d, ks in at.items()}
    say(kind="hold", id=i, name=names.get(i, str(i)), now=g(low), listed=qty, usually_listed=round(listed(i)), waited=wait,
        days=" ".join(f"{d:%a}{d.day}:{g(p)}({qs[d]:.0f})" for d, p in sorted(days[i].items())[-35:]),
        last_12h=[g(x) for x in data[i][0][-6:]])
