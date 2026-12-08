"""An event with a choice of times (design §5.71): officers post several possible times for one raid, each member
ticks every time they can make, officers tick the times that are held, and code puts each person into at most ONE held
time they ticked. Confirm turns each held time into an ordinary one-off event with its people already joined.

THE place for: the stored record (`TimeChoice`, `<guild>/choices/<key>.json` through `ChoiceStore`), a member's answer
(`set_answer`), the officers' edits (`add_time`, `remove_time`, `set_held`, `move`, `another_plan`), the spread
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
from pydantic import BaseModel, Field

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
NOT_TICKED = "{name} did not pick that time."
ONE_TIME = "An event with a choice of times needs at least two times."
TOO_MANY = f"An event can offer {MAX_TIMES} times at most."
TOO_MANY_OPEN = f"The guild already has {MAX_OPEN} choices of times open. Confirm or cancel one first."
SAME_TIME = "That time is already offered."
NONE_HELD = "Tick at least one time to hold first."
FULL = "{when} is full. Move someone out of it first."
NO_FILL = "Nobody who is not placed can make a held time."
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
    moves: dict[str, str] = Field(default_factory=dict)  # str(uid) → the held time an officer placed them on by hand
    plan: dict[str, str] = Field(default_factory=dict)  # str(uid) → the held time they play (by hand or by Auto-fill)
    avoided: list[dict[str, str]] = Field(default_factory=list)  # plans Another plan moved away from
    events: dict[str, str] = Field(default_factory=dict)  # time id → the event's key, once confirmed
    channel_id: Optional[int] = None
    message_id: Optional[int] = None
    created_by: str = ""
    created_at: str = Field(default_factory=now)
    log: list[str] = Field(default_factory=list)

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
    c.log.append(f"{now()} {by}: posted {len(starts)} times")
    cs.save(c, "posted")
    return c


def _need_open(c: TimeChoice) -> None:
    if c.state != "open":
        raise RegistryError(GONE)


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
    ch = ch or m.main or next(iter(m.active()), None)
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
    c.answers[str(m.discord_id)] = a
    _prune(c)  # a place on a time they no longer tick is dropped
    c.log.append(f"{now()} {by or m.display_name}: {m.display_name} picked {len(picked)} of {len(c.times)} times")
    cs.save(c, f"answer {m.display_name}")
    return a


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
    c.log.append(f"{now()} {by}: added {reg.local12(start)}")
    cs.save(c, "time added")
    return t


def remove_time(reg: Registry, cs: ChoiceStore, c: TimeChoice, tid: str, by: str) -> None:
    _need_open(c)
    t = c.time(tid)
    if t is None:
        raise RegistryError(GONE)
    if len(c.times) <= 2:
        raise RegistryError(ONE_TIME)
    c.times = [x for x in c.times if x.id != tid]
    c.held = [x for x in c.held if x != tid]
    for a in c.answers.values():
        a.times = [x for x in a.times if x != tid]
    _prune(c)
    c.avoided = []
    c.log.append(f"{now()} {by}: removed {reg.local12(start_of(t))}")
    cs.save(c, "time removed")


def set_held(reg: Registry, cs: ChoiceStore, c: TimeChoice, held: list[str], by: str) -> None:
    """The times the officers hold (any of the offered ones, none allowed). Nobody is placed by it: whoever played a
    time that is no longer held goes back to Not placed, everyone else stays where they are."""
    _need_open(c)
    if set(held) - {t.id for t in c.times}:
        raise RegistryError(GONE)
    c.held = [t.id for t in c.times if t.id in set(held)]
    _prune(c)
    c.avoided = []
    c.log.append(f"{now()} {by}: holds {len(c.held)} of {len(c.times)} times")
    cs.save(c, "held times")


def move(reg: Registry, cs: ChoiceStore, c: TimeChoice, uid: int, tid: str | None, by: str) -> None:
    """An officer's hand placement: `uid` plays held time `tid` (one they ticked, refused when it is full); "" or None
    takes them off the plan (Not placed). Nobody else moves."""
    _need_open(c)
    u = str(uid)
    a = c.answers.get(u)
    if a is None:
        raise RegistryError("That person has not answered.")
    if not tid:
        c.moves.pop(u, None)
        c.plan.pop(u, None)
    else:
        if tid not in c.held:
            raise RegistryError(NONE_HELD)
        if tid not in a.times:
            raise RegistryError(NOT_TICKED.format(name=a.display_name))
        if sum(1 for x, t in c.plan.items() if t == tid and x != u) >= size_of(reg, c):
            raise RegistryError(FULL.format(when=reg.local12(c.time(tid).starts_at)))
        c.moves[u] = c.plan[u] = tid
    c.avoided = []
    c.log.append(f"{now()} {by}: {'placed' if tid else 'took off'} {a.display_name} by hand")
    cs.save(c, f"moved {a.display_name}")


def _prune(c: TimeChoice) -> None:
    """Drop every place on a time that is no longer held, or that its person no longer ticks."""
    ok = lambda u, t: t in c.held and u in c.answers and t in c.answers[u].times  # noqa: E731
    c.plan = {u: t for u, t in c.plan.items() if ok(u, t)}
    c.moves = {u: t for u, t in c.moves.items() if ok(u, t) and c.plan.get(u) == t}


def auto_fill(reg: Registry, cs: ChoiceStore, c: TimeChoice, by: str) -> None:
    """Auto-fill: spread everyone not placed by hand over the held times (`spread`). Hand placements stay."""
    _need_open(c)
    if not c.held:
        raise RegistryError(NONE_HELD)
    c.avoided = []
    spread(reg, c)
    if not c.plan:
        raise RegistryError(NO_FILL)
    c.log.append(f"{now()} {by}: auto-filled {len(c.plan)} people")
    cs.save(c, "auto-fill")


def another_plan(reg: Registry, cs: ChoiceStore, c: TimeChoice, by: str) -> bool:
    """A different spread of the same people over the same held times (hand placements stay); False when there is
    no other one."""
    _need_open(c)
    if not c.held:
        raise RegistryError(NONE_HELD)
    _prune(c)
    before = dict(c.plan)
    c.avoided = [*c.avoided, before][-8:]
    spread(reg, c)
    if c.plan == before:
        c.avoided = c.avoided[:-1]
        return False
    cs.save(c, "another plan")
    return True


def cancel(reg: Registry, cs: ChoiceStore, c: TimeChoice, by: str) -> None:
    _need_open(c)
    c.state = "cancelled"
    c.log.append(f"{now()} {by}: cancelled")
    cs.save(c, "cancelled")


# ---------------------------------------------------------------- the spread

def spread(reg: Registry, c: TimeChoice) -> dict[str, str]:
    """Who plays which held time (`c.plan`, uid → time id): each person at most one time, only a time they ticked, at
    most the raid's size per time. It fills the most seats first, then fills a time before starting another, then meets
    each time's tank and healer minimums (a time with no tank or no healer at all costs most), then seats earlier
    answers first. Hand placements (`c.moves`) are kept; plans in `c.avoided` are not given again when another exists.
    Only Auto-fill and Another plan call it: no other write places anyone."""
    held = [t.id for t in c.times if t.id in set(c.held)]
    people = sorted((a for a in c.answers.values() if any(t in held for t in a.times)), key=lambda a: (a.answered_at, a.discord_id))
    if not held or not people:
        c.plan = {}
        c.moves = {}
        return c.plan
    size = size_of(reg, c)
    mins = {r: int(n) for r, n in reg.minimums(c.instance, size).items() if r in ("tank", "healer") and int(n) > 0}
    model = cp_model.CpModel()
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    for a in people:
        u = str(a.discord_id)
        for t in held:
            if t in a.times:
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
    for old in c.avoided:
        same = [x[u, t] for u, t in old.items() if (u, t) in x]
        if same:
            model.Add(sum(same) <= len(same) - 1)
    model.Maximize(sum(terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = SPREAD_TIME_LIMIT_S
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 1
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):  # nothing (else) fits: the plan stays as it is
        return c.plan
    c.plan = {u: t for (u, t), v in x.items() if solver.Value(v)}
    return c.plan


# ---------------------------------------------------------------- the read model

ROLES = ("tank", "healer", "dps")


def kind(role: str) -> str:
    """A spec's role as the three counts name it: tank, healer, or dps for every damage role."""
    return role if role in ("tank", "healer") else "dps"


