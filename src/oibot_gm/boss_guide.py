"""The public raid guide (GET /strats): profiles/<game>/boss_guide.yaml — raids, their encounters (facts, the plan by
role, abilities with their casts and damage shares, class/spec tips, evidence) — validated against `Guide` and rendered as a call sheet:
raid tabs in the top bar, a numbered rail of the raid's bosses, one sheet per raid, prep list or encounter (hash-routed;
without the script every view shows), and ONE class and spec pick (top bar) that shows that spec's kit and prep list,
marks its plan column and filters the tips, held across encounters and visits.

boss_notes.py stays the reader of the sweep's Markdown log and the fallback page when no guide file is there; this
module reuses its safe inline renderer (escaped text, only bold / italic / tag chips / https links put back), its tag
words and its fetch-and-keep loader. The guide's file sits beside the notes file: in the profile folder, or at the same
folder of OIBOT_BOSS_NOTES_URL (boss_notes.md → boss_guide.yaml), so one setting feeds both."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import logging
import math
import re
import time
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .boss_notes import (  # noqa: F401 — URL_ENV re-exported
    MAX_BYTES,
    REFRESH_S,
    TAG_WORDS,
    TAGS,
    URL_ENV,
    inline,
    url_for,
)
from .site_head import ICON_LINKS, og, titled

log = logging.getLogger(__name__)

FILE = "boss_guide.yaml"
Tag = Literal["live", "confirmed", "reported", "pre-launch", "inferred"]
KINDS = ("consumable", "buff", "talent", "gear", "utility", "rotation")
ROLES = ("tank", "healer", "melee", "ranged")
PLAN_ROLES = (("all", "Everyone"), ("tank", "Tanks"), ("healer", "Healers"), ("dps", "Damage"))


class Source(BaseModel):
    name: str
    url: str | None = None


class Line(BaseModel):
    text: str
    tag: Tag | None = None
    sources: list[Source] = Field(default_factory=list)


class Ability(BaseModel):
    name: str
    text: str = ""
    tag: Tag | None = None


class Share(BaseModel):
    name: str
    pct: float


class TipItem(BaseModel):
    """One logged item on a spec's gear or consumable tip, for the Kit rows: `kills` = the share (0-100) of that spec in
    the fastest kills that used it, `top` = how many of the spec's top `of` parses did, `more` = more here than on other
    bosses. Optional: without `items` the page reads the same three from the tip's sentence (tip_items)."""
    name: str = Field(max_length=120)
    kills: float | None = Field(default=None, ge=0, le=100)
    top: int | None = Field(default=None, ge=0, le=50)
    of: int = Field(default=3, ge=1, le=50)  # how many top parses `top` is out of
    more: bool = False


class Tip(BaseModel):
    classes: list[str] = Field(default_factory=list)
    specs: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    kind: str = "utility"
    text: str
    tag: Tag | None = None
    sources: list[Source] = Field(default_factory=list)
    items: list[TipItem] = Field(default_factory=list, max_length=20)


MarkKind = Literal["boss", "add", "tank", "healer", "melee", "ranged", "marked", "hazard"]
Coord = Annotated[float, Field(ge=0, le=100)]


class Mark(BaseModel):
    """One thing on a positions diagram. x and y are 0-100 across the field (0,0 top left); `facing` is degrees
    clockwise from up; `radius` is yards (a hazard's size, or how far apart a group stands); `to` is the path it
    moves along, drawn as an arrow with a dot travelling it (a danger area does not move). Every number is bounded and
    every list capped: the file is fetched, so nothing in it may break or bloat the page."""
    kind: MarkKind
    x: Coord
    y: Coord
    facing: float | None = Field(default=None, ge=-360, le=360, allow_inf_nan=False)
    radius: float | None = Field(default=None, gt=0, le=200)
    to: list[tuple[Coord, Coord]] = Field(default_factory=list, max_length=8)
    label: str = Field(default="", max_length=80)


class Diagram(BaseModel):
    title: str = Field(default="", max_length=80)
    width_yards: float = Field(default=60, ge=20, le=300)
    marks: list[Mark] = Field(default_factory=list, max_length=40)
    tag: Tag | None = None
    sources: list[Source] = Field(default_factory=list)


Second = Annotated[float, Field(ge=0)]


class Cast(BaseModel):
    """One of the boss's casts on the timeline: `at` = seconds from the pull in the reference kill."""
    name: str = Field(max_length=120)
    at: list[Second] = Field(default_factory=list)


class Sample(BaseModel):
    """One sampled player's uses of a cooldown: `at` = seconds from the pull in a kill `length` seconds long."""
    length: float = Field(ge=1)
    at: list[Second] = Field(default_factory=list)


class Cooldown(BaseModel):
    """When one spec presses one cooldown (or potion) on this boss: `kills` = the share (0-100) of that spec's players in
    the fastest kills who used it, `parses` = a few sampled players, `on` = the 'Class:Spec' it is cast on, most common
    first, for one cast on somebody else (Power Infusion, Innervate)."""
    model_config = {"populate_by_name": True}
    cls: str = Field(alias="class")
    spec: str
    name: str = Field(max_length=120)
    kills: float | None = Field(default=None, ge=0)
    parses: list[Sample] = Field(default_factory=list)
    on: list[str] = Field(default_factory=list)
    note: str = Field(default="", max_length=200)

    @model_validator(mode="before")
    @classmethod
    def yaml_on(cls, data):
        """YAML 1.1 reads a bare `on:` key as the boolean true; it is this model's `on`."""
        if isinstance(data, dict) and True in data and "on" not in data:
            data = {("on" if k is True else k): v for k, v in data.items()}
        return data


class Timeline(BaseModel):
    """An encounter's timeline from the logs (the sweep's cooldown pull): `length` = the kill it is drawn against, in
    seconds (the median of the fastest kills), the boss's casts, and each spec's cooldowns. No list is capped here and
    seconds may be fractions — abilities() draws only so many rows and marks and clamps what falls off the axis; a
    timeline that still does not read is dropped by Encounter.readable_timeline, never the whole guide."""
    length: float = Field(ge=10)
    casts: list[Cast] = Field(default_factory=list)
    cooldowns: list[Cooldown] = Field(default_factory=list)
    tag: Tag | None = None
    sources: list[Source] = Field(default_factory=list)


class Enemy(BaseModel):
    """One enemy in a fight and its creature type, as Wowhead's Forever NPC data shows it (creature_types.yaml)."""
    name: str
    npc: int | None = None
    type: str


class Against(BaseModel):
    """An item whose bonus works only against one creature type, for a fight with that type in it. specs = the
    'Class:Spec' keys it is for; empty = everyone."""
    type: str
    name: str
    effect: str = ""
    item: int | None = None
    specs: list[str] = Field(default_factory=list)


class Encounter(BaseModel):
    id: str
    name: str
    kind: Literal["boss", "key", "other"] = "boss"
    facts: dict[str, str] = Field(default_factory=dict)
    summary: str = ""
    strategy: dict[str, list[str]] = Field(default_factory=dict)
    positions: list[Diagram] = Field(default_factory=list, max_length=6)
    abilities: list[Ability] = Field(default_factory=list)
    damage_taken: list[Share] = Field(default_factory=list)
    tips: list[Tip] = Field(default_factory=list)
    timeline: Timeline | None = None
    notes: list[Line] = Field(default_factory=list)
    enemies: list[Enemy] = Field(default_factory=list)  # laid over by with_creature_types(), not written by the sweep
    against: list[Against] = Field(default_factory=list)

    @field_validator("timeline", mode="before")
    @classmethod
    def readable_timeline(cls, v):
        """A timeline that does not read is left out (the boss keeps the rest of its sheet); it never rejects the guide."""
        if v is None or isinstance(v, Timeline):
            return v
        try:
            return Timeline.model_validate(v)
        except ValidationError as e:
            log.warning("boss guide: a timeline doesn't read (%s errors), left out", e.error_count())
            return None


PrepKind = Literal["trinket", "potion", "elixir", "food", "weapon", "rune", "engineering", "protection", "healing"]


class PrepItem(BaseModel):
    name: str
    kind: PrepKind
    bosses: list[str] = Field(default_factory=list)  # the encounters' names it was used on; empty = every boss
    swap: bool = False  # worn or used on these bosses more than on the others
    alts: list[str] = Field(default_factory=list)  # other items that fill the same row (a shared cooldown, one buff): any one does

    @property
    def words(self) -> str:
        """The row's name: "Dark Rune or Demonic Rune"; ranks of one item say only the rank ("Mageblood Elixir, Greater
        or Lesser")."""
        if not self.alts:
            return self.name
        ranks = all(a.endswith(" " + self.name) for a in self.alts)
        names = [a.removesuffix(" " + self.name) for a in self.alts] if ranks else [self.name, *self.alts]
        said = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
        return f"{self.name}, {said}" if ranks else said


class SpecPrep(BaseModel):
    model_config = {"populate_by_name": True}
    cls: str = Field(alias="class")
    spec: str
    items: list[PrepItem] = Field(default_factory=list)


class Prep(BaseModel):
    """A raid's prep checklist by spec (the sweep's wcl_specapply.py): what each spec brought to the fastest kills
    and top parses, boss by boss. Rendered as the raid's "Raid prep" view, first in its sidebar list."""
    specs: list[SpecPrep] = Field(default_factory=list)
    notes: list[Line] = Field(default_factory=list)


class Raid(BaseModel):
    id: str
    name: str
    size: int | None = None
    bosses: int | None = None
    summary: str = ""
    facts: dict[str, str] = Field(default_factory=dict)
    order: list[str] = Field(default_factory=list)
    order_note: str = ""
    progress: list[Line] = Field(default_factory=list)
    notes: list[Line] = Field(default_factory=list)
    encounters: list[Encounter] = Field(default_factory=list)
    prep: Prep | None = None


class Guide(BaseModel):
    updated: str | None = None
    title: str = "Raid guide"
    raids: list[Raid] = Field(default_factory=list)


# ---------------------------------------------------------------- replays (one kill, every player)

REPLAYS = "boss_replays.json"  # beside the guide: {encounter id: Replay}, the sweep's wcl_replay.py
REPLAYS_MAX = 20_000_000  # characters; past it the file is refused whole, like the guide
ReplayKind = Literal["boss", "add", "tank", "healer", "melee", "ranged"]


class Actor(BaseModel):
    """One dot. A player keeps only role (k), class (c) and spec (s) — never a name; d = second of death; an add's w =
    the seconds it is on the field."""
    k: ReplayKind
    c: str = Field(default="", max_length=24)
    s: str = Field(default="", max_length=24)
    d: float | None = Field(default=None, ge=0, le=3600)
    w: tuple[Second, Second] | None = None


class ReplayCast(BaseModel):
    t: float = Field(ge=0, le=3600)
    n: str = Field(max_length=80)


class Kill(BaseModel):
    """Every player's spot through one kill: `tracks[i]` = actor i's x, y in half-yards, `hz` frames a second, inside
    `box` [x0, y0, x1, y1] (yards). Bounded throughout: the file is fetched and handed to browsers."""
    source: str = Field(max_length=300, pattern=r"^https://")
    length: float = Field(gt=0, le=1800)
    hz: int = Field(ge=1, le=4)
    box: tuple[float, float, float, float]
    actors: list[Actor] = Field(max_length=80)
    tracks: list[list[int]] = Field(max_length=80)
    casts: list[ReplayCast] = Field(default_factory=list, max_length=400)

    @model_validator(mode="after")
    def fits(self):
        x0, y0, x1, y1 = self.box
        if not (-1000 <= x0 < x1 <= 1000 and -1000 <= y0 < y1 <= 1000):
            raise ValueError("box")
        if len(self.tracks) != len(self.actors) or not self.actors:
            raise ValueError("one track per actor")
        frames = self.length * self.hz + 1
        for tr in self.tracks:
            if len(tr) % 2 or abs(len(tr) / 2 - frames) > 2:
                raise ValueError("a track's length is not the kill's")
            if any(v < 2 * min(x0, y0) - 1 or v > 2 * max(x1, y1) + 1 for v in tr):
                raise ValueError("a spot outside the box")
        return self


KILLS = 3  # the kills a boss's replay offers, fastest first


class Replay(Kill):
    """A boss's fastest logged kill, and in `more` the next fastest (the reader picks among them)."""
    more: list[Kill] = Field(default_factory=list, max_length=KILLS - 1)

    @property
    def kills(self) -> list[Kill]:
        return [self, *self.more]


def kill_json(rp: Replay, i: int) -> str | None:
    """The i-th fastest kill as the page fetches it (one kill, never its `more`); None when there is no such kill."""
    if not 0 <= i < len(rp.kills):
        return None
    return rp.kills[i].model_dump_json(exclude_none=True, exclude={"more"} if i == 0 else None)


def parse_replays(text: str) -> dict[str, Replay]:
    """The replays that read; one that does not is left out (its boss keeps the still diagram), never the whole file."""
    import json

    if len(text) > REPLAYS_MAX:
        raise TooLong(f"{len(text)} characters, over {REPLAYS_MAX}")
    raw = json.loads(text)
    out: dict[str, Replay] = {}
    for eid, v in (raw.items() if isinstance(raw, dict) else ()):
        if not isinstance(eid, str) or not re.fullmatch(r"[a-z0-9-]{1,80}", eid):
            continue
        try:
            out[eid] = Replay.model_validate(v)
        except ValidationError as e:
            log.warning("boss replays: %s doesn't read (%s errors), left out", eid, e.error_count())
    return out


def parse(text: str) -> Guide:
    return Guide.model_validate(yaml.safe_load(text) or {})


# ---------------------------------------------------------------- pieces

E = html.escape
FACT_WORDS = {"duration": "Kill time", "health": "Health", "creature_type": "Type", "resist": "Damage", "first_kill": "First kill",
              "tanks": "Tanks", "healers": "Healers", "armor": "Armor"}
FACT_ROLE = {"tanks": "tank", "healers": "healer"}  # a count's label is its role icon alone (the Iconography rule)
RAID_FACT_WORDS = {"comp": "Raid makeup", "entrance": "Entrance", "attunement": "Attunement", "lockout": "Lockout", "reward": "Reward"}
KIND_WORDS = {"consumable": "Consumable", "buff": "Buff", "talent": "Talent", "gear": "Gear", "utility": "Utility", "rotation": "Rotation"}
PLAN_COL = {"tank": "tank", "healer": "healer", "melee": "dps", "ranged": "dps"}


def icon(art: str | None, alt: str, cls: str = "ic") -> str:
    if not art:
        return ""
    return f'<img class="{cls}" src="/img/icon/{E(art, quote=True)}.jpg" alt="{E(alt, quote=True)}" title="{E(alt, quote=True)}" loading="lazy">'


def chip(tag: str | None) -> str:
    if not tag:
        return ""
    if tag == "inferred":
        return '<span class="tag inf" title="worked out from the fight, no source yet">inferred</span>'
    return f'<span class="tag {TAGS[tag]}" title="{E(TAG_WORDS[tag], quote=True)}">{E(tag)}</span>'


def sources(src: list[Source]) -> str:
    out = []
    for s in src:
        if s.url and s.url.startswith("https://"):
            out.append(f'<a href="{E(s.url, quote=True)}" rel="noopener nofollow">{E(s.name)}</a>')
        else:
            out.append(f"<span>{E(s.name)}</span>")
    return f'<span class="src">{", ".join(out)}</span>' if out else ""


