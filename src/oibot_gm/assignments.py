"""Assignments on the raid board (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §3, §4): THE place for
the stored model (RaidEvent.assignments, one RosterAssignments per roster), who may hold what (candidates / people) and
the one write path (apply). The game's lists come from the profile (profiles/<version>/assignments.yaml); no spell,
class or blessing name lives here.

People are keyed by the name the board shows (a signup's display name). raidcycle imports the Pydantic models from
here; this module imports raidcycle lazily, inside functions, so `RaidEvent` stays importable."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from .profiles import SpecInfo, option_for, provides

if TYPE_CHECKING:
    from .raidcycle import RaidEvent
    from .registry import Registry

LABEL_MAX = 40


class Holder(BaseModel):
    """What a person named in a roster's assignments was when they got their first job there (member id, class, spec):
    a later change of class or spec is how the prune knows their jobs no longer fit."""

    uid: str = ""
    cls: str = ""
    spec: str = ""


class Label(BaseModel):
    """An officer's one-off label and the people on it, in the order they were added."""

    text: str
    who: list[str] = Field(default_factory=list)


class RosterAssignments(BaseModel):
    """One roster's assignments (RaidEvent.assignments[str(roster index)])."""

    rows: dict[str, str] = Field(default_factory=dict)  # debuff row id → the one person keeping it up
    kits: dict[str, dict[str, str]] = Field(default_factory=dict)  # kit id → {name: choice id}
    # paladin name → {"*": blessing id for every class, "<Class>": id or "" (none, over the "*")}
    blessings: dict[str, dict[str, str]] = Field(default_factory=dict)
    labels: list[Label] = Field(default_factory=list)
    holders: dict[str, Holder] = Field(default_factory=dict)  # everyone named above


class AssignError(ValueError):
    """A refused assignment; its text is one full sentence for the person who asked."""


# ---------------------------------------------------------------- who is on which roster

def _roster_lists(ev: "RaidEvent") -> list[list[str]]:
    """Each roster's board names in board order: after the lock the rosters' seats, before it the officers' layout cut
    into rosters of `ev.assign_groups` groups (0 = one roster). Needs no registry (the prune runs at the store's save)."""
    from . import raidcycle as rc

    if ev.state != "open" and ev.rosters:
        out = []
        for r in ev.rosters:
            seated = [p.signup_name for p in r.selected]
            ordered = [n for g in r.groups for n in g if n in seated]
            out.append(ordered + [n for n in seated if n not in ordered])
        return out
    layout = ev.layout or []
    n = ev.assign_groups or len(layout) or 1
    allowed = rc.board_names(ev)
    return [[name for g in layout[i:i + n] for name in g if name in allowed] for i in range(0, len(layout), n)]


def roster_names(ev: "RaidEvent") -> list[set[str]]:
    """Who is on each roster's board (index = roster). Locked: the rosters' seats; open: the layout by `assign_groups`."""
    return [set(names) for names in _roster_lists(ev)]


def stamp_groups(reg: "Registry", ev: "RaidEvent") -> None:
    """Record how many groups make one roster, so roster_names can cut the layout without a registry (ruling R4)."""
    from . import raidcycle as rc

    ev.assign_groups = rc.groups_per_roster(reg, rc.run_size(reg, ev))


def _roster_count(reg: "Registry", ev: "RaidEvent") -> int:
    from . import raidcycle as rc

    if ev.state != "open" and ev.rosters:
        return len(ev.rosters)
    return max(len(_roster_lists(ev)), rc.run_rosters(reg, ev))


def _plays(reg: "Registry", ev: "RaidEvent", r: int) -> dict[str, tuple[str, str, str]]:
    """Roster r's people in board order: name → (member id, class, spec) as they play in this raid."""
    from . import raidcycle as rc

    lists = _roster_lists(ev)
    if r < 0 or r >= len(lists):
        return {}
    out: dict[str, tuple[str, str, str]] = {}
    if ev.state != "open" and ev.rosters:
        roster = ev.rosters[r]
        seat = {p.signup_name: p for p in roster.selected}
        for name in lists[r]:
            p = seat[name]
            uid = rc.player_uid(ev, p)
            out[name] = (str(uid) if uid is not None else "", p.cls, roster.spec_switches.get(name, p.spec))
        return out
    for name in lists[r]:
        sg = rc.signup_by_name(ev, name)
        if sg is None:
            continue
        s = rc.plays_in(reg, ev, sg)
        out[name] = (str(sg.discord_id), s.cls, s.spec)
    return out


