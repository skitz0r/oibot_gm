"""What raid consumables are made from (the version's raid_mats.yaml, the owner 2026-12-15): which consumables a material
goes into, walked through the recipe list. The Prices page's raid lists read it (price_table)."""
from __future__ import annotations

DEPTH = 4  # crafted steps walked from a consumable down to what it is made of

_USES: dict[int, dict[int, list[str]]] = {}  # id(profile) -> {material id: consumable names}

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


def reset() -> None:
    _USES.clear()


__all__ = ["uses", "reset"]
