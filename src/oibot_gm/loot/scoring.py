"""Deterministic candidate building and base scoring for a drop.

base = upgrade_value × attendance_factor × rank_factor × (1 + wishlist_bonus) / loot_divisor
All factors are returned so the LLM (and the officer) can see the arithmetic.

An item without tier data (a drop the tables don't know yet — every drop on WoW: Forever's first night, design §3.1
decision 4) is still scored: everyone rostered who can equip it is a candidate at `untiered_weight` (default 0.5),
ranked by attendance and recent loot only. Attendance nobody has tracked yet is neutral (factor 1.0), never a penalty.

Attendance (design §3.5 L35, D49) comes from Registry.attendance — done runs, rostered (+ confirmed on a recurring run),
every character of a member rolled up by Discord id — through `attendance_lookup`; when it is unknown (the window holds
fewer than ATTENDANCE_MIN_RUNS real runs, or the member had none) the factor stays 1.0 and the candidate says
`attendance_known: False`."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Callable, Optional

from ..models import Candidate, LootAward, Player
from ..profiles import GameProfile, Item, equippable

UNTIERED_WEIGHT = 0.5


def rank_key(rank: str | None, factors: dict) -> str | None:
    """The rank_factor key a priority rank reads (standing.seat_rank): an in-game rank 'g<index>' reads 'member' (one
    weight for everyone in the guild, Jon 2026-12-14), unless the guild set a factor for that exact index."""
    if rank and rank not in factors and rank[0] == "g" and rank[1:].isdigit():
        return "member"
    return rank


def same_item(a: LootAward, item: Item) -> bool:
    """Is award `a` of this item? By id when the item has one; an item known only by name (id 0) matches by name, so
    two unknown items never collide on id 0."""
    if item.id:
        return a.item_id == item.id
    return not a.item_id and (a.item_name or "").strip().lower() == item.name.strip().lower()


def award_name(a: LootAward, profile: GameProfile, items: dict | None = None) -> str:
    if a.item_name:
        return a.item_name
    it = (items or {}).get(str(a.item_id)) if items else None
    return it.name if it else profile.item_name(a.item_id)


def _award_item(a: LootAward, profile: GameProfile, items: dict | None) -> Item | None:
    if items is not None:
        hit = items.get(str(a.item_id)) if a.item_id else None
        if hit is None and a.item_name:
            n = a.item_name.lower()
            hit = next((it for it in items.values() if it.name.lower() == n), None)
        return hit
    return profile.items.get(a.item_id)


def is_tiered(item: Item) -> bool:
    return bool(item.tiers)


def weight_for(profile: GameProfile, item: Item, spec, cfg: dict) -> tuple[str, float]:
    """(tier, upgrade weight) of `item` for a recipient's spec: the tier × slot weight; an untiered item scores
    `untiered_weight` (tier '?'); a tiered item with no tier for this spec counts as B (a known item awarded to a
    non-candidate, design §3.1 decision 4)."""
    if not is_tiered(item):
        return "?", float(cfg.get("untiered_weight", UNTIERED_WEIGHT))
    tier = (item.tier_for(spec) if spec is not None else None) or "B"
    sw = profile.slot_weight(item, spec) if spec is not None else 1.0
    return tier, round(cfg["tier_weight"].get(tier, cfg["tier_weight"].get("B", 0.05)) * sw, 3)


def attendance_factor(attended: int, total: int, cfg: dict) -> float:
    """The attendance factor: 1 - weight × 0.5 × (1 - ratio) — with the default weight 1.0 that is 0.5 + 0.5 × ratio
    (never zero, never above 1). `total` 0 = unknown → 1.0 (neutral)."""
    if not total:
        return 1.0
    w = float((cfg.get("attendance") or {}).get("weight", 1.0))
    return max(0.0, min(1.0, 1 - w * 0.5 * (1 - attended / total)))


def attendance_lookup(reg) -> Callable[[Player], Optional[tuple[int, int]]]:
    """Player → (attended, total) from Registry.attendance_known over the loot policy's window, or None when unknown.
    By the Player's Discord id; a sub kept by name (no id) is found by character name. Memoised per call site: one
    candidates() call reads each member once, and whether the window is tracked at all is read once per lookup (not
    once per member)."""
    memo: dict = {}
    tracked: list = []

    def look(p: Player) -> Optional[tuple[int, int]]:
        uid = p.discord_id
        if uid is None and p.character:
            try:
                hit = reg.find(p.character)
            except Exception:  # noqa: BLE001 — an ambiguous name is simply unknown
                hit = None
            uid = hit[0].discord_id if hit else None
        if uid is None:
            return None
        if uid not in memo:
            if not tracked:
                tracked.append(bool(reg.attendance_tracked()["known"]))
            if not tracked[0]:
                memo[uid] = None
            else:
                att, total = reg.attendance(uid)
                memo[uid] = (att, total) if total else None
        return memo[uid]
    return look


def _history(reg, live: list[LootAward]) -> Callable[[Player, str], list[LootAward]]:
    """(Player, its name) → the awards it received: by the name as recorded, and — with a registry — every award of
    the same character under a name it had before a rename (design §5.2: history keeps the old name, the loot divisor
    still counts it). Each award's holder is read once per call."""
    if reg is None or not hasattr(reg, "award_holder"):
        return lambda p, who: [a for a in live if a.raider == who]
    held: dict[int, object] = {}

    def holder(a):
        if id(a) not in held:
            held[id(a)] = reg.award_holder(a)
        return held[id(a)]

    def owner(a):  # the award's member now: a character moved since takes its awards along (Registry.owner_of_award, §5.4)
        fn = getattr(reg, "owner_of_award", None)
        return fn(a) if fn is not None else a.discord_id

    def mine(p: Player, who: str) -> list[LootAward]:
        m = reg.members.get(p.discord_id) if p.discord_id is not None else None
        if m is not None:
            c = reg.own_character(m.characters, who)
        else:  # a full name only: a pug who shares a registered character's first name never inherits its history
            hit = reg.find_full(who)
            c = hit[1] if hit else None

        def theirs(a: LootAward) -> bool:
            h = holder(a)
            if h is not None and h[1] is not None:  # a resolved award is decided by its holder only (the id first)
                return h[1] is c
            if a.discord_id is not None and p.discord_id is not None and owner(a) != p.discord_id:
                return False  # someone else's award (a character since gone): never by name
            return a.raider == who  # unresolved: a sub or guest stored by name
        return [a for a in live if theirs(a)]
    return mine