def line(ln: Line) -> str:
    return f"<li>{inline(ln.text)} {chip(ln.tag)} {sources(ln.sources)}</li>"


SPLIT = re.compile(r"(.+?) of (\d+ kills)$")
PART = re.compile(r"(.+?):? (\d{1,3})%$")


def split_of(text: str) -> tuple[list[tuple[str, int]], str] | None:
    """A logged split as the sweep writes it — '2: 63% · 1: 32% of 250 kills' → ([('2', 63), ('1', 32)], '250 kills') —
    for the fact's bar. None for any other wording: the fact then prints as its text."""
    m = SPLIT.match(text.strip())
    if not m:
        return None
    parts = []
    for p in m.group(1).split(" · "):
        pm = PART.match(p.strip())
        if not pm or int(pm.group(2)) > 100:
            return None
        parts.append((pm.group(1), int(pm.group(2))))
    return (parts, m.group(2)) if parts and sum(p for _, p in parts) <= 101 else None


def fact(key: str, value: str, words: dict[str, str], role_icons: dict[str, str]) -> str:
    word = words.get(key, key.replace("_", " ").capitalize())
    dt = icon(role_icons.get(FACT_ROLE.get(key, "")), word) or E(word)
    split = split_of(value) if key in ("tanks", "healers", "armor") else None
    if split:
        parts, of = split
        dd = ('<span class="seg">' + "".join(f'<i style="width:{p}%"></i>' for _, p in parts) + "</span>"
              + " ".join(f'<span class="part"><b>{E(lab)}</b> {p}%</span>' for lab, p in parts) + f' <span class="of">of {E(of)}</span>')
    else:
        dd = inline(value)
    return f"<div><dt>{dt}</dt><dd>{dd}</dd></div>"


def facts_strip(facts: dict[str, str], words: dict[str, str], role_icons: dict[str, str] | None = None) -> str:
    keys = [k for k in words if facts.get(k)] + [k for k in facts if k not in words and facts[k]]
    if not keys:
        return ""
    return '<dl class="facts">' + "".join(fact(k, str(facts[k]), words, role_icons or {}) for k in keys) + "</dl>"


def plan(enc: Encounter, role_icons: dict[str, str], rows: list[Row] | None = None) -> str:
    cols = []
    for key, word in PLAN_ROLES:
        steps = enc.strategy.get(key) or []
        if not steps:
            continue
        if key == "all":
            head = f"<h4>{word}</h4>"
        elif key == "dps":
            head = f'<h4 class="icons">{icon(role_icons.get("melee"), "Melee")}{icon(role_icons.get("ranged"), "Ranged")}</h4>'
        else:
            head = f'<h4 class="icons">{icon(role_icons.get(key), word)}</h4>'
        cols.append(f'<section class="role r-{key}" aria-label="{word}">{head}<ol>'
                    + "".join(f"<li><span>{named(inline(s), rows or [], enc.id)}</span></li>" for s in steps) + "</ol></section>")
    return f'<div class="plan">{"".join(cols)}</div>' if cols else ""


MARK_WORDS = {"boss": "Boss", "add": "Add", "tank": "Tank", "healer": "Healers", "melee": "Melee", "ranged": "Ranged",
              "marked": "Marked player", "hazard": "Danger area"}
INK, PAPER, HOT = "#14171A", "#FBFBF9", "#C4301C"
MARK_COLOURS = {"boss": HOT, "add": HOT, "tank": INK, "healer": INK, "melee": INK, "ranged": INK, "marked": "#FFE23D", "hazard": HOT}


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def mark_svg(m: Mark, unit: float, role_icons: dict[str, str]) -> str:
    """One mark as SVG. Only numbers, fixed colours and escaped text reach the markup."""
    col, x, y = MARK_COLOURS[m.kind], m.x, m.y
    out = [f"<title>{E(m.label or MARK_WORDS[m.kind])}</title>"]
    if m.kind == "hazard":
        r = (m.radius or 5) * unit
        out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="{col}" fill-opacity=".14" stroke="{col}" stroke-opacity=".8" stroke-width=".4" stroke-dasharray="1.2 1"/>')
    else:
        if m.radius:
            out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(m.radius * unit)}" fill="{col}" fill-opacity=".05" stroke="{col}" stroke-opacity=".55" stroke-width=".3" stroke-dasharray="1 1"/>')
        if m.facing is not None:
            a, b, ln = math.radians(m.facing - 35), math.radians(m.facing + 35), 13 if m.kind == "boss" else 8
            out.append(f'<path d="M{n(x)} {n(y)} L{n(x + ln * math.sin(a))} {n(y - ln * math.cos(a))} A{ln} {ln} 0 0 1 '
                       f'{n(x + ln * math.sin(b))} {n(y - ln * math.cos(b))} Z" fill="{col}" fill-opacity=".2"/>')
        art = role_icons.get(m.kind)
        if m.kind in ("boss", "add"):
            r = 4.4 if m.kind == "boss" else 2.4
            out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="{col}"/>')
            if m.kind == "boss":
                out.append(f'<path d="M{n(x - 1.9)} {n(y + 1.3)} L{n(x - 2.3)} {n(y - 1.5)} L{n(x - 1)} {n(y - .3)} L{n(x)} {n(y - 2)} L{n(x + 1)} {n(y - .3)} '
                           f'L{n(x + 2.3)} {n(y - 1.5)} L{n(x + 1.9)} {n(y + 1.3)} Z" fill="{PAPER}"/>')
        elif m.kind == "marked":
            out.append(f'<path d="M{n(x)} {n(y - 3)} L{n(x + 3)} {n(y)} L{n(x)} {n(y + 3)} L{n(x - 3)} {n(y)} Z" fill="{col}" stroke="{INK}" stroke-width=".5"/>')
        elif art:
            out.append(f'<rect x="{n(x - 3.5)}" y="{n(y - 3.5)}" width="7" height="7" fill="{col}"/>'
                       f'<image href="/img/icon/{E(art, quote=True)}.jpg" x="{n(x - 2.9)}" y="{n(y - 2.9)}" width="5.8" height="5.8"/>')
        else:
            out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="3" fill="{col}"/>')
        if m.label and len(m.label) <= 10 and m.kind not in ("boss", "add") and x <= 78:
            out.append(f'<text x="{n(x + 5)}" y="{n(y + 1.1)}" font-size="3" fill="#474D52">{E(m.label)}</text>')
    if m.to and m.kind != "hazard":
        pts = [(x, y), *m.to]
        d = "M" + " L".join(f"{n(px)} {n(py)}" for px, py in pts)
        (ax, ay), (bx, by) = pts[-2], pts[-1]
        ang = math.degrees(math.atan2(by - ay, bx - ax))
        out.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width=".7" stroke-dasharray="1.6 1.2" stroke-linecap="round"/>'
                   f'<path d="M0 0 L-3 -1.6 L-3 1.6 Z" fill="{col}" transform="translate({n(bx)} {n(by)}) rotate({n(ang)})"/>'
                   f'<circle class="mv" r="1.5" fill="{col}" stroke="{PAPER}" stroke-width=".4" style="offset-path:path(\'{d}\')"/>')
    return f'<g class="m m-{m.kind}">{"".join(out)}</g>'


def apart(marks: list[Mark], gap: float = 7.6) -> list[Mark]:
    """Marks that would sit on top of each other (two groups a yard apart) are drawn side by side: each pair closer
    than an icon's width is slid apart sideways, evenly. Danger areas, the boss, a marked player and anything that moves
    stay where they are."""
    out = [m.model_copy() for m in marks]
    free = [m for m in out if m.kind not in ("hazard", "boss", "marked") and not m.to]
    for _ in range(4):
        for i, a in enumerate(free):
            for b in free[i + 1:]:
                if abs(a.y - b.y) < 5.5 and abs(a.x - b.x) < gap:
                    push = (gap - abs(a.x - b.x)) / 2
                    lo, hi = (a, b) if a.x <= b.x else (b, a)
                    lo.x, hi.x = max(4.0, lo.x - push), min(96.0, hi.x + push)
    return out


