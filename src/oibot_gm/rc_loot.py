"""The officers' RCLootCouncil paste tied to an event (design §5.72): which event an export belongs to, who in it was not
rostered, and an event's own loot. THE place for an award's `event` (LootAward.event = rc.event_id, part 0's key).

Nothing here writes: Registry.import_awards is the write (the same preview → rev → apply → Undo as every loot import),
POST /api/loot/import carries the event, GET /api/loot/event/{key} reads it back. The export's `instance` cell is never
read to find the event (an export can name the wrong raid): the award moments (the RC id's unix time) and the rostered
characters decide. A warning (who was not rostered) never blocks the add (warn, don't refuse)."""
from __future__ import annotations

from datetime import timedelta

from . import raidcycle as rc
from .registry import Registry

EARLY = timedelta(hours=1)  # an award this long before an event's start still counts as its loot (a pull before the hour)
AROUND = timedelta(days=7)  # the menu lists the events that started this close to the export's awards


def event_parts(rs: "rc.RaidStore", key: str) -> list["rc.RaidEvent"]:
    """The parts of the event `key` names (part 0's key, or any part's), [] when there is no such event."""
    ev = rs.events.get(key or "")
    if ev is None or ev.dropped:
        return []
    return [p for p in rc.event_parts(rs, ev) if not p.dropped]


def event_label(reg: Registry, parts: list) -> str:
    """'Barrow Deeps · Thu 10 Dec 8:00 PM' — the event as the menu and the log print it (its raids, its start)."""
    first = parts[0]
    return f"{rc.lineup_words(reg, [{'raid': p.instance} for p in parts])} · {reg.local12(first.start)}"


def _window(reg: Registry, parts: list):
    return parts[0].start - EARLY, max(rc.run_close_at(reg, p) for p in parts)


def rostered(parts: list) -> tuple[set[int], set[str]]:
    """Who the event rostered: Discord ids and character names (lower case). Each part's seats, or for a part never locked
    the people in the groups the officers built on its board (RaidEvent.layout, signup names); an event with neither: its
    Join answers."""
    ids, names = set(), set()

    def signed(sg) -> None:
        ids.add(int(sg.discord_id))
        names.update(str(n).lower() for n in (sg.character, sg.display_name) if n)

    for p in parts:
        seated = p.seated()
        for pl in seated:
            if pl.discord_id is not None:
                ids.add(int(pl.discord_id))
            names.update(str(n).lower() for n in (pl.character, pl.signup_name) if n)
        placed = set() if seated else {n for g in p.layout or [] for n in g}
        for sg in p.signups.values():
            if sg.display_name in placed and sg.status != "out":
                signed(sg)
    if not ids and not names:
        for p in parts:
            for sg in p.signups.values():
                if sg.status == "in":
                    signed(sg)
    return ids, names


def _was_rostered(reg: Registry, raider: str, ids: set[int], names: set[str]) -> bool:
    if raider.lower() in names:
        return True
    hit = reg.named_holder(raider)
    return hit is not None and int(hit[0].discord_id) in ids


def not_rostered(reg: Registry, rs: "rc.RaidStore", key: str | None, raiders) -> list[str]:
    """The export's characters the event did not roster, in the file's order, each once (a warning: the add still goes)."""
    parts = event_parts(rs, key or "")
    if not parts:
        return []
    ids, names = rostered(parts)
    out: list[str] = []
    for r in raiders:
        if r and r not in out and not _was_rostered(reg, r, ids, names):
            out.append(r)
    return out


def event_choices(reg: Registry, rs: "rc.RaidStore", rows) -> dict:
    """The event menu for an export's rows: {events: [{key, label}] newest first — the events (part 0's, never a rehearsal
    or a cancelled one) that started within AROUND of the awards —, suggested: the event whose time holds the most awards
    (EARLY before its start to its close); a tie goes to the event that rostered more of the export's characters, then
    to one that ran (locked or finished) over a sheet never locked; None when no award falls in
    any event's time}. Rows with no moment (an export without RC ids) match by the guild day."""
    rows = list(rows)
    moments = [r.received_at for r in rows if getattr(r, "received_at", None) is not None]
    days = [reg.import_day(r) for r in rows]
    if not days:
        return {"events": [], "suggested": None}
    lo_day, hi_day = min(days), max(days)
    out, best, best_score = [], None, (0, 0, False)
    for first in sorted(rs.events.values(), key=lambda e: e.starts_at, reverse=True):
        if not rc._first_part(first) or first.dropped or first.state == "cancelled" or rc.rehearsal_run(reg, first):
            continue
        day = first.start.astimezone(reg.tz).date()
        if not (lo_day - AROUND <= day <= hi_day + AROUND):
            continue
        parts = event_parts(rs, first.key)
        out.append({"key": first.key, "label": event_label(reg, parts)})
        start, end = _window(reg, parts)
        inside = sum(1 for m in moments if start <= m <= end)
        inside += sum(1 for r in rows if getattr(r, "received_at", None) is None and reg.import_day(r) == day)
        if not inside:
            continue
        ids, names = rostered(parts)
        ran = any(rc.ever_locked(p) for p in parts)
        # who was there outranks "it locked" (Jon, 2026-12-12): the night's real run was a sheet never locked, and the
        # locked event at the same hour was a leftover test with fewer of the export's names
        score = (inside, sum(1 for r in rows if _was_rostered(reg, r.raider, ids, names)), ran)
        if score > best_score:
            best, best_score = first.key, score
    return {"events": out, "suggested": best}


__all__ = ["event_choices", "event_label", "event_parts", "not_rostered", "rostered"]