def _spec(reg: "Registry", cls: str, spec: str) -> SpecInfo | None:
    try:
        return reg.profile.spec(cls, spec)
    except KeyError:
        return None


def candidates(reg: "Registry", ev: "RaidEvent", r: int, row_id: str) -> list[dict]:
    """Everyone on roster r who can keep up debuff row `row_id`, in board order: {name, cls, spell, art, abbr, on}
    (`on` = they hold the row)."""
    row = reg.profile.assignments.row(row_id)
    if row is None:
        raise AssignError(f"This game has no debuff called {row_id}.")
    held = ev.assignments.get(str(r), RosterAssignments()).rows.get(row_id)
    out = []
    for name, (_, cls, spec) in _plays(reg, ev, r).items():
        si = _spec(reg, cls, spec)
        opt = option_for(row, si) if si else None
        if opt:
            out.append({"name": name, "cls": cls, "spell": opt.spell, "art": opt.art, "abbr": opt.abbr, "on": name == held})
    return out


def people(reg: "Registry", ev: "RaidEvent", r: int, providers: list[str]) -> list[dict]:
    """Everyone on roster r whose class and spec match `providers` ("Class:Spec" / "Class:*"), in board order: {name, cls}."""
    out = []
    for name, (_, cls, spec) in _plays(reg, ev, r).items():
        si = _spec(reg, cls, spec)
        if si and provides(providers, si):
            out.append({"name": name, "cls": cls})
    return out


def blessing_of(ra: RosterAssignments, paladin: str, cls: str) -> str:
    """The blessing `paladin` gives class `cls`: the cell's own pick, else the row's All, else "" (none)."""
    row = ra.blessings.get(paladin) or {}
    return row[cls] if cls in row else row.get("*", "")


# ---------------------------------------------------------------- the one write path

def _named(ra: RosterAssignments) -> set[str]:
    return (set(ra.rows.values()) | {n for k in ra.kits.values() for n in k} | set(ra.blessings)
            | {n for lb in ra.labels for n in lb.who})


def _sync_holders(ra: RosterAssignments, plays: dict[str, tuple[str, str, str]]) -> None:
    """`holders` names exactly the people with a job: a new one is added as they play now, the last job gone drops them.
    A person who already holds a job keeps their record (the prune compares it with how they play now)."""
    kept = {}
    for name in sorted(_named(ra)):
        h = ra.holders.get(name)
        if h is None and name in plays:
            uid, cls, spec = plays[name]
            h = Holder(uid=uid, cls=cls, spec=spec)
        if h is not None:
            kept[name] = h
    ra.holders = kept


def _label_text(text: str) -> str:
    t = (text or "").strip()
    if len(t.splitlines()) > 1 or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in t):
        raise AssignError("A label is one line of text.")
    if not t:
        raise AssignError("A label needs at least one character.")
    if len(t) > LABEL_MAX:
        raise AssignError(f"A label is at most {LABEL_MAX} characters long.")
    return t


def _label(ra: RosterAssignments, text: str) -> Label | None:
    t = (text or "").strip().lower()
    return next((lb for lb in ra.labels if lb.text.lower() == t), None)


