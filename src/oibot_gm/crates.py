"""The Prices page's Crates pane (the owner, 2026-12-16): every Waylaid Crate the version's crates.yaml lists, with the
crate's lowest price, what each way of filling it costs now, the Merchant's Favor and silver a sealed one pays, and what
one Favor costs through it. Reads only the price table: PURE, no history, no network."""
from __future__ import annotations

from . import discord_auctions, prices
from .auctions import money

CRATE_TIERS = ("Apprentice", "Journeyman", "Expert", "Artisan")  # a crate's level, lowest first
NONE_WORDS = "This game version has no Waylaid Crates on record."
CRATE_NAME = "Waylaid Crate: "  # the bot's name for a crate is this and the file's name

_VIEW: dict[str, tuple] = {}  # guild key -> (stamp, answer)


def _source(reg) -> dict:
    """Where the fills and the rewards come from: the unverified mark's words beside the Reward heading."""
    src = getattr(reg.profile, "crates_source", None) or {}
    fills, rewards = src.get("fills") or {}, src.get("rewards") or {}
    words = (f"Unverified: fills from the {fills['name']}, Favor and silver from the {rewards['name']}, read {rewards['read']}."
             if fills.get("name") and rewards.get("name") and rewards.get("read") else "")
    return {"source_words": words, "source_url": str(rewards.get("url") or "") if words else "", "tiers": list(CRATE_TIERS)}


def reward_words(favor: int | None, silver: int | None) -> str:
    """'10 Favor · 5s'; the Favor alone when the silver isn't on record; "" when the Favor isn't."""
    if favor is None:
        return ""
    return f"{favor} Favor" + (f" · {money(silver)}" if silver else "")


def _fill(f, t) -> dict:
    p = t.prices.get(f.id)
    cost = p.low * f.qty if p is not None else None
    return {"id": f.id, "name": f.name, "qty": f.qty, "each_words": money(p.low) if p else "",
            "cost": cost, "cost_words": money(cost) if cost is not None else "", "listed": p.qty if p else 0,
            "short": p is None or p.qty < f.qty}


def view(reg) -> dict:
    """The pane: {ready, rows, none_words, source_words (the unverified mark's words, "" = none), source_url, tiers
    (CRATE_TIERS)}. A row {id (the crate), name, tier / tier_rank, crate_low / crate_words / crate_qty (None / "" / 0 =
    none listed), fills [{id, name, qty, each_words, cost / cost_words (qty × the lowest price; None / "" = none listed),
    listed, short (fewer listed than it takes)}] cheapest first, best_id (the cheapest fill with enough listed | None),
    fill_low / fill_words (its cost), total / total_words (crate + that fill), favor / silver (None = not on record),
    reward_words, per_favor / per_favor_words (the total less the silver paid, over the Favor; None / "")}. The cheapest
    Favor first, rows without a figure after in the file's order. Not ready (no rows) while prices are hidden. Answered
    once per price table."""
    out = {"ready": False, "rows": [], "none_words": NONE_WORDS, **_source(reg)}
    t = discord_auctions.table(reg)
    if t is None or not prices._shown(reg):
        return out
    crates = getattr(reg.profile, "crates", None) or ()
    known = prices.names(reg)
    stamp = (t.at, id(t.prices), id(crates), len(known))
    hit = _VIEW.get(reg.key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    rows = []
    for n, c in enumerate(crates):
        cp = t.prices.get(c.id)
        fills = sorted((_fill(f, t) for f in c.fills), key=lambda f: (f["cost"] is None, f["short"], f["cost"] or 0))
        best = next((f for f in fills if not f["short"]), None)
        fill_low = best["cost"] if best else None
        total = cp.low + fill_low if cp is not None and fill_low is not None else None
        per = round((total - (c.silver or 0)) / c.favor) if total is not None and c.favor else None
        name = known.get(c.id, "")
        rows.append({"id": c.id, "name": name[len(CRATE_NAME):] if name.startswith(CRATE_NAME) else c.name, "tier": c.tier,
                     "tier_rank": CRATE_TIERS.index(c.tier) if c.tier in CRATE_TIERS else None,
                     "crate_low": cp.low if cp else None, "crate_words": money(cp.low) if cp else "", "crate_qty": cp.qty if cp else 0,
                     "fills": fills, "best_id": best["id"] if best else None,
                     "fill_low": fill_low, "fill_words": money(fill_low) if fill_low is not None else "",
                     "total": total, "total_words": money(total) if total is not None else "",
                     "favor": c.favor, "silver": c.silver, "reward_words": reward_words(c.favor, c.silver),
                     "per_favor": per, "per_favor_words": money(per) if per is not None else "", "_n": n})
    rows.sort(key=lambda r: (r["per_favor"] is None, r["per_favor"] or 0, r["_n"]))
    for r in rows:
        del r["_n"]
    out = {"ready": True, "rows": rows, "none_words": NONE_WORDS, **_source(reg)}
    _VIEW[reg.key] = (stamp, out)
    return out


def reset() -> None:
    _VIEW.clear()


__all__ = ["view", "reset", "reward_words", "CRATE_TIERS", "NONE_WORDS", "CRATE_NAME"]
