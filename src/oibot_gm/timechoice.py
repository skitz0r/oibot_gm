"""An event with a choice of times (design §5.71): officers post several possible times for one raid, each member
ticks every time they can make, officers tick the times that are held, and code puts each person into at most ONE held
time they ticked. Confirm turns each held time into an ordinary one-off event with its people already joined.

THE place for: the stored record (`TimeChoice`, `<guild>/choices/<key>.json` through `ChoiceStore`), a member's answer
(`set_answer`), the officers' edits (`add_time`, `remove_time`, `set_held`, `move`, `auto_fill`), the spread
(`spread`: a small CP-SAT model, no network or model call) and the one read model every surface prints (`view`).
Nothing here talks to Discord; `discord_times.py` posts the card and `confirm` there opens the events.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ortools.sat.python import cp_model
from pydantic import BaseModel, Field, model_validator

from . import raidcycle as rc
from .registry import DEFAULT_RAID_SIZE, Member, Registry, RegistryError, now
from .store import GitStore

log = logging.getLogger(__name__)

MAX_TIMES = 10  # one multi-select in Discord, one row each on the card
MAX_OPEN = 5  # choices of times a guild may have open at once
STATES = ("open", "confirmed", "cancelled")
SPREAD_TIME_LIMIT_S = 3.0
CLOSED = "Answers are closed for these times."
GONE = "These times are no longer offered."
NO_TIMES = "Pick at least one time, or press Can't make any."
# an officer may place someone on a held time they did not pick: a WARNING on the plan and in the confirm box, never a
# refusal (the owner, 2026-12-07: "warn with an explanation of the concern and allow the action anyway")
NOT_PICKED = "{who} did not pick {when}, but the plan puts them there."
ONE_TIME = "An event with a choice of times needs at least two times."
TOO_MANY = f"An event can offer {MAX_TIMES} times at most."
TOO_MANY_OPEN = f"The guild already has {MAX_OPEN} choices of times open. Confirm or cancel one first."
SAME_TIME = "That time is already offered."
NONE_HELD = "Tick at least one time to hold first."
FULL = "{when} is full. Move someone out of it first."
GROUP_FULL = "Group {n} is full. Move someone out of it first."
ON_BOTH = "{who} already answered {name} {when}. Confirm puts them on both events."
NAME_LONG = "A plan's name is 60 characters at most."
MAX_NAME = 60
# what Confirm plan posts for each held time (the owner, 2026-12-08: asked at Confirm, the site and /raid times alike)
# ("event": the event opens with nothing posted yet; /raid sheet or Post board places it later)
POSTS = {"sheet": "Signup sheet", "roster": "Roster", "event": "Don't post yet"}
PING_LABEL = "Ping everyone on the roster"  # the same words as Post board's tick (consequences.BOARD_PING)
POST_UNKNOWN = "Pick Signup sheet, Roster or Don't post yet."
GROUP_TIME_LIMIT_S = 3.0
NO_FILL = "Nobody who is not placed can make a held time."
KEEP_OPEN_LABEL = "Keep signups open"  # a Roster time whose event posts its roster and does not lock (the owner, 2026-12-15)
POSTED = "{when} is already posted. Change its roster on its event."
# another of a person's characters on another held time (the owner, 2026-12-19: "players should just sign up and it'll be
# at the officers liberty to slot main or alt or both"): the member's answer stays one character; an officer adds a seat
BUSY_THEN = "{who} already plays {when} as {character}. Pick another time."
NOT_THEIRS = "{who} has no character named {character} that can raid."
IN_USE = "{who} is already on the plan as {character}."
OVERLAP = "{who} plays {first} and {second}, and those times overlap."
NOT_HELD = "Hold {when} before you post it."
LISTENERS: list = []  # fn(guild_key, choice_key) after every save (the web's live topic)


class Answer(BaseModel):
    discord_id: int
    display_name: str
    character: str
    cls: str
    spec: str
    role: str
    times: list[str] = Field(default_factory=list)  # the time ids ticked; empty = can't make any
    source: str = "member"  # member | officer
    answered_at: str = Field(default_factory=now)  # the first answer: the order seats go in when a time is over-full
    updated_at: str = Field(default_factory=now)


class Entry(BaseModel):
    """One line of a plan's history (the owner, 2026-12-15: "need to see when people answer, change answers, etc"):
    who did it (`by`, a display name), the person it is about when there is one (`uid` and what they came as), and what
    happened in the page's words. `kind` = "answer" (an answer or a change of one) or "plan" (anything an officer did)."""
    at: str = Field(default_factory=now)
    by: str
    kind: str = "plan"
    uid: Optional[str] = None
    name: Optional[str] = None  # that person's display name (a line `by` someone else is an officer's)
    who: Optional[str] = None  # the character it is about (their answer's)
    cls: Optional[str] = None
    spec: Optional[str] = None
    text: str


class OfferedTime(BaseModel):
    id: str
    starts_at: str  # ISO with offset


class TimeChoice(BaseModel):
    key: str
    instance: str
    times: list[OfferedTime] = Field(default_factory=list)
    held: list[str] = Field(default_factory=list)  # the time ids the officers hold
    closes_at: Optional[str] = None  # ISO with offset; None = answers stay open until Confirm
    state: str = "open"
    answers: dict[str, Answer] = Field(default_factory=dict)  # str(uid) → Answer
    # an officer's extra seat for a person on another character (add_seat): seat id "<uid>+<character>" → that seat's
    # Answer (source "officer", `times` = the one held time it plays). It lives on the plan only while it is placed
    extras: dict[str, Answer] = Field(default_factory=dict)
    moves: dict[str, str] = Field(default_factory=dict)  # str(uid) → the held time an officer placed them on by hand
    plan: dict[str, str] = Field(default_factory=dict)  # str(uid) → the held time they play: `layout`, read by person
    layout: dict[str, list[list[str]]] = Field(default_factory=dict)  # held time id → its groups of str(uid): THE plan
    name: Optional[str] = None  # the officers' own name for the plan (Edit plan); None = the raid's name
    channels: dict[str, dict[str, str]] = Field(default_factory=dict)  # time id → its event's own channels {field: id}
    post_as: dict[str, str] = Field(default_factory=dict)  # time id → what Confirm posts for it (POSTS; absent = "sheet")
    pings: list[str] = Field(default_factory=list)  # Roster times whose post pings everyone on the roster (board_post.ping_roster)
    keep_open: list[str] = Field(default_factory=list)  # Roster times whose event keeps its signups open: no lock (KEEP_OPEN_LABEL)
    posted_in: dict[str, int] = Field(default_factory=dict)  # time id → the channel its early post went to (the card links it)
    avoided: list[dict[str, str]] = Field(default_factory=list)  # unused since Another plan went (2026-12-07); kept so stored files read
    events: dict[str, str] = Field(default_factory=dict)  # time id → the event's key, once confirmed or posted early (posted())
    channel_id: Optional[int] = None
    message_id: Optional[int] = None
    created_by: str = ""
    created_at: str = Field(default_factory=now)
    log: list[str] = Field(default_factory=list)  # the history before Entry (2026-12-15): "<ISO> <by>: <words>", read by history_rows, no longer written
    history: list[Entry] = Field(default_factory=list)  # THE history, oldest first (note())

    @model_validator(mode="after")
    def _groups_from_plan(self) -> "TimeChoice":
        """A plan stored before groups (2026-12-07) had people per time only: they are poured into groups of 5 in the
        order stored, once, at the first read."""
        if self.plan and not self.layout:
            per: dict[str, list[str]] = {}
            for u, t in self.plan.items():
                per.setdefault(t, []).append(u)
            self.layout = {t: [us[i:i + 5] for i in range(0, len(us), 5)] for t, us in per.items()}
        return self

    def time(self, tid: str) -> Optional[OfferedTime]:
        return next((t for t in self.times if t.id == tid), None)

    def rel_path(self, guild_key: str) -> Path:
        return Path(guild_key) / "choices" / f"{self.key}.json"


