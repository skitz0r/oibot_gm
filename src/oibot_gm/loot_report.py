"""The loot council's report (design §5.73): what each raider received over a window, read from the ledger the RC pastes
fill. THE place for an award's slot word (`slot_of`), its response kind (`response_kind`) and the Raiders table
(`raiders`). Nothing here writes; the scores the old council computed are not read.

- A slot is one of SLOTS: an RC export's equipLoc ("Hands", "One-Hand", "Held In Off-hand") and the item tables' slot
  ("shoulders", "two_hand", "ranged_weapon_stat") land on the same word. An award without one (a token, an older row)
  takes its item's slot; none at all is "".
- A response kind is major | minor | offspec | pass | disenchant | other, read from RC's button text (a guild may rename the buttons;
  "BiS" counts as major). An award from before RC pastes has no response: offspec when it was marked so, else other.
- Disenchanted loot (`award_kind` "disenchant": recorded to nobody, or to a raider with a Disenchant response) is nobody's
  loot: no raider's row counts it, and it sits in `raiders`' own `disenchanted` groups, one per raid. A raider it was awarded to
  was still at that raid.
- Raids per raider (Jon, 2026-12-16): the events some loot was imported to, in the window, that they signed up for
  (Join, Tentative or Bench on any of its raids, or a seat on it; No thanks and an away answer don't count), each once,
  and the events their own awards are tied to. An award tied to no event counts its day, unless one of those events
  that day holds it. An event nobody pasted loot for says nothing about who is due, so it never counts.
  Overdue = those raids after the last major.
- `basis` "attended" (Jon, 2026-12-30) counts the same looted events only for who was on the roster (rc_loot.rostered: a
  seat on any of its raids; never locked: a place in the groups on its board; neither: its Join answers) or took loot there."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .registry import Registry

SLOTS = ("head", "neck", "shoulders", "back", "chest", "wrist", "hands", "waist", "legs", "feet", "finger", "trinket",
         "weapon", "off_hand", "ranged")
SLOT_WORDS = {"head": "Head", "neck": "Neck", "shoulders": "Shoulder", "back": "Back", "chest": "Chest", "wrist": "Wrist",
              "hands": "Hands", "waist": "Waist", "legs": "Legs", "feet": "Feet", "finger": "Finger", "trinket": "Trinket",
              "weapon": "Weapon", "off_hand": "Off hand", "ranged": "Ranged"}
_ALIASES = {
    "head": "head", "neck": "neck", "shoulder": "shoulders", "shoulders": "shoulders", "back": "back", "cloak": "back",
    "chest": "chest", "robe": "chest", "wrist": "wrist", "wrists": "wrist", "hand": "hands", "hands": "hands", "waist": "waist",
    "legs": "legs", "feet": "feet", "finger": "finger", "ring": "finger", "trinket": "trinket",
    "onehand": "weapon", "twohand": "weapon", "mainhand": "weapon", "weapon": "weapon", "weaponmainhand": "weapon",
    "offhand": "off_hand", "heldinoffhand": "off_hand", "holdable": "off_hand", "shield": "off_hand", "weaponoffhand": "off_hand",
    "ranged": "ranged", "rangedright": "ranged", "thrown": "ranged", "relic": "ranged", "wand": "ranged",
    "rangedweaponprimary": "ranged", "rangedweaponstat": "ranged", "rangedweapon": "ranged",
}
_MAJOR = re.compile(r"major|\bbis\b|best in slot", re.I)
_MINOR = re.compile(r"minor|upgrade|main\s*-?\s*spec|\bms\b|need", re.I)
_OFF = re.compile(r"off\s*-?\s*spec|\bos\b|pvp", re.I)
_PASS = re.compile(r"pass|greed|transmog|sell", re.I)
_DE = re.compile(r"disenchant|\bde\b", re.I)
SIGNED = ("in", "maybe", "sub")  # Join, Tentative, Bench: signed up (No thanks and an away answer are not)
BASES = ("signups", "attended")  # the Raiders tab's switch: raids signed up for, or only those they were at
WINDOWS = {"4": 28, "8": 56, "12": 84, "all": None}  # the Raiders tab's menu: weeks → days (None: every award)


def slot_of(text) -> str | None:
    """'Hands' / 'INVTYPE_HAND' / 'two_hand' / 'Held In Off-hand' → one of SLOTS; None when the text names no slot."""
    t = re.sub(r"[^a-z]", "", str(text or "").lower().replace("invtype_", ""))
    if not t:
        return None
    return _ALIASES.get(t) or _ALIASES.get(t.rstrip("s"))


def award_slot(reg: Registry, a) -> str:
    """The slot an award fills: the file's own (LootAward.slot), else its item's on the tables; '' when neither says."""
    if getattr(a, "slot", None):
        return a.slot
    it = reg.item(a.item_id or None, a.item_name)
    return (slot_of(it.slot) or "") if it is not None else ""


def response_kind(response: str | None, offspec: bool = False) -> str:
    """major | minor | offspec | pass | disenchant | other — RC's button text read loosely; no response: offspec or other."""
    t = str(response or "")
    if not t:
        return "offspec" if offspec else "other"
    if _DE.search(t):
        return "disenchant"
    if _OFF.search(t):
        return "offspec"
    if _MAJOR.search(t):
        return "major"
    if _PASS.search(t):
        return "pass"
    if _MINOR.search(t):
        return "minor"
    return "other"


