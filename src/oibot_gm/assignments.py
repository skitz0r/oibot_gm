"""Assignments on the raid board (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §3, §4): THE place for
the stored model (RaidEvent.assignments, one RosterAssignments per roster), who may hold what (candidates / people) and
the one write path (apply). The game's lists come from the profile (profiles/<version>/assignments.yaml); no spell,
class or blessing name lives here.

People are keyed by the name the board shows (a signup's display name). raidcycle imports the Pydantic models from
here; this module imports raidcycle lazily, inside functions, so `RaidEvent` stays importable."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, field_validator

from .profiles import SpecInfo, option_for, provides

if TYPE_CHECKING:
    from .raidcycle import RaidEvent
    from .registry import Registry

LABEL_MAX = 40


class Holder(BaseModel):
    """What a person named in a roster's assignments was when they got their first job there (member id, class, spec,
    character): a later change of character, class or spec is how the prune knows their jobs no longer fit. A record
    from before `character` was kept has "" there (not recorded: the class and spec decide alone)."""

    uid: str = ""
    cls: str = ""
    spec: str = ""
    character: str = ""


class Label(BaseModel):
    """An officer's one-off label and the people on it, in the order they were added."""

    text: str
    who: list[str] = Field(default_factory=list)


class RosterAssignments(BaseModel):
    """One roster's assignments (RaidEvent.assignments[str(roster index)])."""

    rows: dict[str, list[str]] = Field(default_factory=dict)  # debuff row id → the people keeping it up, in the order given
    kits: dict[str, dict[str, str]] = Field(default_factory=dict)  # kit id → {name: choice id}
    # paladin name → {"*": blessing id for every class, "<Class>": id or "" (none, over the "*")}
    blessings: dict[str, dict[str, str]] = Field(default_factory=dict)
    labels: list[Label] = Field(default_factory=list)
    holders: dict[str, Holder] = Field(default_factory=dict)  # everyone named above

    @field_validator("rows", mode="before")
    @classmethod
    def _rows_as_lists(cls, v):
        """A row saved before it could hold several people stored one name: read it as a list of one."""
        if isinstance(v, dict):
            return {k: ([x] if isinstance(x, str) else list(x or [])) for k, x in v.items() if x}
        return v


class AssignError(ValueError):
    """A refused assignment; its text is one full sentence for the person who asked."""


ENDED = "This event has finished or was cancelled, so its assignments stay as they are."  # RaidMixin.assign's refusal; the wizard's last screen


# ---------------------------------------------------------------- who is on which roster

def _roster_lists(ev: "RaidEvent", groups: int | None = None) -> list[list[str]]:
    """Each roster's board names in board order: after the lock the rosters' seats, before it the officers' layout cut
    into rosters of `groups` groups (None = the event's stamped `assign_groups`; 0 = one roster). Needs no registry (the
    prune runs at the store's save); a reader with one passes groups_of(reg, ev)."""
    from . import raidcycle as rc

    if ev.state != "open" and ev.rosters:
        out = []
        for r in ev.rosters:
            seated = [p.signup_name for p in r.selected]
            ordered = [n for g in r.groups for n in g if n in seated]
            out.append(ordered + [n for n in seated if n not in ordered])
        return out
    layout = ev.layout or []
    n = (ev.assign_groups if groups is None else groups) or len(layout) or 1
    allowed = rc.board_names(ev)
    return [[name for g in layout[i:i + n] for name in g if name in allowed] for i in range(0, len(layout), n)]


def roster_names(ev: "RaidEvent", groups: int | None = None) -> list[set[str]]:
    """Who is on each roster's board (index = roster). Locked: the rosters' seats; open: the layout by `groups` (None =
    the stamped `assign_groups`)."""
    return [set(names) for names in _roster_lists(ev, groups)]


def groups_of(reg: "Registry", ev: "RaidEvent") -> int:
    """How many groups make one roster of this raid, read from the registry (writes nothing: a reader's number)."""
    from . import raidcycle as rc

    return rc.groups_per_roster(reg, rc.run_size(reg, ev))


def stamp_groups(reg: "Registry", ev: "RaidEvent") -> None:
    """Record how many groups make one roster, so roster_names can cut the layout without a registry (ruling R4).
    Writers only: a read (view, candidates, people) passes groups_of instead and leaves the event as it was."""
    ev.assign_groups = groups_of(reg, ev)


def _roster_count(reg: "Registry", ev: "RaidEvent") -> int:
    from . import raidcycle as rc

    if ev.state != "open" and ev.rosters:
        return len(ev.rosters)
    return max(len(_roster_lists(ev, groups_of(reg, ev))), rc.run_rosters(reg, ev))