def diagram(d: Diagram, role_icons: dict[str, str]) -> str:
    unit = 100 / d.width_yards
    grid = "".join(f'<path d="M{n(v)} 0V100M0 {n(v)}H100" stroke="#DADDD8" stroke-width=".25"/>'
                   for v in (i * 10 * unit for i in range(1, int(d.width_yards // 10) + 1)) if v < 100)
    order = sorted(apart(d.marks), key=lambda m: (m.kind != "hazard", m.kind not in ("boss", "add")))
    words = ", ".join(dict.fromkeys(m.label or MARK_WORDS[m.kind] for m in d.marks))
    bar = (f'<path d="M4 95.5H{n(4 + 10 * unit)}" stroke="#474D52" stroke-width=".6"/>'
           f'<text x="{n(5.5 + 10 * unit)}" y="96.6" font-size="3" fill="#474D52">10 yd</text>')
    cap = " ".join(x for x in (E(d.title), chip(d.tag), sources(d.sources)) if x)
    return (f'<figure class="map"><svg viewBox="0 0 100 100" role="img" aria-label="{E((d.title + ": " if d.title else "") + words, quote=True)}">'
            f'<rect width="100" height="100" fill="{PAPER}"/>{grid}{"".join(mark_svg(m, unit, role_icons) for m in order)}{bar}</svg>'
            + (f"<figcaption>{cap}</figcaption>" if cap else "") + "</figure>")


def positions(enc: Encounter, role_icons: dict[str, str]) -> str:
    shown = [d for d in enc.positions if d.marks]
    if not shown:
        return ""
    return '<div class="pos"><h3>Positions</h3><div class="maps">' + "".join(diagram(d, role_icons) for d in shown) + "</div></div>"


RP_COLOURS = {"tank": INK, "healer": "#1F7A4D", "melee": "#B26B00", "ranged": "#2A5DB0"}
RP_SHAPES = {"tank": '<rect x="1" y="1" width="10" height="10"/>', "healer": '<path d="M4 0h4v4h4v4H8v4H4V8H0V4h4z"/>',
             "melee": '<path d="M6 0l6 6-6 6-6-6z"/>', "ranged": '<circle cx="6" cy="6" r="5.5"/>'}


KILL_WORDS = ["Fastest", "2nd fastest", "3rd fastest"]


def kill_url(url: str, i: int) -> str:
    return url if i == 0 else f"{url}{'&' if '?' in url else '?'}kill={i}"


def kv(i: int) -> str:
    """Marks a piece of the page that belongs to the i-th kill: the first shows, the others wait for the pick."""
    return f' data-kv="{i}"' + (" hidden" if i else "")


def replay(enc: Encounter, rp: Replay, url: str, role_icons: dict[str, str]) -> str:
    """Positions as a replay of one kill: a canvas the page's script draws from `url` (the tracks, fetched when the
    sheet opens), the play controls and the role key (shape + role icon + count). Its time line is the Abilities
    section right under it (abilities(rp=…)): the boss's casts and the deaths are rows there, not repeated here.
    With more than one kill logged (the owner's ask, 2026-12-13) the bar picks among the 3 fastest: each pick fetches
    its kill (`url` + ?kill=i) and swaps the key, the caption and the Abilities lanes marked data-kv."""
    kills = rp.kills
    keys, caps, picks = "", "", ""
    for i, k in enumerate(kills):
        count: dict[str, int] = {}
        for a in k.actors:
            count[a.k] = count.get(a.k, 0) + 1
        keys += f'<span class="rpk"{kv(i)}>' + "".join(
            f'<span class="rk" title="{E(MARK_WORDS[r], quote=True)}"><svg viewBox="0 0 12 12" style="fill:var(--c-{r})">{RP_SHAPES[r]}</svg>'
            f'{icon(role_icons.get(r), MARK_WORDS[r])}{count[r]}</span>' for r in ROLES if count.get(r)) + "</span>"
        word = KILL_WORDS[i] if i < len(KILL_WORDS) else f"{i + 1}th fastest"
        cap = " ".join(x for x in (E(f"{word} logged kill, {clock(k.length)}"), chip("live"), sources([Source(name="Warcraft Logs", url=k.source)])) if x)
        caps += f'<p class="rpc"{kv(i)}>{cap}</p>'
        x0, y0, x1, y1 = k.box
        picks += (f'<button type="button" data-kv="{i}" data-src="{E(kill_url(url, i), quote=True)}" data-len="{k.length:g}" '
                  f'data-ar="{x1 - x0:g}/{y1 - y0:g}" aria-pressed="{"true" if i == 0 else "false"}">'
                  f'{E(word.split()[0])} {clock(k.length)}</button>')
    L = rp.length
    x0, y0, x1, y1 = rp.box
    pick = f'<span class="rpv" role="group" aria-label="Kill">{picks}</span>' if len(kills) > 1 else ""
    return (f'<div class="rp" data-src="{E(url, quote=True)}" data-len="{L:g}"><h3>Positions</h3>'
            f'<div class="rpf" style="aspect-ratio:{x1 - x0:g}/{y1 - y0:g}"><canvas role="img" aria-label="Every player through the kill, by role"></canvas></div>'
            f'<div class="rpb"><button type="button" class="rpp" aria-label="Play">▶</button><span class="rpt">0:00 / {clock(L)}</span>'
            '<span class="rps"><button type="button" data-x="1">1×</button><button type="button" data-x="4" aria-pressed="true">4×</button>'
            f'<button type="button" data-x="10">10×</button></span>{pick}{keys}</div>'
            f'{caps}</div>')


TL_ROWS, TL_MARKS = 12, 80  # the most cast rows / cooldown rows per spec, and marks per row, the timeline draws


def clock(sec: float) -> str:
    return f"{int(sec) // 60}:{int(sec) % 60:02d}"


def first_use(firsts: list[float]) -> str:
    """Where a row starts, in words: the middle of its first uses; within 5 s of the pull is 'pull'."""
    if not firsts:
        return ""
    mid = sorted(firsts)[len(firsts) // 2]
    return "pull" if mid <= 5 else clock(mid)


def lane(marks: list[float], cls: str = "", attrs: str = "") -> str:
    """marks = each use as a share (0-100) of the kill."""
    return f'<span class="ln"{attrs}>' + "".join(f'<i{cls} style="left:{max(0.0, min(100.0, m)):.1f}%"></i>' for m in marks[:TL_MARKS]) + "</span>"


def sk_words(sk: str) -> str:
    """'Hunter:BeastMastery' as a tooltip reads it: 'Beast Mastery Hunter'."""
    cls, _, spec = sk.partition(":")
    return f"{PREP_WORDS.get(spec, spec)} {cls}".strip()


def cooldown_row(c: Cooldown, length: float, profile_icons: dict, who: bool = False) -> str:
    marks = [100 * a / p.length for p in c.parses for a in p.at]
    firsts = [min(length, length * min(p.at) / p.length) for p in c.parses if p.at]
    specs = profile_icons.get("specs", {})
    caster = icon(specs.get(f"{c.cls}:{c.spec}"), sk_words(f"{c.cls}:{c.spec}")) if who else ""
    on = "".join(icon(specs.get(sk), sk_words(sk)) for sk in c.on[:3])
    return (f'<div class="tr"><span class="nm">{caster}{E(c.name)}{("<s>›</s>" + on) if on else ""}</span>{lane(marks)}'
            f'<span class="us">{f"{min(c.kills, 100):.0f}%" if c.kills is not None else ""}</span><span class="wh">{first_use(firsts)}</span></div>')


class Row(BaseModel):
    """One line of Abilities: an ability, a logged cast or a damage share, joined by name."""
    id: str
    name: str
    names: list[str]  # every name a plan step may call it by
    text: str = ""
    tag: Tag | None = None
    pct: float | None = None
    at: list[float] = Field(default_factory=list)
    more: list[list[float]] = Field(default_factory=list)  # the casts in each of the replay's other kills

    def kills(self, n: int) -> list[list[float]]:
        """The marks of each of n kills: the fastest first."""
        return [self.at, *(self.more + [[]] * n)[: n - 1]]


def ability_rows(enc: Encounter, rp: Replay | None = None) -> list[Row]:
    """The boss's abilities, its casts (the replay's kill when the boss has one, so the marks are the moments the map
    plays; else the timeline's) and the damage-taken shares as ONE list, joined by name: an ability
    named 'A / B' takes the casts of A and of B, 'A (on players)' those of A; a cast or a share with no ability of
    that name (Melee) gets its own row. Biggest share first, then by first cast, then the file's order."""
    rows: list[Row] = []

    def add(name: str, **kw) -> Row:
        base = re.sub(r"\s*\([^)]*\)\s*$", "", name)
        names = list(dict.fromkeys(n for n in [name, base, *(x.strip() for x in base.split(" / "))] if n))
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "x"
        rows.append(Row(id=f"{enc.id}--{slug}-{len(rows)}", name=name, names=names, **kw))
        return rows[-1]

    for a in enc.abilities:
        add(a.name, text=a.text, tag=a.tag)
    for sh in enc.damage_taken:
        row = next((r for r in rows if r.name == sh.name and r.pct is None), None) or add(sh.name)
        row.pct = sh.pct
    known = len(rows)
    kills: list[tuple[float, dict[str, list[float]]]] = []
    for k in (rp.kills if rp else []):
        casts: dict[str, list[float]] = {}
        for c in k.casts:
            casts.setdefault(c.n, []).append(c.t)
        kills.append((k.length, casts))
    if not rp:
        kills = [(min(enc.timeline.length, 7200) if enc.timeline else 0, {c.name: c.at for c in (enc.timeline.casts if enc.timeline else [])})]
    marks: dict[str, list[list[float]]] = {}
    for ki, (length, casts) in enumerate(kills):
        for name, at in casts.items():
            if not at:
                continue
            row = next((r for r in rows if r.name == name), None) or next((r for r in rows[:known] if name in r.names), None)
            if row is None:
                if len(rows) - known >= TL_ROWS:
                    continue
                row = add(name)
            got = marks.setdefault(row.id, [[] for _ in kills])
            got[ki] = sorted(got[ki] + [min(length, a) for a in at])
    for r in rows:
        if r.id in marks:
            r.at, r.more = marks[r.id][0], marks[r.id][1:]
    order = {r.id: i for i, r in enumerate(rows)}
    return sorted(rows, key=lambda r: (-(r.pct or 0), min(m[0] for m in [r.at, *r.more] if m) if (r.at or any(r.more)) else math.inf, order[r.id]))


def named(html_text: str, rows: list[Row], view: str) -> str:
    """A plan step with each ability it names made a jump to that ability's row (the first mention of each). Only the
    text between tags is read, so a link's address is never touched; a bare damage share (Melee) is an ordinary word."""
    by = {html.escape(n, quote=True): r.id for r in rows if r.text or r.at or any(r.more) for n in r.names if len(n) >= 4}
    if not by:
        return html_text
    pat = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in sorted(by, key=len, reverse=True)) + r")(?![\w-])")
    seen: set[str] = set()

    def jump(m: re.Match) -> str:
        rid = by[m.group(1)]
        if rid in seen:
            return m.group(1)
        seen.add(rid)
        return f'<a class="ab" href="#{E(view, quote=True)}" data-ab="{E(rid, quote=True)}">{m.group(1)}</a>'

    out, inside = [], 0
    for part in re.split(r"(<[^>]+>)", html_text):
        if part.startswith("<"):
            inside += 1 if part.startswith("<a") else -1 if part.startswith("</a") else 0
            out.append(part)
        else:
            out.append(part if inside else pat.sub(jump, part))
    return "".join(out)


def abilities(enc: Encounter, rows: list[Row], profile_icons: dict, rp: Replay | None = None) -> str:
    """Abilities, right under the Plan (the owner's pick of two, 2026-12-11): each ability with what it does, its share
    of the damage taken and — where the logs have a timeline — a mark per cast on one time axis from the pull to the
    kill; under them, on the same axis, the picked spec's cooldowns (a mark per use by the sampled players, the share
    who used it, where the first use falls), then the cooldowns cast on somebody else, which show for every reader.
    With a replay (the owner's pick of two, 2026-12-11) this IS the replay's time line: the axis is that kill's length,
    a Deaths row closes the boss's rows, and the script runs a playhead through every lane (--ph) and seeks from them."""
    tl = enc.timeline
    by: dict[str, list[Cooldown]] = {}
    for c in (tl.cooldowns if tl else []):
        if any(p.at for p in c.parses):
            by.setdefault(f"{c.cls}:{c.spec}", []).append(c)
    timed = bool(rp or (tl and (by or any(r.at for r in rows))))
    if not rows and not timed:
        return ""
    kills = rp.kills if rp else []
    lens = [k.length for k in kills] or [min(tl.length, 7200) if timed else 0]
    length = lens[0]
    steps = [30 if n <= 480 else 60 for n in lens]
    step = steps[0]
    many = len(lens) > 1
    at = (lambda i: kv(i)) if many else (lambda i: "")

    def lanes(per: list[list[float]], mk=lambda d, n: lane([100 * a / n for a in d], " class=b")) -> str:
        return "".join(mk(d, n).replace('<span class="ln">', f'<span class="ln"{at(i)}>', 1) if d else f'<span class="ln off"{at(i)}></span>'
                       for i, (d, n) in enumerate(zip(per, lens)))

    def firsts(per: list[list[float]]) -> str:
        return "".join(f'<span class="wh"{at(i)}>{clock(d[0]) if d else ""}</span>' for i, d in enumerate(per))

    top = max((r.pct or 0) for r in rows) if rows else 0
    body = ""
    for r in rows:
        share = f'<u style="width:{36 * r.pct / top:.0f}px"></u>{r.pct:g}%' if r.pct and top else ""
        what = f"<em>{inline(r.text)} {chip(r.tag)}</em>" if r.text else ""
        per = r.kills(len(lens))
        body += (f'<div class="tr ab" id="{E(r.id, quote=True)}"><span class="nm"><b>{E(r.name)}</b>{what}</span>'
                 + (lanes(per) if timed else "")
                 + f'<span class="us">{share}</span>' + (firsts(per) if timed else "") + "</div>")
    dead = [sorted(min(a.d, k.length) for a in k.actors if a.d is not None and a.k in ROLES) for k in kills]
    if any(dead):
        body += ('<div class="tr ab"><span class="nm"><b>Deaths</b></span>'
                 + lanes(dead, lambda d, n: '<span class="ln">' + "".join(f'<i class="dd" style="left:{100 * x / n:.1f}%">×</i>' for x in d[:TL_MARKS]) + "</span>")
                 + '<span class="us"></span>' + firsts(dead) + "</div>")
    head = ""
    if timed:
        head = ('<div class="tr ax"><span></span>'
                + "".join(f'<span class="ln"{at(i)}>' + "".join(f'<span style="left:{100 * t / n:.1f}%">{clock(t)}</span>' for t in range(0, int(n) - st // 3, st)) + "</span>"
                          for i, (n, st) in enumerate(zip(lens, steps)))
                + f'<span class="us">{"damage" if top else ""}</span><span class="wh">first</span></div>')
    elif top:
        head = '<div class="tr ax"><span></span><span class="us">damage</span></div>'
    specs = profile_icons.get("specs", {})
    mine = slot(f"{enc.id}:cooldowns", "".join(spec_block(
        key, f'<div class="tl-s" data-k="{E(key, quote=True)}"><div class="tr gp"><b>{icon(specs.get(key), sk_words(key)) or E(sk_words(key))}</b></div>'
        + "".join(cooldown_row(c, length, profile_icons) for c in cds[:TL_ROWS]) + "</div>") for key, cds in by.items()))
    given = [c for cds in by.values() for c in cds if c.on][:TL_ROWS]
    raid = ('<div class="tr gp"><b>Raid</b></div>' + "".join(cooldown_row(c, length, profile_icons, who=True) for c in given)) if given else ""
    cap = " ".join(x for x in (chip(tl.tag), sources(tl.sources)) if x) if tl and timed else ""
    cds_ = ""
    if mine:
        cds_ = ('<div class="tr gp cd"><b>Cooldowns</b><span></span><span class="us">used</span><span class="wh">first</span></div>'
                '<div class="mine">' + PICKME.format("Pick your class and spec to see your cooldowns.")
                + '<p class="nomatch nokit" hidden>The logs have no cooldowns for this spec on this boss yet.</p>' + mine + "</div>" + raid)
    return (f'<div class="tl{"" if timed else " nt"}"' + (" data-rp" if rp else "") + (f' style="--step:{100 * step / length:.2f}%"' if timed else "")
            + (f' data-steps="{",".join(f"{100 * st / n:.2f}%" for st, n in zip(steps, lens))}"' if many else "") + f"><h3>Abilities</h3>{head}{body}"
            + cds_ + (f'<p class="cap">{cap}</p>' if cap else "") + "</div>")


ITEM = re.compile(r"\*\*(.+?)\*\* \(([^)]*)\)")


def tip_items(t: Tip) -> list[TipItem]:
    """A spec's logged items on this boss: the tip's own `items`, else read from the sweep's sentence ('**Name** (62%
    in the fastest kills, 2 of the top 3 parses, more than on other bosses); …', any number of top parses). [] = not that shape: the tip then
    prints as its sentence."""
    if t.items:
        return t.items
    out = []
    for name, det in ITEM.findall(t.text):
        k = re.search(r"(\d{1,3})% in the fastest kills", det)
        p = re.search(r"(\b\d{1,2}|none) of the top (\d{1,2}) parses", det)
        if not k and not p:
            return []
        out.append(TipItem(name=name, kills=min(100, int(k.group(1))) if k else None,
                           top=(0 if p.group(1) == "none" else min(50, int(p.group(1)))) if p else None,
                           of=max(1, min(50, int(p.group(2)))) if p else 3, more="more than on other" in det))
    return out


SWAP = '<span class="swap" title="worn or used on these bosses more than on the others">swap</span>'


def kit_rows(items: list[TipItem]) -> str:
    return "".join(
        f'<li><span class="nm">{E(i.name)}{SWAP if i.more else ""}</span>'
        + (f'<span class="k"><i><u style="width:{i.kills:g}%"></u></i>{i.kills:g}%</span>' if i.kills is not None else "<span></span>")
        + f'<span class="p">{f"{min(i.top, i.of)}/{i.of}" if i.top is not None else ""}</span></li>'
        for i in sorted(items, key=lambda i: -(i.kills or 0)))


def tip_row(t: Tip, profile_icons: dict) -> str:
    who = []
    for c in t.classes:
        specs = [s for s in t.specs if f"{c}:{s}" in profile_icons.get("specs", {})]
        if specs:
            who += [icon(profile_icons["specs"][f"{c}:{s}"], f"{s} {c}") for s in specs]
        else:
            who.append(icon(profile_icons.get("classes", {}).get(c), c))
    if not t.classes:
        who += [icon(profile_icons.get("roles", {}).get(r), r.capitalize()) for r in t.roles]
    if not who:
        who.append('<span class="every">All</span>')
    keys = " ".join(f"{c}:{s}" for c in t.classes for s in t.specs)
    data = (f'data-c="{E(" ".join(t.classes), quote=True)}" data-s="{E(keys, quote=True)}" data-r="{E(" ".join(t.roles), quote=True)}" '
            f'data-k="{E(t.kind, quote=True)}"')
    return (f'<li class="tip" {data}><span class="who">{"".join(who)}</span><span class="what">'
            f"{inline(t.text)} {chip(t.tag)} {sources(t.sources)}</span></li>")


WOWHEAD = "https://www.wowhead.com/forever/{}={}"


def who_icons(keys: list[str], profile_icons: dict) -> str:
    """A class's icon where every spec of it is named, else each named spec's icon; 'All' for no keys."""
    if not keys:
        return '<span class="every">All</span>'
    every = profile_icons.get("specs", {})
    out, done = [], set()
    for k in keys:
        c = k.partition(":")[0]
        if c in done:
            continue
        mine = [x for x in every if x.partition(":")[0] == c]
        if mine and set(mine) <= set(keys):
            done.add(c)
            out.append(icon(profile_icons.get("classes", {}).get(c), c))
        else:
            sp = k.partition(":")[2]
            out.append(icon(every.get(k), f"{sp} {c}"))
    return "".join(out)


def vs_row(a: Against, profile_icons: dict) -> str:
    classes = list(dict.fromkeys(k.partition(":")[0] for k in a.specs))
    data = f'data-c="{E(" ".join(classes), quote=True)}" data-s="{E(" ".join(a.specs), quote=True)}" data-r="" data-k="gear"'
    src = sources([Source(name="Wowhead", url=WOWHEAD.format("item", a.item))] if a.item else [])
    return (f'<li class="tip" {data}><span class="who">{who_icons(a.specs, profile_icons)}</span><span class="what">'
            f"<b>{E(a.name)}</b> {E(a.effect)} {src}</span></li>")


def vs_blocks(enc: Encounter, profile_icons: dict) -> str:
    """'Against <type>': the items for each creature type in the fight, filtered by the pick like the tips; a block
    whose rows the pick hides goes with them (the page script)."""
    types = list(dict.fromkeys(a.type for a in enc.against))
    return "".join(f'<div class="vs"><h4>Against {E(t)}</h4><ul class="tipl">'
                   + "".join(vs_row(a, profile_icons) for a in enc.against if a.type == t) + "</ul></div>" for t in types)


def kit(enc: Encounter, profile_icons: dict) -> str:
    """Kit: the picked spec's trinkets and consumables from the logs as rows (share of the fastest kills, how many of
    the top parses), and every other tip as a line the pick filters by class and role. A tip for everyone always shows."""
    if not enc.tips and not enc.against:
        return ""
    by: dict[str, dict[str, list]] = {}
    rest: list[Tip] = []
    for t in enc.tips:
        rows = tip_items(t) if len(t.classes) == 1 and len(t.specs) == 1 and t.kind in ("gear", "consumable") else []
        if rows:
            got = by.setdefault(f"{t.classes[0]}:{t.specs[0]}", {"gear": [], "consumable": [], "src": []})
            got[t.kind] += rows
            got["src"] += [s for s in t.sources if s not in got["src"]]
        else:
            rest.append(t)
    head = lambda w: f'<h4>{w}<span>fastest kills</span><span>top</span></h4>'
    blocks = slot(f"{enc.id}:kit", "".join(spec_block(
        key, f'<div class="kit-s" data-k="{E(key, quote=True)}"><div class="kcols">'
        + "".join(f'<div>{head(w)}<ul class="its">{kit_rows(got[k])}</ul></div>' for k, w in (("gear", "Trinkets"), ("consumable", "Consumables")) if got[k])
        + f"</div>{sources(got['src'])}</div>") for key, got in by.items()))
    order = {k: i for i, k in enumerate(KINDS)}
    tips_ = "".join(tip_row(t, profile_icons) for t in sorted(rest, key=lambda t: order.get(t.kind, 99)))
    return ('<div class="kit"><h3>Kit</h3><div class="kgrid"><div class="mine">'
            + PICKME.format("Pick your class and spec to see your kit.")
            + '<p class="nomatch nokit" hidden>The logs have no kit for this spec on this boss yet.</p>' + blocks + "</div>"
            + (f'<div>{tips_ and f'<h4>Tips</h4><ul class="tipl">{tips_}</ul>'}{vs_blocks(enc, profile_icons)}</div>'
               if tips_ or enc.against else "") + "</div></div>")


# One spec's copy of a block (its kit, its cooldowns, its prep list) and the place those copies sit. The page has 28 copies
# of each, one per spec, and a reader sees one: page_parts() cuts them out into one fragment per spec, which the page
# fetches when a spec is picked (production-readiness audit, 2026-12-14: 80% of a 3.2 MB page). page() strips the marks
# and keeps every copy, as it always did. Marks are HTML comments: text from the guide is escaped, so none can forge one.
def spec_block(key: str, html_: str) -> str:
    return f"<!--sk:{E(key)}-->{html_}<!--/sk-->"


def slot(name: str, html_: str) -> str:
    return f"<!--slot:{E(name)}-->{html_}<!--/slot-->" if html_ else ""


SLOT_RE = re.compile(r"<!--slot:([^>]*?)-->(.*?)<!--/slot-->", re.S)
SPEC_RE = re.compile(r"<!--sk:([^>]*?)-->(.*?)<!--/sk-->", re.S)
MARK_RE = re.compile(r"<!--/?(?:sk|slot)(?::[^>]*?)?-->")


def split_specs(html_: str) -> tuple[str, dict[str, str]]:
    """(the page with each slot an empty <div data-slot>, {'Class:Spec': its fragment}). A fragment is that spec's blocks,
    each in a <div data-slot> naming the slot it fills; a spec with nothing in the guide has no entry."""
    frags: dict[str, list[str]] = {}

    def cut(m: re.Match) -> str:
        for b in SPEC_RE.finditer(m.group(2)):
            frags.setdefault(html.unescape(b.group(1)), []).append(f'<div data-slot="{m.group(1)}">{b.group(2)}</div>')
        return f'<div data-slot="{m.group(1)}"></div>'

    return SLOT_RE.sub(cut, html_), {k: "".join(v) for k, v in frags.items()}


PICKME = '<button type="button" class="pickme" data-open>{}</button>'
PREP_KINDS = (("trinket", "Trinkets"), ("potion", "Potions"), ("elixir", "Elixirs and flasks"), ("food", "Food"),
              ("weapon", "Weapon stones and oils"),
              ("rune", "Runes and gems"), ("engineering", "Engineering"),
              ("protection", "Protection and escape"), ("healing", "Healing"))
PREP_WORDS = {"BeastMastery": "Beast Mastery"}


def prep_id(raid: Raid) -> str:
    """The prep view's anchor: the sweep's old checklist encounter had this id, so shared links keep working."""
    return f"{raid.id}-prep-checklist"


def spec_words(sp: SpecPrep) -> str:
    return f"{PREP_WORDS.get(sp.spec, sp.spec)} {sp.cls}"


def spec_key(sp: SpecPrep) -> str:
    return f"{sp.cls}:{sp.spec}"


def prep_pack(raid: Raid, sp: SpecPrep, bosses: list[str]) -> str:
    """Packing list: one block per kind of item, each a tick box with how many bosses it was used on and which."""
    n, cards = len(bosses), []
    for kind, word in PREP_KINDS:
        rows = []
        for it in (i for i in sp.items if i.kind == kind):
            every = not it.bosses
            names = [b for b in bosses if b in it.bosses] + [b for b in it.bosses if b not in bosses]
            tick = E(f"{raid.id}|{spec_key(sp)}|{it.name}", quote=True)
            rows.append(f'<li><input type="checkbox" data-t="{tick}" aria-label="{E(it.words, quote=True)}"><span>'
                        f'<span class="nm">{E(it.words)}</span>' + (SWAP if it.swap else "")
                        + ("" if every else f'<span class="bs">{E(", ".join(names))}</span>')
                        + f'</span><span class="cnt{" all" if every else ""}">'
                        + ("Every boss" if every else f"{len(it.bosses)} of {n}" if n else "") + "</span></li>")
        if rows:
            cards.append(f'<section class="pcard"><h4>{word}</h4><ul class="chk">{"".join(rows)}</ul></section>')
    return f'<div class="pcards">{"".join(cards)}</div>'


def prep_grid(raid: Raid, sp: SpecPrep, bosses: list[str]) -> str:
    """Boss grid: items down the side grouped by kind, bosses across in kill order, a mark where it was used (a swap's
    in the highlighter). Above the packing list; hidden on phones, where the list stands alone."""
    head = "<tr><th></th>" + "".join(f'<th scope="col" title="{E(b, quote=True)}"><span>{E(b)}</span></th>' for b in bosses) + "</tr>"
    body = []
    for kind, word in PREP_KINDS:
        its = [i for i in sp.items if i.kind == kind]
        if not its:
            continue
        body.append(f'<tr class="grp"><th colspan="{len(bosses) + 1}" scope="rowgroup">{word}</th></tr>')
        for it in its:
            tick = E(f"{raid.id}|{spec_key(sp)}|{it.name}", quote=True)
            dot = f'<i class="dot{" sw" if it.swap else ""}" title="{E(it.words + (", a swap for this boss" if it.swap else ""), quote=True)}"></i>'
            body.append(f'<tr><th scope="row"><label><input type="checkbox" data-t="{tick}"><span class="nm">{E(it.words)}</span></label></th>'
                        + "".join(f"<td>{dot if not it.bosses or b in it.bosses else ''}</td>" for b in bosses) + "</tr>")
    return f'<div class="gridwrap"><table class="pgrid"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>'


def evidence(notes: list[Line], word: str = "Evidence and sources") -> str:
    if not notes:
        return ""
    return f'<details class="evidence"><summary>{word} ({len(notes)})</summary><ul>' + "".join(line(x) for x in notes) + "</ul></details>"


def foot(prev: tuple[str, str] | None, nxt: tuple[str, str] | None) -> str:
    return ('<nav class="pn">' + (f'<a href="#{E(prev[0], quote=True)}">‹ {E(prev[1])}</a>' if prev else "<span></span>")
            + (f'<a href="#{E(nxt[0], quote=True)}">{E(nxt[1])} ›</a>' if nxt else "") + "</nav>")


def prep_view(raid: Raid, nxt: tuple[str, str] | None, profile_icons: dict) -> str:
    prep = raid.prep or Prep()
    bosses = [e.name for e in raid.encounters if e.kind == "boss"]
    specs = slot(f"{prep_id(raid)}:prep", "".join(spec_block(
        spec_key(sp), f'<section class="spec" data-k="{E(spec_key(sp), quote=True)}"><div class="spech">'
        f'{icon(profile_icons.get("specs", {}).get(spec_key(sp)), spec_words(sp))}<b>{E(spec_words(sp))}</b></div>'
        f'<h3 class="bygrid">Boss by boss</h3>{prep_grid(raid, sp, bosses)}<h3>Pack</h3>{prep_pack(raid, sp, bosses)}</section>')
        for sp in prep.specs if sp.items))
    return (f'<article class="view enc prep" id="{E(prep_id(raid), quote=True)}" data-raid="{E(raid.id, quote=True)}">'
            f'<div class="head"><div><span class="no">00 / {len(bosses):02d}</span><h2>Raid prep</h2></div></div>'
            + (PICKME.format("Pick your class and spec to see your list.")
               + '<p class="nomatch nokit" hidden>The logs have no prep list for this spec in this raid yet.</p>' + specs
               if specs else '<p class="nomatch">The logs have no prep list for this raid yet. It fills in as kills are logged.</p>')
            + evidence(prep.notes) + foot((raid.id, raid.name), nxt) + "</article>")


def encounters_of(raid: Raid) -> list[Encounter]:
    """The raid's encounters, less the sweep's old checklist encounter once the raid has its prep view."""
    return [e for e in raid.encounters if not (raid.prep and e.id == prep_id(raid))]


def numbers(raid: Raid) -> dict[str, str]:
    """Each boss's place in the raid's list ('01', '02', …); an encounter that is not a boss has none."""
    return {e.id: f"{i:02d}" for i, e in enumerate((e for e in raid.encounters if e.kind == "boss"), 1)}


def encounter_view(raid: Raid, enc: Encounter, prev: tuple[str, str] | None, nxt: tuple[str, str] | None, profile_icons: dict,
                   rp: Replay | None = None, rp_url: str = "") -> str:
    """Plan, then Abilities (the plan's steps jump to the abilities they name), then Positions. With a replay, it is
    the Positions section and sits ABOVE Abilities, which is its time line; it takes the place of the still diagrams
    drawn from the logs, and a hand-drawn diagram (not tagged live) stays under Abilities."""
    roles = profile_icons.get("roles", {})
    num = numbers(raid)
    no = f'<span class="no">{num[enc.id]} / {len(num):02d}</span>' if enc.id in num else ""
    still = enc.model_copy(update={"positions": [d for d in enc.positions if d.tag != "live"]}) if rp else enc
    rows = ability_rows(enc, rp)
    two = positions(still, roles)
    return (f'<article class="view enc" id="{E(enc.id, quote=True)}" data-raid="{E(raid.id, quote=True)}">'
            f'<div class="head"><div>{no}<h2>{E(enc.name)}</h2>'
            + (f'<p class="lede">{inline(enc.summary)}</p>' if enc.summary else "") + "</div>"
            + facts_strip(enc.facts, FACT_WORDS, roles) + "</div>"
            + (f"<h3>Plan</h3>{plan(enc, roles, rows)}" if enc.strategy else "")
            + (replay(enc, rp, rp_url, roles) if rp else "")
            + abilities(enc, rows, profile_icons, rp)
            + (f'<div class="two">{two}</div>' if two else "")
            + kit(enc, profile_icons) + evidence(enc.notes) + foot(prev, nxt) + "</article>")


def raid_view(raid: Raid) -> str:
    size = " · ".join(x for x in (f"{raid.size}-player" if raid.size else "", f"{raid.bosses} bosses" if raid.bosses else "") if x)
    num = numbers(raid)
    rows = "".join(f'<li><a href="#{E(e.id, quote=True)}"><b>{num.get(e.id, "")}</b><span class="nm">{E(e.name)}</span>'
                   + (f'<span class="sm">{inline(e.summary)}</span>' if e.summary else "<span></span>") + "</a></li>" for e in encounters_of(raid))
    order = ""
    if raid.order:
        order = ("<h3>Order</h3><ol class=\"order\">" + "".join(f"<li>{E(o)}</li>" for o in raid.order) + "</ol>"
                 + (f'<p class="note">{inline(raid.order_note)}</p>' if raid.order_note else ""))
    progress = ('<h3>Progress</h3><ul class="lines">' + "".join(line(p) for p in raid.progress) + "</ul>") if raid.progress else ""
    return (f'<article class="view raid" id="{E(raid.id, quote=True)}" data-raid="{E(raid.id, quote=True)}">'
            f'<div class="head"><div>' + (f'<span class="no">{E(size)}</span>' if size else "") + f"<h2>{E(raid.name)}</h2>"
            + (f'<p class="lede">{inline(raid.summary)}</p>' if raid.summary else "") + "</div>"
            + facts_strip(raid.facts, RAID_FACT_WORDS) + "</div>"
            + f'<h3>Encounters</h3><ol class="encs">{rows}</ol>'
            + order + progress + evidence(raid.notes, "Raid notes") + "</article>")


# The Dark switch (the owner's pick, 2026-12-11: light stays what everyone sees until they switch; held per device in
# guide.theme). Two on the page — in the top bar, and in the pick panel where a phone shows it — one state.
THEME_BUTTON = '<button type="button" class="thm" aria-pressed="false"><i></i>Dark</button>'


def picker(profile_icons: dict, classes: dict[str, list[str]], specs: dict[str, str]) -> str:
    """THE class and spec pick (one on the page, in the top bar): it sets whose kit, tips, plan column and prep list show.
    classes = {class: [its roles]} in profile order; specs = {'Class:Spec': role}."""
    cb = "".join(f'<button type="button" data-pc="{E(c, quote=True)}" aria-pressed="false">'
                 f'{icon(profile_icons.get("classes", {}).get(c), c) or E(c)}</button>' for c in classes)
    named = [(sk, role, *sk.partition(":")[::2]) for sk, role in specs.items()]  # (key, role, class, spec)
    sb = "".join(f'<button type="button" data-ps="{E(sk, quote=True)}" data-pc="{E(c, quote=True)}" data-role="{E(role, quote=True)}" aria-pressed="false">'
                 f'{icon(profile_icons.get("specs", {}).get(sk), words) or E(words)}</button>'
                 for sk, role, c, sp in named for words in [f"{PREP_WORDS.get(sp, sp)} {c}"])
    mine = "".join(f'<span data-mk="{E(k, quote=True)}" hidden>{icon(profile_icons.get("specs", {}).get(k), k.replace(":", " "))}</span>' for k in specs)
    return (f'{THEME_BUTTON}<details class="me"><summary aria-label="Your class and spec"><span class="none">Pick your spec</span>{mine}</summary>'
            f'<div class="pick" role="group" aria-label="Your class and spec"><div class="row">{cb}</div><div class="row specs">{sb}</div>{THEME_BUTTON}</div></details>')


# ---------------------------------------------------------------- the page

CSS = """
:root{color-scheme:light;--paper:#E9EBE7;--sheet:#FBFBF9;--ink:#14171A;--ink2:#474D52;--mute:#7A8187;--hair:#CDD1CC;--mark:#FFE23D;--hot:#C4301C;
--bar:#14171A;--onmark:#14171A;--seg3:#A9AFB3;--grid:#DADDD8;--c-tank:#14171A;--c-healer:#1F7A4D;--c-melee:#B26B00;--c-ranged:#2A5DB0;
--disp:"Barlow Condensed","Arial Narrow",sans-serif;--body:Barlow,"Helvetica Neue",Arial,sans-serif;--mono:"IBM Plex Mono",ui-monospace,Menlo,monospace}
:root[data-theme=dark]{color-scheme:dark;--paper:#0B0C0B;--sheet:#141513;--ink:#ECEDE6;--ink2:#B4B8AF;--mute:#7E847C;--hair:#2D302B;--hot:#FF5B42;
--bar:#000;--seg3:#4A4F49;--grid:#262925;--c-tank:#ECEDE6;--c-healer:#43C285;--c-melee:#EFA63A;--c-ranged:#78A6F5}
[data-theme=dark] .top{border-bottom:1px solid var(--hair)}
[data-theme=dark] svg [fill="#14171A"]{fill:var(--ink)}[data-theme=dark] svg [stroke="#14171A"]{stroke:var(--ink)}[data-theme=dark] svg [fill="#FBFBF9"]{fill:var(--sheet)}[data-theme=dark] svg [stroke="#FBFBF9"]{stroke:var(--sheet)}[data-theme=dark] svg [fill="#C4301C"]{fill:var(--hot)}[data-theme=dark] svg [stroke="#C4301C"]{stroke:var(--hot)}[data-theme=dark] svg [fill="#474D52"]{fill:var(--ink2)}[data-theme=dark] svg [stroke="#474D52"]{stroke:var(--ink2)}[data-theme=dark] svg [stroke="#DADDD8"]{stroke:var(--grid)}
*{box-sizing:border-box;min-width:0}html{scroll-padding-top:16px}
body{margin:0;background:var(--paper);color:var(--ink);font:400 16px/1.45 var(--body)}
a{color:var(--ink)}
.ic{width:22px;height:22px;vertical-align:middle}
.top{background:var(--bar);color:#fff;position:relative}
.top .in{max-width:1320px;margin:0 auto;padding:0 28px;display:flex;align-items:stretch;gap:22px;height:52px}
.top .home{font:600 15px/52px var(--disp);letter-spacing:.14em;text-transform:uppercase;color:#fff;opacity:.6;text-decoration:none}.top .home:hover{opacity:1}
.raids{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;flex:1 1 auto}
.raids a{font:600 19px/52px var(--disp);letter-spacing:.04em;text-transform:uppercase;color:#fff;opacity:.6;padding:0 14px;text-decoration:none;white-space:nowrap}
.raids a:hover{opacity:1}.raids a sup{font:500 11px var(--mono);margin-left:5px;vertical-align:8px;letter-spacing:0}
.raids a.on{opacity:1;background:var(--sheet);color:var(--ink)}
/* the site bar is ONE bar on every page of the site (frontend skin.css .sitebar, web/app.py SITE_DRESS_CSS .sb): edge to edge, 24px in, Strats · Guild first, the Dark switch then the name last */
.top.site .in{max-width:none;padding:0 24px}[data-theme=dark] .top.site{border-bottom:0;box-shadow:0 1px 0 var(--hair)}@media(prefers-reduced-motion:no-preference){@view-transition{navigation:auto}}.top.site{view-transition-name:sitebar}.top.site .me{order:1}.top.site .in>.thm{order:2}.top.site .who{order:3}
.top .home.on,.top .home.who{opacity:1}.top .sep{width:1px;background:rgba(255,255,255,.22);margin:14px -6px}
.top .home.who{max-width:16ch;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.upd{display:flex;align-items:center;font:400 12px var(--mono);opacity:.6;white-space:nowrap}
.me{display:flex;align-items:center}
.me summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:8px;height:52px;font:600 16px var(--disp);letter-spacing:.06em;text-transform:uppercase;white-space:nowrap}
.me summary::-webkit-details-marker{display:none}.me summary::after{content:"▾";font:400 12px var(--mono);opacity:.6}
.me summary .ic{width:30px;height:30px}.me summary:focus-visible{outline:2px solid var(--mark)}
.me .none{border-bottom:2px solid var(--mark);line-height:1.3}
.pick{position:absolute;right:0;left:0;top:52px;z-index:5;background:var(--sheet);color:var(--ink);border-bottom:3px solid var(--ink);padding:14px 28px;display:flex;flex-wrap:wrap;gap:10px 22px;justify-content:flex-end;align-items:center}
.pick .row{display:flex;gap:5px;flex-wrap:wrap}.pick .specs{padding-left:22px;border-left:1px solid var(--hair)}
.js .pick .specs:not(:has(button:not([hidden]))){display:none}
.pick .row button{all:unset;cursor:pointer;line-height:0;opacity:.8;filter:grayscale(1)}
.pick .row button:hover{opacity:1;filter:none}.pick .row button[aria-pressed=true]{opacity:1;filter:none;outline:3px solid var(--mark)}
.pick .row button:focus-visible{outline:2px solid var(--ink)}.pick .row button[hidden]{display:none}
.pick .ic{width:34px;height:34px}.pick .specs .ic{width:40px;height:40px}
.wrap{max-width:1320px;margin:0 auto;padding:0 28px 80px}
.rail{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);background:var(--sheet);border-bottom:3px solid var(--ink)}
.js .rail:not(.on){display:none}
.rail a{padding:9px 8px 10px;border-left:1px solid var(--hair);text-decoration:none;color:var(--ink2);display:block}
.rail a:first-child{border-left:0}.rail a:hover{color:var(--ink);background:var(--paper)}
.rail a b{display:block;font:500 11px var(--mono);color:var(--mute);margin-bottom:2px;min-height:14px}
.rail a span{font:600 15px/1.1 var(--disp);letter-spacing:.01em;display:block}
.rail a.on{background:var(--mark);color:var(--onmark)}.rail a.on b{color:var(--onmark)}
main{background:var(--sheet);padding:0 32px 40px}
.js .view{display:none}.js .view.on{display:block}
.view{padding:0 0 24px}
.head{display:grid;grid-template-columns:minmax(0,1fr) 430px;gap:48px;padding:34px 0;align-items:start}
.no{font:500 13px var(--mono);color:var(--mute)}
h2{font:700 clamp(64px,8.2vw,118px)/.86 var(--disp);letter-spacing:-.01em;text-transform:uppercase;margin:6px 0 16px -4px;text-wrap:balance;overflow-wrap:break-word}
.raid h2,.prep h2{font-size:clamp(56px,6vw,88px)}
.lede{font-size:19px;line-height:1.4;max-width:34em;margin:0;color:var(--ink2)}
.facts{margin:0;border-top:1px solid var(--ink)}
.facts>div{display:grid;grid-template-columns:86px minmax(0,1fr);gap:14px;padding:7px 0;border-bottom:1px solid var(--hair);align-items:baseline}
.facts dt{font:600 13px var(--disp);letter-spacing:.1em;text-transform:uppercase;color:var(--mute)}.facts dt .ic{width:20px;height:20px}
.facts dd{margin:0;font:400 14px/1.45 var(--mono)}
.seg{display:flex;height:8px;margin:5px 0 4px;background:var(--hair)}.seg i{display:block;background:var(--ink)}
.seg i+i{background:var(--mute);border-left:2px solid var(--sheet)}.seg i+i+i{background:var(--seg3)}
.part{margin-right:12px;font-size:12px;color:var(--mute);white-space:nowrap}.part b{font:500 14px var(--mono);color:var(--ink)}.of{font-size:12px;color:var(--mute);white-space:nowrap}
h3{font:600 14px var(--disp);letter-spacing:.14em;text-transform:uppercase;border-top:3px solid var(--ink);padding:8px 0 0;margin:0 0 14px}
.plan{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:0 28px;margin:0 0 38px}
.role h4{margin:0 0 10px;font:700 24px/28px var(--disp);text-transform:uppercase;letter-spacing:.02em;display:flex;gap:6px;align-items:center;height:28px}
.role h4 .ic{width:28px;height:28px}
.role ol{list-style:none;margin:0;padding:0;counter-reset:s}
.role li{counter-increment:s;display:grid;grid-template-columns:22px minmax(0,1fr);padding:8px 0;border-top:1px solid var(--hair);font-size:16.5px;line-height:1.35}
.role li::before{content:counter(s);font:500 13px/22px var(--mono);color:var(--mute)}
.role.you{background:linear-gradient(var(--mark),var(--mark)) 0 0/100% 28px no-repeat}.role.you h4{padding-left:6px}.role.you li{font-weight:500}
.two{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:48px;margin:0 0 38px}.two>:only-child{grid-column:1/-1}.two>.pos:only-child{max-width:420px}
table{border-collapse:collapse;width:100%}
.tag{font:400 11.5px var(--mono);color:var(--mute);white-space:nowrap}
.tag::before{content:"";display:inline-block;width:7px;height:7px;border:1px solid var(--ink2);margin-right:5px}
.tag.live::before,.tag.confirmed::before{background:var(--ink2)}.tag.reported::before{background:linear-gradient(90deg,var(--ink2) 50%,transparent 50%)}
.maps{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:16px}
.rp{margin:0 0 26px}.rpf{width:100%;border:1px solid var(--ink);max-height:440px;background:var(--sheet)}.rpf canvas{display:block;width:100%;height:100%}
.rpb{display:flex;flex-wrap:wrap;align-items:center;gap:10px 14px;border:1px solid var(--ink);border-top:0;padding:8px 10px;font:500 13px var(--mono)}
.rpb button{font:500 13px var(--mono);background:none;border:1px solid var(--ink);color:var(--ink);height:30px;min-width:38px;padding:0 8px;cursor:pointer}
.rpb button[aria-pressed=true]{background:var(--ink);color:var(--sheet)}.rpb button:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.rps,.rpv{display:flex}.rps button+button,.rpv button+button{border-left:0}.rpt{min-width:96px}[data-kv][hidden]{display:none!important}
.rpk{margin-left:auto;display:flex;flex-wrap:wrap;gap:14px;align-items:center;color:var(--ink2)}.rk{display:inline-flex;align-items:center;gap:4px}.rk svg{width:11px;height:11px}.rk .ic{width:18px;height:18px}
.tl[data-rp] .ln{cursor:pointer;touch-action:pan-y;user-select:none}.tl[data-rp] .ln.off{background:repeating-linear-gradient(90deg,var(--hair) 0 1px,transparent 1px var(--step))}
.tl[data-rp] .tr:not(.ax) .ln::after{content:"";position:absolute;top:0;bottom:0;left:var(--ph,0%);border-left:1.5px solid var(--ink);pointer-events:none}
.ln i.dd{background:none;opacity:1;width:auto;height:auto;top:7px;margin-left:-4px;font:700 13px/1 var(--mono);font-style:normal;color:var(--ink)}
.rpc{font:400 12px/1.5 var(--mono);color:var(--mute);margin:7px 0 0}
@media(max-width:700px){.rpk{margin-left:0}}
.map{margin:0}.map svg{display:block;width:100%;height:auto;border:1px solid var(--ink);font-family:var(--mono)}
.map figcaption{font:400 12px/1.5 var(--mono);color:var(--mute);padding:7px 0 0}
.mv{offset-rotate:0deg;animation:mv 3.2s ease-in-out infinite}
@keyframes mv{0%{offset-distance:0%;opacity:0}8%{opacity:1}75%{offset-distance:100%;opacity:1}90%,100%{offset-distance:100%;opacity:0}}
@media(prefers-reduced-motion:reduce){.mv{animation:none;display:none}}
.tl{margin:0 0 38px}
.tr{display:grid;grid-template-columns:380px minmax(0,1fr) 84px 52px;gap:0 14px;align-items:center;border-bottom:1px solid var(--hair);min-height:32px}
.tr .nm{font:600 17px/1.2 var(--disp);letter-spacing:.01em;display:flex;flex-wrap:wrap;gap:3px 6px;align-items:center}.tr .nm .ic{width:20px;height:20px}
.tr .nm s{text-decoration:none;color:var(--mute);font:400 13px var(--mono)}.tr.ab{align-items:start;padding:7px 0;scroll-margin-top:90px}.tr.ab .nm{display:block}.tr.ab .nm b{display:block;font:600 18px/1.2 var(--disp)}
.tr.ab .nm em{display:block;margin-top:2px;font:400 14.5px/1.35 var(--body);letter-spacing:0;color:var(--ink2)}
.tr.ab .ln{align-self:stretch;height:auto;min-height:32px}.tr.ab .ln i.b{top:8px}.ln.off{background:none}
.tr.ab .us{color:var(--ink);padding-top:3px}.tr.ab .wh{padding-top:3px}.tr .us u{display:inline-block;height:9px;margin-right:6px;background:var(--hot);vertical-align:middle}
.tr.lit{background:var(--mark)}.tr.lit,.tr.lit .nm b,.tr.lit .nm em,.tr.lit .us,.tr.lit .wh,.tr.lit .tag{color:var(--onmark)}.tl[data-rp] .tr.lit .ln::after{border-color:var(--onmark)}
.tl.nt .tr{grid-template-columns:minmax(0,1fr) 84px}.tl.nt .tr.ab .nm em{max-width:78ch}
.tr.gp.cd{display:grid;align-items:end;margin-top:14px;padding:0 0 4px}.tr.gp.cd .us,.tr.gp.cd .wh{font:400 11px var(--mono);color:var(--mute)}
a.ab{color:inherit;font-weight:600;text-decoration:underline;text-decoration-color:var(--hot);text-decoration-thickness:2px;text-underline-offset:3px}
.tr .us,.tr .wh{font:500 13px var(--mono);text-align:right;white-space:nowrap}.tr .us{color:var(--mute)}
.ln{position:relative;display:block;height:32px;background:repeating-linear-gradient(90deg,var(--hair) 0 1px,transparent 1px var(--step))}
.ln i{position:absolute;top:10px;width:11px;height:11px;margin-left:-5px;background:var(--ink);opacity:.5}
.ln i.b{background:var(--hot);opacity:1;width:3px;margin-left:-1px;top:6px;height:19px}
.tr.ax{border-bottom:1px solid var(--ink);min-height:22px}.tr.ax .ln{height:22px;background:none}
.tr.ax .ln span{position:absolute;top:4px;font:400 11px var(--mono);color:var(--mute);transform:translateX(-50%)}.tr.ax .ln span:first-child{transform:none}
.tr.ax .us,.tr.ax .wh{font:400 11px var(--mono);color:var(--mute)}
.tr.gp{border-bottom:1px solid var(--ink);min-height:0;padding:14px 0 5px}.tr.gp b{font:600 13px var(--disp);letter-spacing:.1em;text-transform:uppercase;color:var(--mute);line-height:1.1}.tr.gp b .ic{display:block}
.tr.gp b .ic{width:24px;height:24px}
.js .tl-s{display:none}.js .tl-s.on{display:block}.tl .mine .pickme,.tl .mine .nomatch{margin:14px 0 0}
.tl .cap{margin:8px 0 0}
.kit{margin:0 0 34px}
.kgrid{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:0 40px}.kgrid>:only-child{grid-column:1/-1}
.kcols{display:grid;grid-template-columns:1fr 1fr;gap:0 40px}
.js .kit-s{display:none}.js .kit-s.on{display:block}.kit-s{margin:0 0 14px}
.kit h4{margin:0;font:600 13px var(--disp);letter-spacing:.1em;text-transform:uppercase;color:var(--mute);display:grid;grid-template-columns:minmax(0,1fr) 96px 40px;gap:10px;padding:0 0 6px;border-bottom:1px solid var(--ink)}
.kit h4 span{font:400 11px var(--mono);letter-spacing:0;text-transform:none;text-align:right}
.its{list-style:none;margin:0 0 12px;padding:0}
.its li{display:grid;grid-template-columns:minmax(0,1fr) 96px 40px;gap:10px;padding:8px 0;border-bottom:1px solid var(--hair);align-items:center}
.its .nm{font:600 17px/1.2 var(--disp);letter-spacing:.01em}
.its .k{display:flex;align-items:center;gap:6px;font:500 13px var(--mono);justify-content:flex-end}.its .k i{flex:1;height:7px;background:var(--hair)}.its .k u{display:block;height:100%;background:var(--ink)}
.its .p{font:500 13px var(--mono);text-align:right}
.swap{font:400 11.5px var(--mono);background:var(--mark);color:var(--onmark);padding:1px 5px;margin-left:6px;vertical-align:1px;white-space:nowrap}
.tipl{list-style:none;margin:0;padding:0}.kit .vs{margin-top:26px}.kit .vs:first-child{margin-top:0}
.tip{display:grid;grid-template-columns:52px minmax(0,1fr);gap:8px;padding:8px 0;border-bottom:1px solid var(--hair);font-size:15.5px;line-height:1.35}.tip[hidden]{display:none}
.who{display:flex;flex-wrap:wrap;gap:3px;align-content:flex-start}.every{font:600 12px var(--disp);letter-spacing:.1em;text-transform:uppercase;color:var(--mute);padding-top:3px}
.what{color:var(--ink2)}.what b{color:var(--ink);font-weight:600}
.src{font:400 12px var(--mono);color:var(--mute)}.src a{color:var(--mute)}.src a:hover{color:var(--ink)}
.nomatch,.pickme{all:unset;display:block;box-sizing:border-box;width:100%;color:var(--ink2);border:1px dashed var(--mute);padding:14px;margin:0 0 14px;font:400 16px var(--body)}
.pickme{cursor:pointer}.pickme:hover{border-style:solid;color:var(--ink)}.pickme:focus-visible{outline:2px solid var(--ink)}
.pickme[hidden],.nomatch[hidden]{display:none}
.evidence{margin:0;border-top:1px solid var(--ink);padding:12px 0}
.evidence summary{cursor:pointer;font:400 13px var(--mono);color:var(--ink2)}
.evidence ul,.lines{margin:12px 0 4px;padding-left:18px;color:var(--ink2);max-width:80ch}.evidence li,.lines li{margin:0 0 8px}
.pn{display:flex;justify-content:space-between;gap:12px;border-top:1px solid var(--hair);padding:14px 0 0;font:600 17px var(--disp);letter-spacing:.04em;text-transform:uppercase}
.pn a{text-decoration:none}
.encs{list-style:none;margin:0 0 38px;padding:0}
.encs a{display:grid;grid-template-columns:34px 240px minmax(0,1fr);gap:12px;padding:9px 0;border-bottom:1px solid var(--hair);text-decoration:none;align-items:baseline}
.encs a:hover .nm{background:var(--mark);color:var(--onmark)}
.encs b{font:500 12px var(--mono);color:var(--mute)}.encs .nm{font:600 20px/1.15 var(--disp);letter-spacing:.01em;justify-self:start}.encs .sm{color:var(--ink2);font-size:15.5px}
.order{columns:2;padding-left:22px;color:var(--ink2);margin:0 0 10px}.note{color:var(--mute);font-size:14.5px;margin:0 0 38px}.lines{margin-bottom:38px}
.spech{display:flex;align-items:center;gap:12px;margin:0 0 22px}.spech .ic{width:40px;height:40px}.spech b{font:700 30px var(--disp);text-transform:uppercase;letter-spacing:.02em}
.js .spec{display:none}.js .spec.on{display:block}.spec{margin:0 0 28px}
.pcards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:0 40px;align-items:start;margin:0 0 20px}
.pcard{margin:0 0 20px}.pcard h4{margin:0;padding:0 0 6px;border-bottom:1px solid var(--ink);font:600 13px var(--disp);letter-spacing:.1em;text-transform:uppercase;color:var(--mute)}
.chk{list-style:none;margin:0;padding:0}.chk li{display:grid;grid-template-columns:22px minmax(0,1fr) auto;gap:10px;padding:8px 0;border-bottom:1px solid var(--hair);align-items:start}
.chk input,.pgrid input{width:17px;height:17px;margin:3px 0 0;accent-color:var(--ink);cursor:pointer}
.chk input:checked+span .nm,.pgrid input:checked+.nm{color:var(--mute);text-decoration:line-through}
.chk .nm,.pgrid .nm{font:600 17px/1.2 var(--disp);letter-spacing:.01em}.chk .bs{display:block;font-size:13.5px;color:var(--mute)}
.chk .cnt{font:400 12px var(--mono);color:var(--mute);white-space:nowrap;padding-top:3px}.chk .all{color:var(--ink)}
.gridwrap{overflow-x:auto;margin:0 0 34px}
.pgrid th,.pgrid td{padding:6px 4px;border-bottom:1px solid var(--hair);text-align:center}
.pgrid thead th{height:150px;vertical-align:bottom;padding-bottom:8px;border-bottom:1px solid var(--ink)}
.pgrid thead th span{writing-mode:vertical-rl;transform:rotate(180deg);font:600 14px var(--disp);letter-spacing:.02em;white-space:nowrap}
.pgrid tbody th{text-align:left;white-space:nowrap;font-weight:400}
.pgrid label{display:flex;gap:10px;align-items:center;cursor:pointer}.pgrid input{margin:0}
.pgrid tr.grp th{padding:14px 0 4px;font:600 13px var(--disp);letter-spacing:.1em;text-transform:uppercase;color:var(--mute)}
.dot{display:inline-block;width:11px;height:11px;background:var(--ink);vertical-align:middle}.dot.sw{background:var(--mark);outline:1px solid var(--ink)}
.thm{align-self:center;display:flex;align-items:center;gap:6px;height:28px;padding:0 9px;background:none;border:1px solid rgba(255,255,255,.35);color:#fff;font:500 12px var(--mono);letter-spacing:.04em;cursor:pointer;white-space:nowrap}
.thm i{width:11px;height:11px;border-radius:50%;border:1px solid currentColor;background:linear-gradient(90deg,currentColor 50%,transparent 50%)}
.thm[aria-pressed=true]{background:#fff;color:#000;border-color:#fff}.thm:focus-visible{outline:2px solid var(--mark);outline-offset:2px}
.pick .thm{display:none;border-color:var(--ink);color:var(--ink);height:34px;padding:0 12px;font-size:13px}.pick .thm[aria-pressed=true]{background:var(--ink);color:var(--sheet);border-color:var(--ink)}
.key{display:flex;flex-wrap:wrap;gap:6px 20px;padding:16px 4px 0;font:400 12px var(--mono);color:var(--mute)}.key .tag{margin-right:6px}
@media(max-width:920px){.head{grid-template-columns:1fr;gap:22px}.two{grid-template-columns:1fr;gap:30px}.kgrid{grid-template-columns:1fr;gap:26px}.encs a{grid-template-columns:34px minmax(0,1fr)}.encs .sm{grid-column:2}}
@media(max-width:700px){.top .in{padding:0 0 0 16px;gap:10px;height:46px}.top .home,.upd,.top .sep{display:none}.top.site .home{display:block;flex:none;font-size:13px;line-height:46px;letter-spacing:.1em}.top.site .who,.top.site .home.on{display:none}.top.site .raids{min-width:0}.top.site .raids a{flex:none}.top.site .me{flex:none}.raids a{line-height:46px;font-size:16px;padding:0 9px}.raids a sup{display:none}
.top .in>.thm{display:none}.pick .thm{display:flex}.me summary{height:46px;padding:0 14px 0 4px}.pick{top:46px;padding:12px 16px;justify-content:flex-start}.pick .specs{padding-left:0;border-left:0}
.wrap{padding:0 0 48px}.rail{display:flex;overflow-x:auto;scrollbar-width:none}.rail a{flex:0 0 auto;padding:8px 11px}.rail a b{font-size:13px;margin:0}
.js .rail a:not(.on) span{display:none}.js .rail a.on{display:flex;gap:8px;align-items:baseline}.rail a span{white-space:nowrap}
main{padding:0 16px 32px}.head{padding:20px 0 24px}.lede{font-size:17px}h2{margin-left:-2px}
.plan{grid-template-columns:1fr;gap:22px}.role.you{order:-1}
.kcols{grid-template-columns:1fr;gap:14px}.tr{grid-template-columns:minmax(0,1fr) 44px 46px;gap:0 10px;padding:6px 0 0}.tr .ln{grid-column:1/-1;grid-row:2}.tr.ax{padding:0 0 3px}.tr.ax .ln,.tl .ln.off,.tr .us u{display:none}.tr.ab .ln{min-height:26px}.tr.gp.cd>span:empty{display:none}.tl.nt .tr,.tr.gp.cd{grid-template-columns:minmax(0,1fr) 44px 46px}.tl.nt .tr{grid-template-columns:minmax(0,1fr) 46px}.tr.gp{padding:14px 0 5px}.order{columns:1}.spec .gridwrap,.spec .bygrid{display:none}}
"""

# The page's one script. Views: the hash picks one raid, prep or encounter view (else the first raid); the raid tabs and
# the boss rail follow it. The pick: ONE class and spec (localStorage guide.spec) shows that spec's kit and prep list,
# marks its plan column, and hides the tips for other classes and roles; a tip for everyone always shows. Ticks on the
# packing list are kept in guide.packed. A page from page_parts() (<main data-specs>) holds no spec's blocks: the pick
# fetches that spec's fragment once and drops each block into its <div data-slot>; until it lands, no 'nothing logged' line.
JS = """(()=>{const D=document;D.documentElement.classList.add('js');const $=(s,r)=>[...(r||D).querySelectorAll(s)];
const who=D.querySelector('[data-who]');if(who)fetch('/auth/whoami',{credentials:'same-origin'}).then(r=>r.ok?r.json():0).then(j=>{if(j&&j.name){who.textContent=j.name;who.href='/app/me';const g=D.querySelector('.top.site a[href="/guild"]');if(g)g.href='/app/me'}}).catch(()=>{});
const views=$('.view'),rails=$('.rail'),tabs=$('.raids a');
const show=()=>{const id=decodeURIComponent(location.hash.slice(1));const v=views.find(x=>x.id===id)||views[0];if(!v)return;
for(const x of views)x.classList.toggle('on',x===v);
for(const t of tabs)t.classList.toggle('on',t.dataset.raid===v.dataset.raid);
for(const r of rails){const on=r.dataset.raid===v.dataset.raid;r.classList.toggle('on',on);
for(const a of r.children){const cur=a.getAttribute('href').slice(1)===v.id;a.classList.toggle('on',cur);if(on&&cur)r.scrollLeft=Math.max(0,a.offsetLeft-r.offsetLeft-12)}}
if(id)setTimeout(()=>scrollTo(0,0))};
addEventListener('hashchange',show);show();addEventListener('load',()=>{if(location.hash)scrollTo(0,0)});
let ps;try{ps=JSON.parse(localStorage.getItem('guide.spec')||'{}')||{}}catch(e){ps={}}
let tk;try{tk=JSON.parse(localStorage.getItem('guide.packed')||'{}')||{}}catch(e){tk={}}
const SU=(D.querySelector('main')||{dataset:{}}).dataset.specs,got={},want={};
const fill=sk=>{if(!SU||!sk||got[sk]||want[sk])return;want[sk]=1;fetch(SU.replace('{sk}',encodeURIComponent(sk))).then(r=>r.ok?r.text():Promise.reject()).then(h=>{
const t=D.createElement('template');t.innerHTML=h;for(const x of t.content.querySelectorAll('[data-slot]')){const m=D.querySelector('main [data-slot="'+CSS.escape(x.dataset.slot)+'"]');if(m)m.append(...x.childNodes)}
got[sk]=1;tick();apply()}).catch(()=>{}).finally(()=>{delete want[sk]})};
const cb=$('.pick [data-pc]:not([data-ps])'),sb=$('.pick [data-ps]'),me=$('.me')[0];
if(!sb.some(b=>b.dataset.ps===ps.s))delete ps.s;if(!cb.some(b=>b.dataset.pc===ps.c))ps={};
const apply=()=>{let role='';for(const b of cb)b.setAttribute('aria-pressed',String(b.dataset.pc===ps.c));
for(const b of sb){b.hidden=b.dataset.pc!==ps.c;const on=b.dataset.ps===ps.s;b.setAttribute('aria-pressed',String(on));if(on)role=b.dataset.role||''}
const col=role==='tank'||role==='healer'?role:role?'dps':'';
for(const x of $('.role'))x.classList.toggle('you',!!col&&x.classList.contains('r-'+col));
for(const x of $('.kit-s,.spec,.tl-s'))x.classList.toggle('on',x.dataset.k===ps.s);
fill(ps.s);const wait=!!SU&&!!ps.s&&!got[ps.s];
for(const k of $('.mine,.view.prep')){const any=!!k.querySelector('.kit-s.on,.spec.on,.tl-s.on');for(const p of $('.pickme',k))p.hidden=!!ps.s;for(const p of $('.nokit',k))p.hidden=!ps.s||any||wait}
for(const t of $('.tip')){const c=t.dataset.c?t.dataset.c.split(' '):[],s=t.dataset.s?t.dataset.s.split(' '):[],r=t.dataset.r?t.dataset.r.split(' '):[];
t.hidden=!(!ps.c||(!c.length&&!r.length)||(c.length?c.includes(ps.c)&&(!s.length||!ps.s||s.includes(ps.s)):!!role&&r.includes(role)))}
for(const v of $('.vs'))v.hidden=!v.querySelector('.tip:not([hidden])');
for(const m of $('.me [data-mk]'))m.hidden=m.dataset.mk!==ps.s;for(const m of $('.me .none'))m.hidden=!!ps.s;
try{localStorage.setItem('guide.spec',JSON.stringify(ps))}catch(e){}for(const r of rps)r.draw()};
for(const b of cb)b.addEventListener('click',()=>{if(ps.c===b.dataset.pc)ps={};else{const own=sb.filter(x=>x.dataset.pc===b.dataset.pc);ps={c:b.dataset.pc};if(own.length===1)ps.s=own[0].dataset.ps}
if(ps.s&&me)me.open=false;apply()});
for(const b of sb)b.addEventListener('click',()=>{ps.s=b.dataset.ps;if(me)me.open=false;apply()});
for(const a of $('a.ab'))a.addEventListener('click',e=>{const r=D.getElementById(a.dataset.ab);e.preventDefault();if(!r)return;for(const x of $('.tr.lit'))x.classList.remove('lit');r.classList.add('lit');r.scrollIntoView({block:'center',behavior:'smooth'})});
const tb=$('.thm'),theme=on=>{if(on)D.documentElement.dataset.theme='dark';else delete D.documentElement.dataset.theme;for(const b of tb)b.setAttribute('aria-pressed',String(on));pal();for(const r of rps)r.draw()};
for(const b of tb)b.addEventListener('click',()=>{const on=D.documentElement.dataset.theme!=='dark';try{localStorage.setItem('guide.theme',on?'dark':'light')}catch(e){}theme(on)});
for(const b of $('[data-open]'))b.addEventListener('click',()=>{if(me){me.open=true;scrollTo(0,0);(me.querySelector('.pick button')||me).focus()}});
const tick=()=>{for(const c of $('input[data-t]'))c.checked=!!tk[c.dataset.t]};tick();
D.addEventListener('change',e=>{const c=e.target;if(!c.matches||!c.matches('input[data-t]'))return;if(c.checked)tk[c.dataset.t]=1;else delete tk[c.dataset.t];
for(const o of $('input[data-t]'))if(o!==c&&o.dataset.t===c.dataset.t)o.checked=c.checked;try{localStorage.setItem('guide.packed',JSON.stringify(tk))}catch(e){}});
const rps=[],P={},pal=()=>{const cs=getComputedStyle(D.documentElement),v=n=>cs.getPropertyValue(n).trim();Object.assign(P,{sheet:v('--sheet'),grid:v('--grid'),ink:v('--ink'),ink2:v('--ink2'),mute:v('--mute'),boss:v('--hot'),add:v('--hot'),tank:v('--c-tank'),healer:v('--c-healer'),melee:v('--c-melee'),ranged:v('--c-ranged')})},RC=P;pal();
const clk=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
for(const el of $('.rp')){const cv=el.querySelector('canvas'),cx=cv.getContext('2d'),pl=el.querySelector('.rpp'),tt=el.querySelector('.rpt'),ls=el.parentElement.querySelector('.tl[data-rp]'),pk=[...el.querySelectorAll('.rpv button')];
let L=+el.dataset.len,R=null,t=0,go=false,x=4,last=null,busy=false,K=0;const C={};
const at=(i,s)=>{const tr=R.tracks[i],n=tr.length/2,f=Math.min(n-1.001,Math.max(0,s*R.hz)),j=Math.floor(f),k=f-j;return[(tr[2*j]*(1-k)+tr[2*j+2]*k)/2,(tr[2*j+1]*(1-k)+tr[2*j+3]*k)/2]};
const shape=(k,p,q,r)=>{cx.beginPath();if(k==='ranged')cx.arc(p,q,r,0,7);else if(k==='melee'){cx.moveTo(p,q-r*1.25);cx.lineTo(p+r*1.25,q);cx.lineTo(p,q+r*1.25);cx.lineTo(p-r*1.25,q);cx.closePath()}
else if(k==='healer'){const a=r*.42,b=r*1.15;[[-a,-b],[a,-b],[a,-a],[b,-a],[b,a],[a,a],[a,b],[-a,b],[-a,a],[-b,a],[-b,-a],[-a,-a]].forEach(([u,v],i)=>i?cx.lineTo(p+u,q+v):cx.moveTo(p+u,q+v));cx.closePath()}else cx.rect(p-r,q-r,2*r,2*r)};
const draw=()=>{if(ls)ls.style.setProperty('--ph',(100*t/L).toFixed(2)+'%');tt.textContent=clk(t)+' / '+clk(L);
if(!R)return;const W=cv.clientWidth,H=cv.clientHeight,d=devicePixelRatio||1;if(cv.width!==Math.round(W*d)||cv.height!==Math.round(H*d)){cv.width=Math.round(W*d);cv.height=Math.round(H*d)}
cx.setTransform(d,0,0,d,0,0);cx.fillStyle=P.sheet;cx.fillRect(0,0,W,H);
const[b0,b1,b2,b3]=R.box,u=Math.min(W/(b2-b0),H/(b3-b1)),ox=(W-(b2-b0)*u)/2,oy=(H-(b3-b1)*u)/2,X=v=>ox+(v-b0)*u,Y=v=>oy+(v-b1)*u;
cx.strokeStyle=P.grid;cx.lineWidth=1;cx.beginPath();for(let g=Math.ceil(b0/10)*10;g<=b2;g+=10){cx.moveTo(X(g),0);cx.lineTo(X(g),H)}for(let g=Math.ceil(b1/10)*10;g<=b3;g+=10){cx.moveTo(0,Y(g));cx.lineTo(W,Y(g))}cx.stroke();
cx.strokeStyle=P.ink2;cx.lineWidth=1.5;cx.beginPath();cx.moveTo(12,H-14);cx.lineTo(12+10*u,H-14);cx.stroke();cx.fillStyle=P.ink2;cx.font='11px "IBM Plex Mono",monospace';cx.fillText('10 yd',18+10*u,H-10);
const A=R.actors,on=(a,s)=>!a.w||(s>=a.w[0]&&s<=a.w[1]),alive=(a,s)=>a.d==null||s<=a.d;
for(let i=0;i<A.length;i++){const a=A[i];if(a.k==='boss'||!on(a,t)||!alive(a,t))continue;cx.strokeStyle=RC[a.k];cx.globalAlpha=.22;cx.lineWidth=1.5;cx.beginPath();const s0=Math.max(0,t-5,a.w?a.w[0]:0);
for(let s=s0;s<=t;s+=.25){const[p,q]=at(i,s);s===s0?cx.moveTo(X(p),Y(q)):cx.lineTo(X(p),Y(q))}cx.stroke();cx.globalAlpha=1}
for(let i=0;i<A.length;i++){const a=A[i];if(a.k!=='add'||!on(a,t))continue;const[p,q]=at(i,t);cx.globalAlpha=.6;cx.fillStyle=RC.add;cx.beginPath();cx.arc(X(p),Y(q),5,0,7);cx.fill();cx.globalAlpha=1}
for(let i=0;i<A.length;i++){const a=A[i];if(a.k!=='boss')continue;const[p,q]=at(i,t),c=X(p),e=Y(q);cx.fillStyle=RC.boss;cx.beginPath();cx.arc(c,e,12,0,7);cx.fill();cx.fillStyle=P.sheet;cx.beginPath();
[[-5,3.5],[-6,-4],[-2.7,-1],[0,-5.5],[2.7,-1],[6,-4],[5,3.5]].forEach(([u2,v2],k)=>k?cx.lineTo(c+u2,e+v2):cx.moveTo(c+u2,e+v2));cx.fill()}
for(let i=0;i<A.length;i++){const a=A[i];if(a.k==='boss'||a.k==='add')continue;const[p,q]=at(i,t),c=X(p),e=Y(q);
if(!alive(a,t)){cx.strokeStyle=P.mute;cx.lineWidth=2;cx.beginPath();cx.moveTo(c-4,e-4);cx.lineTo(c+4,e+4);cx.moveTo(c+4,e-4);cx.lineTo(c-4,e+4);cx.stroke();continue}
if(ps.s&&ps.s===a.c+':'+a.s){cx.strokeStyle=P.ink;cx.lineWidth=2;cx.beginPath();cx.arc(c,e,10,0,7);cx.stroke()}
shape(a.k,c,e,5);cx.fillStyle=RC[a.k];cx.fill();cx.strokeStyle=P.sheet;cx.lineWidth=1.2;cx.stroke()}
const now=R.casts.filter(c=>c.t<=t&&t-c.t<3).pop();if(now){cx.font='600 16px "Barlow Condensed","Arial Narrow",sans-serif';cx.fillStyle=P.boss;cx.fillText(now.n.toUpperCase(),12,24)}};
const load=()=>{if(R||busy)return;busy=true;const k=K;fetch(pk.length?pk[k].dataset.src:el.dataset.src).then(r=>r.ok?r.json():Promise.reject()).then(j=>{C[k]=j;if(k===K){R=j;draw()}}).catch(()=>{if(!k)el.hidden=true}).finally(()=>{busy=false;if(k!==K)load()})};
const stop=()=>{go=false;pl.textContent='▶';pl.setAttribute('aria-label','Play')};
const step=ts=>{if(!go)return;if(last!=null)t+=(ts-last)/1000*x;last=ts;if(t>=L){t=L;stop()}draw();if(go)requestAnimationFrame(step)};
pl.addEventListener('click',()=>{if(go){stop();return}if(!R)return;if(t>=L)t=0;go=true;last=null;pl.textContent='❚❚';pl.setAttribute('aria-label','Pause');requestAnimationFrame(step)});
for(const b of el.querySelectorAll('[data-x]'))b.addEventListener('click',()=>{x=+b.dataset.x;for(const o of el.querySelectorAll('[data-x]'))o.setAttribute('aria-pressed',String(o===b))});
if(ls){let ln=null;const seek=e=>{const r=ln.getBoundingClientRect();t=Math.max(0,Math.min(L,(e.clientX-r.left)/r.width*L));draw()},end=()=>{ls.onpointermove=null};
let sx=0,sy=0,drag=false;ls.addEventListener('pointerdown',e=>{ln=e.target.closest('.ln');if(!ln)return;ls.setPointerCapture(e.pointerId);sx=e.clientX;sy=e.clientY;drag=e.pointerType!=='touch';if(drag)seek(e);ls.onpointermove=m=>{if(!drag&&Math.abs(m.clientX-sx)>6&&Math.abs(m.clientX-sx)>Math.abs(m.clientY-sy))drag=true;if(drag)seek(m)}});ls.addEventListener('pointerup',e=>{if(ln&&ls.onpointermove&&(drag||Math.abs(e.clientY-sy)<8))seek(e);end()});ls.addEventListener('pointercancel',end)}
for(const b of pk)b.addEventListener('click',()=>{const k=+b.dataset.kv;if(k===K)return;stop();K=k;L=+b.dataset.len;t=0;R=C[k]||null;el.querySelector('.rpf').style.aspectRatio=b.dataset.ar;
for(const o of pk)o.setAttribute('aria-pressed',String(o===b));for(const o of [...el.querySelectorAll('[data-kv]:not(button)'),...(ls?ls.querySelectorAll('[data-kv]'):[])])o.hidden=+o.dataset.kv!==k;
if(ls&&ls.dataset.steps)ls.style.setProperty('--step',ls.dataset.steps.split(',')[k]);load();draw()});
rps.push({el,load,draw,stop})}
const rpShow=()=>{for(const r of rps){if(r.el.closest('.view.on')){r.load();r.draw()}else r.stop()}};addEventListener('hashchange',rpShow);rpShow();
addEventListener('resize',()=>{for(const r of rps)r.draw()});
theme(D.documentElement.dataset.theme==='dark');
apply()})();"""

# In the head, before the page paints: a reader who picked Dark never sees the light sheet flash. Its own CSP hash.
# THE site bar's two ends on the guide (page(site=True)): the sections in the corner, and who is signed in at the far end.
# The page is the same for every visitor (cacheable, no session read): the script asks /auth/whoami and, for a signed-in
# member, puts their name there with the way to their own page. The guild app's bar (frontend SiteBar) is its twin.
SITE_BAR = '<a class="home on" href="/">Strats</a><a class="home" href="/guild">Guild</a><i class="sep"></i>'
SITE_WHO = '<a class="home who" href="/auth/login?next=/app/me" data-who>Log in</a>'
THEME_JS = "try{if(localStorage.getItem('guide.theme')==='dark')document.documentElement.dataset.theme='dark'}catch(e){}"

SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
# Cloudflare Web Analytics: the edge adds its beacon script to the page; it counts the visit and sends it to its RUM
# endpoint. Allowed by host so the guide's visits are counted (the owner, 2026-12-15); no cookie, no other script.
CF_BEACON = "https://static.cloudflareinsights.com"
CF_RUM = "https://cloudflareinsights.com"
THEME_HASH = "sha256-" + base64.b64encode(hashlib.sha256(THEME_JS.encode()).digest()).decode()
CSP = ("default-src 'none'; style-src 'unsafe-inline' 'self'; font-src 'self'; "
       f"script-src '{SCRIPT_HASH}' '{THEME_HASH}' {CF_BEACON}; img-src 'self'; connect-src 'self' {CF_RUM}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
FONTS = "/fonts/fonts.css"  # the site's own copy (scripts/fetch_fonts.py): no page calls Google


def spec_roles(profile_icons: dict, classes: dict[str, list[str]]) -> dict[str, str]:
    """{'Class:Spec': role} when the caller has none: the profile's spec icons name the specs, and a class with one role
    gives it to each of its specs (else no role: the pick then marks no plan column)."""
    out = {}
    for sk in profile_icons.get("specs", {}):
        roles = classes.get(sk.partition(":")[0])
        if ":" in sk and roles is not None:
            out[sk] = roles[0] if len(roles) == 1 else ""
    return out


def page(guide: Guide, profile_icons: dict, classes: dict[str, list[str]], home: str = "/", home_label: str = "Home",
         specs: dict[str, str] | None = None, replays: dict[str, Replay] | None = None, replay_url: str = "/strats/replay/{id}.json",
         site: bool = False) -> str:
    """The whole guide in one page, every spec's copy of each block included (see marked())."""
    return MARK_RE.sub("", marked(guide, profile_icons, classes, home, home_label, specs, replays, replay_url, site))


def page_parts(guide: Guide, profile_icons: dict, classes: dict[str, list[str]], home: str = "/", home_label: str = "Home",
               specs: dict[str, str] | None = None, replays: dict[str, Replay] | None = None, replay_url: str = "/strats/replay/{id}.json",
               site: bool = False, spec_url: str = "/strats/spec/{sk}.html") -> tuple[str, dict[str, str]]:
    """(the page the site serves, {'Class:Spec': its fragment}): the page carries no spec's blocks and fetches the picked
    spec's from spec_url ({sk} = the 'Class:Spec' key, URI-encoded by the script). split_specs() cuts them."""
    return split_specs(marked(guide, profile_icons, classes, home, home_label, specs, replays, replay_url, site, spec_url))


def marked(guide: Guide, profile_icons: dict, classes: dict[str, list[str]], home: str = "/", home_label: str = "Home",
           specs: dict[str, str] | None = None, replays: dict[str, Replay] | None = None, replay_url: str = "/strats/replay/{id}.json",
           site: bool = False, spec_url: str | None = None) -> str:
    """site = the page is the front page of the whole site (web/app.py, the front address): THE site bar (SITE_BAR's
    Strats · Guild in the corner in place of the home link, site_who() at the far end, 'Updated' under the page).
    classes = {class: [its roles]} in profile order; specs = {'Class:Spec': role} (web/app.py passes the profile's);
    replays = {encounter id: Replay}, each fetched by the page from replay_url with {id} filled in."""
    replays = replays or {}
    specs = specs if specs is not None else spec_roles(profile_icons, classes)
    tabs, rails, views = [], [], []
    for raid in guide.raids:
        seq, num = encounters_of(raid), numbers(raid)
        rid = E(raid.id, quote=True)
        tabs.append(f'<a href="#{rid}" data-raid="{rid}">{E(raid.name)}' + (f"<sup>{raid.size}</sup>" if raid.size else "") + "</a>")
        rails.append(f'<nav class="rail" data-raid="{rid}" aria-label="{E(raid.name, quote=True)}">'
                     + (f'<a href="#{E(prep_id(raid), quote=True)}"><b>00</b><span>Raid prep</span></a>' if raid.prep else "")
                     + "".join(f'<a href="#{E(e.id, quote=True)}"><b>{num.get(e.id, "")}</b><span>{E(e.name)}</span></a>' for e in seq) + "</nav>")
        views.append(raid_view(raid))
        if raid.prep:
            views.append(prep_view(raid, (seq[0].id, seq[0].name) if seq else None, profile_icons))
        for i, e in enumerate(seq):
            prev = (seq[i - 1].id, seq[i - 1].name) if i else ((prep_id(raid), "Raid prep") if raid.prep else (raid.id, raid.name))
            nxt = (seq[i + 1].id, seq[i + 1].name) if i + 1 < len(seq) else None
            views.append(encounter_view(raid, e, prev, nxt, profile_icons, replays.get(e.id), replay_url.replace("{id}", e.id)))
    key = "".join(f"<span>{chip(t)}{E(w)}</span>" for t, w in TAG_WORDS.items())
    names = ", ".join(r.name for r in guide.raids)
    desc = "Boss plans, abilities and class tips for " + names + "."
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{E(titled(guide.title))}</title><meta name="description" content="{E(desc, quote=True)}">{ICON_LINKS}{og(guide.title, desc)}'
            f'<link rel="stylesheet" href="{FONTS}">'
            f"<style>{CSS}</style><script>{THEME_JS}</script></head><body>"
            f'<header class="top{" site" if site else ""}"><div class="in">'
            + (SITE_BAR if site else f'<a class="home" href="{E(home, quote=True)}">{E(home_label)}</a>')
            + f'<nav class="raids" aria-label="Raids">{"".join(tabs)}</nav>{picker(profile_icons, classes, specs)}'
            + (SITE_WHO if site else f'<span class="upd">Updated {E(guide.updated)}</span>' if guide.updated else "") + "</div></header>"
            + f'<div class="wrap">{"".join(rails)}<main' + (f' data-specs="{E(spec_url, quote=True)}"' if spec_url else "") + f'>{"".join(views)}</main>'
            + f'<div class="key">{key}<span>{chip("inferred")}worked out, no source yet</span>'
            + (f"<span>Updated {E(guide.updated)}</span>" if site and guide.updated else "") + "</div></div>"
            + f"<script>{JS}</script></body></html>")


# ---------------------------------------------------------------- which game

PROFILES = Path(__file__).resolve().parents[2] / "profiles"


def games() -> list[Path]:
    """The game profile folders that have a guide or notes to show, A-Z. The page belongs to a game, not a guild."""
    from .boss_notes import has_notes

    return [d for d in sorted(PROFILES.iterdir()) if d.is_dir() and ((d / FILE).exists() or has_notes(d))]


_profiles: dict[Path, object] = {}


def profile_of(root: Path):
    """The game's own profile (icons, classes), loaded once: no guild's copy or overrides."""
    from .profiles import GameProfile

    if root not in _profiles:
        _profiles[root] = GameProfile.load(root)
    return _profiles[root]


# ---------------------------------------------------------------- where it comes from

GUIDE_MAX = 12_000_000  # characters; a guide past it is refused whole (the last good copy stays), never cut short


class TooLong(ValueError):
    pass


def whole(text: str) -> str:
    """The guide's text, or TooLong: a file cut at a limit can still read, with its last raids silently gone."""
    if len(text) > GUIDE_MAX:
        raise TooLong(f"{len(text)} characters, over {GUIDE_MAX}")
    return text

_file_cache: dict[Path, tuple[float, Guide]] = {}


def from_file(profile_root: Path) -> Guide | None:
    path = Path(profile_root) / FILE
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _file_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        g = parse(whole(path.read_text(encoding="utf-8")))
    except (yaml.YAMLError, ValidationError, TooLong) as e:
        log.warning("boss guide: %s doesn't read (%s)", path, type(e).__name__)
        return None
    _file_cache[path] = (mtime, g)
    return g


def remote_url(profile_root: Path) -> str | None:
    """OIBOT_BOSS_NOTES_URL's folder + boss_guide.yaml (one setting feeds the notes and the guide), only for the profile
    that URL names (boss_notes.url_for)."""
    url = url_for(profile_root)
    return url.rsplit("/", 1)[0] + "/" + FILE if url else None


class Remote:
    """One fetched file kept fresh: `guide` holds the last copy that read (the guide, or with parser=parse_replays
    the replays)."""
    def __init__(self, url: str, parser=None):
        self.url, self.guide, self.at, self.task = url, None, 0.0, None
        self.parser = parser or (lambda text: parse(whole(text)))

    async def fetch(self) -> None:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=8, follow_redirects=True) as hc:
                r = await hc.get(self.url)
            if r.status_code == 200 and r.text.strip():
                self.guide = await asyncio.to_thread(self.parser, r.text)
            else:
                log.warning("boss guide: %s answered %s", self.url, r.status_code)
        except Exception as e:  # noqa: BLE001 — keep the last good copy
            log.warning("boss guide: fetch failed (%s)", type(e).__name__)
        finally:
            self.at = time.monotonic()

    async def get(self) -> Guide | None:
        if self.guide is None and not self.at:
            await self.fetch()
        elif time.monotonic() - self.at > REFRESH_S and (self.task is None or self.task.done()):
            self.at = time.monotonic()
            self.task = asyncio.create_task(self.fetch())
        return self.guide


_remote: dict[str, Remote] = {}


async def current(profile_root: Path) -> Guide | None:
    url = remote_url(profile_root)
    g = await _remote.setdefault(url, Remote(url)).get() if url else None
    if g is None:
        g = await asyncio.to_thread(from_file, profile_root)
    if g is None:
        return None
    return await asyncio.to_thread(lambda: with_creature_types(with_prep_rules(g, profile_root), profile_root))


# ---------------------------------------------------------------- the game's own prep rows

PREP_RULES = "raid_prep.yaml"


class PrepAdd(BaseModel):
    raid: str = ""  # empty = every raid that has a prep list
    cls: str = Field("", alias="class")
    specs: list[str] = Field(default_factory=list)  # empty = every spec of the class
    who: list[str] = Field(default_factory=list)  # a `readers` name, "Class" or "Class Spec" each, in place of class + specs
    items: list[PrepItem] = Field(default_factory=list)

    def readers(self, classes: dict[str, list[str]], named: dict[str, list[str]] | None = None) -> list[tuple[str, str]]:
        """The (class, spec) lists this row goes on: `who`, else `class` + `specs`, else every class."""
        if self.who:
            out: list[tuple[str, str]] = []
            todo, done = list(self.who), set()
            while todo:
                w = todo.pop(0)
                if w in done:
                    continue
                done.add(w)
                if named and w in named:
                    todo = list(named[w]) + todo
                    continue
                c, _, sp = w.partition(" ")
                out += [(c, sp)] if sp else [(c, s) for s in classes.get(c, [])]
            return list(dict.fromkeys(out))
        if self.cls:
            return [(self.cls, s) for s in self.specs or classes.get(self.cls, [])]
        return [(c, s) for c, specs in classes.items() for s in specs]


class PrepRules(BaseModel):
    """profiles/<game>/raid_prep.yaml: rows the logs don't give on their own (`add`), items that share one row
    (`one_row`: a shared cooldown or the same buff, any one fills it) and the logs' names put right (`rename`: a weapon
    enchant's label for the stone that gives it, an item Forever renamed). Laid over whatever guide the page shows, so
    the hourly sweep's copy gets them too."""
    rename: dict[str, str] = Field(default_factory=dict)
    readers: dict[str, list[str]] = Field(default_factory=dict)  # a name for a list of "Class" / "Class Spec", for `who`
    one_row: list[list[str]] = Field(default_factory=list)
    add: list[PrepAdd] = Field(default_factory=list)


def merge_rows(items: list[PrepItem], groups: list[list[str]], bosses: list[str]) -> list[PrepItem]:
    """One row per group, where the first of its items stood: every boss any of them was used on (every boss if one was
    used on all), a swap only if each was. The group's order names the row."""
    where = {n: gi for gi, grp in enumerate(groups) for n in grp}
    seen: dict[int, list[PrepItem]] = {}
    out: list[PrepItem | int] = []
    for it in items:
        gi = next((where[n] for n in (it.name, *it.alts) if n in where), None)
        if gi is None:
            out.append(it)
            continue
        if gi not in seen:
            seen[gi] = []
            out.append(gi)
        seen[gi].append(it)
    rows = []
    for x in out:
        if isinstance(x, PrepItem):
            rows.append(x)
            continue
        its, grp = seen[x], groups[x]
        have = {n for it in its for n in (it.name, *it.alts)}
        names = list(grp) + sorted(have - set(grp))
        if any(not it.bosses for it in its):
            on: list[str] = []
        else:
            used = {b for it in its for b in it.bosses}
            on = [b for b in bosses if b in used] + sorted(used - set(bosses))
            if bosses and set(bosses) <= used:
                on = []
        rows.append(PrepItem(name=names[0], alts=names[1:], kind=its[0].kind, bosses=on, swap=all(it.swap for it in its)))
    return rows


def apply_prep_rules(guide: Guide, rules: PrepRules, classes: dict[str, list[str]]) -> Guide:
    """The guide with the logs' names put right and the game's prep rows added and grouped; the guide itself is not
    changed. A row naming bosses goes only on the raids that have one of them, for those bosses."""
    if not rules.one_row and not rules.add and not rules.rename:
        return guide
    g = guide.model_copy(deep=True)
    ren = rules.rename
    for raid in g.raids:
        adds = [a for a in rules.add if a.raid == raid.id or (not a.raid and raid.prep is not None)]
        if raid.prep is None and not adds:
            continue
        raid.prep = raid.prep or Prep()
        bosses = [e.name for e in raid.encounters if e.kind == "boss"]
        for sp in raid.prep.specs:
            for it in sp.items:
                it.name, it.alts = ren.get(it.name, it.name), [ren.get(a, a) for a in it.alts]
            seen: set[str] = set()
            sp.items = [it for it in sp.items if not (it.name in seen or seen.add(it.name))]
        for a in adds:
            items = []
            for it in a.items:
                if it.bosses and not (on := [b for b in it.bosses if b in bosses]):
                    continue
                items.append(it.model_copy(update={"bosses": on} if it.bosses else {}))
            for cls, spec in a.readers(classes, rules.readers):
                sp = next((s for s in raid.prep.specs if s.cls == cls and s.spec == spec), None)
                if sp is None:
                    sp = SpecPrep(cls=cls, spec=spec)
                    raid.prep.specs.append(sp)
                have = {n for it in sp.items for n in (it.name, *it.alts)}
                sp.items += [it.model_copy() for it in items if it.name not in have]
        for sp in raid.prep.specs:
            sp.items = merge_rows(sp.items, rules.one_row, bosses)
    return g


_rules_cache: dict[Path, tuple[float, PrepRules]] = {}
_ruled: dict[Path, tuple[Guide, float, Guide]] = {}


def prep_rules(profile_root: Path) -> PrepRules:
    path = Path(profile_root) / PREP_RULES
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return PrepRules()
    hit = _rules_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        r = PrepRules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (yaml.YAMLError, ValidationError) as e:
        log.warning("boss guide: %s doesn't read (%s)", path, type(e).__name__)
        r = PrepRules()
    _rules_cache[path] = (mtime, r)
    return r


def with_prep_rules(guide: Guide, profile_root: Path) -> Guide:
    """apply_prep_rules, kept per source guide: the page cache knows a guide by identity, so the same source must give
    the same object back."""
    root = Path(profile_root)
    rules = prep_rules(root)
    stamp = _rules_cache.get(root / PREP_RULES, (0.0,))[0]
    hit = _ruled.get(root)
    if hit and hit[0] is guide and hit[1] == stamp:
        return hit[2]
    classes = {c: list(specs) for c, specs in profile_of(root).classes.items()} if any(not a.specs for a in rules.add) else {}
    out = apply_prep_rules(guide, rules, classes)
    _ruled[root] = (guide, stamp, out)
    return out


# ---------------------------------------------------------------- what each boss is

TYPES = "creature_types.yaml"


class TypeItem(BaseModel):
    name: str
    item: int | None = None  # Wowhead's Forever item id, for the link
    kind: str = "gear"  # a PrepKind also puts it on the raid prep list; anything else shows on the boss page only
    effect: str = ""
    who: list[str] = Field(default_factory=list)  # as PrepAdd.who; empty = everyone


class CreatureTypes(BaseModel):
    """profiles/<game>/creature_types.yaml: each fight's enemies and their creature type (Wowhead's Forever NPC data),
    and the items whose bonus works only against a type. Laid over whatever guide the page shows, like the prep rules:
    the Type fact, an 'Against <type>' list under Kit and a swap row on the raid prep list for the bosses of that type."""
    encounters: dict[str, list[Enemy]] = Field(default_factory=dict)
    types: dict[str, list[TypeItem]] = Field(default_factory=dict)


def type_words(enemies: list[Enemy]) -> str:
    """'Undead'; a fight of several types names each enemy: 'Vaelorian Humanoid, Basaltus Giant, Astraea Dragonkin'."""
    kinds = list(dict.fromkeys(e.type for e in enemies))
    return kinds[0] if len(kinds) == 1 else ", ".join(f"{e.name} {e.type}" for e in enemies)


PREP_KINDS_OK = set(PrepKind.__args__)


def apply_creature_types(guide: Guide, ct: CreatureTypes, classes: dict[str, list[str]],
                         readers: dict[str, list[str]] | None = None) -> Guide:
    """The guide with each known fight's enemies, its Type fact and its 'Against' items, and those items on the prep
    list of the specs that use them, for the bosses of that type (a swap). The guide itself is not changed."""
    if not ct.encounters:
        return guide
    g = guide.model_copy(deep=True)
    keys = lambda it: [f"{c}:{sp}" for c, sp in PrepAdd(who=it.who).readers(classes, readers)] if it.who else []
    adds: dict[tuple, PrepAdd] = {}
    for raid in g.raids:
        for enc in raid.encounters:
            enemies = ct.encounters.get(enc.name)
            if not enemies:
                continue
            enc.enemies = [e.model_copy() for e in enemies]
            enc.facts["creature_type"] = type_words(enemies)
            enc.against = []
            for t in dict.fromkeys(e.type for e in enemies):
                for it in ct.types.get(t, []):
                    enc.against.append(Against(type=t, name=it.name, effect=it.effect, item=it.item, specs=keys(it)))
                    if it.kind in PREP_KINDS_OK and enc.kind == "boss":
                        a = adds.setdefault((raid.id, it.name, it.item), PrepAdd(raid=raid.id, who=it.who, items=[
                            PrepItem(name=it.name, kind=it.kind, swap=True)]))
                        a.items[0].bosses.append(enc.name)
    if not adds:
        return g
    g = apply_prep_rules(g, PrepRules(readers=readers or {}, add=list(adds.values())), classes)
    for raid in g.raids:  # a row the logs already give, on some bosses only, gains this type's bosses too
        order = [e.name for e in raid.encounters]
        for a in (a for a in adds.values() if a.raid == raid.id and raid.prep):
            on = set(a.items[0].bosses)
            for cls, spec in a.readers(classes, readers):
                for sp in (s for s in raid.prep.specs if s.cls == cls and s.spec == spec):
                    for it in sp.items:
                        if a.items[0].name in (it.name, *it.alts) and it.bosses and not on <= set(it.bosses):
                            got = set(it.bosses) | on
                            it.bosses = [b for b in order if b in got] + sorted(got - set(order))
    return g


_types_cache: dict[Path, tuple[float, CreatureTypes]] = {}
_typed: dict[Path, tuple[Guide, float, Guide]] = {}


def creature_types(profile_root: Path) -> CreatureTypes:
    path = Path(profile_root) / TYPES
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return CreatureTypes()
    hit = _types_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        ct = CreatureTypes.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (yaml.YAMLError, ValidationError) as e:
        log.warning("boss guide: %s doesn't read (%s)", path, type(e).__name__)
        ct = CreatureTypes()
    _types_cache[path] = (mtime, ct)
    return ct


def with_creature_types(guide: Guide, profile_root: Path) -> Guide:
    """apply_creature_types, kept per source guide (the page cache knows a guide by identity)."""
    root = Path(profile_root)
    ct = creature_types(root)
    stamp = _types_cache.get(root / TYPES, (0.0,))[0]
    hit = _typed.get(root)
    if hit and hit[0] is guide and hit[1] == stamp:
        return hit[2]
    classes = {c: list(specs) for c, specs in profile_of(root).classes.items()} if ct.encounters else {}
    out = apply_creature_types(guide, ct, classes, prep_rules(root).readers)
    _typed[root] = (guide, stamp, out)
    return out


_replay_files: dict[Path, tuple[float, dict[str, Replay]]] = {}


def replays_from_file(profile_root: Path) -> dict[str, Replay]:
    path = Path(profile_root) / REPLAYS
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    hit = _replay_files.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        rp = parse_replays(path.read_text(encoding="utf-8"))
    except (ValueError, TooLong) as e:  # json.JSONDecodeError is a ValueError
        log.warning("boss replays: %s doesn't read (%s)", path, type(e).__name__)
        return {}
    _replay_files[path] = (mtime, rp)
    return rp


async def current_replays(profile_root: Path) -> dict[str, Replay]:
    """The replays beside the guide: OIBOT_BOSS_NOTES_URL's folder + boss_replays.json (refreshed like the guide), else
    the profile folder's file; {} when neither reads."""
    url = url_for(profile_root)
    if url:
        got = await _remote.setdefault("replays:" + url, Remote(url.rsplit("/", 1)[0] + "/" + REPLAYS, parse_replays)).get()
        if got:
            return got
    return await asyncio.to_thread(replays_from_file, profile_root)