def candidates(
    profile: GameProfile,
    item: Item,
    roster: list[Player],
    awards: list[LootAward],
    wishlists: dict[str, list[dict]],
    raid_date: date,
    *,
    cfg: dict | None = None,
    items: dict | None = None,
    reg=None,
    attendance: Callable[[Player], Optional[tuple[int, int]]] | None = None,
) -> list[Candidate]:
    """The candidate table for one drop. `cfg`: the guild's loot settings (default Registry.loot_cfg() with `reg`, else
    the profile's); `items`: the item lookup for past awards' slots (default Registry.items() with `reg`, else the
    profile's tables); `attendance`: Player → (attended, total) | None (default attendance_lookup(reg) with `reg`) —
    it decides for every Player with a Discord id (a run's seats carry players_for's count from the lock: a snapshot)
    and for one with no attendance of its own; a Player with no id keeps its own (an imported roster's)."""
    if reg is not None:
        cfg = cfg or reg.loot_cfg()
        items = items if items is not None else reg.items()
        attendance = attendance or attendance_lookup(reg)
    cfg = cfg or {**profile.loot, "untiered_weight": profile.loot.get("untiered_weight", UNTIERED_WEIGHT)}
    tiered = is_tiered(item)
    window = timedelta(days=cfg["loot_divisor"]["window_days"])
    slot_cfg = cfg.get("slot_repeat", {"window_days": 7, "multiplier": 0.25})
    slot_window = timedelta(days=slot_cfg["window_days"])
    out: list[Candidate] = []
    live = [a for a in awards if not a.void]
    history = _history(reg, live)
    for p in roster:
        try:
            spec = profile.spec(p.cls, p.spec)
        except KeyError:
            continue
        if tiered and not item.usable_by(spec):
            continue
        ok, _why = equippable(item, spec, profile)
        if not ok:  # tier data said yes (or there is none), the game says no: never a candidate
            continue
        who = p.character or p.signup_name
        wl = next((w for w in wishlists.get(who, []) if w.get("item") == item.id or (not item.id and str(w.get("item")).lower() == item.name.lower())), None)
        offspec = bool(wl and wl.get("offspec"))
        if tiered:
            tier = item.tier_for(spec)
            if tier is None and not offspec:
                continue  # usable but not an upgrade for this spec, and not asked for
            tier = tier or "B"
            upgrade = cfg["tier_weight"][tier] * profile.slot_weight(item, spec)
        else:
            tier = "?"
            upgrade = float(cfg.get("untiered_weight", UNTIERED_WEIGHT))
        hist = history(p, who)
        already = any(same_item(a, item) for a in hist)
        recent = [a for a in hist if raid_date - window <= a.received <= raid_date]
        recent_power = sum(a.total_weight for a in recent)

        if offspec:
            upgrade *= cfg["wishlist"]["offspec_multiplier"]
        if attendance is not None and (p.discord_id is not None or not p.attendance_total):
            # the registry's history decides for a member it knows (a seat's count was a snapshot at lock — runs may
            # have ended since); unknown there is neutral (0/0). A Player with no id keeps its own (an imported roster's)
            seen = attendance(p)
            if seen:
                p = p.model_copy(update={"attended": seen[0], "attendance_total": seen[1]})
            elif p.discord_id is not None and p.attendance_total:
                p = p.model_copy(update={"attended": 0, "attendance_total": 0})
        known_att = bool(p.attendance_total)
        att_factor = attendance_factor(p.attended, p.attendance_total, cfg)  # unknown attendance is neutral (decision 10)
        rank_factor = cfg["rank_factor"].get("unknown" if p.unmapped else rank_key(p.rank, cfg["rank_factor"]), cfg["rank_factor"]["unknown"])
        wl_bonus = cfg["wishlist"]["rank_bonus"].get(wl["rank"], 0.0) if wl else 0.0
        ld = cfg["loot_divisor"]
        eff = max(0.0, recent_power - ld["free_allowance_power"])
        divisor = 1 + ld["k"] * (eff ** ld["p"])
        # same slot again this week (incl. earlier tonight): strong discount unless nobody else wants it; an item whose
        # slot nobody knows (untiered, learned by name) never counts as "the same slot"
        same_slot = []
        if item.slot and item.slot != "unknown":
            for a in hist:
                if raid_date - slot_window <= a.received <= raid_date:
                    ai = _award_item(a, profile, items)
                    if ai is not None and ai.slot == item.slot:
                        same_slot.append(a)
        slot_factor = slot_cfg["multiplier"] if same_slot else 1.0
        score = 0.0 if already else upgrade * att_factor * rank_factor * (1 + wl_bonus) * slot_factor / divisor
        out.append(
            Candidate(
                character=who,
                cls=p.cls,
                spec=p.spec,
                rank="unknown" if p.unmapped else p.rank,
                unmapped=p.unmapped,
                tier=tier,
                offspec=offspec,
                upgrade_value=round(upgrade, 3),
                attendance=round(p.attendance, 2),
                attendance_str=f"{p.attended}/{p.attendance_total}" if known_att else "n/a",
                attendance_known=known_att,
                tiered=tiered,
                recent_power=round(recent_power, 2),
                recent_items=[f"{award_name(a, profile, items)} ({a.tier}, {a.received.isoformat()})" for a in recent],
                wishlist_rank=wl["rank"] if wl else None,
                base_score=round(score, 3),
                factors={
                    "upgrade": round(upgrade, 3),
                    "attendance": round(att_factor, 3),
                    "rank": rank_factor,
                    "wishlist": round(1 + wl_bonus, 3),
                    "slot_repeat": slot_factor,
                    "divisor": round(divisor, 3),
                },
                already_has=already,
            )
        )
    out.sort(key=lambda c: -c.base_score)
    return out