def roster_count(reg: "Registry", ev: "RaidEvent") -> int:
    """How many rosters this event keeps assignments for (apply refuses a roster past it); a read, writes nothing.
    Plain text's context lists each of them (configops.assignments_text)."""
    return _roster_count(reg, ev)


NONE_WORDS = ("", "none", "nothing", "no", "clear", "off")
OFF_WORDS = ("off", "remove", "clear", "take off", "none")  # a debuff row taken from someone (ruling R7: value "off")
EVERY_CLASS_WORDS = ("*", "all", "everyone", "everybody", "every class", "all classes")


def _match(word: str, named: list[tuple[str, list[str]]]) -> str | None:
    """The one id among `named` ((id, its words)) that `word` names: exactly, in any case (an id, a name, a spell, an
    abbreviation), else as the start of one of its words ("sunder" → Sunder Armor, "kings" → Blessing of Kings). None
    when nothing or more than one id matches."""
    w = " ".join((word or "").lower().split())
    if not w:
        return None
    exact = {i for i, words in named if w in {x.lower() for x in words}}
    if exact:
        return exact.pop() if len(exact) == 1 else None
    loose = {i for i, words in named if any(x.lower().startswith(w) or any(t.startswith(w) for t in x.lower().split()) for x in words)}
    return loose.pop() if len(loose) == 1 else None


def resolve_words(reg: "Registry", field: str, value: str = "") -> tuple[str, str]:
    """A plain-text request's words onto the field grammar's ids (configops' run_assign): a debuff row named by its id,
    its name, one of its spells or their abbreviations ("sunder" → row:armor); a kit by id or name, else by a choice
    only one kit holds (within the group the field names: "kit:totems" + "stoneskin" → kit:totem_earth; or the field's
    own words: "kit:stoneskin"), an ambiguous word left on the group ("kit:totems"); a kit's or the
    blessings' choice by id, name, abbreviation or one word of its name ("recklessness", "kings"); a row's "remove" /
    "clear" = "off"; a class by its name
    or its plural ("warriors" → bless:Warrior), every class by "all" / "everyone" (bless:*); "none" as a choice = "".
    Words it cannot place stay as written, so apply refuses them in its own sentence. A label is returned unchanged."""
    defs = reg.profile.assignments
    kind, sep, ident = (field or "").strip().partition(":")
    kind, ident, value = kind.strip().lower(), ident.strip(), (value or "").strip()

    def words(c) -> list[str]:
        return [c.id, c.name, c.abbr] + ([c.short] if c.short else [])

    def choice(kit) -> str:
        if value.lower() in NONE_WORDS:
            return ""
        return (_match(value, [(c.id, words(c)) for c in kit.choices]) or value) if kit is not None else value

    if kind == "row" and sep:
        ident = _match(ident, [(r.id, [r.id, r.name] + [x for o in r.options for x in (o.spell, o.abbr)]) for r in defs.rows]) or ident
        return f"row:{ident}", "off" if value.lower() in OFF_WORDS else value
    if kind == "kit" and sep:
        kit_id = _match(ident, [(k.id, [k.id, k.name]) for k in defs.kits])
        if kit_id is None:  # a group's name ("totems") or a choice's own words ("kit:stoneskin"): the one kit holding it
            group = _match(ident, [(g.id, [g.id, g.name, g.name.rstrip("s")]) for g in defs.groups])
            pool = defs.grouped(group) if group else defs.kits
            said = value if value.lower() not in NONE_WORDS else ""
            word = said or ("" if group else ident)
            kit_id = _match(word, [(k.id, [w for c in k.choices for w in words(c)]) for k in pool]) if word else None
            if kit_id is None:
                return f"kit:{group or ident}", value
            if not value:  # the field named the choice itself; a "none" said beside it stays none
                value = word
        return f"kit:{kit_id}", choice(defs.kit(kit_id))
    if kind == "bless" and sep:
        if ident.lower() in EVERY_CLASS_WORDS:
            ident = "*"
        else:
            ident = _match(ident, [(c, [c, reg.profile.plurals.get(c, c)]) for c in reg.profile.classes]) or ident
        return f"bless:{ident}", choice(defs.blessings)
    return field, value


def _plays(reg: "Registry", ev: "RaidEvent", r: int) -> dict[str, tuple[str, str, str, str]]:
    """Roster r's people in board order: name → (member id, class, spec, character) as they play in this raid (a locked
    seat's own spec: the solve and every later switch write the spec played onto the seat)."""
    from . import raidcycle as rc

    lists = _roster_lists(ev, groups_of(reg, ev))
    if r < 0 or r >= len(lists):
        return {}
    out: dict[str, tuple[str, str, str, str]] = {}
    if ev.state != "open" and ev.rosters:
        roster = ev.rosters[r]
        seat = {p.signup_name: p for p in roster.selected}
        for name in lists[r]:
            p = seat[name]
            uid = rc.player_uid(ev, p)
            out[name] = (str(uid) if uid is not None else "", p.cls, p.spec, p.character or "")
        return out
    for name in lists[r]:
        sg = rc.signup_by_name(ev, name)
        if sg is None:
            continue
        s = rc.plays_in(reg, ev, sg)
        out[name] = (str(sg.discord_id), s.cls, s.spec, s.character)
    return out


