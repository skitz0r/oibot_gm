"""The loot council's report (design §5.73): what each raider received over a window, read from the ledger the RC pastes
fill. THE place for an award's slot word (`slot_of`), its response kind (`response_kind`) and the Raiders table
(`raiders`). Nothing here writes; the scores the old council computed are not read.

- A slot is one of SLOTS: an RC export's equipLoc ("Hands", "One-Hand", "Held In Off-hand") and the item tables' slot
  ("shoulders", "two_hand", "ranged_weapon_stat") land on the same word. An award without one (a token, an older row)
  takes its item's slot; none at all is "".
- A response kind is major | minor | offspec | pass | other, read from RC's button text (a guild may rename the buttons;
  "BiS" counts as major). An award from before RC pastes has no response: offspec when it was marked so, else other.
- Raids per raider: the done runs they attended in the window (Registry.attendance_runs, the bench counts) and the
  events their awards are tied to, each once (an event counts once when they attended any of its raids); an award tied to no event counts its day, unless they raided that day. Upgrades = major + minor. Overdue = raids attended after the last major."""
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
_PASS = re.compile(r"pass|greed|transmog|disenchant|\bde\b|sell", re.I)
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
    """major | minor | offspec | pass | other — RC's button text read loosely; no response: offspec or other."""
    t = str(response or "")
    if not t:
        return "offspec" if offspec else "other"
    if _OFF.search(t):
        return "offspec"
    if _MAJOR.search(t):
        return "major"
    if _PASS.search(t):
        return "pass"
    if _MINOR.search(t):
        return "minor"
    return "other"


def since_of(reg: Registry, window: str | None) -> tuple[str, date | None, int | None]:
    """The window menu's value ('4' | '8' | '12' | 'all'; anything else: '8') → (value, first day, days)."""
    w = str(window or "8")
    w = w if w in WINDOWS else "8"
    days = WINDOWS[w]
    return w, (reg.now_local().date() - timedelta(days=days) if days else None), days


def raiders(reg: Registry, ctx, *, window: str | None = "8", rs=None) -> dict:
    """The Raiders tab: one row per person (a member by Discord id, every character of theirs; anyone else by name) who
    attended a raid or received an award in the window. Each row: {key, member (the Discord id as text, None for someone
    nobody registered), name, cls, spec, raids, awards, major, minor,
    offspec, pass, other, upgrades_per_raid (None: no raids), last_major (ISO day or None), last_major_label, since_major
    (raids after the last major; every raid when there is none)}; the awards themselves come from GET /api/loot/log?member=…
    when a row is opened. Sorted: the most raids since a major first (who is overdue)."""
    from .loot_ops import _log_owner, log_day

    w, since, days = since_of(reg, window)
    memo: dict = {}
    people: dict[str, dict] = {}
    held: dict[str, set] = {}

    def parts_of(key: str) -> set:
        """Every run key of the event an award is tied to (part 0's key names it), once per event."""
        if key not in held:
            from . import rc_loot

            held[key] = {key} | ({pt.key for pt in rc_loot.event_parts(rs, key)} if rs is not None else set())
        return held[key]

    def person(key: str, name: str, cls, spec, uid) -> dict:
        return people.setdefault(key, {"key": key, "member": str(uid) if uid is not None else None, "name": name, "cls": cls, "spec": spec, "raids": {}, "awards": 0,
                                       "major": 0, "minor": 0, "offspec": 0, "pass": 0, "other": 0, "last_major": None})

    for m in reg.members.values():
        if m.test:
            continue
        rows = reg.attendance_runs(m, days or 3650)
        went = {r["key"]: str(r.get("start") or "")[:10] for r in rows if r.get("attended_view")}
        if not went:
            continue
        c = m.main or next(iter(m.active()), None)
        p = person(f"m{m.discord_id}", c.label if c and c.name else m.display_name, c.cls if c else None, c.spec if c else None, m.discord_id)
        p["raids"].update(went)
    for a in ctx.ledger:
        if a.void or (since is not None and a.received < since) or a.raider == "disenchant":
            continue
        h = _log_owner(reg, a, memo)
        if h is not None and not h[0].test:
            m = h[0]
            c = m.main or h[1]
            p = person(f"m{m.discord_id}", c.label if c and c.name else m.display_name, c.cls if c else None, c.spec if c else None, m.discord_id)
        else:
            p = person(f"n{a.raider.lower()}", a.raider, None, None, None)
        p["awards"] += 1
        k = response_kind(a.response, a.offspec)
        p[k] += 1
        if a.event:
            parts = parts_of(a.event)
            if not any(k in p["raids"] for k in parts):  # attended another part of that event: one raid, not two
                p["raids"].setdefault(a.event, a.received.isoformat())
        else:
            p.setdefault("_days", set()).add(a.received.isoformat())
        if k == "major" and (p["last_major"] is None or a.received.isoformat() > p["last_major"]):
            p["last_major"] = a.received.isoformat()
    out = []
    for p in people.values():
        for d in p.pop("_days", ()):  # an award tied to no event: its day is a raid, unless a raid of theirs that day holds it
            if d not in p["raids"].values():
                p["raids"][f"day:{d}"] = d
        n = len(p["raids"])
        up = p["major"] + p["minor"]
        after = sum(1 for d in p["raids"].values() if p["last_major"] is None or d > p["last_major"])
        out.append({**p, "raids": n, "since_major": after, "upgrades_per_raid": round(up / n, 2) if n else None,
                    "last_major_label": log_day(reg, p["last_major"]) if p["last_major"] else ""})
    out.sort(key=lambda r: (-r["since_major"], r["last_major"] or "", r["name"].lower()))
    return {"window": w, "since": since.isoformat() if since else None, "rows": out}