class ChoiceStore:
    def __init__(self, store: GitStore, guild_key: str):
        self.store, self.key = store, guild_key
        self.choices: dict[str, TimeChoice] = {}
        d = store.root / guild_key / "choices"
        if d.exists():
            for f in d.glob("*.json"):
                try:
                    c = TimeChoice.model_validate_json(f.read_text())
                except ValueError:
                    log.exception("unreadable choice of times %s", f.name)
                    continue
                self.choices[c.key] = c

    def save(self, c: TimeChoice, message: str) -> None:
        self.store.write_text(c.rel_path(self.key), c.model_dump_json(indent=1))
        self.choices[c.key] = c
        self.store.commit(f"{self.key}: times {c.key}: {message}")
        for fn in list(LISTENERS):
            try:
                fn(self.key, c.key)
            except Exception:  # noqa: BLE001 — a listener must never break a save
                log.exception("choice listener failed")

    def live(self) -> list[TimeChoice]:
        return sorted([c for c in self.choices.values() if c.state == "open"], key=lambda c: first_start(c))


def start_of(t: OfferedTime) -> datetime:
    return datetime.fromisoformat(t.starts_at)


def first_start(c: TimeChoice) -> datetime:
    return min((start_of(t) for t in c.times), default=datetime.max.replace(tzinfo=timezone.utc))


def label(reg: Registry, c: TimeChoice) -> str:
    """What the plan is called where it is listed and headed: its own name, else the raid's."""
    return c.name or raid_name(reg, c)


def group_size(reg: Registry) -> int:
    return int(reg.profile.comp_rules["group_size"])


def n_groups(reg: Registry, c: TimeChoice) -> int:
    return rc.groups_per_roster(reg, size_of(reg, c))


def groups_of(reg: Registry, c: TimeChoice, tid: str) -> list[list[str]]:
    """Time `tid`'s groups, padded to the raid's number of groups (the stored list itself: a write may change it)."""
    gs = c.layout.setdefault(tid, [])
    while len(gs) < n_groups(reg, c):
        gs.append([])
    return gs


def _sync(c: TimeChoice) -> None:
    c.layout = {t: gs for t, gs in c.layout.items() if any(gs)}
    c.plan = {u: t for t, gs in c.layout.items() for g in gs for u in g}
    c.moves = {u: t for u, t in c.moves.items() if c.plan.get(u) == t}
    c.extras = {u: a for u, a in c.extras.items() if u in c.plan}


def _seat(c: TimeChoice, u: str) -> tuple[str, int, int] | None:
    for t, gs in c.layout.items():
        for gi, g in enumerate(gs):
            if u in g:
                return t, gi, g.index(u)
    return None


def member_of(u: str) -> str:
    """The person a seat id belongs to: the uid of "<uid>" or of an extra seat's "<uid>+<character>"."""
    return u.split("+", 1)[0]


def seat_answer(c: TimeChoice, u: str) -> Optional[Answer]:
    """The Answer a seat id plays: the person's own answer, or an officer's extra seat on another character."""
    return c.answers.get(u) or c.extras.get(u)


def ticked(c: TimeChoice, u: str) -> list[str]:
    """The times the person behind seat `u` picked (their own answer's; an extra seat has none of its own)."""
    a = c.answers.get(member_of(u))
    return list(a.times) if a else []


def seats_of(c: TimeChoice, member: str) -> dict[str, str]:
    """Every placed seat of one person: seat id → the held time it plays."""
    return {u: t for u, t in c.plan.items() if member_of(u) == member}


def overlaps(reg: Registry, c: TimeChoice, t1: str, t2: str) -> bool:
    """Do two offered times overlap, by the raid's duration (duration_hours)?"""
    a, b = c.time(t1), c.time(t2)
    if a is None or b is None:
        return False
    hours = float(reg.raid_def(c.instance).get("duration_hours") or 3)
    return abs((start_of(a) - start_of(b)).total_seconds()) < hours * 3600


def raid_name(reg: Registry, c: TimeChoice) -> str:
    return reg.raid_def(c.instance).get("name", c.instance)


def size_of(reg: Registry, c: TimeChoice) -> int:
    return int(reg.raid_def(c.instance).get("size") or DEFAULT_RAID_SIZE)


def closed(c: TimeChoice, at: datetime | None = None) -> bool:
    """Members' answers are closed: the choice is confirmed or cancelled, or its closing time has passed."""
    if c.state != "open":
        return True
    return bool(c.closes_at) and (at or datetime.now(timezone.utc)) >= datetime.fromisoformat(c.closes_at)


def _sorted_times(times: list[OfferedTime]) -> list[OfferedTime]:
    return sorted(times, key=start_of)


def _new_id(c: TimeChoice | None) -> str:
    have = {t.id for t in c.times} if c else set()
    while True:
        tid = secrets.token_hex(2)
        if tid not in have:
            return tid


def _aware(reg: Registry, start: datetime) -> datetime:
    return start if start.tzinfo else start.replace(tzinfo=reg.tz)


def create(reg: Registry, cs: ChoiceStore, instance: str, starts: list[datetime], closes: datetime | None, by: str) -> TimeChoice:
    """A new choice of times for raid `instance`: two or more future times, none twice. Nothing is posted here."""
    if instance not in reg.profile.raids:
        raise RegistryError("That raid isn't one of the guild's raids.")
    if len(cs.live()) >= MAX_OPEN:
        raise RegistryError(TOO_MANY_OPEN)
    starts = sorted({_aware(reg, s).replace(second=0, microsecond=0) for s in starts})
    if len(starts) < 2:
        raise RegistryError(ONE_TIME)
    if len(starts) > MAX_TIMES:
        raise RegistryError(TOO_MANY)
    for s in starts:
        rc.refuse_past_start(reg, s)
    if closes is not None:
        closes = _aware(reg, closes)
        if closes <= datetime.now(timezone.utc):
            raise RegistryError("Answers can't close in the past. Pick a later time.")
    c = TimeChoice(key=f"{rc.abbr(instance)}-t{secrets.token_hex(3)}", instance=instance, closes_at=closes.isoformat() if closes else None, created_by=by)
    for s in starts:
        c.times.append(OfferedTime(id=_new_id(c), starts_at=s.isoformat()))
    note(c, by, "Offered " + _days(reg, c, [t.id for t in c.times]))
    cs.save(c, "posted")
    return c