def apply(reg: "Registry", ev: "RaidEvent", r: int, field: str, member: str = "", value: str = "", text: str = "") -> str:
    """THE write of an assignment (every surface calls it through RaidMixin.assign; the caller saves the event):
    `field` = row:<id> | kit:<id> | bless:* | bless:<Class> | label (see the plan's field grammar). Returns the log line,
    one sentence saying what the assignment now is (it names the person assigned, not the officer); raises AssignError
    with a sentence for the person."""
    stamp_groups(reg, ev)
    if r < 0 or r >= _roster_count(reg, ev):
        raise AssignError(f"This event has no roster {r + 1}.")
    plays = _plays(reg, ev, r)
    member = (member or "").strip()
    if member and member not in plays:
        raise AssignError(f"{member} is not in a group of this roster.")
    defs = reg.profile.assignments
    ra = ev.assignments.get(str(r)) or RosterAssignments()
    kind, _, ident = field.partition(":")  # the field's own id (a row, a kit, a class): no schedule ident

    def can(providers_ok) -> bool:
        _, cls, spec = plays[member]
        si = _spec(reg, cls, spec)
        return bool(si and providers_ok(si))

    if kind == "row" and ident:
        row = defs.row(ident)
        if row is None:
            raise AssignError(f"This game has no debuff called {ident}.")
        prev = ra.rows.get(ident)
        if not member or member == prev:
            ra.rows.pop(ident, None)
            line = f"{prev} no longer keeps up {row.name}." if prev else f"Nobody keeps up {row.name}."
        else:
            if not can(lambda si: option_for(row, si) is not None):
                raise AssignError(f"{member} cannot keep up {row.name}.")
            _, cls, spec = plays[member]
            ra.rows[ident] = member
            line = f"{member} has {option_for(row, _spec(reg, cls, spec)).spell}."
    elif kind == "kit" and ident:
        kit = defs.kit(ident)
        if kit is None:
            raise AssignError(f"This game has no {ident} to bring.")
        if not member:
            raise AssignError(f"Choose who brings {kit.name}.")
        if not can(lambda si: provides(kit.providers, si)):
            raise AssignError(f"{member} cannot bring {kit.name}.")
        choice = next((c for c in kit.choices if c.id == value), None) if value else None
        if value and choice is None:
            raise AssignError(f"{kit.name} has no choice called {value}.")
        picks = ra.kits.setdefault(ident, {})
        if choice:
            picks[member] = value
            line = f"{member} brings {choice.name}."
        else:
            picks.pop(member, None)
            line = f"{member} brings nothing for {kit.name}."
        if not picks:
            ra.kits.pop(ident, None)
    elif kind == "bless" and ident:
        bl = defs.blessings
        if bl is None:
            raise AssignError("This game has no blessings to give.")
        if not member:
            raise AssignError(f"Choose who gives {bl.name}.")
        if not can(lambda si: provides(bl.providers, si)):
            raise AssignError(f"{member} cannot give {bl.name}.")
        choice = next((c for c in bl.choices if c.id == value), None) if value else None
        if value and choice is None:
            raise AssignError(f"{bl.name} has no choice called {value}.")
        if ident == "*":
            if choice:
                ra.blessings[member] = {"*": value}
                line = f"{member} gives {choice.name} to every class."
            else:
                ra.blessings.pop(member, None)
                line = f"{member} gives no blessings."
        else:
            if ident not in reg.profile.classes:
                raise AssignError(f"This game has no class called {ident}.")
            row = ra.blessings.setdefault(member, {})
            if choice:
                row[ident] = value
                line = f"{member} gives {choice.name} to every {ident}."
            else:
                if "*" in row:
                    row[ident] = ""
                else:
                    row.pop(ident, None)
                line = f"{member} gives no blessing to {ident}."
            if not row:
                ra.blessings.pop(member, None)
    elif kind == "label" and not ident:
        if value in ("add", "drop"):
            t = _label_text(text)
            found = _label(ra, t)
            if value == "add":
                if found is not None:
                    raise AssignError(f"This roster already has a label called {found.text}.")
                ra.labels.append(Label(text=t))
                line = f"The label {t} was added."
            else:
                if found is None:
                    raise AssignError(f"This roster has no label called {t}.")
                ra.labels.remove(found)
                line = f"The label {found.text} was removed."
        elif value in ("on", "off"):
            if not (text or "").strip():
                raise AssignError("Choose which label to put a person on or take a person off.")
            found = _label(ra, text)
            if found is None:
                raise AssignError(f"This roster has no label called {(text or '').strip()}.")
            if not member:
                raise AssignError(f"Choose who goes on {found.text}.")
            if value == "on":
                if member not in found.who:
                    found.who.append(member)
                line = f"{member} is on {found.text}."
            else:
                if member in found.who:
                    found.who.remove(member)
                line = f"{member} is off {found.text}."
        else:
            raise AssignError("A label can be added, removed, or have a person put on or taken off.")
    else:
        raise AssignError("The raid board assigns debuffs, what each person brings, blessings and labels, and nothing else.")

    _sync_holders(ra, plays)
    ev.assignments[str(r)] = ra
    return line