def _spec(reg: "Registry", cls: str, spec: str) -> SpecInfo | None:
    try:
        return reg.profile.spec(cls, spec)
    except KeyError:
        return None


def candidates(reg: "Registry", ev: "RaidEvent", r: int, row_id: str, *, plays: dict | None = None) -> list[dict]:
    """Everyone on roster r who can keep up debuff row `row_id`, in board order: {name, cls, spell, art, abbr, on}
    (`on` = they hold the row). `plays`: roster r's _plays when the caller already read it (view)."""
    row = reg.profile.assignments.row(row_id)
    if row is None:
        raise AssignError(f"This game has no debuff called {row_id}.")
    held = ev.assignments.get(str(r), RosterAssignments()).rows.get(row_id) or []
    out = []
    for name, (_, cls, spec, _c) in (_plays(reg, ev, r) if plays is None else plays).items():
        si = _spec(reg, cls, spec)
        opt = option_for(row, si) if si else None
        if opt:
            out.append({"name": name, "cls": cls, "spell": opt.spell, "art": opt.art, "abbr": opt.abbr, "on": name in held})
    return out


def people(reg: "Registry", ev: "RaidEvent", r: int, providers: list[str], *, plays: dict | None = None) -> list[dict]:
    """Everyone on roster r whose class and spec match `providers` ("Class:Spec" / "Class:*"), in board order: {name, cls}."""
    out = []
    for name, (_, cls, spec, _c) in (_plays(reg, ev, r) if plays is None else plays).items():
        si = _spec(reg, cls, spec)
        if si and provides(providers, si):
            out.append({"name": name, "cls": cls})
    return out


def giver(reg: "Registry", providers: list[str] | None = None) -> str:
    """Who gives the blessings (or, with `providers`, who brings a group of kits), in a word from the profile: the
    providers' one class in lower case ('paladin'), "" when they are several classes or there are none (the caller then
    names the thing instead)."""
    if providers is None:
        bl = reg.profile.assignments.blessings
        providers = bl.providers if bl is not None else []
    classes = {p.partition(":")[0] for p in providers}
    return next(iter(classes)).lower() if len(classes) == 1 else ""


def blessing_of(ra: RosterAssignments, paladin: str, cls: str) -> str:
    """The blessing `paladin` gives class `cls`: the cell's own pick, else the row's All, else "" (none)."""
    row = ra.blessings.get(paladin) or {}
    return row[cls] if cls in row else row.get("*", "")


# ---------------------------------------------------------------- the site's read model

def _choices(kit) -> list[dict]:
    return [{"id": c.id, "name": c.name, "art": c.art, "abbr": c.abbr} for c in kit.choices]