def _roles(answers: list[Answer]) -> dict[str, int]:
    return {r: sum(1 for a in answers if kind(a.role) == r) for r in ROLES}


def _person(a: Answer, placed: str | None, by_hand: bool) -> dict:
    return {"uid": str(a.discord_id), "name": a.display_name, "character": a.character, "cls": a.cls, "spec": a.spec, "role": a.role,
            "times": list(a.times), "placed": placed, "by_hand": by_hand}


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


def left_out(c: TimeChoice) -> list[Answer]:
    """Who ticked a held time and plays none, earliest answer first."""
    held = set(c.held)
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


def view(reg: Registry, c: TimeChoice, uid: int | None = None) -> dict:
    """THE read model of one choice of times: every word and number the card, the wizard and the site print."""
    size = size_of(reg, c)
    answers = sorted(c.answers.values(), key=lambda a: a.display_name.lower())
    held = set(c.held)
    rows = []
    for t in c.times:
        ticked = [a for a in answers if t.id in a.times]
        is_held = t.id in held
        placed = [a for a in ticked if c.plan.get(str(a.discord_id)) == t.id]
        free = placed if is_held else [a for a in ticked if str(a.discord_id) not in c.plan]
        rows.append({"id": t.id, "when": reg.local12(t.starts_at), "unix": int(start_of(t).timestamp()), "starts_local": start_of(t).astimezone(reg.tz).strftime("%Y-%m-%d %H:%M"),
                     "held": is_held, "ticked": len(ticked), "could": len(free), "roles": _roles(free), "size": size,
                     "placed": [_person(a, t.id, str(a.discord_id) in c.moves) for a in placed],
                     "short": short_words(reg, c, placed) if is_held else "", "event": c.events.get(t.id)})
    mine = c.answers.get(str(uid)) if uid is not None else None
    out = left_out(c)
    return {"key": c.key, "raid": c.instance, "raid_name": raid_name(reg, c), "size": size, "state": c.state, "state_words": state_words(reg, c),
            "closed": closed(c), "closes_local": datetime.fromisoformat(c.closes_at).astimezone(reg.tz).strftime("%Y-%m-%d %H:%M") if c.closes_at else None,
            "title": f"{raid_name(reg, c)} · {len(c.times)} times",
            "times": rows, "any_held": bool(held), "any_placed": bool(c.plan),
            "people": [_person(a, c.plan.get(str(a.discord_id)), str(a.discord_id) in c.moves) for a in answers],
            "answered": len(answers), "cannot": [a.display_name for a in answers if not a.times],
            "left_out": [a.display_name for a in out],
            "mine": _person(mine, c.plan.get(str(uid)), False) if mine else None,
            "max_times": MAX_TIMES, "can_remove": len(c.times) > 2 and c.state == "open", "can_add": len(c.times) < MAX_TIMES and c.state == "open"}


def list_rows(reg: Registry, cs: ChoiceStore) -> list[dict]:
    """The open choices of times, soonest first, as list items."""
    return [{"key": c.key, "title": raid_name(reg, c), "subtitle": f"{len(c.times)} times · {len(c.answers)} answered", "state_words": state_words(reg, c)}
            for c in cs.live()]


def characters(reg: Registry, m: Member) -> list[dict]:
    """The characters `m` may answer with and the specs each may play, the main first."""
    return [{"label": ch.label, "cls": ch.cls, "spec": ch.spec, "main": ch.is_main, "specs": rc.specs_of(reg, ch)}
            for ch in sorted(m.active(), key=lambda x: (not x.is_main, x.label.lower()))]