def _need_open(c: TimeChoice) -> None:
    if c.state != "open":
        raise RegistryError(GONE)


def posted(c: TimeChoice) -> set[str]:
    """The held times already posted from an open plan (Post this roster now, the owner 2026-12-15): their event is
    open, their people stay where they are, and the plan goes on for its other times. Nothing on the plan changes them."""
    return set(c.events) if c.state == "open" else set()


def _need_unposted(reg: Registry, c: TimeChoice, *tids: str | None) -> None:
    for tid in tids:
        if tid and tid in posted(c) and (t := c.time(tid)) is not None:
            raise RegistryError(POSTED.format(when=reg.local12(t.starts_at)))


def to_open(c: TimeChoice) -> list[OfferedTime]:
    """The held times Confirm opens: every held one not posted already."""
    held, done = set(c.held), posted(c)
    return [t for t in c.times if t.id in held and t.id not in done]


def mark_posted(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, ev_key: str, channel_id: int | None, by: str) -> None:
    """Held time `tid` is posted early as event `ev_key`: everyone the plan puts there is pinned to it for good."""
    c.events[tid] = ev_key
    if channel_id:
        c.posted_in[tid] = int(channel_id)
    for u, t in c.plan.items():
        if t == tid:
            c.moves[u] = tid
    note(c, by, f"Posted {reg.local12(c.time(tid).starts_at)}")
    cs.save(c, "posted one time")


def note(c: TimeChoice, by: str, text: str, *, a: "Answer | None" = None, kind: str = "plan") -> None:
    """Add a line to the plan's history (Entry): `a` = the answer it is about (its person and what they come as)."""
    c.history.append(Entry(at=now(), by=by, kind=kind, text=text, uid=str(a.discord_id) if a else None, name=a.display_name if a else None, who=a.character if a else None,
                           cls=a.cls if a else None, spec=a.spec if a else None))


def _days(reg: Registry, c: TimeChoice, ids) -> str:
    """'Wed 16, Fri 18': the offered times `ids` by their day, in time order."""
    ids = set(ids)
    return ", ".join(reg.local12(t.starts_at, "%a %d") for t in c.times if t.id in ids)


def set_answer(reg: Registry, cs: ChoiceStore, c: TimeChoice, m: Member, character: str | None, times: list[str], *,
               spec: str | None = None, by: str | None = None, officer: bool = False) -> Answer:
    """`m`'s answer: the character (None = their main, or the one they answered with before), the spec it plays (None =
    its own) and the time ids they can make (empty = none of them). A member's own answer is refused once answers are
    closed; an officer's stands until Confirm."""
    _need_open(c)
    if not officer and closed(c):
        raise RegistryError(CLOSED)
    old = c.answers.get(str(m.discord_id))
    ch = None
    if character:
        ch = next((x for x in m.active() if x.label.lower() == character.strip().lower() or (x.name or "").lower() == character.strip().lower()), None)
        if ch is None:
            raise RegistryError(f"{m.display_name} has no character named {character}.")
    elif old is not None:
        ch = next((x for x in m.active() if x.label == old.character), None)
    ch = ch or rc.answer_character(reg, m, None) or next(iter(m.active()), None)
    if ch is None:
        raise RegistryError(f"{m.display_name} has no character to answer with.")
    if spec is None and old is not None and old.character == ch.label:
        spec = old.spec
    spec = spec or ch.spec
    role = rc.spec_role(reg, ch, spec)
    offered = {t.id for t in c.times}
    picked = [t.id for t in c.times if t.id in set(times)]
    if set(times) - offered:
        raise RegistryError(GONE)
    a = Answer(discord_id=m.discord_id, display_name=m.display_name, character=ch.label, cls=ch.cls, spec=spec, role=role, times=picked,
               source="officer" if officer else "member", answered_at=old.answered_at if old else now())
    u = str(m.discord_id)
    if old is not None and set(old.times) != set(picked) and c.moves.get(u) not in picked and c.moves.get(u) not in posted(c):
        c.moves.pop(u, None)  # their times changed: a hand place on a time they don't pick now gives way to their word
    c.answers[u] = a
    for x in [x for x, e in c.extras.items() if member_of(x) == u and e.character == a.character and x not in posted_seats(c)]:
        for gs in c.layout.values():  # their own answer now plays that character: its extra seat goes
            for g in gs:
                if x in g:
                    g.remove(x)
    _prune(c)  # a place on a time they no longer tick is dropped (a hand place there is kept while their times stand)
    if (words := answer_words(reg, c, old, a)) is not None:
        note(c, by or m.display_name, words, a=a, kind="answer")
    cs.save(c, f"answer {m.display_name}")
    return a


def answer_words(reg: Registry, c: TimeChoice, old: "Answer | None", a: Answer) -> str | None:
    """What an answer changed, for the history: 'Picked Wed 16, Fri 18', "Can't make any", 'Added Sat 19, dropped
    Wed 16', 'Now comes as Kazor · Fury'; None when nothing changed."""
    parts = []
    if old is None:
        parts.append("Picked " + _days(reg, c, a.times) if a.times else "Can't make any")
    else:
        add, drop = [t for t in a.times if t not in old.times], [t for t in old.times if t not in a.times]
        if not a.times and old.times:
            parts.append("Can't make any")
        elif add or drop:
            parts.append(", ".join([*(["Added " + _days(reg, c, add)] if add else []), *(["dropped " + _days(reg, c, drop)] if drop else [])]))
        if (old.character, old.spec) != (a.character, a.spec):
            parts.append(f"now comes as {a.character} · {a.spec}")
    if not parts:
        return None
    out = ", ".join(parts)
    return out[0].upper() + out[1:]


def add_time(reg: Registry, cs: ChoiceStore, c: TimeChoice, start: datetime, by: str) -> OfferedTime:
    _need_open(c)
    start = _aware(reg, start).replace(second=0, microsecond=0)
    if len(c.times) >= MAX_TIMES:
        raise RegistryError(TOO_MANY)
    if any(start_of(t) == start for t in c.times):
        raise RegistryError(SAME_TIME)
    rc.refuse_past_start(reg, start)
    t = OfferedTime(id=_new_id(c), starts_at=start.isoformat())
    c.times = _sorted_times([*c.times, t])
    note(c, by, f"Added a time: {reg.local12(start)}")
    cs.save(c, "time added")
    return t


def remove_time(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, by: str) -> None:
    _need_open(c)
    t = c.time(tid)
    if t is None:
        raise RegistryError(GONE)
    if len(c.times) <= 2:
        raise RegistryError(ONE_TIME)
    _need_unposted(reg, c, tid)
    c.times = [x for x in c.times if x.id != tid]
    c.held = [x for x in c.held if x != tid]
    c.channels.pop(tid, None)
    for a in c.answers.values():
        a.times = [x for x in a.times if x != tid]
    _prune(c)
    note(c, by, f"Removed {reg.local12(start_of(t))}")
    cs.save(c, "time removed")