def view(reg: "Registry", ev: "RaidEvent", r: int) -> dict:
    """Roster r's assignments as the event page draws them (spec §3, §5, §9): {rows, kits, groups, blessings, labels,
    people}. Only what someone on the roster can do is here (§3e): a debuff row with ≥ 1 candidate ({id, name, who:
    candidates}), a kit of no group with ≥ 1 person ({id, name, choices, who: [{name, cls, choice}]}, choice "" = none),
    a group of kits (Totems) with ≥ 1 person providing any of them, as ONE entry ({id, name, columns: [{id (the kit's),
    name, short (the select's word), choices}], who: [{name, cls, picks: {kit id: choice id, only what is picked}}]}) —
    its kits are not also in `kits` —, and `blessings` null with
    no paladin, else {choices, classes (the roster's, in classes.yaml order), rows: [{name, all, cells}]} — `all` the
    row's every-class pick ("" unset), `cells` the EFFECTIVE blessing per class (blessing_of), so the page never works
    out which pick wins. `labels` [{text, who: [{name, cls}]}]; `people` = the roster ({name, cls}), for a label."""
    plays = _plays(reg, ev, r)  # cut by groups_of, the number every write stamps; a read writes nothing
    defs = reg.profile.assignments
    ra = ev.assignments.get(str(r)) or RosterAssignments()
    cls_of = {name: cls for name, (_, cls, _s, _c) in plays.items()}
    rows = [{"id": row.id, "name": row.name, "who": who} for row in defs.rows
            if (who := candidates(reg, ev, r, row.id, plays=plays))]
    kits = []
    for kit in defs.kits:
        if kit.group:
            continue  # drawn in its group's card
        who = people(reg, ev, r, kit.providers, plays=plays)
        if who:
            picks = ra.kits.get(kit.id, {})
            kits.append({"id": kit.id, "name": kit.name, "choices": _choices(kit),
                         "who": [{**p, "choice": picks.get(p["name"], "")} for p in who]})
    blessings = None
    bl = defs.blessings
    paladins = people(reg, ev, r, bl.providers, plays=plays) if bl is not None else []
    if paladins:
        here = set(cls_of.values())
        classes = [c for c in reg.profile.classes if c in here]
        blessings = {"choices": _choices(bl), "classes": classes,
                     "rows": [{"name": p["name"], "all": (ra.blessings.get(p["name"]) or {}).get("*", ""),
                               "cells": {c: blessing_of(ra, p["name"], c) for c in classes}} for p in paladins]}
    groups = []
    for g in defs.groups:
        cols = defs.grouped(g.id)
        anyone = sorted({p for k in cols for p in k.providers})
        who = people(reg, ev, r, anyone, plays=plays)
        if who and cols:
            groups.append({"id": g.id, "name": g.name,
                           "columns": [{"id": k.id, "name": k.name, "short": k.short or k.name, "choices": _choices(k)} for k in cols],
                           "who": [{**p, "picks": {k.id: c for k in cols if (c := (ra.kits.get(k.id) or {}).get(p["name"]))}}
                                   for p in who]})
    labels = [{"text": lb.text, "who": [{"name": n, "cls": cls_of.get(n, "")} for n in lb.who]} for lb in ra.labels]
    return {"rows": rows, "kits": kits, "groups": groups, "blessings": blessings, "labels": labels,
            "people": [{"name": n, "cls": c} for n, c in cls_of.items()]}


# ---------------------------------------------------------------- the board post's lines

def _blessing_line(reg: "Registry", ra: RosterAssignments, paladin: str, classes: list[str]) -> str | None:
    """One paladin's blessings as the board post prints them: "**Aldric** — " + _blessing_text, escaped for Discord.
    None when they give nothing on this roster."""
    text = _blessing_text(reg, ra, paladin, classes, esc=_esc)
    return f"**{_esc(paladin)}** — {text}" if text else None


def _blessing_text(reg: "Registry", ra: RosterAssignments, paladin: str, classes: list[str], *, esc=str) -> str | None:
    """One paladin's blessings as read out on raid night, without their name: the roster's classes grouped by the
    blessing they get, groups in classes.yaml order, each blessing by its `short` name, joined by " · " ("Might: warriors,
    rogues · Wisdom: everyone else"). One blessing for every class: "Kings: everyone". With every class given something
    and two groups or more, the largest group after the first goes last and reads "everyone else". None when they give
    nothing on this roster. `esc` = how a blessing's name is printed (the post escapes it; a member's own line is plain)."""
    from .constants import PAGE_WORDS

    words = PAGE_WORDS["assignments"]
    bl = reg.profile.assignments.blessings
    names = {c.id: c.short or c.name for c in bl.choices} if bl is not None else {}
    groups: dict[str, list[str]] = {}
    for c in classes:
        b = blessing_of(ra, paladin, c)
        if b in names:
            groups.setdefault(b, []).append(c)
    if not groups:
        return None
    order = list(groups)
    covered = sum(len(v) for v in groups.values()) == len(classes)
    rest = ""
    if covered and len(order) == 1:
        return f"{esc(names[order[0]])}: {words['everyone']}"
    if covered and len(order) >= 2:
        rest = max(order[1:], key=lambda b: len(groups[b]))
        order = [b for b in order if b != rest] + [rest]
    plural = reg.profile.plurals
    parts = [f"{esc(names[b])}: " + (words["everyone_else"] if b == rest else ", ".join(plural.get(c, c) for c in groups[b]))
             for b in order]
    return " · ".join(parts)


def _esc(text: str) -> str:
    import discord

    return discord.utils.escape_markdown(str(text))


