"""A read-only study of price_cycle.own_week on a kept history (thread "Make weekly flips easier to read"); not for main."""
import collections
import importlib.util
import json
import random
import re
import statistics as st
import sys
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pc", sys.argv[1])
m = importlib.util.module_from_spec(spec)
sys.modules["pc"] = m
spec.loader.exec_module(m)
db, names_file, mats_file = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
D = m.DAYS
raw = json.loads(names_file.read_text())
names = {}


def walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if str(k).isdigit():
                n = v if isinstance(v, str) else (v.get("name") if isinstance(v, dict) else v[0] if isinstance(v, list) and v else None)
                if isinstance(n, str):
                    names[int(k)] = n
            else:
                walk(v)


walk(raw)
raid = {int(x) for x in re.findall(r"\b\d{3,6}\b", mats_file.read_text())}
nm = lambda i: names.get(i, str(i))[:34]  # noqa: E731
g = lambda c: f"{c / 10000:.2f}g"  # noqa: E731
tz = ZoneInfo("America/Los_Angeles")
stop, first = m.floor_bucket(m.last_at(db)), m.first_at(db)
start = m.floor_bucket(first)
n = int((stop - start).total_seconds() // 7200)
local = [(start + timedelta(hours=2 * i)).astimezone(tz) for i in range(n)]
clock = [(t.date(), t.hour) for t in local]
today = stop.astimezone(tz).date()
data = {i: (p, q) for i, p, q in m.read(db, start, stop)}
print("names", len(names), "items", len(data), "kept", local[0], "to", local[-1])
seen = []
real_holds = m.holds


def spy(weeks, cut):
    seen.append(weeks)
    return real_holds(weeks, cut)


m.holds = spy
rng = random.Random(5)


def judge(day):
    cut_at = next((i for i, c in enumerate(clock) if c[0] >= day), n)
    out = {}
    for i, (p, q) in data.items():
        w = m.own_week(p[:cut_at], q[:cut_at], clock[:cut_at], day)
        if w and (i in raid or m.dependable(w)):
            out[i] = w
    return out


def flips(ws):
    return {i: w for i, w in ws.items() if w.weekly and w.usual > 0}


def day_price(i, day):
    v = [p for (d, _), p in zip(clock, data[i][0]) if d == day and p]
    return st.median(v) if len(v) >= 6 else None


for back in (0, 7, 14):
    day = today - timedelta(days=back)
    seen.clear()
    ws = judge(day)
    f = flips(ws)
    null = sum(real_holds([w[r:] + w[:r] for w in wk for r in [rng.randrange(7)]], m.CUT) for wk in seen)
    print(f"\n== as of {day}: judged {len(ws)}, repeat {sum(w.weekly for w in ws.values())}, repeat+paid {len(f)}; "
          f"holds() true of all {len(seen)}: {sum(real_holds(w, m.CUT) for w in seen)}, with weekdays scrambled {null}")
    if back:
        for label, pool in (("picked", f), ("picked raid", {i: w for i, w in f.items() if i in raid}),
                            ("picked, qty 200+ & 1g+", {i: w for i, w in f.items() if w.level >= 10000 and st.median([x for x in data[i][1] if x] or [0]) >= 200}),
                            ("everything else", {i: w for i, w in ws.items() if i not in f})):
            nets = []
            for i, w in pool.items():
                b = next(day + timedelta(days=k) for k in range(7) if (day + timedelta(days=k)).weekday() == w.buy)
                a, z = day_price(i, b), day_price(i, b + timedelta(days=(w.sell - w.buy) % 7))
                if a and z:
                    nets.append(z * .95 / a - 1)
            if nets:
                print(f"  next week, {label}: n {len(nets)}, paid {sum(x > 0 for x in nets) / len(nets):.0%}, middle {st.median(nets):+.0%}")
    else:
        now = ws

f = flips(now)
print("\nbuy>sell days, all kept flips:", collections.Counter(f"{D[w.buy]}>{D[w.sell]}" for w in f.values()).most_common(20))
print("cheapest day:", collections.Counter(D[w.buy] for w in f.values()), "\ndearest day:", collections.Counter(D[w.sell] for w in f.values()))


def line(i, w):
    q = st.median([x for x in data[i][1][-84:] if x] or [0])
    return (f"{i}|{nm(i)}|{'raid' if i in raid else ''}|{g(w.level)}|q{q:.0f}|{D[w.buy]}>{D[w.sell]}|{w.usual:+.0%}|{w.paid}/{len(w.runs)}|"
            + " ".join(f"{(m.math.exp(v) - 1) * 100:+.0f}" for v in w.days))


print("\nTOP by usual gain, price 50s+, qty 100+ (days Mon..Sun, % against trend)")
good = [(i, w) for i, w in f.items() if w.level >= 5000 and st.median([x for x in data[i][1][-84:] if x] or [0]) >= 100]
print(len(good))
for i, w in sorted(good, key=lambda x: -x[1].usual)[:45]:
    print(line(i, w))
print("\nBuy Mon-Wed, sell Fri-Sun")
for i, w in sorted(f.items(), key=lambda x: -x[1].usual):
    if w.buy in (0, 1, 2) and w.sell in (4, 5, 6) and w.level >= 1000:
        print(line(i, w))
print("\nASKED")
for i in {274030, 12436} | {i for i, x in names.items() if "essence of nature" in x.lower() or "e'ko" in x.lower()}:
    if i not in data:
        continue
    w = now.get(i) or m.own_week(*data[i], clock, today)
    print(line(i, w) + f" weekly={w.weekly}" if w else f"{i}|{nm(i)}| no week")
    if i in (274030, 12436):
        dd = sorted({c[0] for c in clock})[-28:]
        print("   ", " ".join(f"{d:%a%d}:{day_price(i, d) / 10000:.2f}" for d in dd if day_price(i, d)))
        if w:
            print("   ", [(str(r.bought_on), str(r.sold_on), f"{r.net:+.0%}") for r in w.runs])