def set_held(reg: Registry, cs: ChoiceStore, c: TimeChoice, held: list[str], by: str) -> None:
    """The times the officers hold (any of the offered ones, none allowed). Nobody is placed by it: whoever played a
    time that is no longer held goes back to Not placed, everyone else stays where they are."""
    _need_open(c)
    if set(held) - {t.id for t in c.times}:
        raise RegistryError(GONE)
    _need_unposted(reg, c, *(posted(c) - set(held)))
    was = set(c.held)
    c.held = [t.id for t in c.times if t.id in set(held)]
    _prune(c)
    for t in c.times:
        if (t.id in c.held) != (t.id in was):
            note(c, by, f"{'Held' if t.id in c.held else 'Let go of'} {reg.local12(t.starts_at)}")
    cs.save(c, "held times")


def move(reg: Registry, cs: ChoiceStore, c: TimeChoice, uid: int, tid: str | None, by: str, group: int | None = None, index: int | None = None) -> None:
    """An officer's hand placement: `uid` plays held time `tid` (one they did not tick too: not_picked's warning, never a
    refusal) in its group `group` (0-based; None =
    the first group with room) at place `index` (None = the end); "" or None for `tid` takes them off the plan (Not
    placed). A drop on a person of the mover's own group reorders it (the mover takes that place, the people between
    shift by one); on a person of another group it swaps the two, and from Not placed it takes the other person's place
    when the group is full (they go back to Not placed); a person swapped onto a time they did not tick goes back to Not
    placed. A full group or a full time with nobody to swap is refused. Nobody else moves."""
    _need_open(c)
    u = str(uid)
    a = seat_answer(c, u)
    if a is None:
        raise RegistryError("That person has not answered.")
    origin = _seat(c, u)
    _need_unposted(reg, c, tid, origin[0] if origin else None)
    if tid:
        _need_free(reg, c, u, tid)
    if not tid:
        if origin:
            c.layout[origin[0]][origin[1]].remove(u)
        c.moves.pop(u, None)
    else:
        if tid not in c.held:
            raise RegistryError(NONE_HELD)
        gs, cap = groups_of(reg, c, tid), group_size(reg)
        if group is None:
            if origin and origin[0] == tid:
                group = origin[1]
            else:
                group = next((i for i, g in enumerate(gs) if len(g) < cap), None)
                if group is None:
                    raise RegistryError(FULL.format(when=reg.local12(c.time(tid).starts_at)))
        if not 0 <= group < len(gs):
            raise RegistryError(GONE)
        g = gs[group]
        other = g[index] if index is not None and 0 <= index < len(g) and g[index] != u else None
        here = origin is not None and origin[0] == tid
        room = len(g) < cap or (here and origin[1] == group)
        swap = other is not None and (origin is not None or not room)
        if not here and not swap and sum(len(x) for x in gs) >= size_of(reg, c):
            raise RegistryError(FULL.format(when=reg.local12(c.time(tid).starts_at)))
        if swap:
            oi = g.index(other)
            if origin is None:  # from Not placed onto a full group: the other person goes back there
                g[oi] = u
                c.moves.pop(other, None)  # (an extra seat swapped out is dropped: it lives only while placed)
            else:
                ot, ogi, opos = origin
                og = c.layout[ot][ogi]
                if og is g:  # one group: the mover takes that place and the people between shift by one
                    del g[opos]
                    g.insert(oi, u)
                elif ot in ticked(c, other) or other in c.extras:
                    _need_free(reg, c, other, ot, but=u)
                    g[oi], og[opos] = u, other
                    c.moves[other] = ot
                else:  # the other person did not tick the mover's time
                    g[oi] = u
                    del og[opos]
                    c.moves.pop(other, None)
        elif not room:
            raise RegistryError(GROUP_FULL.format(n=group + 1))
        else:
            if origin is not None:
                del c.layout[origin[0]][origin[1]][origin[2]]
            g.insert(len(g) if index is None else max(0, min(index, len(g))), u)
        c.moves[u] = tid
    _sync(c)
    seat = _seat(c, u)
    gone = u in c.extras or "+" in u
    note(c, by, f"Placed on {reg.local12(c.time(tid).starts_at, '%a %d')} · Group {seat[1] + 1}" if tid and seat
         else f"Took {a.character} off the plan" if gone else "Back to Not placed", a=a)
    cs.save(c, f"moved {a.display_name}")


def _need_free(reg: Registry, c: TimeChoice, u: str, tid: str, but: str | None = None) -> None:
    """Refuse seat `u` on held time `tid` when another seat of the same person already plays that time: one event holds
    one character per person. Overlapping times are a warning (overlap_words), never a refusal."""
    for x, t in seats_of(c, member_of(u)).items():
        if x not in (u, but) and t == tid:
            a = seat_answer(c, x)
            raise RegistryError(BUSY_THEN.format(who=a.display_name, when=reg.local12(c.time(tid).starts_at), character=a.character))


def posted_seats(c: TimeChoice) -> set[str]:
    """The seats on a time posted already (they are on its event)."""
    done = posted(c)
    return {u for u, t in c.plan.items() if t in done}


def add_seat(reg: Registry, cs: ChoiceStore, c: TimeChoice, uid: int | str, character: str, tid: str, by: str, spec: str | None = None) -> str:
    """An officer puts another of a person's characters on held time `tid` beside the seat their answer gives them
    (the owner, 2026-12-19: officers slot main, alt or both). The seat goes in the first group with room; its person may
    not already play that time, nor be on the plan as that character. → the new seat's id."""
    _need_open(c)
    m = reg.members.get(int(member_of(str(uid))))
    own = c.answers.get(str(uid)) if m else None
    if m is None or own is None:
        raise RegistryError("That person has not answered.")
    ch = next((x for x in reg.raid_characters(m) if x.label.lower() == character.strip().lower()), None)
    if ch is None:
        raise RegistryError(NOT_THEIRS.format(who=m.display_name, character=character))
    u = f"{m.discord_id}+{ch.label}"
    if own.character == ch.label or u in c.extras:
        raise RegistryError(IN_USE.format(who=m.display_name, character=ch.label))
    if tid not in c.held:
        raise RegistryError(NONE_HELD)
    _need_unposted(reg, c, tid)
    _need_free(reg, c, u, tid)
    spec = spec if spec in rc.specs_of(reg, ch) else ch.spec
    c.extras[u] = Answer(discord_id=m.discord_id, display_name=m.display_name, character=ch.label, cls=ch.cls, spec=spec,
                         role=rc.spec_role(reg, ch, spec), times=[tid], source="officer")
    try:
        move(reg, cs, c, u, tid, by)
    except RegistryError:
        c.extras.pop(u, None)
        raise
    return u