def post_sections(reg: "Registry", ev: "RaidEvent", r: int) -> list[tuple[str, list[str]]]:
    """Roster r's assignments as the board post prints them (spec §5 "Discord board post"), by job as read out on raid
    night: [(heading, lines)] — Debuffs (each held row by the SPELL its holders bring, a line per spell with everyone on it,
    then each ungrouped kit's choices with who brings them: "Sunder Armor — **Brakk**, **Grom**", "Curse of the Elements
    — **Nyx**, **Thorn**"), each group of kits
    under its profile name (a line per person with a pick, their picks' short names in kit order: "**Korr** —
    Stoneskin, Mana Spring"), Blessings (a line per paladin
    who gives any: _blessing_line), Other (each label with its people: "Interrupts — **Sile**, **Pim**"). Only what is
    assigned: no line for a row, kit or label nobody holds, no section without lines; [] when nothing is. Headings are
    PAGE_WORDS["assignments"]; every name and label goes through escape_markdown (a label is the officer's prose)."""
    from .constants import PAGE_WORDS

    words = PAGE_WORDS["assignments"]
    ra = ev.assignments.get(str(r))
    if ra is None:
        return []
    defs = reg.profile.assignments
    plays = _plays(reg, ev, r)
    order = {name: i for i, name in enumerate(plays)}

    def people(names) -> str:
        return ", ".join(f"**{_esc(n)}**" for n in sorted(names, key=lambda n: order.get(n, len(order))))

    debuffs = []
    for row in defs.rows:
        by_spell: dict[str, list[str]] = {}
        for who in ra.rows.get(row.id) or []:
            by_spell.setdefault(_spell(reg, ra, row, who, plays), []).append(who)
        for spell, who in by_spell.items():
            debuffs.append(f"{_esc(spell)} — {people(who)}")
    for kit in defs.kits:
        if kit.group:
            continue  # posted per person under its group's heading
        picks = ra.kits.get(kit.id) or {}
        for choice in kit.choices:
            who = [n for n, c in picks.items() if c == choice.id]
            if who:
                debuffs.append(f"{_esc(choice.name)} — {people(who)}")
    grouped = []
    for g in defs.groups:
        cols = defs.grouped(g.id)
        named = {n for k in cols for n in (ra.kits.get(k.id) or {})}
        lines = []
        for n in sorted(named, key=lambda n: order.get(n, len(order))):
            picks = [_choice_short(k, (ra.kits.get(k.id) or {}).get(n)) for k in cols]
            picks = [_esc(x) for x in picks if x]
            if picks:
                lines.append(f"**{_esc(n)}** — {', '.join(picks)}")
        if lines:
            grouped.append((g.name, lines))
    blessings = []
    if ra.blessings:
        here = {cls for _, cls, _s, _c in plays.values()}
        classes = [c for c in reg.profile.classes if c in here]
        for paladin in sorted(ra.blessings, key=lambda n: order.get(n, len(order))):
            line = _blessing_line(reg, ra, paladin, classes)
            if line:
                blessings.append(line)
    other = [f"{_esc(lb.text)} — {people(lb.who)}" for lb in ra.labels if lb.who]
    return ([(words["debuffs"], debuffs)] if debuffs else []) + grouped \
        + [(words[k], lines) for k, lines in (("blessings", blessings), ("other", other)) if lines]


def _choice_short(kit, pick: str | None) -> str:
    """The name the post reads for `pick` of `kit` (its `short`, else its name); "" for no pick or an unknown one."""
    c = next((c for c in kit.choices if c.id == pick), None) if pick else None
    return (c.short or c.name) if c is not None else ""


def _spell(reg: "Registry", ra: RosterAssignments, row, who: str, plays: dict) -> str:
    """The spell `who` brings for debuff row `row`, by how they play now (else as they were when given it), else the
    row's own name."""
    now, was = plays.get(who), ra.holders.get(who) or Holder()
    si = _spec(reg, *((now[1], now[2]) if now else (was.cls, was.spec)))
    opt = option_for(row, si) if si else None
    return opt.spell if opt else row.name


# ---------------------------------------------------------------- a member's own

def board_name(ev: "RaidEvent", uid: int) -> str | None:
    """The name member `uid` goes by on this event's board: their seat's name once locked, else their signup's display
    name; None when they are on neither."""
    seat = ev.seat_of(uid) if ev.state != "open" else None
    if seat:
        return seat[1].signup_name
    s = ev.signups.get(str(uid))
    return s.display_name if s else None


def mine(reg: "Registry", ev: "RaidEvent", name: str, roster: int | None = None) -> list[str]:
    """What `name` keeps up on this event, every roster they are on (`roster` = that one alone), as plain names with no
    sentence: their debuff rows (the SPELL they bring, as the post prints it), their kit choices (the choice's name), their
    blessings when they are a paladin with anything set (_blessing_text: "Might: warriors, rogues · Wisdom: everyone
    else"), then the labels they are on (the label's text). Unescaped: the site prints it as text, Discord escapes it.
    The Me page, /me view and the members' event page all read this (the page through mine_all); [] for a person on no
    roster, and at once for an event with no assignments (no roster is worked out)."""
    if not ev.assignments:
        return []
    rosters = sorted(int(k) for k in ev.assignments if k.isdigit()) if roster is None else [roster]
    out: list[str] = []
    for r in rosters:
        out += mine_all(reg, ev, r).get(name, [])
    return out