def rescore(profile: GameProfile, run: dict, old_cfg: dict, new_cfg: dict, *, wishlists: dict[str, list[dict]],
            items: dict | None = None, attendance: Callable[[Player], Optional[tuple[int, int]]] | None = None, top: int = 3) -> dict:
    """"Re-score last run" (Config › Loot scoring, dual interfaces phase 4 — design §5.48): every drop of a past council
    scored again by the numbers alone, under the weights as they are (`old_cfg`) and as drafted (`new_cfg`). No model
    call, nothing written: a preview of what a weight change would have done. `run` = {date, drops: [{drop_id, item
    (Item), boss, to (who got it, or None)}], roster: [Player], awards: [LootAward] (the ledger BEFORE that night)} —
    each drop is scored against those same awards (the night's earlier picks don't count: the table compares weights,
    it does not replay the night). Returns {rows: [{drop_id, item, item_id (None = no id), boss, awarded, old: [{character, cls, spec, score}],
    new: […], old_pick, new_pick, moved}], moved: N, drops: N}."""
    rows = []
    for d in run.get("drops") or []:
        item = d["item"]
        tables = {}
        for which, cfg in (("old", old_cfg), ("new", new_cfg)):
            cands = candidates(profile, item, run.get("roster") or [], run.get("awards") or [], wishlists, run["date"], cfg=cfg, items=items,
                               attendance=attendance)
            pick = next((c.character for c in cands if not c.already_has), None)
            tables[which] = ([{"character": c.character, "cls": c.cls, "spec": c.spec, "score": c.base_score} for c in cands[:top]], pick)
        (old, old_pick), (new, new_pick) = tables["old"], tables["new"]
        rows.append({"drop_id": d.get("drop_id"), "item": item.name, "item_id": getattr(item, "id", None) or None, "boss": d.get("boss") or item.boss, "awarded": d.get("to"), "old": old, "new": new,
                     "old_pick": old_pick, "new_pick": new_pick, "moved": old_pick != new_pick})
    return {"rows": rows, "moved": sum(1 for r in rows if r["moved"]), "drops": len(rows)}