def seat_as(reg: Registry, cs: ChoiceStore, c: TimeChoice, u: str, character: str, spec: str | None, by: str) -> str:
    """An officer changes what an extra seat comes as: another spec, or another of the person's characters (one not on
    the plan for them already). The seat keeps its time and its place. → the seat's id (a new one for a new character)."""
    _need_open(c)
    old = c.extras.get(u)
    if old is None:
        raise RegistryError(GONE)
    at = _seat(c, u)
    _need_unposted(reg, c, at[0] if at else None)
    m = reg.members.get(old.discord_id)
    ch = next((x for x in reg.raid_characters(m) if x.label.lower() == character.strip().lower()), None) if m else None
    if ch is None:
        raise RegistryError(NOT_THEIRS.format(who=old.display_name, character=character))
    new = f"{old.discord_id}+{ch.label}"
    own = c.answers.get(str(old.discord_id))
    if new != u and ((own and own.character == ch.label) or new in c.extras):
        raise RegistryError(IN_USE.format(who=old.display_name, character=ch.label))
    spec = spec if spec in rc.specs_of(reg, ch) else ch.spec
    a = old.model_copy(update={"character": ch.label, "cls": ch.cls, "spec": spec, "role": rc.spec_role(reg, ch, spec), "updated_at": now()})
    del c.extras[u]
    c.extras[new] = a
    if new != u:
        for gs in c.layout.values():
            for g in gs:
                if u in g:
                    g[g.index(u)] = new
        if u in c.moves:
            c.moves[new] = c.moves.pop(u)
    _sync(c)
    note(c, by, f"Comes as {ch.label} · {spec}" if new != u else f"Plays {spec}", a=a)
    cs.save(c, f"seat {a.display_name} as {ch.label}")
    return new


def overlap_words(reg: Registry, c: TimeChoice) -> list[str]:
    """One OVERLAP warning per person with two seats on times that overlap (a warning, never a refusal)."""
    out: list[str] = []
    per: dict[str, list[str]] = {}
    for u, t in c.plan.items():
        per.setdefault(member_of(u), []).append(t)
    for member, ts in per.items():
        ts = sorted(set(ts), key=lambda t: start_of(c.time(t)) if c.time(t) else datetime.max.replace(tzinfo=timezone.utc))
        for i, t1 in enumerate(ts):
            for t2 in ts[i + 1:]:
                if overlaps(reg, c, t1, t2):
                    a = c.answers.get(member) or next(iter(e for x, e in c.extras.items() if member_of(x) == member), None)
                    if a:
                        out.append(OVERLAP.format(who=a.display_name, first=reg.local12(c.time(t1).starts_at), second=reg.local12(c.time(t2).starts_at)))
    return out


def _prune(c: TimeChoice) -> None:
    """Drop every place on a time that is no longer held, or that its person no longer ticks unless an officer placed
    them there by hand (set_answer lets go of that hand place when the person's own times change)."""
    done = posted(c)
    ok = lambda u, t: t in c.held and seat_answer(c, u) is not None and (t in ticked(c, u) or c.moves.get(u) == t or t in done)  # noqa: E731
    c.layout = {t: [[u for u in g if ok(u, t)] for g in gs] for t, gs in c.layout.items() if t in c.held}
    _sync(c)


def clear(reg: Registry, cs: ChoiceStore, c: TimeChoice, by: str) -> None:
    """Reset Assignments: everyone goes back to Not placed, hand placements too. The held times stay held."""
    _need_open(c)
    done = posted(c)  # a posted time's people stay: they are on its event
    c.layout = {t: gs for t, gs in c.layout.items() if t in done}
    c.moves = {u: t for u, t in c.moves.items() if t in done}
    _sync(c)
    note(c, by, "Reset assignments")
    cs.save(c, "cleared")


def rename(reg: Registry, cs: ChoiceStore, c: TimeChoice, name: str | None, by: str) -> None:
    """Edit plan: the plan's own name (empty = the raid's name again)."""
    _need_open(c)
    name = " ".join((name or "").split())
    if len(name) > MAX_NAME:
        raise RegistryError(NAME_LONG)
    c.name = name or None
    note(c, by, f"Named the plan {name}" if name else "Gave the plan the raid's name again")
    cs.save(c, "renamed")


def post_of(c: TimeChoice, tid: str) -> str:
    """What Confirm posts for held time `tid` (POSTS): "sheet" unless an officer picked Roster."""
    return c.post_as.get(tid) or "sheet"


def lead_channel(post: str) -> str:
    """The one channel a held time's Confirm asks for up front (the rest fold away): the signup sheet's for a sheet,
    the board posts' for a roster, none for an event posted later (registry.SCHEDULE_CHANNELS)."""
    return {"roster": "board_channel", "sheet": "sheet_channel"}.get(post, "")


def set_post(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, post: str, by: str) -> None:
    """What Confirm posts for held time `tid` (POSTS): "sheet" = its event opens with its signup sheet and locks on its
    own clock; "roster" = its event locks at Confirm with the plan's groups and only its roster is posted."""
    _need_open(c)
    if c.time(tid) is None:
        raise RegistryError(GONE)
    _need_unposted(reg, c, tid)
    if post not in POSTS:
        raise RegistryError(POST_UNKNOWN)
    if post == "sheet":
        c.post_as.pop(tid, None)
    else:
        c.post_as[tid] = post
    note(c, by, f"{reg.local12(c.time(tid).starts_at)} posts as {POSTS[post]}")
    cs.save(c, "post")


def set_ping(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, on: bool, by: str) -> None:
    """Whether held time `tid`'s roster post pings everyone on the roster (Post board's tick, board_post.ping_roster).
    Read only when that time posts as Roster."""
    _need_open(c)
    if c.time(tid) is None:
        raise RegistryError(GONE)
    _need_unposted(reg, c, tid)
    c.pings = [t for t in c.pings if t != tid] + ([tid] if on else [])
    note(c, by, f"{reg.local12(c.time(tid).starts_at)} {'pings' if on else 'does not ping'} the roster")
    cs.save(c, "ping")


def set_keep_open(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, on: bool, by: str) -> None:
    """Whether held time `tid`'s Roster keeps its event's signups open (KEEP_OPEN_LABEL): its roster is posted and the
    event does not lock, so late answers land on the board as not placed. Read only when that time posts as Roster."""
    _need_open(c)
    if c.time(tid) is None:
        raise RegistryError(GONE)
    _need_unposted(reg, c, tid)
    c.keep_open = [t for t in c.keep_open if t != tid] + ([tid] if on else [])
    note(c, by, f"{reg.local12(c.time(tid).starts_at)} {'keeps' if on else 'closes'} its signups")
    cs.save(c, "keep open")


def post_kind(c: TimeChoice, tid: str) -> str:
    """POSTS' pick for `tid`, with a Roster that keeps signups open told apart: "open_roster"."""
    post = post_of(c, tid)
    return "open_roster" if post == "roster" and tid in c.keep_open else post