def mine_all(reg: "Registry", ev: "RaidEvent", r: int) -> dict[str, list[str]]:
    """mine for everyone on roster r at once (name → their jobs, only people with any), the roster worked out once: the
    members' event page reads each seat's list from it. {} when the roster has no assignments."""
    ra = ev.assignments.get(str(r))
    if ra is None:
        return {}
    defs = reg.profile.assignments
    plays = _plays(reg, ev, r)
    here = {cls for _, cls, _s, _c in plays.values()}
    classes = [c for c in reg.profile.classes if c in here]
    out: dict[str, list[str]] = {}
    for name in plays:
        jobs = [_spell(reg, ra, row, name, plays) for row in defs.rows if name in (ra.rows.get(row.id) or [])]
        for kit in defs.kits:
            pick = (ra.kits.get(kit.id) or {}).get(name)
            choice = next((c for c in kit.choices if c.id == pick), None) if pick else None
            if choice is not None:
                jobs.append(choice.name)
        if name in ra.blessings:
            text = _blessing_text(reg, ra, name, classes)
            if text:
                jobs.append(text)
        jobs += [lb.text for lb in ra.labels if name in lb.who]
        if jobs:
            out[name] = jobs
    return out


def assigned_ids(reg: "Registry", ev: "RaidEvent") -> list[int]:
    """The members with any assignment on this raid (mine_all), once each, in roster and board order: who the ping under
    the posted assignments mentions."""
    out: list[int] = []
    for r in sorted(int(k) for k in ev.assignments if k.isdigit()):
        jobs = mine_all(reg, ev, r)
        for name, (uid, *_rest) in (_plays(reg, ev, r) if jobs else {}).items():
            if name in jobs and uid.isdigit() and int(uid) not in out:
                out.append(int(uid))
    return out


def jobs_of(reg: "Registry", ev: "RaidEvent", uid: int) -> list[str]:
    """mine for member `uid` by the name they go by on this board (board_name); [] when they are not on it."""
    name = board_name(ev, uid)
    return mine(reg, ev, name) if name else []


# ---------------------------------------------------------------- the one write path

def _named(ra: RosterAssignments) -> set[str]:
    return ({n for who in ra.rows.values() for n in who} | {n for k in ra.kits.values() for n in k} | set(ra.blessings)
            | {n for lb in ra.labels for n in lb.who})


