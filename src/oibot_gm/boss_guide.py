"""The public raid guide (GET /strats): profiles/<game>/boss_guide.yaml — raids, their encounters (facts, the plan by
role, abilities, damage taken, class/spec tips, evidence) — validated against `Guide` and rendered as a guide site:
a sidebar of raids and encounters, one view per raid or encounter (hash-routed; without the script every view shows),
and a class / role / kind filter on the tips that holds across encounters.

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
import time
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

from .boss_notes import (  # noqa: F401 — URL_ENV re-exported
    MAX_BYTES,
    REFRESH_S,
    TAG_WORDS,
    TAGS,
    URL_ENV,
    inline,
    url_for,
)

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


class Tip(BaseModel):
    classes: list[str] = Field(default_factory=list)
    specs: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    kind: str = "utility"
    text: str
    tag: Tag | None = None
    sources: list[Source] = Field(default_factory=list)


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
    notes: list[Line] = Field(default_factory=list)


PrepKind = Literal["trinket", "potion", "rune", "engineering", "protection", "healing"]


class PrepItem(BaseModel):
    name: str
    kind: PrepKind
    bosses: list[str] = Field(default_factory=list)  # the encounters' names it was used on; empty = every boss
    swap: bool = False  # worn or used on these bosses more than on the others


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


def parse(text: str) -> Guide:
    return Guide.model_validate(yaml.safe_load(text) or {})


# ---------------------------------------------------------------- pieces

E = html.escape
FACT_WORDS = {"health": "Health", "duration": "Kill time", "creature_type": "Type", "resist": "Damage", "first_kill": "First kill"}
RAID_FACT_WORDS = {"comp": "Raid makeup", "entrance": "Entrance", "attunement": "Attunement", "lockout": "Lockout", "reward": "Reward"}
KIND_WORDS = {"consumable": "Consumable", "buff": "Buff", "talent": "Talent", "gear": "Gear", "utility": "Utility", "rotation": "Rotation"}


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


def facts_strip(facts: dict[str, str], words: dict[str, str], rows: bool = False) -> str:
    keys = [k for k in words if facts.get(k)] + [k for k in facts if k not in words and facts[k]]
    if not keys:
        return ""
    return f'<dl class="facts{" rows" if rows else ""}">' + "".join(
        f'<div><dt>{E(words.get(k, k.replace("_", " ").capitalize()))}</dt><dd>{inline(str(facts[k]))}</dd></div>' for k in keys) + "</dl>"


def plan(enc: Encounter, role_icons: dict[str, str]) -> str:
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
                    + "".join(f"<li>{inline(s)}</li>" for s in steps) + "</ol></section>")
    return f'<div class="plan">{"".join(cols)}</div>' if cols else ""


MARK_WORDS = {"boss": "Boss", "add": "Add", "tank": "Tank", "healer": "Healers", "melee": "Melee", "ranged": "Ranged",
              "marked": "Marked player", "hazard": "Danger area"}
MARK_COLOURS = {"boss": "#E06C6C", "add": "#E06C6C", "tank": "#6FA8DC", "healer": "#7CCB8F", "melee": "#E0A448",
                "ranged": "#C9A4FF", "marked": "#F2D45C", "hazard": "#E06C6C"}


def n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def mark_svg(m: Mark, unit: float, role_icons: dict[str, str]) -> str:
    """One mark as SVG. Only numbers, fixed colours and escaped text reach the markup."""
    col, x, y = MARK_COLOURS[m.kind], m.x, m.y
    out = [f"<title>{E(m.label or MARK_WORDS[m.kind])}</title>"]
    if m.kind == "hazard":
        r = (m.radius or 5) * unit
        out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="{col}" fill-opacity=".18" stroke="{col}" stroke-opacity=".7" stroke-width=".4" stroke-dasharray="1.2 1"/>')
    else:
        if m.radius:
            out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(m.radius * unit)}" fill="{col}" fill-opacity=".07" stroke="{col}" stroke-opacity=".55" stroke-width=".3" stroke-dasharray="1 1"/>')
        if m.facing is not None:
            a, b, ln = math.radians(m.facing - 35), math.radians(m.facing + 35), 13 if m.kind == "boss" else 8
            out.append(f'<path d="M{n(x)} {n(y)} L{n(x + ln * math.sin(a))} {n(y - ln * math.cos(a))} A{ln} {ln} 0 0 1 '
                       f'{n(x + ln * math.sin(b))} {n(y - ln * math.cos(b))} Z" fill="{col}" fill-opacity=".2"/>')
        art = role_icons.get(m.kind)
        if m.kind in ("boss", "add"):
            r = 4.2 if m.kind == "boss" else 2.4
            out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" fill="#2A1719" stroke="{col}" stroke-width=".8"/>')
            if m.kind == "boss":
                out.append(f'<path d="M{n(x - 1.9)} {n(y + 1.3)} L{n(x - 2.3)} {n(y - 1.5)} L{n(x - 1)} {n(y - .3)} L{n(x)} {n(y - 2)} L{n(x + 1)} {n(y - .3)} '
                           f'L{n(x + 2.3)} {n(y - 1.5)} L{n(x + 1.9)} {n(y + 1.3)} Z" fill="{col}"/>')
        elif m.kind == "marked":
            out.append(f'<path d="M{n(x)} {n(y - 3)} L{n(x + 3)} {n(y)} L{n(x)} {n(y + 3)} L{n(x - 3)} {n(y)} Z" fill="{col}" stroke="#0F1318" stroke-width=".5"/>')
        elif art:
            out.append(f'<rect x="{n(x - 3.4)}" y="{n(y - 3.4)}" width="6.8" height="6.8" rx="1.6" fill="{col}"/>'
                       f'<image href="/img/icon/{E(art, quote=True)}.jpg" x="{n(x - 2.8)}" y="{n(y - 2.8)}" width="5.6" height="5.6"/>')
        else:
            out.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="3" fill="{col}" stroke="#0F1318" stroke-width=".5"/>')
    if m.to and m.kind != "hazard":
        pts = [(x, y), *m.to]
        d = "M" + " L".join(f"{n(px)} {n(py)}" for px, py in pts)
        (ax, ay), (bx, by) = pts[-2], pts[-1]
        ang = math.degrees(math.atan2(by - ay, bx - ax))
        out.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width=".7" stroke-dasharray="1.6 1.2" stroke-linecap="round"/>'
                   f'<path d="M0 0 L-3 -1.6 L-3 1.6 Z" fill="{col}" transform="translate({n(bx)} {n(by)}) rotate({n(ang)})"/>'
                   f'<circle class="mv" r="1.5" fill="{col}" stroke="#0F1318" stroke-width=".4" style="offset-path:path(\'{d}\')"/>')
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
    grid = "".join(f'<path d="M{n(v)} 0V100M0 {n(v)}H100" stroke="#262E39" stroke-width=".25"/>'
                   for v in (i * 10 * unit for i in range(1, int(d.width_yards // 10) + 1)) if v < 100)
    order = sorted(apart(d.marks), key=lambda m: (m.kind != "hazard", m.kind not in ("boss", "add")))
    words = ", ".join(dict.fromkeys(m.label or MARK_WORDS[m.kind] for m in d.marks))
    bar = (f'<path d="M4 95.5H{n(4 + 10 * unit)}" stroke="#8C97A8" stroke-width=".6"/>'
           f'<text x="{n(5.5 + 10 * unit)}" y="96.6" font-size="3.2" fill="#8C97A8">10 yd</text>')
    cap = " ".join(x for x in (E(d.title), chip(d.tag), sources(d.sources)) if x)
    return (f'<figure class="map"><svg viewBox="0 0 100 100" role="img" aria-label="{E((d.title + ": " if d.title else "") + words, quote=True)}">'
            f'<rect width="100" height="100" fill="#141920"/>{grid}{"".join(mark_svg(m, unit, role_icons) for m in order)}{bar}</svg>'
            + (f"<figcaption>{cap}</figcaption>" if cap else "") + "</figure>")


def positions(enc: Encounter, role_icons: dict[str, str]) -> str:
    shown = [d for d in enc.positions if d.marks]
    if not shown:
        return ""
    return '<h3>Positions</h3><div class="maps">' + "".join(diagram(d, role_icons) for d in shown) + "</div>"


def abilities(enc: Encounter) -> str:
    if not enc.abilities:
        return ""
    rows = "".join(f'<tr><th scope="row">{E(a.name)}</th><td>{inline(a.text)} {chip(a.tag)}</td></tr>' for a in enc.abilities)
    return f'<h3>Abilities</h3><table class="abil">{rows}</table>'


def damage(enc: Encounter) -> str:
    if not enc.damage_taken:
        return ""
    top = max(s.pct for s in enc.damage_taken) or 1
    rows = "".join(f'<div class="dmg"><span class="n">{E(s.name)}</span><span class="b"><i style="width:{100 * s.pct / top:.0f}%"></i></span>'
                   f'<span class="p">{s.pct:g}%</span></div>' for s in sorted(enc.damage_taken, key=lambda s: -s.pct))
    return f'<h3>Damage taken</h3><div class="dmgs">{rows}</div>'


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
        who.append('<span class="every">Everyone</span>')
    data = (f'data-c="{E(" ".join(t.classes), quote=True)}" data-r="{E(" ".join(t.roles), quote=True)}" '
            f'data-k="{E(t.kind, quote=True)}"')
    return (f'<li class="tip" {data}><span class="who">{"".join(who)}</span><span class="what"><span class="kind">{E(KIND_WORDS.get(t.kind, t.kind.capitalize()))}</span>'
            f"{inline(t.text)} {chip(t.tag)} {sources(t.sources)}</span></li>")


def tips(enc: Encounter, profile_icons: dict, filt: str = "") -> str:
    if not enc.tips:
        return ""
    order = {k: i for i, k in enumerate(KINDS)}
    rows = "".join(tip_row(t, profile_icons) for t in sorted(enc.tips, key=lambda t: order.get(t.kind, 99)))
    return (f'<div class="tiphead"><h3>Tips by class</h3>{filt}</div><ul class="tips">{rows}</ul>'
            '<p class="nomatch" hidden>No tips for the picked classes on this fight yet.</p>')


PREP_KINDS = (("trinket", "Trinkets"), ("potion", "Potions"), ("rune", "Runes and gems"), ("engineering", "Engineering"),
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
    """Packing list: one card per kind of item, each a tick box with how many bosses it was used on and which."""
    n, cards = len(bosses), []
    for kind, word in PREP_KINDS:
        rows = []
        for it in (i for i in sp.items if i.kind == kind):
            every = not it.bosses
            names = [b for b in bosses if b in it.bosses] + [b for b in it.bosses if b not in bosses]
            tick = E(f"{raid.id}|{spec_key(sp)}|{it.name}", quote=True)
            rows.append(f'<li><input type="checkbox" data-t="{tick}" aria-label="{E(it.name, quote=True)}"><span>'
                        f'<span class="nm">{E(it.name)}</span>' + (SWAP if it.swap else "")
                        + ("" if every else f'<span class="bs">{E(", ".join(names))}</span>')
                        + f'</span><span class="cnt{" all" if every else ""}">'
                        + ("Every boss" if every else f"{len(it.bosses)} of {n}" if n else "") + "</span></li>")
        if rows:
            cards.append(f'<section class="pcard"><h4>{word}</h4><ul class="chk">{"".join(rows)}</ul></section>')
    return f'<div class="pcards">{"".join(cards)}</div>'


SWAP = '<span class="swap" title="worn or used on these bosses more than on the others">swap</span>'


def prep_grid(raid: Raid, sp: SpecPrep, bosses: list[str]) -> str:
    """Boss grid: items down the side grouped by kind, bosses across in kill order, a dot where it was used (a swap's
    dot in the swap colour). Above the packing list; hidden on phones, where the list stands alone."""
    head = "<tr><th></th>" + "".join(f'<th scope="col" title="{E(b, quote=True)}"><span>{E(b)}</span></th>' for b in bosses) + "</tr>"
    body = []
    for kind, word in PREP_KINDS:
        its = [i for i in sp.items if i.kind == kind]
        if not its:
            continue
        body.append(f'<tr class="grp"><th colspan="{len(bosses) + 1}" scope="rowgroup">{word}</th></tr>')
        for it in its:
            tick = E(f"{raid.id}|{spec_key(sp)}|{it.name}", quote=True)
            dot = f'<i class="dot{" sw" if it.swap else ""}" title="{E(it.name + (", a swap for this boss" if it.swap else ""), quote=True)}"></i>'
            body.append(f'<tr><th scope="row"><label><input type="checkbox" data-t="{tick}"><span class="nm">{E(it.name)}</span></label></th>'
                        + "".join(f"<td>{dot if not it.bosses or b in it.bosses else ''}</td>" for b in bosses) + "</tr>")
    return f'<div class="gridwrap"><table class="pgrid"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>'


def prep_picker(prep: Prep, profile_icons: dict, classes: dict[str, list[str]]) -> str:
    have = {sp.cls for sp in prep.specs}
    cls = [c for c in classes if c in have] + sorted(have - set(classes))
    cb = "".join(f'<button type="button" data-pc="{E(c, quote=True)}" aria-pressed="false">'
                 f'{icon(profile_icons.get("classes", {}).get(c), c) or E(c)}</button>' for c in cls)
    sb = "".join(f'<button type="button" data-ps="{E(spec_key(sp), quote=True)}" data-pc="{E(sp.cls, quote=True)}" aria-pressed="false">'
                 f'{icon(profile_icons.get("specs", {}).get(spec_key(sp)), spec_words(sp)) or E(spec_words(sp))}</button>'
                 for sp in sorted(prep.specs, key=lambda x: (cls.index(x.cls), x.spec)))
    return f'<div class="pick" role="group" aria-label="Your class and spec"><div class="row">{cb}</div><div class="row specs">{sb}</div></div>'


def prep_view(raid: Raid, nxt: tuple[str, str] | None, profile_icons: dict, classes: dict[str, list[str]]) -> str:
    prep = raid.prep or Prep()
    bosses = [e.name for e in raid.encounters if e.kind == "boss"]
    specs = "".join(
        f'<section class="spec" data-k="{E(spec_key(sp), quote=True)}"><div class="spech">'
        f'{icon(profile_icons.get("specs", {}).get(spec_key(sp)), spec_words(sp))}<b>{E(spec_words(sp))}</b></div>'
        f'<h3 class="bygrid">Boss by boss</h3>{prep_grid(raid, sp, bosses)}<h3>Pack</h3>{prep_pack(raid, sp, bosses)}</section>'
        for sp in prep.specs if sp.items)
    evidence = ('<details class="evidence"><summary>Evidence and sources (' + str(len(prep.notes)) + ")</summary><ul>"
                + "".join(line(n) for n in prep.notes) + "</ul></details>") if prep.notes else ""
    pn = ('<nav class="pn">' + f'<a href="#{E(raid.id, quote=True)}">‹ {E(raid.name)}</a>'
          + (f'<a href="#{E(nxt[0], quote=True)}">{E(nxt[1])} ›</a>' if nxt else "") + "</nav>")
    return (f'<article class="view enc prep" id="{E(prep_id(raid), quote=True)}" data-raid="{E(raid.id, quote=True)}">'
            f'<p class="crumb"><a href="#{E(raid.id, quote=True)}">{E(raid.name)}</a></p><h2>Raid prep</h2>'
            + (prep_picker(prep, profile_icons, classes) + '<p class="pickme">Pick your class and spec to see your list.</p>' + specs
               if specs else '<p class="nomatch">The logs have no prep list for this raid yet. It fills in as kills are logged.</p>')
            + evidence + pn + "</article>")


def encounters_of(raid: Raid) -> list[Encounter]:
    """The raid's encounters, less the sweep's old checklist encounter once the raid has its prep view."""
    return [e for e in raid.encounters if not (raid.prep and e.id == prep_id(raid))]


def encounter_view(raid: Raid, enc: Encounter, prev: tuple[str, str] | None, nxt: tuple[str, str] | None, profile_icons: dict, filt: str = "") -> str:
    roles = profile_icons.get("roles", {})
    evidence = ('<details class="evidence"><summary>Evidence and sources (' + str(len(enc.notes)) + ")</summary><ul>"
                + "".join(line(n) for n in enc.notes) + "</ul></details>") if enc.notes else ""
    pn = ('<nav class="pn">' + (f'<a href="#{prev[0]}">‹ {E(prev[1])}</a>' if prev else "<span></span>")
          + (f'<a href="#{nxt[0]}">{E(nxt[1])} ›</a>' if nxt else "") + "</nav>")
    return (f'<article class="view enc" id="{E(enc.id, quote=True)}" data-raid="{E(raid.id, quote=True)}">'
            f'<p class="crumb"><a href="#{E(raid.id, quote=True)}">{E(raid.name)}</a></p><h2>{E(enc.name)}</h2>'
            + (f'<p class="lede">{inline(enc.summary)}</p>' if enc.summary else "")
            + facts_strip(enc.facts, FACT_WORDS)
            + (f"<h3>The plan</h3>{plan(enc, roles)}" if enc.strategy else "")
            + positions(enc, roles) + tips(enc, profile_icons, filt) + damage(enc) + abilities(enc) + evidence + pn + "</article>")


def raid_view(raid: Raid) -> str:
    size = " · ".join(x for x in (f"{raid.size}-player" if raid.size else "", f"{raid.bosses} bosses" if raid.bosses else "") if x)
    bosses = [e for e in raid.encounters if e.kind == "boss"]
    others = [e for e in encounters_of(raid) if e.kind != "boss"]
    cards = "".join(f'<a class="ecard" href="#{E(e.id, quote=True)}"><b>{E(e.name)}</b>'
                    + (f"<span>{inline(e.summary)}</span>" if e.summary else "") + "</a>" for e in bosses)
    extra = "".join(f'<a class="ecard minor" href="#{E(e.id, quote=True)}"><b>{E(e.name)}</b></a>' for e in others)
    order = ""
    if raid.order:
        order = ("<h3>Order</h3><ol class=\"order\">" + "".join(f"<li>{E(o)}</li>" for o in raid.order) + "</ol>"
                 + (f'<p class="note">{inline(raid.order_note)}</p>' if raid.order_note else ""))
    progress = ('<h3>Progress</h3><ul class="lines">' + "".join(line(p) for p in raid.progress) + "</ul>") if raid.progress else ""
    notes = ('<details class="evidence"><summary>Raid notes (' + str(len(raid.notes)) + ")</summary><ul>"
             + "".join(line(n) for n in raid.notes) + "</ul></details>") if raid.notes else ""
    return (f'<article class="view raid" id="{E(raid.id, quote=True)}" data-raid="{E(raid.id, quote=True)}"><h2>{E(raid.name)}</h2>'
            + (f'<p class="size">{E(size)}</p>' if size else "") + (f'<p class="lede">{inline(raid.summary)}</p>' if raid.summary else "")
            + facts_strip(raid.facts, RAID_FACT_WORDS, rows=True)
            + (f'<a class="ecard prepcard" href="#{E(prep_id(raid), quote=True)}"><b>Raid prep</b><span>Trinkets, potions and engineering for your spec, boss by boss.</span></a>' if raid.prep else "")
            + f'<h3>Encounters</h3><div class="ecards">{cards}{extra}</div>'
            + order + progress + notes + "</article>")


def class_filter(profile_icons: dict, classes: dict[str, list[str]]) -> str:
    """classes = {class: [its roles]} in profile order."""
    cls = "".join(f'<button type="button" data-c="{E(c, quote=True)}" data-roles="{E(" ".join(classes[c]), quote=True)}" aria-pressed="false">{icon(profile_icons.get("classes", {}).get(c), c)}</button>'
                  for c in classes)
    roles = "".join(f'<button type="button" data-r="{r}" aria-pressed="false">{icon(profile_icons.get("roles", {}).get(r), r.capitalize())}</button>'
                    for r in ROLES)
    return f'<div class="filter" role="group" aria-label="Show tips for"><div class="row">{cls}</div><div class="row">{roles}</div></div>'


# ---------------------------------------------------------------- the page

CSS = """
:root{color-scheme:dark;--bg:#0F1318;--panel:#181E26;--panel2:#1E252E;--line:#313B48;--line2:#262E39;--ink:#EAEFF5;--ink2:#C9D1DC;--mute:#8C97A8;--dim:#5D687A;--acc:#38B2A0;--acc2:#5EC3B3}
*{box-sizing:border-box;min-width:0}html{scroll-padding-top:16px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Source Sans 3",system-ui,sans-serif}
a{color:var(--acc2)}a:hover{color:#8FD6CA}
.bar{border-bottom:1px solid var(--line);background:#141920}
.bar .in{max-width:1240px;margin:0 auto;padding:12px 24px;display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}
.bar .home{color:var(--mute);text-decoration:none;font-size:14px}.bar .home:hover{color:var(--ink2)}
.bar .title{font:700 18px Manrope,sans-serif;color:var(--ink)}.bar .upd{margin-left:auto;color:var(--mute);font-size:14px}
.layout{max-width:1240px;margin:0 auto;padding:24px 24px 80px;display:grid;grid-template-columns:240px minmax(0,1fr);gap:40px;align-items:start}
aside{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto;scrollbar-width:thin}
aside .raid{margin:0 0 8px}
aside .rname{display:block;padding:6px 10px;border-radius:8px;color:var(--ink);text-decoration:none;font:700 15px Manrope,sans-serif}
aside .rname:hover{background:var(--panel)}aside .rname.on{color:var(--acc2);background:var(--panel)}
html.js aside .raid:not(.open) ol{display:none}
aside ol{list-style:none;margin:2px 0 10px 10px;padding:0 0 0 10px;border-left:1px solid var(--line2)}
aside ol a{display:block;padding:3px 10px;border-radius:6px;color:var(--mute);text-decoration:none;font-size:14.5px;line-height:1.35}
aside ol a:hover{color:var(--ink);background:var(--panel)}aside ol a.on{color:var(--ink);background:var(--panel2);box-shadow:inset 2px 0 0 var(--acc)}
aside .side-h{font-size:12.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--dim);margin:20px 10px 8px}
.tiphead{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:8px 16px;margin:34px 0 12px}.tiphead h3{margin:0}
.filter{display:flex;flex-wrap:wrap;gap:4px 12px}.filter .row{display:flex;flex-wrap:wrap;gap:3px}
.filter button{all:unset;cursor:pointer;border-radius:7px;padding:2px;line-height:0;border:1px solid transparent;opacity:.55}
.filter button:hover{opacity:1}.filter button[aria-pressed=true]{opacity:1;border-color:var(--acc);background:var(--panel2)}
.filter button:focus-visible{outline:2px solid var(--acc)}
.filter .ic{width:26px;height:26px}
.key{display:grid;gap:6px;margin:4px 10px;font-size:13px;color:var(--mute)}.key .tag{margin-right:6px}
.ic{width:22px;height:22px;border-radius:5px;vertical-align:middle;background:var(--panel2)}
main{max-width:860px}
.js .view{display:none}.js .view.on{display:block}
.view{margin:0 0 64px}
.crumb{margin:0 0 4px;font-size:14px}.crumb a{color:var(--mute);text-decoration:none}.crumb a:hover{color:var(--ink2)}
h2{font:700 clamp(28px,3.6vw,36px)/1.15 Manrope,sans-serif;margin:0 0 6px}
h3{font:700 19px/1.3 Manrope,sans-serif;margin:34px 0 12px}
.size{color:var(--mute);margin:0 0 6px}.lede{font-size:18px;color:var(--ink2);margin:6px 0 18px;max-width:70ch}
.facts{display:flex;flex-wrap:wrap;border:1px solid var(--line);border-radius:12px;overflow:hidden;margin:0 0 8px;background:var(--panel)}
.facts div{flex:1 1 150px;padding:10px 14px;border-left:1px solid var(--line);border-top:1px solid var(--line);margin:-1px 0 0 -1px}
.facts dt{font-size:12.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--mute)}.facts dd{margin:2px 0 0;font-weight:600;color:var(--ink)}
.facts.rows{display:block}.facts.rows div{display:grid;grid-template-columns:9.5em minmax(0,1fr);gap:12px;margin:0;border-left:0;padding:9px 14px}
.facts.rows div:first-child{border-top:0}.facts.rows dt{padding-top:2px}.facts.rows dd{margin:0;font-weight:400;color:var(--ink2)}
.plan{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:12px}
.role{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px 6px}
.role.r-all{grid-column:1/-1;border-color:#2C5A53;background:linear-gradient(180deg,#17302C,var(--panel) 70%)}
.role h4{margin:0 0 8px;font:700 14px Manrope,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--acc2);display:flex;gap:6px;align-items:center}
.role h4 .ic{width:28px;height:28px}
.role ol{margin:0;padding:0;list-style:none;counter-reset:s}
.role li{counter-increment:s;position:relative;padding:0 0 10px 34px;color:var(--ink)}
.role li::before{content:counter(s);position:absolute;left:0;top:1px;width:22px;height:22px;border-radius:50%;background:var(--panel2);border:1px solid var(--line);color:var(--acc2);font:700 12px/20px Manrope,sans-serif;text-align:center}
.r-all li{columns:auto}
.maps{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px}
.map{margin:0;background:var(--panel);border:1px solid var(--line);border-radius:12px;overflow:hidden;max-width:420px}
.map svg{display:block;width:100%;height:auto;font-family:"Source Sans 3",system-ui,sans-serif}
.map figcaption{padding:9px 14px 10px;border-top:1px solid var(--line2);font-weight:600;color:var(--ink2);font-size:15px}
.map figcaption .tag{margin-left:4px}.map figcaption .src{font-weight:400}
.mv{offset-rotate:0deg;animation:mv 3.2s ease-in-out infinite}
@keyframes mv{0%{offset-distance:0%;opacity:0}8%{opacity:1}75%{offset-distance:100%;opacity:1}90%,100%{offset-distance:100%;opacity:0}}
@media(prefers-reduced-motion:reduce){.mv{animation:none;display:none}}
.tips{list-style:none;margin:0;padding:0;border:1px solid var(--line);border-radius:12px;overflow:hidden}
.tip{display:grid;grid-template-columns:72px minmax(0,1fr);gap:12px;padding:11px 14px;background:var(--panel);border-top:1px solid var(--line2)}
.tip:first-child{border-top:0}.tip[hidden]{display:none}
.who{display:flex;flex-wrap:wrap;gap:3px;align-content:flex-start}.who .ic{width:24px;height:24px}
.every{font-size:12.5px;color:var(--mute);text-transform:uppercase;letter-spacing:.05em;padding-top:3px}
.what{color:var(--ink2)}.kind{display:inline-block;font-size:12px;font-weight:600;color:var(--mute);border:1px solid var(--line);border-radius:5px;padding:0 6px;margin-right:8px}
.src{font-size:13.5px;color:var(--mute)}.src a{color:var(--mute)}.src a:hover{color:var(--ink2)}
.nomatch{color:var(--mute);border:1px dashed var(--line);border-radius:12px;padding:14px}
.dmgs{display:grid;gap:6px}.dmg{display:grid;grid-template-columns:minmax(0,12em) minmax(0,1fr) 3.5em;gap:12px;align-items:center;font-size:15px}
.dmg .b{height:10px;background:var(--line2);border-radius:5px;overflow:hidden}.dmg .b i{display:block;height:100%;background:#E0A448;border-radius:5px}
.dmg .p{text-align:right;color:var(--mute)}
.abil{border-collapse:collapse;width:100%;font-size:15px}.abil th{text-align:left;vertical-align:top;padding:8px 14px 8px 0;white-space:nowrap;font-weight:600;color:var(--ink)}
.abil td{padding:8px 0;color:var(--ink2);border-top:1px solid var(--line2)}.abil th{border-top:1px solid var(--line2)}
.evidence{margin:34px 0 0;border:1px solid var(--line);border-radius:12px;background:var(--panel);padding:12px 16px}
.evidence summary{cursor:pointer;font:700 15px Manrope,sans-serif;color:var(--ink2)}
.evidence ul,.lines{margin:10px 0 4px;padding-left:18px;color:var(--ink2)}.evidence li,.lines li{margin:0 0 8px}
.tag{display:inline-block;font:600 11.5px/1 "Source Sans 3",sans-serif;padding:3px 6px 4px;border-radius:5px;color:#0F1318;white-space:nowrap;vertical-align:1px}
.live{background:#7CCB8F}.confirmed{background:#6FA8DC}.reported{background:#E0A448}.pre{background:#C9A4FF}.inf{background:#5D687A;color:#EAEFF5}
.ecards{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px}
.ecard{display:block;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 14px;text-decoration:none;color:var(--ink2);font-size:14.5px}
.ecard b{display:block;color:var(--ink);font:700 16px Manrope,sans-serif;margin:0 0 4px}.ecard:hover{border-color:var(--acc)}
.ecard.minor{background:transparent}
.order{columns:2;padding-left:22px;color:var(--ink2)}.note{color:var(--mute);font-size:14px}
.pn{display:flex;justify-content:space-between;gap:12px;margin:34px 0 0;border-top:1px solid var(--line);padding-top:14px}
.pn a{text-decoration:none;font-weight:600}
.prepcard{margin:14px 0 0;border-color:#2C5A53;background:linear-gradient(180deg,#17302C,var(--panel) 80%)}.prepcard b{color:var(--acc2)}
aside li.prep a{color:var(--acc2);font-weight:600;margin:0 0 6px}
.pick{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;margin:18px 0 22px;padding:10px 12px;background:var(--panel);border:1px solid var(--line);border-radius:12px}
.pick .row{display:flex;gap:3px;flex-wrap:wrap}.pick .specs{padding-left:18px;border-left:1px solid var(--line)}
.js .pick .specs:not(:has(button:not([hidden]))){display:none}
.pick button{all:unset;cursor:pointer;border-radius:8px;padding:2px;line-height:0;border:1px solid transparent;opacity:.5}
.pick button:hover{opacity:1}.pick button[aria-pressed=true]{opacity:1;border-color:var(--acc);background:var(--panel2)}
.pick button:focus-visible{outline:2px solid var(--acc)}.pick button[hidden]{display:none}
.pick .ic{width:30px;height:30px}.pick .specs .ic{width:36px;height:36px}
.pickme{color:var(--mute);border:1px dashed var(--line);border-radius:12px;padding:14px}.pickme[hidden]{display:none}
.js .spec{display:none}.js .spec.on{display:block}.spec{margin:0 0 28px}
.spech{display:flex;align-items:center;gap:12px;margin:0 0 4px}.spech .ic{width:44px;height:44px;border-radius:9px}.spech b{font:700 24px Manrope,sans-serif}
.spec h3{margin:22px 0 10px}
.pcards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:12px;align-items:start}
.pcard{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 16px 6px}
.pcard h4{margin:0 0 6px;font:700 13px Manrope,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--acc2)}
.chk{list-style:none;margin:0;padding:0}.chk li{display:grid;grid-template-columns:22px minmax(0,1fr) auto;gap:10px;padding:8px 0;border-top:1px solid var(--line2);align-items:start}
.chk li:first-child{border-top:0}.chk input{width:18px;height:18px;margin:3px 0 0;accent-color:var(--acc);cursor:pointer}
.chk input:checked+span .nm{color:var(--mute);text-decoration:line-through}
.chk .nm{font-weight:600;color:var(--ink)}.chk .bs{display:block;font-size:13.5px;color:var(--mute)}
.chk .cnt{font-size:13.5px;color:var(--mute);white-space:nowrap;padding-top:2px}.chk .all{color:var(--acc2);font-weight:600}
.swap{display:inline-block;font:600 11.5px/1 "Source Sans 3",sans-serif;padding:3px 6px 4px;border-radius:5px;background:#E0A448;color:#0F1318;margin-left:6px;vertical-align:1px}
.gridwrap{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.pgrid{border-collapse:collapse;width:100%;font-size:14.5px}
.pgrid th,.pgrid td{padding:6px 4px;border-top:1px solid var(--line2);text-align:center}
.pgrid thead th{border-top:0;height:150px;vertical-align:bottom;padding-bottom:8px}
.pgrid thead th span{writing-mode:vertical-rl;transform:rotate(180deg);font-weight:600;color:var(--ink2);font-size:13px;white-space:nowrap}
.pgrid tbody th{text-align:left;padding-left:14px;font-weight:600;color:var(--ink);white-space:nowrap}
.pgrid label{display:flex;gap:10px;align-items:center;cursor:pointer}.pgrid input{width:16px;height:16px;margin:0;accent-color:var(--acc);cursor:pointer}
.pgrid input:checked+.nm{color:var(--mute);text-decoration:line-through}
.pgrid tr.grp th{padding:10px 14px 4px;font:700 12.5px Manrope,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--acc2);background:var(--panel2)}
.pgrid td:nth-child(even){background:rgba(255,255,255,.015)}
.dot{display:inline-block;width:12px;height:12px;border-radius:50%;background:var(--acc);vertical-align:middle}.dot.sw{background:#E0A448}
@media(max-width:700px){.spec .gridwrap,.spec .bygrid{display:none}}
.mbar{display:none}
@media(max-width:920px){.layout{display:block;padding:16px 16px 64px}aside{display:none}
.mbar{display:grid;gap:8px;position:sticky;top:0;z-index:3;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px}
.mbar select{width:100%;background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:600 15px "Source Sans 3",sans-serif}
.plan{grid-template-columns:1fr}.order{columns:1}}
@media(max-width:560px){.facts.rows div{grid-template-columns:1fr;gap:0}.pick .specs{padding-left:0;border-left:0}.tip{grid-template-columns:1fr}.dmg{grid-template-columns:minmax(0,1fr) 3em}.dmg .b{grid-column:1/-1;grid-row:2}}
"""

# The page's one script. Views: the hash picks one raid or encounter view (else the first raid); the sidebar and the
# phone picker follow it. Filter: class and role buttons (several may be on) hide the tips for nobody picked; a tip for
# everyone always shows; the choice is kept in localStorage so it holds across encounters and visits.
JS = """(()=>{document.documentElement.classList.add('js');
const views=[...document.querySelectorAll('.view')],side=[...document.querySelectorAll('aside ol a')],sel=document.querySelector('.mbar select');
const show=()=>{const id=decodeURIComponent(location.hash.slice(1));const v=views.find(x=>x.id===id)||views[0];if(!v)return;
for(const x of views)x.classList.toggle('on',x===v);
for(const a of side)a.classList.toggle('on',a.getAttribute('href').slice(1)===v.id);
for(const r of document.querySelectorAll('aside .raid')){const on=r.dataset.raid===v.dataset.raid;r.querySelector('.rname').classList.toggle('on',on);r.classList.toggle('open',on)}
if(sel)sel.value=v.id;if(id)setTimeout(()=>scrollTo(0,0))};
addEventListener('hashchange',show);show();addEventListener('load',()=>{if(location.hash)scrollTo(0,0)});
if(sel)sel.addEventListener('change',()=>{location.hash=sel.value});
let pick;try{pick=JSON.parse(localStorage.getItem('guide.pick')||'{}')}catch(e){pick={}}
pick.c=Array.isArray(pick.c)?pick.c:[];pick.r=Array.isArray(pick.r)?pick.r:[];
const bts=[...document.querySelectorAll('.filter button')],croles={};
for(const b of bts)if(b.dataset.c)croles[b.dataset.c]=(b.dataset.roles||'').split(' ');
const apply=()=>{for(const b of bts)b.setAttribute('aria-pressed',String(b.dataset.c?pick.c.includes(b.dataset.c):pick.r.includes(b.dataset.r)));
const any=pick.c.length+pick.r.length,roles=new Set(pick.r);for(const c of pick.c)for(const r of croles[c]||[])roles.add(r);
for(const ul of document.querySelectorAll('.tips')){let n=0;for(const t of ul.children){const c=t.dataset.c?t.dataset.c.split(' '):[],r=t.dataset.r?t.dataset.r.split(' '):[];
const ok=!any||(!c.length&&!r.length)||(c.length?c.some(x=>pick.c.includes(x))||(!pick.c.length&&r.some(x=>roles.has(x))):r.some(x=>roles.has(x)));
t.hidden=!ok;if(ok)n++}const nm=ul.nextElementSibling;if(nm)nm.hidden=n>0}
try{localStorage.setItem('guide.pick',JSON.stringify(pick))}catch(e){}};
for(const b of bts)b.addEventListener('click',()=>{const k=b.dataset.c?'c':'r',v=b.dataset.c||b.dataset.r,l=pick[k],i=l.indexOf(v);if(i<0)l.push(v);else l.splice(i,1);apply()});
apply();
let ps;try{ps=JSON.parse(localStorage.getItem('guide.spec')||'{}')}catch(e){ps={}}
let tk;try{tk=JSON.parse(localStorage.getItem('guide.packed')||'{}')}catch(e){tk={}}
if(!ps.c&&pick.c.length===1)ps.c=pick.c[0];
const pcb=[...document.querySelectorAll('.pick [data-pc]:not([data-ps])')],psb=[...document.querySelectorAll('.pick [data-ps]')];
const papply=()=>{for(const b of pcb)b.setAttribute('aria-pressed',String(b.dataset.pc===ps.c));
for(const b of psb){b.hidden=b.dataset.pc!==ps.c;b.setAttribute('aria-pressed',String(b.dataset.ps===ps.s))}
for(const v of document.querySelectorAll('.view.prep')){let on=false;for(const x of v.querySelectorAll('.spec')){const m=x.dataset.k===ps.s;x.classList.toggle('on',m);on=on||m}
const p=v.querySelector('.pickme');if(p)p.hidden=on}
try{localStorage.setItem('guide.spec',JSON.stringify(ps))}catch(e){}};
for(const b of pcb)b.addEventListener('click',()=>{if(ps.c!==b.dataset.pc){ps.c=b.dataset.pc;const own=psb.filter(x=>x.dataset.pc===ps.c);ps.s=own.length===1?own[0].dataset.ps:(own.find(x=>x.dataset.ps===ps.s)||{dataset:{}}).dataset.ps}papply()});
for(const b of psb)b.addEventListener('click',()=>{ps.s=b.dataset.ps;papply()});
for(const c of document.querySelectorAll('.chk input')){c.checked=!!tk[c.dataset.t];c.addEventListener('change',()=>{if(c.checked)tk[c.dataset.t]=1;else delete tk[c.dataset.t];
for(const o of document.querySelectorAll('.chk input'))if(o!==c&&o.dataset.t===c.dataset.t)o.checked=c.checked;try{localStorage.setItem('guide.packed',JSON.stringify(tk))}catch(e){}})}
papply()})();"""

SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
CSP = ("default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       f"script-src '{SCRIPT_HASH}'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def page(guide: Guide, profile_icons: dict, classes: dict[str, list[str]], home: str = "/", home_label: str = "Home") -> str:
    side, opts, views = [], [], []
    filt = class_filter(profile_icons, classes)
    for raid in guide.raids:
        seq = encounters_of(raid)
        pid = E(prep_id(raid), quote=True)
        side.append(f'<div class="raid" data-raid="{E(raid.id, quote=True)}"><a class="rname" href="#{E(raid.id, quote=True)}">{E(raid.name)}</a><ol>'
                    + (f'<li class="prep"><a href="#{pid}">Raid prep</a></li>' if raid.prep else "")
                    + "".join(f'<li><a href="#{E(e.id, quote=True)}">{E(e.name)}</a></li>' for e in seq) + "</ol></div>")
        opts.append(f'<optgroup label="{E(raid.name, quote=True)}"><option value="{E(raid.id, quote=True)}">{E(raid.name)}: overview</option>'
                    + (f'<option value="{pid}">{E(raid.name)}: raid prep</option>' if raid.prep else "")
                    + "".join(f'<option value="{E(e.id, quote=True)}">{E(e.name)}</option>' for e in seq) + "</optgroup>")
        views.append(raid_view(raid))
        if raid.prep:
            views.append(prep_view(raid, (seq[0].id, seq[0].name) if seq else None, profile_icons, classes))
        for i, e in enumerate(seq):
            prev = (seq[i - 1].id, seq[i - 1].name) if i else ((prep_id(raid), "Raid prep") if raid.prep else (raid.id, raid.name))
            nxt = (seq[i + 1].id, seq[i + 1].name) if i + 1 < len(seq) else None
            views.append(encounter_view(raid, e, prev, nxt, profile_icons, filt))
    key = "".join(f"<span>{chip(t)}{E(w)}</span>" for t, w in TAG_WORDS.items())
    names = ", ".join(r.name for r in guide.raids)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{E(guide.title)}</title><meta name="description" content="{E("Boss plans, abilities and class tips for " + names + ".", quote=True)}">'
            '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Manrope:wght@700&family=Source+Sans+3:wght@400;600&display=swap">'
            f"<style>{CSS}</style></head><body>"
            f'<header class="bar"><div class="in"><a class="home" href="{E(home, quote=True)}">{E(home_label)}</a><span class="title">{E(guide.title)}</span>'
            + (f'<span class="upd">Updated {E(guide.updated)}</span>' if guide.updated else "") + "</div></header>"
            + f'<div class="mbar"><select aria-label="Encounter">{"".join(opts)}</select></div>'
            + f'<div class="layout"><aside aria-label="Raids and encounters">{"".join(side)}'
            + f'<p class="side-h">Sources</p><div class="key">{key}<span>{chip("inferred")}worked out, no source yet</span></div></aside>'
            + f'<main>{"".join(views)}</main></div><script>{JS}</script></body></html>')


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
        g = parse(path.read_text(encoding="utf-8")[:MAX_BYTES * 2])
    except (yaml.YAMLError, ValidationError) as e:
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
    def __init__(self, url: str):
        self.url, self.guide, self.at, self.task = url, None, 0.0, None

    async def fetch(self) -> None:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=8, follow_redirects=True) as hc:
                r = await hc.get(self.url)
            if r.status_code == 200 and r.text.strip():
                self.guide = await asyncio.to_thread(parse, r.text[:MAX_BYTES * 2])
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
    if url:
        g = await _remote.setdefault(url, Remote(url)).get()
        if g is not None:
            return g
    return await asyncio.to_thread(from_file, profile_root)