def set_channels(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, channels: dict, by: str) -> None:
    """The channels the event of time `tid` will use once confirmed ({field: channel id}, registry.SCHEDULE_CHANNELS;
    an empty value = the guild's). The officers' cards may not share the signup sheet's channel (registry.channel_clash)."""
    from .registry import SCHEDULE_CHANNELS, channel_clash, channel_value, new_channel_args

    _need_open(c)
    if c.time(tid) is None:
        raise RegistryError(GONE)
    _need_unposted(reg, c, tid)
    own = {f: v for f in SCHEDULE_CHANNELS if (v := channel_value((channels or {}).get(f)))}
    own.update(new_channel_args(channels))  # a channel the bot makes for that time's event (registry.NEW_CHANNEL_FIELDS)
    if why := channel_clash(reg.config, own.get("sheet_channel"), own.get("officers_channel")):
        raise RegistryError(why)
    if own:
        c.channels[tid] = own
    else:
        c.channels.pop(tid, None)
    note(c, by, f"Set the channels of {reg.local12(c.time(tid).starts_at)}")
    cs.save(c, "channels")


def _regroup(reg: Registry, c: TimeChoice) -> None:
    """Write `c.plan` (who plays which time, the spread's answer) into groups: a hand placement keeps its group, the
    others are grouped the way an event's groups are (roster.solver, archetype seeds, 3 s a time); when no grouping
    comes back they fill the groups in order."""
    from . import comp
    from .roster import solver

    cap, n = group_size(reg), n_groups(reg, c)
    done = posted(c)
    out: dict[str, list[list[str]]] = {t: gs for t, gs in c.layout.items() if t in done}  # a posted time's groups are its event's
    for t in c.held:
        if t in done:
            continue
        us = [u for u, x in c.plan.items() if x == t and seat_answer(c, u) is not None]
        if not us:
            continue
        old = c.layout.get(t, [])
        pins = {u: gi for gi, g in enumerate(old) for u in g if u in us and c.moves.get(u) == t and gi < n}
        groups: list[list[str]] | None = None
        try:
            seats = [{"discord_id": seat_answer(c, u).discord_id, "display_name": u, "character": seat_answer(c, u).character, "cls": seat_answer(c, u).cls,
                      "spec": seat_answer(c, u).spec, "role": seat_answer(c, u).role} for u in us]
            players = comp.players_from_seats(reg, seats)
            for p in players:
                p.offspec = None  # they come as the spec they answered with
            size = size_of(reg, c)
            bounds = reg.role_bounds(c.instance, size)
            have = {r: sum(1 for p in players if p.role == r) for r in ("tank", "healer")}
            labels = comp.archetype_groups(n, None)
            opts = solver.SolveOptions(raid_size=size, minimums={r: min(bounds[r]["min"], have[r]) for r in ("tank", "healer")},
                                       prefer_group=comp.seed_preferences(reg.profile, players, labels), prefer_weight=12, pins=pins or None,
                                       force_in=tuple(us), allow_offspec=False, time_limit_s=GROUP_TIME_LIMIT_S, workers=4)
            res = solver.solve(reg.profile, players, c.instance, opts)
            got = [[u for u in g if u in us] for g in res.groups][:n]
            if sorted(u for g in got for u in g) == sorted(us) and all(len(g) <= cap for g in got):
                groups = got
        except Exception:  # noqa: BLE001 — a plan never fails over its grouping
            log.info("times %s: groups of %s poured in order", c.key, t, exc_info=True)
        if groups is None:
            groups = [[] for _ in range(n)]
            for u, gi in pins.items():
                groups[gi].append(u)
            for u in us:
                if u not in pins:
                    next(g for g in groups if len(g) < cap).append(u)
        out[t] = groups
    c.layout = out
    _sync(c)


def auto_fill(reg: Registry, cs: ChoiceStore, c: TimeChoice, by: str) -> None:
    """Auto-fill: spread everyone not placed by hand over the held times (`spread`). Hand placements stay."""
    _need_open(c)
    if not c.held:
        raise RegistryError(NONE_HELD)
    spread(reg, c)
    if not c.plan:
        raise RegistryError(NO_FILL)
    _regroup(reg, c)
    note(c, by, f"Auto-filled {len(c.plan)} people")
    cs.save(c, "auto-fill")


def cancel(reg: Registry, cs: ChoiceStore, c: TimeChoice, by: str) -> None:
    _need_open(c)
    c.state = "cancelled"
    note(c, by, "Cancelled the plan")
    cs.save(c, "cancelled")


# ---------------------------------------------------------------- the spread