def _sync_holders(ra: RosterAssignments, plays: dict[str, tuple[str, str, str, str]]) -> None:
    """`holders` names exactly the people with a job: a new one is added as they play now, the last job gone drops them.
    A person who already holds a job keeps their record (the prune compares it with how they play now)."""
    kept = {}
    for name in sorted(_named(ra)):
        h = ra.holders.get(name)
        if h is None and name in plays:
            uid, cls, spec, character = plays[name]
            h = Holder(uid=uid, cls=cls, spec=spec, character=character)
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
    `field` = row:<id> | kit:<id> | bless:* | bless:<Class> | label (see the plan's field grammar). A debuff row holds
    any number of people (Jon, 2026-12-09: two on Armor) and is written with explicit intent, never toggled (ruling
    R7): member + value "" adds them beside whoever has it (refused when they already have it), member + "off" takes it
    from them alone (refused when they do not hold it), no member clears it from everyone (refused when nobody holds
    it); the page's press-again-to-clear sends "off". Returns the log line,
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
        _, cls, spec, _c = plays[member]
        si = _spec(reg, cls, spec)
        return bool(si and providers_ok(si))

    if kind == "row" and ident:
        row = defs.row(ident)
        if row is None:
            raise AssignError(f"This game has no debuff called {ident}.")
        prev = list(ra.rows.get(ident) or [])
        off = (value or "").strip().lower()
        if off not in ("", "off"):
            raise AssignError("A debuff is given to a person or taken off them, and nothing else.")
        if off == "off" or not member:  # ruling R7: explicit intent, never a toggle (the page sends "off" for its lit holder)
            if member and member not in prev:
                raise AssignError(f"{member} does not keep up {row.name}.")
            if not prev:
                raise AssignError(f"Nobody keeps up {row.name}, so there is nothing to clear.")
            from .registry import join_words

            gone = [member] if member else prev
            left = [n for n in prev if n not in gone]
            if left:
                ra.rows[ident] = left
            else:
                ra.rows.pop(ident, None)
            line = f"{join_words(gone)} no longer {'keeps' if len(gone) == 1 else 'keep'} up {row.name}."
        else:
            if not can(lambda si: option_for(row, si) is not None):
                raise AssignError(f"{member} cannot keep up {row.name}.")
            _, cls, spec, _c = plays[member]
            spell = option_for(row, _spec(reg, cls, spec)).spell
            if member in prev:
                raise AssignError(f"{member} already has {spell}.")
            ra.rows[ident] = prev + [member]
            line = f"{member} has {spell}."
    elif kind == "kit" and ident:
        kit = defs.kit(ident)
        group = next((g for g in defs.groups if g.id == ident), None)
        if kit is None and group is not None:  # plain text named the group and a word more than one of its kits holds
            raise AssignError(f"Choose one of the {group.name} by its name.")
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
                line = f"{member} gives {choice.name} to {reg.profile.plurals.get(ident, ident)}."  # the preview's words (configops)
            else:
                if "*" in row:
                    row[ident] = ""
                else:
                    row.pop(ident, None)
                line = f"{member} gives no blessing to {reg.profile.plurals.get(ident, ident)}."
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


# ---------------------------------------------------------------- life: hand-over, re-key, prune (spec §4)

def _person(reg: "Registry", ev: "RaidEvent", name: str) -> tuple[str, str, str, str] | None:
    """(member id, class, spec, character) of `name` as they play in this raid wherever they are: their seat once locked, else
    their answer as the raid reads it (rc.plays_in). None for a name the raid does not know."""
    from . import raidcycle as rc

    if ev.state != "open" and ev.rosters:
        hit = ev.seat_of(name)
        if hit is not None:
            i, p = hit
            uid = rc.player_uid(ev, p)
            return (str(uid) if uid is not None else "", p.cls, p.spec, p.character or "")
    sg = rc.signup_by_name(ev, name)
    if sg is None:
        return None
    s = rc.plays_in(reg, ev, sg)
    return str(sg.discord_id), s.cls, s.spec, s.character


def hand_over(reg: "Registry", ev: "RaidEvent", pairs: list[tuple[str, str]]) -> None:
    """A board swap or substitute (RaidMixin.board_move): for each (incoming, leaving) pair, what the incoming person
    CAN take of the leaving person's jobs on every roster, resolved now with the registry (the store's save has none):
    each debuff row they have a spell for, the kit choice and the blessing row of a kit / grid they provide, and every
    label. Kept on the event (`ev._handover`, never saved) for the prune of the same save, which moves them only when
    the leaving person left that roster's board and the incoming one is on it (a swap inside one roster moves nothing)."""
    defs = reg.profile.assignments
    plan = []
    for inc, leave in pairs:
        me = _person(reg, ev, inc)
        if me is None or inc == leave:
            continue
        uid, cls, spec, character = me
        si = _spec(reg, cls, spec)
        for key, ra in ev.assignments.items():
            if leave not in _named(ra):
                continue
            rows = [rid for rid, who in ra.rows.items()
                    if leave in who and si and (row := defs.row(rid)) is not None and option_for(row, si) is not None]
            kits = [kid for kid, picks in ra.kits.items()
                    if leave in picks and si and (kit := defs.kit(kid)) is not None and provides(kit.providers, si)]
            bless = bool(leave in ra.blessings and si and defs.blessings is not None and provides(defs.blessings.providers, si))
            plan.append({"r": key, "inc": inc, "leave": leave, "rows": rows, "kits": kits, "bless": bless,
                         "holder": Holder(uid=uid, cls=cls, spec=spec, character=character)})
    ev._handover = list(ev._handover) + plan


def _rename(ra: RosterAssignments, old: str, new: str) -> None:
    ra.rows = {k: list(dict.fromkeys(new if n == old else n for n in who)) for k, who in ra.rows.items()}
    ra.kits = {k: {(new if n == old else n): c for n, c in picks.items()} for k, picks in ra.kits.items()}
    ra.blessings = {(new if n == old else n): row for n, row in ra.blessings.items()}
    for lb in ra.labels:
        lb.who = [new if n == old else n for n in lb.who]
    ra.holders = {(new if n == old else n): h for n, h in ra.holders.items()}


def rekey(ev: "RaidEvent", old: str, new: str, *, uid: str | None = None) -> None:
    """A display name changed (move_on_runs, a nick): every roster's rows, kits, blessings, labels and holders that
    name `old` name `new`; `uid` (a character moved to another member) becomes their holder record's member id."""
    if not old or not new or old == new:
        return
    for ra in ev.assignments.values():
        if old not in _named(ra) and old not in ra.holders:
            continue
        _rename(ra, old, new)
        if uid is not None and new in ra.holders:
            ra.holders[new].uid = str(uid)


def _drop(ra: RosterAssignments, name: str) -> None:
    ra.rows = {k: kept for k, who in ra.rows.items() if (kept := [n for n in who if n != name])}
    for picks in ra.kits.values():
        picks.pop(name, None)
    ra.kits = {k: picks for k, picks in ra.kits.items() if picks}
    ra.blessings.pop(name, None)
    for lb in ra.labels:
        lb.who = [n for n in lb.who if n != name]
    ra.holders.pop(name, None)


def _take(ra: RosterAssignments, h: dict) -> bool:
    """The incoming person takes what `hand_over` resolved; True when it was all the leaving person held."""
    inc, leave = h["inc"], h["leave"]
    whole = True
    for rid, who in list(ra.rows.items()):  # in the leaving person's place, or where they already are
        if leave in who:
            if rid in h["rows"]:
                ra.rows[rid] = [n for n in who if n != leave] if inc in who else [inc if n == leave else n for n in who]
            else:
                whole = False
    for kid, picks in ra.kits.items():  # their own choice wins: a kit they already bring for is theirs
        if leave in picks:
            if kid in h["kits"] and inc not in picks:
                picks[inc] = picks[leave]
            else:
                whole = False
    if leave in ra.blessings:  # likewise their own blessing row
        if h["bless"] and inc not in ra.blessings:
            ra.blessings[inc] = dict(ra.blessings[leave])
        else:
            whole = False
    for lb in ra.labels:  # in the leaving person's place, or where they already are
        if leave in lb.who:
            lb.who = [n for n in lb.who if n != leave] if inc in lb.who else [inc if n == leave else n for n in lb.who]
    if inc not in ra.holders and inc in _named(ra):
        ra.holders[inc] = h["holder"]
    return whole


def _plays_now(ev: "RaidEvent", r: int, name: str) -> tuple[str | None, str, str] | None:
    """(class, spec, character) `name` plays on roster r now, read without a registry: the seat once locked (its own
    spec, as _plays reads it), else the answer with the raid's own switch or unlocked offspec seat (rc.plays_in's
    order). A switch to another character leaves the class unknown (None); its character still tells."""
    from . import raidcycle as rc

    if ev.state != "open" and ev.rosters:
        if r >= len(ev.rosters):
            return None
        roster = ev.rosters[r]
        p = next((p for p in roster.selected if p.signup_name == name), None)
        return (p.cls, p.spec, p.character or "") if p is not None else None
    sg = rc.signup_by_name(ev, name)
    if sg is None:
        return None
    sw = ev.switched.get(name)
    if sw is not None:
        return (sg.cls if sw.character == sg.character else None), sw.spec, sw.character
    return sg.cls, ev.played_as.get(name) or sg.spec, sg.character


def _changed(h: Holder, now: tuple[str | None, str, str] | None) -> bool:
    """Whether the person plays something else than their holder record: another character (when both are known),
    another class (when known now) or another spec. An unknown class is never a change by itself."""
    if now is None:
        return False
    cls, spec, character = now
    if h.character and character and character != h.character:
        return True
    return bool(cls is not None and h.cls and cls != h.cls) or bool(h.spec and spec != h.spec)


def prune(ev: "RaidEvent") -> list[str]:
    """Run by every RaidStore.save, in EVERY state (ruling R3), with no registry: first the hand-over `hand_over` left
    on the event (consumed whatever happens), then a holder whose name left roster r's board but whose member is on it
    under another name (a nick) is re-keyed, then everyone named who is not on that roster's board (roster_names) or
    whose class or spec there differs from their holder record loses every job on that roster. One log line per
    person on the event's log; a roster left with nothing is removed. → the log lines written."""
    pending, ev._handover = list(ev._handover), []
    if not ev.assignments:
        return []
    names = roster_names(ev)
    many = len(names) > 1 or len(ev.assignments) > 1
    lines: list[str] = []
    for key in sorted(ev.assignments, key=int):
        ra = ev.assignments[key]
        r = int(key)
        here = names[r] if 0 <= r < len(names) else set()
        where = f" on roster {r + 1}" if many else ""
        handed: set[str] = set()
        for h in pending:
            if h["r"] != key or h["leave"] in here or h["inc"] not in here or h["leave"] not in _named(ra):
                continue
            whole = _take(ra, h)
            handed.add(h["leave"])
            lines.append(f"{h['inc']} took over {h['leave']}'s assignments{where}." if whole
                         else f"{h['inc']} took over the assignments of {h['leave']}{where} that they can do, and the rest were removed.")
        for name in sorted(set(ra.holders)):
            if name in here or name in handed:
                continue
            sg = ev.signups.get(ra.holders[name].uid) if ra.holders[name].uid else None
            if sg is not None and sg.display_name != name and sg.display_name in here and sg.display_name not in _named(ra):
                _rename(ra, name, sg.display_name)
        for name in sorted(_named(ra) | set(ra.holders)):
            h = ra.holders.get(name)
            if name in here and not (h is not None and _changed(h, _plays_now(ev, r, name))):
                continue
            _drop(ra, name)
            if name not in handed:
                lines.append(f"{name}'s assignments{where} were removed.")
        if not (ra.rows or ra.kits or ra.blessings or ra.labels):
            del ev.assignments[key]
    ev.log.extend(lines)
    return lines