def award_kind(a) -> str:
    """One award's kind: "disenchant" when it was recorded to nobody, whatever its response; else its response's."""
    from .loot.session import DISENCHANT

    return "disenchant" if a.raider == DISENCHANT else response_kind(a.response, a.offspec)


def since_of(reg: Registry, window: str | None) -> tuple[str, date | None, int | None]:
    """The window menu's value ('4' | '8' | '12' | 'all'; anything else: '8') → (value, first day, days)."""
    w = str(window or "8")
    w = w if w in WINDOWS else "8"
    days = WINDOWS[w]
    return w, (reg.now_local().date() - timedelta(days=days) if days else None), days


def raiders(reg: Registry, ctx, *, window: str | None = "8", basis: str | None = "signups", rs=None) -> dict:
    """The Raiders tab: one row per person (a member by Discord id, every character of theirs; anyone else by name) who
    signed up for an event with imported loot (`basis` "attended": were on its roster) or received an award in the window. Each row: {key, member (the Discord id as text, None for someone
    nobody registered), name, cls, spec, raids, awards, major, minor,
    offspec, pass, other, last_major (ISO day or None), last_major_label, since_major (raids after the last major; every
    raid when there is none), per_raid (each raid oldest first: {day, day_label, items: [{item, item_id, kind}]}, [] items =
    nothing that raid)}; the awards themselves come from GET /api/loot/log?member=…
    when a row is opened. Sorted: the most raids since a major first (who is overdue). Beside the rows, `disenchanted`: every
    raid with loot, oldest first: {day, day_label, event (its key or None), label, items: [{item, item_id, slot, character (None
    when it was recorded to nobody), cls, spec}]} ([] = nothing disenchanted that raid)."""
    from . import rc_loot
    from .loot.session import DISENCHANT
    from .loot_ops import _log_owner, log_day

    w, since, _days = since_of(reg, window)
    basis = basis if basis in BASES else "signups"
    memo: dict = {}
    people: dict[str, dict] = {}
    alias: dict[str, str] = {}  # an award's event key (any part's) → the event's own key (part 0's)
    looted: dict[str, tuple[list, str | None]] = {}  # every event some loot was imported to → (its parts, its day)

    def person(key: str, name: str, cls, spec, uid) -> dict:
        return people.setdefault(key, {"key": key, "member": str(uid) if uid is not None else None, "name": name, "cls": cls, "spec": spec, "raids": {}, "awards": 0,
                                       "major": 0, "minor": 0, "offspec": 0, "pass": 0, "other": 0, "last_major": None, "_loot": {}})

    def member_row(m, c=None) -> dict:
        c = m.main or c or next(iter(m.active()), None)
        return person(f"m{m.discord_id}", c.label if c and c.name else m.display_name, c.cls if c else None, c.spec if c else None, m.discord_id)

    for e in {a.event for a in ctx.ledger if a.event and not a.void}:
        parts = rc_loot.event_parts(rs, e) if rs is not None else []
        key = parts[0].key if parts else e
        alias[e] = key
        looted[key] = (parts, parts[0].start.date().isoformat() if parts else None)
    scrap: dict[str, dict] = {}  # the disenchanted items, by raid

    def scrap_of(key: str, day: str) -> dict:
        return scrap.setdefault(key, {"day": day, "day_label": log_day(reg, day), "event": None, "label": log_day(reg, day), "items": []})

    for key, (parts, day) in looted.items():  # who signed up: Join, Tentative or Bench on any of its raids, or a seat on it
        if not parts or (since is not None and day < since.isoformat()):
            continue
        scrap_of(key, day)
        if basis == "attended":
            uids = rc_loot.rostered(parts)[0]
        else:
            uids = {int(pl.discord_id) for pt in parts for pl in pt.seated() if pl.discord_id is not None}
            uids |= {int(sg.discord_id) for pt in parts for sg in pt.signups.values() if sg.status in SIGNED and sg.source != "absence"}
        for uid in uids:
            m = reg.members.get(uid)
            if m is not None and not m.test:
                member_row(m)["raids"][key] = day
    de_ties: list[tuple[str, str, str]] = []  # (person, event key or "", day): at that raid, with nothing of their own to show for it
    for a in ctx.ledger:
        if a.void or (since is not None and a.received < since):
            continue
        h = _log_owner(reg, a, memo)
        k = award_kind(a)
        name = a.item_name or (it.name if (it := reg.item(a.item_id or None, None)) is not None else f"item {a.item_id}")
        if k == "disenchant":
            day, nobody = a.received.isoformat(), a.raider == DISENCHANT
            key = alias.get(a.event, a.event) if a.event else f"day:{day}"
            c = h[1] if h is not None and not nobody else None
            scrap_of(key, looted.get(key, ([], None))[1] or day)["items"].append(
                {"item": name, "item_id": a.item_id, "slot": award_slot(reg, a), "character": None if nobody else a.raider,
                 "cls": c.cls if c else None, "spec": c.spec if c else None})
            if not nobody:
                who = f"m{h[0].discord_id}" if h is not None and not h[0].test else f"n{a.raider.lower()}"
                de_ties.append((who, key if a.event else "", day))
            continue
        if h is not None and not h[0].test:
            p = member_row(h[0], h[1])
        else:
            p = person(f"n{a.raider.lower()}", a.raider, None, None, None)
        p["awards"] += 1
        p[k] += 1
        got = {"item": name, "item_id": a.item_id, "kind": k}
        if a.event:
            key = alias.get(a.event, a.event)  # their loot ties them to the event even when they never signed up for it or held a seat
            p["raids"].setdefault(key, looted.get(key, ([], None))[1] or a.received.isoformat())
            p["_loot"].setdefault(key, []).append(got)
        else:
            p.setdefault("_days", {}).setdefault(a.received.isoformat(), []).append(got)
        if k == "major" and (p["last_major"] is None or a.received.isoformat() > p["last_major"]):
            p["last_major"] = a.received.isoformat()
    for key, g in scrap.items():
        if g["items"] and (parts := looted.get(key, ([], None))[0]):
            g.update(event=key, label=rc_loot.event_label(reg, parts))
    for who, key, day in de_ties:  # someone who only ever took disenchants gets no row for it
        if (p := people.get(who)) is None:
            continue
        if key:
            p["raids"].setdefault(key, looted.get(key, ([], None))[1] or day)
        else:
            p.setdefault("_days", {}).setdefault(day, [])
    out = []
    for p in people.values():
        loot = p.pop("_loot")
        for d, got in p.pop("_days", {}).items():  # an award tied to no event: its day is a raid, unless a raid of theirs that day holds it
            key = next((x for x, day in p["raids"].items() if day == d), f"day:{d}")
            p["raids"].setdefault(key, d)
            loot.setdefault(key, []).extend(got)
        n = len(p["raids"])
        after = sum(1 for d in p["raids"].values() if p["last_major"] is None or d > p["last_major"])
        per_raid = [{"day": d, "day_label": log_day(reg, d), "items": loot.get(key, [])}
                    for key, d in sorted(p["raids"].items(), key=lambda kv: (kv[1], kv[0]))]
        out.append({**p, "raids": n, "since_major": after, "per_raid": per_raid,
                    "last_major_label": log_day(reg, p["last_major"]) if p["last_major"] else ""})
    out.sort(key=lambda r: (-r["since_major"], r["last_major"] or "", r["name"].lower()))
    return {"window": w, "basis": basis, "since": since.isoformat() if since else None, "rows": out,
            "disenchanted": sorted(scrap.values(), key=lambda g: g["day"])}