def spread(reg: Registry, c: TimeChoice) -> dict[str, str]:
    """Who plays which held time (`c.plan`, uid → time id): each person at most one time, only a time they ticked (or
    the one an officer placed them on by hand), at most the raid's size per time. It fills the most seats first, then fills a time before starting another, then meets
    each time's tank and healer minimums (a time with no tank or no healer at all costs most), then seats earlier
    answers first. Hand placements (`c.moves`) are kept.
    Only Auto-fill calls it: no other write places anyone."""
    done = posted(c)
    kept = {u: t for u, t in c.plan.items() if t in done or u in c.extras}  # a posted time's people stay on it and play nothing else; an officer's extra seat stays
    held = [t.id for t in c.times if t.id in set(c.held) and t.id not in done]
    people = sorted((a for u, a in c.answers.items() if str(a.discord_id) not in kept and (any(t in held for t in a.times) or c.moves.get(u) in held)),
                    key=lambda a: (a.answered_at, a.discord_id))
    if not held or not people:
        c.plan = dict(kept)
        c.moves = {u: t for u, t in c.moves.items() if t in done or u in c.extras}
        return c.plan
    size = size_of(reg, c)
    mins = {r: int(n) for r, n in reg.minimums(c.instance, size).items() if r in ("tank", "healer") and int(n) > 0}
    model = cp_model.CpModel()
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    for a in people:
        u = str(a.discord_id)
        busy = [t for x_, t in kept.items() if member_of(x_) == u]  # their other seats' times: never the same or an overlapping one
        for t in held:
            if (t in a.times or c.moves.get(u) == t) and not any(t == b or overlaps(reg, c, t, b) for b in busy):
                x[u, t] = model.NewBoolVar(f"x_{u}_{t}")
        mine = [x[u, t] for t in held if (u, t) in x]
        model.Add(sum(mine) <= 1)
        forced = c.moves.get(u)
        if forced and (u, forced) in x:
            model.Add(x[u, forced] == 1)
    terms = []
    n = len(people)
    for i, a in enumerate(people):
        u = str(a.discord_id)
        for t in held:
            if (u, t) in x:
                terms.append((10_000 + (n - i)) * x[u, t])  # a seat filled, an earlier answer a hair ahead
    for t in held:
        count = sum(x[str(a.discord_id), t] for a in people if (str(a.discord_id), t) in x)
        model.Add(count <= size)
        used, full = model.NewBoolVar(f"used_{t}"), model.NewBoolVar(f"full_{t}")
        model.Add(count >= used)
        model.Add(count <= size * used)
        model.Add(count >= size * full)
        terms.append(2_000 * full - 5_000 * (used - full))  # a full time over two half-filled ones
        for role, need in mins.items():
            got = sum(x[str(a.discord_id), t] for a in people if a.role == role and (str(a.discord_id), t) in x)
            short = model.NewIntVar(0, need, f"short_{t}_{role}")
            model.Add(short >= need - got)
            none = model.NewBoolVar(f"none_{t}_{role}")  # a time played with no tank at all, or no healer
            model.Add(none >= used - got)
            terms.append(-4_000 * short - 3_000 * none)
    model.Maximize(sum(terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = SPREAD_TIME_LIMIT_S
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 1
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):  # nothing (else) fits: the plan stays as it is
        return c.plan
    c.plan = {**kept, **{u: t for (u, t), v in x.items() if solver.Value(v)}}
    return c.plan


# ---------------------------------------------------------------- the read model

ROLES = ("tank", "healer", "dps")


def kind(role: str) -> str:
    """A spec's role as the three counts name it: tank, healer, or dps for every damage role."""
    return role if role in ("tank", "healer") else "dps"


def _roles(answers: list[Answer]) -> dict[str, int]:
    return {r: sum(1 for a in answers if kind(a.role) == r) for r in ROLES}


def _person(a: Answer, placed: str | None, by_hand: bool, seat: str | None = None, times: list[str] | None = None) -> dict:
    """One seat as the page draws it: `uid` = the seat id (the person's uid, or an extra seat's "<uid>+<character>"),
    `member` = the person's uid, `extra` = an officer's extra seat on another character."""
    return {"uid": seat or str(a.discord_id), "member": str(a.discord_id), "extra": bool(seat and "+" in seat), "name": a.display_name,
            "character": a.character, "cls": a.cls, "spec": a.spec, "role": a.role,
            "times": list(a.times if times is None else times), "placed": placed, "by_hand": by_hand}


def short_words(reg: Registry, c: TimeChoice, placed: list[Answer]) -> str:
    """What a held time is still missing, as words ('2 players, 1 healer'), or ''."""
    size = size_of(reg, c)
    parts = []
    if len(placed) < size:
        k = size - len(placed)
        parts.append(f"{k} player{'s' if k != 1 else ''}")
    got = _roles(placed)
    for role, need in reg.minimums(c.instance, size).items():
        if role in ("tank", "healer") and got.get(role, 0) < int(need):
            k = int(need) - got.get(role, 0)
            parts.append(f"{k} {role}{'s' if k != 1 else ''}")
    return ", ".join(parts)


def summary_of(reg: Registry, c: TimeChoice, tid: str) -> dict:
    """Time `tid`'s groups as an event's board reads them (comp.groups_summary: role counts, the raid-wide buffs, each
    group's auras present and missing) — the same helpers, with no solve."""
    from . import comp
    from .models import Player, RosterResult
    from .roster import coverage

    names: dict[str, str] = {}
    players = []
    for g in groups_of(reg, c, tid):
        for u in g:
            a = seat_answer(c, u)
            name = a.display_name if a.display_name not in names.values() else f"{a.display_name} ({a.character})"
            names[u] = name
            players.append(Player(signup_name=name, pos=len(players) + 1, discord_id=a.discord_id, status="signed", cls=a.cls, spec=a.spec, role=a.role, character=a.character))
    groups = [[names[u] for u in g] for g in groups_of(reg, c, tid)]
    res = RosterResult(selected=players, benched=[], groups=groups, group_reports=[], objective=0, synergy_value=0,
                       role_counts={r: sum(1 for p in players if p.role == r) for r in comp.ROLES}, advisories=[])
    try:
        return comp.groups_summary(reg, players, res, coverage.compute(reg.profile, players, res))
    except Exception:  # noqa: BLE001 — the board still draws without its auras
        log.info("times %s: no aura summary for %s", c.key, tid, exc_info=True)
        return comp.groups_summary(reg, players, None, None)


def not_picked_on(reg: Registry, c: TimeChoice, tid: str) -> tuple[str, int]:
    """Held time `tid`'s NOT_PICKED sentence and how many it names ("" and 0 when everyone there picked it): the line
    under that time's block on the plan board, and one of not_picked's."""
    t = next((x for x in c.times if x.id == tid), None)
    if t is None or tid not in c.held:
        return "", 0
    who = sorted(seat_answer(c, u).display_name for u, x in c.plan.items() if x == tid and seat_answer(c, u) is not None and tid not in ticked(c, u))
    if not who:
        return "", 0
    names = ", ".join(who[:2]) + (f" and {len(who) - 2} more" if len(who) > 2 else "")
    return NOT_PICKED.format(who=names, when=reg.local12(t.starts_at)), len(who)


def not_picked(reg: Registry, c: TimeChoice) -> tuple[list[str], dict[str, int]]:
    """People an officer placed on a held time they did not pick: (one NOT_PICKED sentence per such time, the plan page's
    and the plan screen's warnings; held time id → how many, the confirm box's line). Never a refusal."""
    warnings: list[str] = []
    count: dict[str, int] = {}
    for t in c.times:
        words, n = not_picked_on(reg, c, t.id)
        if n:
            count[t.id] = n
            warnings.append(words)
    return warnings, count


def left_out(c: TimeChoice) -> list[Answer]:
    """Who ticked a held time not posted yet and plays none, earliest answer first."""
    held = set(c.held) - posted(c)
    return sorted((a for u, a in c.answers.items() if u not in c.plan and held & set(a.times)), key=lambda a: (a.answered_at, a.discord_id))


def state_words(reg: Registry, c: TimeChoice) -> str:
    if c.state == "confirmed":
        return "Confirmed"
    if c.state == "cancelled":
        return "Cancelled"
    if c.closes_at is None:
        return "Answers are open"
    when = reg.local12(c.closes_at)
    return f"Answers closed {when}" if closed(c) else f"Answers close {when}"


def history_rows(reg: Registry, c: TimeChoice) -> list[dict]:
    """The plan page's History (officers): every Entry newest first as {when, by, for (by an officer for that person),
    uid, who, cls, spec, kind, what}, the
    lines a plan kept before Entry (`log`) after them, read as they were written (by and words, no person)."""
    rows = [{"at": e.at, "when": reg.local12(e.at), "by": e.by, "for": bool(e.uid) and e.by != e.name, "uid": e.uid, "who": e.who, "cls": e.cls, "spec": e.spec,
             "kind": e.kind, "what": e.text}
            for e in reversed(c.history)]
    for line in reversed(c.log):
        at, _, rest = line.partition(" ")
        by, sep, words = rest.partition(": ")
        if not sep:
            continue
        try:
            when = reg.local12(at)
        except ValueError:
            continue
        rows.append({"at": at, "when": when, "by": by, "for": False, "uid": None, "who": None, "cls": None, "spec": None,
                     "kind": "answer" if " picked " in f" {words}" else "plan", "what": words[:1].upper() + words[1:]})
    rows.sort(key=lambda r: r["at"], reverse=True)  # stable: lines of one second stay newest first
    for r in rows:
        del r["at"]
    return rows


def view(reg: Registry, c: TimeChoice, uid: int | None = None) -> dict:
    """THE read model of one choice of times: every word and number the card, the wizard and the site print."""
    size = size_of(reg, c)
    answers = sorted(c.answers.values(), key=lambda a: a.display_name.lower())
    held = set(c.held)
    rows = []
    chars: dict[str, list[dict]] = {}
    if c.state == "open":  # what each person could come as instead (the chip's menu)
        for a in answers:
            m = reg.members.get(a.discord_id)
            chars[str(a.discord_id)] = characters(reg, m) if m else []
    for t in c.times:
        picked = [a for a in answers if t.id in a.times]
        is_held = t.id in held
        placed = [a for a in answers if c.plan.get(str(a.discord_id)) == t.id]  # a hand place on a time not picked too
        placed += sorted((e for u, e in c.extras.items() if c.plan.get(u) == t.id), key=lambda e: e.display_name.lower())
        free = placed if is_held else [a for a in picked if str(a.discord_id) not in c.plan]
        row = {"id": t.id, "when": reg.local12(t.starts_at), "unix": int(start_of(t).timestamp()), "starts_local": start_of(t).astimezone(reg.tz).strftime("%Y-%m-%d %H:%M"),
               "held": is_held, "ticked": len(picked), "could": len(free), "roles": _roles(free), "size": size,
               "placed": [_person(a, t.id, _seat_id(c, a) in c.moves, _seat_id(c, a), ticked(c, _seat_id(c, a))) for a in placed],
               "short": short_words(reg, c, placed) if is_held else "", "not_picked": not_picked_on(reg, c, t.id)[0], "event": c.events.get(t.id),
               "channels": dict(c.channels.get(t.id, {})), "post": post_of(c, t.id), "lead": lead_channel(post_of(c, t.id)), "ping": t.id in c.pings,
               "keep_open": t.id in c.keep_open, "posted": t.id in posted(c), "groups": [], "summary": None}
        if is_held:
            row["groups"] = [[_person(seat_answer(c, u), t.id, u in c.moves, u, ticked(c, u)) for u in g if seat_answer(c, u) is not None] for g in groups_of(reg, c, t.id)]
            row["summary"] = summary_of(reg, c, t.id)
        rows.append(row)
    c.layout = {t: gs for t, gs in c.layout.items() if any(gs)}  # groups_of's padding is not stored
    mine = c.answers.get(str(uid)) if uid is not None else None
    out = left_out(c)
    return {"key": c.key, "raid": c.instance, "raid_name": raid_name(reg, c), "label": label(reg, c), "size": size, "state": c.state, "state_words": state_words(reg, c),
            "closed": closed(c), "closes_local": datetime.fromisoformat(c.closes_at).astimezone(reg.tz).strftime("%Y-%m-%d %H:%M") if c.closes_at else None,
            "title": f"{label(reg, c)} · {len(c.times)} times", "name": c.name, "max_name": MAX_NAME,
            "n_groups": n_groups(reg, c), "group_size": group_size(reg),
            "times": rows, "any_held": bool(held), "any_placed": bool(c.plan),
            "people": [{**_person(a, c.plan.get(str(a.discord_id)), str(a.discord_id) in c.moves), "chars": chars.get(str(a.discord_id), [])} for a in answers],
            "extras": [_person(e, c.plan.get(u), True, u, ticked(c, u)) for u, e in sorted(c.extras.items(), key=lambda x: (x[1].display_name.lower(), x[1].character.lower()))],
            "overlaps": overlap_words(reg, c),
            "answered": len(answers), "cannot": [a.display_name for a in answers if not a.times],
            "left_out": [a.display_name for a in out],
            "mine": _person(mine, c.plan.get(str(uid)), False) if mine else None,
            "posts": [{"value": k, "label": w} for k, w in POSTS.items()], "ping_label": PING_LABEL, "keep_open_label": KEEP_OPEN_LABEL,
            "any_to_open": bool(to_open(c)),
            "max_times": MAX_TIMES, "can_remove": len(c.times) > 2 and c.state == "open", "can_add": len(c.times) < MAX_TIMES and c.state == "open"}


def _seat_id(c: TimeChoice, a: Answer) -> str:
    """The seat id an Answer sits under: the person's uid for their own answer, else its extra seat's id."""
    return str(a.discord_id) if c.answers.get(str(a.discord_id)) is a else f"{a.discord_id}+{a.character}"


def placed_on(c: TimeChoice, tid: str) -> list[Answer]:
    """Every seat held time `tid` plays (the people's own answers, then the officers' extra seats): Confirm joins these."""
    return [a for u, a in c.answers.items() if c.plan.get(u) == tid] + [e for u, e in c.extras.items() if c.plan.get(u) == tid]


def list_rows(reg: Registry, cs: ChoiceStore) -> list[dict]:
    """The open choices of times, soonest first, as list items."""
    return [{"key": c.key, "title": label(reg, c), "subtitle": (f"{raid_name(reg, c)} · " if c.name else "") + f"{len(c.times)} times · {len(c.answers)} answered", "state_words": state_words(reg, c)}
            for c in cs.live()]


def past_rows(reg: Registry, cs: ChoiceStore) -> list[dict]:
    """Confirmed and cancelled choices of times, newest first, as Events › History items: `at` (the first offered
    time, ISO) lets the page sort them among the events."""
    done = sorted((c for c in cs.choices.values() if c.state != "open"), key=lambda c: first_start(c), reverse=True)
    return [{"key": c.key, "title": label(reg, c), "subtitle": f"{len(c.times)} times · {state_words(reg, c)}", "state": c.state, "at": first_start(c).isoformat()}
            for c in done]


def characters(reg: Registry, m: Member) -> list[dict]:
    """The characters `m` may answer with (Registry.raid_characters: never one below the raid level) and the specs each
    may play, the main first."""
    return [{"label": ch.label, "cls": ch.cls, "spec": ch.spec, "main": ch.is_main, "specs": rc.specs_of(reg, ch)}
            for ch in sorted(reg.raid_characters(m), key=lambda x: (not x.is_main, x.label.lower()))]


def answerable(reg: Registry, c: TimeChoice) -> list[dict]:
    """Answer for someone (officers, while the plan is open): every registered member with a character, the real ones
    first, then by name — each with the characters they may answer with and their answer so far (None = not yet).
    Test-bench puppets are listed after everyone else: they can't press the card, so an officer answers for them."""
    if c.state != "open":
        return []
    out = []
    for m in sorted((m for m in reg.members.values() if reg.raid_characters(m)), key=lambda m: (m.test, m.display_name.lower())):
        a = c.answers.get(str(m.discord_id))
        out.append({"uid": str(m.discord_id), "display_name": m.display_name, "chars": characters(reg, m),
                    "answer": {"character": a.character, "spec": a.spec, "times": list(a.times)} if a else None})
    return out
