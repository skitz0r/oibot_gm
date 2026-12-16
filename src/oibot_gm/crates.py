"""The Prices page's Crates pane (the owner, 2026-12-16): every Merchant's Favor crate the version's crates.yaml lists —
the crate's lowest price, each way to fill it priced at the lowest price of its item, what turning it in pays (Favor and
money), what that leaves it costing, and that cost per Favor. Reads only: the price table and the names the bot knows.

The crates, their fills and their pay are UNVERIFIED fan data (crates.yaml `source`); the pane marks the Favor column."""
from __future__ import annotations

from . import discord_auctions, prices
from .auctions import money

NONE_WORDS = "This game version has no Merchant's Favor crates on record."
NO_FAVOR = "Favor not on record"  # the group of crates whose pay crates.yaml doesn't know (Artisan)

_VIEW: dict[str, tuple] = {}  # guild key -> (stamp, answer)


def signed(copper: int) -> str:
    """Money that may be below zero: '−5s' when turning the crate in pays more than it cost."""
    return money(copper) if copper >= 0 else "\u2212" + money(-copper)


def _source(reg) -> dict:
    src = getattr(reg.profile, "crates_source", None) or {}
    words = (f"Unverified: copied by hand from the {src['name']}, read {src['read']}."
             if src.get("name") and src.get("read") else "")
    return {"source_words": words, "source_url": str(src.get("url") or ""), "tiers": list(getattr(reg.profile, "crate_tiers", ()) or ()),
            "no_favor_words": NO_FAVOR}


def _fill(t, f, known: dict) -> dict:
    p = t.prices.get(f.id)
    cost = p.low * f.qty if p is not None else None
    return {"id": f.id, "name": known.get(f.id, f.name), "qty": f.qty,
            "each": p.low if p else None, "each_words": money(p.low) if p else "", "listed": p.qty if p else 0,
            "cost": cost, "cost_words": money(cost) if cost is not None else ""}


def _row(reg, t, c, known: dict, tiers: tuple) -> dict:
    cp = t.prices.get(c.id)
    fills = sorted((_fill(t, f, known) for f in c.fills), key=lambda x: (x["cost"] is None, x["cost"] or 0, x["name"].casefold()))
    best = fills[0] if fills and fills[0]["cost"] is not None else None
    pays = c.pays
    net = cp.low + best["cost"] - (pays or 0) if cp is not None and best is not None else None
    per = round(net / c.favor) if net is not None and c.favor else None
    return {"id": c.id, "name": f"{c.tier} {c.kind}", "tier": c.tier, "tier_rank": tiers.index(c.tier) if c.tier in tiers else None,
            "kind": c.kind, "favor": c.favor,
            "crate_low": cp.low if cp else None, "crate_words": money(cp.low) if cp else "", "crate_qty": cp.qty if cp else 0,
            "fills": fills, "fill": best,
            "pays": pays, "pays_words": money(pays) if pays else "",
            "net": net, "net_words": signed(net) if net is not None else "", "gain": net is not None and net < 0,
            "per_favor": per, "per_favor_words": signed(per) if per is not None else ""}


def view(reg) -> dict:
    """The pane: {ready, rows, none_words, source_words (the unverified mark's words), source_url, tiers (the levels
    lowest first), no_favor_words}. A row per crate {id (the crate's item), name ('Journeyman Herbs'), tier / tier_rank,
    kind, favor (int | None = not on record), crate_low / crate_words / crate_qty (its lowest price now; None / "" / 0 =
    none listed), fills [{id, name, qty, each / each_words (one's lowest price), listed, cost / cost_words (the stack)}]
    cheapest first, fill (the cheapest priced one | None), pays / pays_words (the money it pays; None / "" = not on
    record), net / net_words (crate + cheapest fill − pays; '−' = it pays more than it costs; gain = so), per_favor /
    per_favor_words (net over Favor)}; the cheapest per Favor first, then the rest by level and name. Not ready (no rows)
    while prices are hidden. Answered once per price table and set of names."""
    crates = getattr(reg.profile, "crates", ()) or ()
    out = {"ready": False, "rows": [], "none_words": NONE_WORDS, **_source(reg)}
    t = discord_auctions.table(reg)
    if t is None or not prices._shown(reg):
        return out
    known = prices.names(reg)
    stamp = (t.at, id(t.prices), id(crates), len(known))
    hit = _VIEW.get(reg.key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    tiers = tuple(getattr(reg.profile, "crate_tiers", ()) or ())
    rows = [_row(reg, t, c, known, tiers) for c in crates]
    rows.sort(key=lambda r: (r["per_favor"] is None, r["per_favor"] if r["per_favor"] is not None else 0,
                             r["tier_rank"] if r["tier_rank"] is not None else 99, r["name"].casefold()))
    out = {"ready": True, "rows": rows, "none_words": NONE_WORDS, **_source(reg)}
    _VIEW[reg.key] = (stamp, out)
    return out


def reset() -> None:
    _VIEW.clear()


__all__ = ["view", "reset", "signed", "NONE_WORDS", "NO_FAVOR"]
