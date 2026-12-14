"""The public boss notes (GET /strats): profiles/<game>/boss_notes.md, the hourly sweep's cumulative raid notes, read and
rendered for anyone, no login. Foreign reference data (written from public guides and logs), so it lives with the
profile, never in the data repo.

The file's shape is the sweep's contract (keep it stable on both sides):
    # Title
    intro lines (one paragraph each; "Last sweep: …" is lifted into the header)
    ## <Raid>                    raid notes (lines, and "- " bullets)
    ### <Boss>                   "- **Plan.** …" first, "- **Type:** …" next, then the tagged facts
    ## Sources already read      a two-column table; only rows whose first cell is a date are shown
Tags: **[live]** **[confirmed]** **[reported]** **[pre-launch]** become chips.

Rendering is a small reader of that shape, not a Markdown engine: every line is HTML-escaped first, and the only markup
put back is bold, italic, a tag chip and an http(s) link, so nothing in the file can inject HTML.

Where the text comes from (`current`): `OIBOT_BOSS_NOTES_URL` when set (the raw file on the branch the sweep pushes to;
read at most every REFRESH_S, in the background, the last good copy kept), else the checkout's file, re-read when its
mtime changes. So a `git pull` alone, or a push to that branch, updates the page with no restart."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .site_head import ICON_LINKS

log = logging.getLogger(__name__)

FILE = "boss_notes.md"
URL_ENV = "OIBOT_BOSS_NOTES_URL"
REFRESH_S = 600
MAX_BYTES = 1_000_000
TAGS = {"live": "live", "confirmed": "confirmed", "reported": "reported", "pre-launch": "pre"}
TAG_WORDS = {"live": "seen in logs or play", "confirmed": "two or more sources", "reported": "one source",
             "pre-launch": "client data or a guess"}
SOURCES_HEADING = "sources"


@dataclass
class Boss:
    name: str
    slug: str
    plan: list[str] = field(default_factory=list)
    kind: list[str] = field(default_factory=list)  # "**Type:**" lines
    facts: list[str] = field(default_factory=list)


@dataclass
class Raid:
    name: str
    slug: str
    notes: list[str] = field(default_factory=list)  # paragraphs and bullets before the first boss
    bosses: list[Boss] = field(default_factory=list)


@dataclass
class Notes:
    title: str = "Raid boss notes"
    intro: list[str] = field(default_factory=list)
    updated: str | None = None
    raids: list[Raid] = field(default_factory=list)
    sources: list[tuple[str, str]] = field(default_factory=list)


def slug(text: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"
    s, n = base, 2
    while s in taken:
        s, n = f"{base}-{n}", n + 1
    taken.add(s)
    return s


def _blocks(lines: list[str]) -> list[str]:
    """Lines → blocks: a '- ' bullet takes the indented or plain lines under it until a blank line or the next bullet;
    any other non-empty line is a paragraph of its own (the file puts one fact per line)."""
    out: list[str] = []
    in_bullet = False
    for raw in lines:
        line = raw.rstrip()
        if not line.strip() or line.strip() == "---":
            in_bullet = False
            continue
        if line.startswith("- "):
            out.append(line)
            in_bullet = True
        elif in_bullet and raw.startswith((" ", "\t")):
            out[-1] += " " + line.strip()
        else:
            out.append(line.strip())
            in_bullet = False
    return out


def _bullet(b: str) -> str:
    return b[2:].strip() if b.startswith("- ") else b


def parse(md: str) -> Notes:
    notes = Notes()
    taken: set[str] = set()
    sections: list[tuple[int, str, list[str]]] = [(1, "", [])]
    for line in md.splitlines():
        m = re.match(r"^(#{1,3}) (.+?)\s*$", line)
        if m:
            sections.append((len(m.group(1)), m.group(2), []))
        else:
            sections[-1][2].append(line)
    raid: Raid | None = None
    in_sources = False
    for level, heading, lines in sections:
        if level == 1:
            if heading:
                notes.title = heading
            for b in _blocks(lines):
                m = re.match(r"^Last sweep:\s*(.+)$", b)
                if m:
                    notes.updated = m.group(1).strip()
                else:
                    notes.intro.append(_bullet(b))
        elif level == 2:
            in_sources = heading.lower().startswith(SOURCES_HEADING)
            if in_sources:
                for row in lines:
                    cells = [c.strip() for c in row.strip().strip("|").split("|")]
                    if len(cells) >= 2 and re.match(r"^\d", cells[0]):
                        notes.sources.append((cells[0], " | ".join(cells[1:])))
                raid = None
                continue
            raid = Raid(heading, slug(heading, taken), notes=_blocks(lines))
            notes.raids.append(raid)
        elif level == 3 and not in_sources:
            if raid is None:
                raid = Raid("Notes", slug("notes", taken))
                notes.raids.append(raid)
            boss = Boss(heading, slug(heading, taken))
            for b in _blocks(lines):
                t = _bullet(b)
                if re.match(r"^\*\*Plan\.?\*\*", t):
                    boss.plan.append(re.sub(r"^\*\*Plan\.?\*\*\s*", "", t))
                elif re.match(r"^\*\*Types?:\*\*", t):
                    boss.kind.append(re.sub(r"^\*\*Types?:\*\*\s*", "", t))
                else:
                    boss.facts.append(t)
            raid.bosses.append(boss)
    return notes


_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_BARE = re.compile(r"(?<![\"=>])\bhttps?://[^\s<)]+")
_TAG = re.compile(r"\*\*\[(" + "|".join(re.escape(t) for t in TAGS) + r")\]\*\*")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITAL = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")


def chip(tag: str) -> str:
    return f'<span class="tag {TAGS[tag]}" title="{html.escape(TAG_WORDS[tag], quote=True)}">{html.escape(tag)}</span>'


def inline(text: str, bare_links: bool = False) -> str:
    """One line of the file → safe HTML: escaped, then bold / italic / tag chips / http(s) links put back."""
    s = html.escape(text, quote=True)
    links: list[str] = []

    def keep(text: str, url: str) -> str:
        links.append(f'<a href="{url}" rel="noopener nofollow">{text}</a>')
        return f"\x00{len(links) - 1}\x00"

    s = _LINK.sub(lambda m: keep(m.group(1), m.group(2)), s)
    if bare_links:
        s = _BARE.sub(lambda m: keep(re.sub(r"^https?://(www\.)?", "", m.group(0)).rstrip("/"), m.group(0)), s)
    s = _TAG.sub(lambda m: chip(m.group(1)), s)
    s = _BOLD.sub(r"<b>\1</b>", s)
    s = _ITAL.sub(r"<i>\1</i>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: links[int(m.group(1))], s)


def tag_counts(raid: Raid) -> dict[str, int]:
    text = " ".join(raid.notes + [x for b in raid.bosses for x in b.plan + b.kind + b.facts])
    return {t: len(re.findall(r"\*\*\[" + re.escape(t) + r"\]\*\*", text)) for t in TAGS}


# ---------------------------------------------------------------- the page

CSS = """
:root{color-scheme:dark}*{box-sizing:border-box;min-width:0}html{scroll-padding-top:16px}
body{margin:0;background:#0F1318;color:#EAEFF5;font:16px/1.55 "Source Sans 3",system-ui,sans-serif}
a{color:#5EC3B3}a:hover{color:#8FD6CA}
.top{border-bottom:1px solid #313B48;background:#141920}
.shell{max-width:1180px;margin:0 auto;padding:0 24px}
header .shell{padding-top:28px;padding-bottom:22px}
.brand{margin:0 0 14px;font-size:14px}.brand a{color:#8C97A8;text-decoration:none}.brand a:hover{color:#C9D1DC}
h1{font:700 clamp(28px,4vw,36px)/1.15 Manrope,sans-serif;margin:0 0 6px}
.sub{color:#8C97A8;margin:0 0 18px}
.raidrows{display:grid;gap:8px;margin:0 0 16px;max-width:760px}
.raidrow{display:grid;grid-template-columns:minmax(0,12em) minmax(0,1fr) 2.5em;gap:14px;align-items:center;color:#C9D1DC;text-decoration:none}
.raidrow:hover{color:#EAEFF5}.raidrow b{font-weight:600}.raidrow em{font-style:normal;text-align:right;color:#8C97A8;font-size:14px}
.bar{display:flex;height:10px;border-radius:5px;overflow:hidden;background:#262E39}.bar i{display:block;height:100%}
.key{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:13.5px;color:#8C97A8;align-items:center}
.key button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:6px;border-radius:6px;padding:2px 4px 2px 0}
.key button:focus-visible{outline:2px solid #38B2A0}
.key button[aria-pressed=false]{opacity:.45}.key button[aria-pressed=false] .tag{text-decoration:line-through}
.tag{display:inline-block;font:600 12px/1 "Source Sans 3",sans-serif;padding:3px 7px 4px;border-radius:5px;color:#0F1318;white-space:nowrap;vertical-align:1px}
.live,.bar .live{background:#7CCB8F}.confirmed,.bar .confirmed{background:#6FA8DC}.reported,.bar .reported{background:#E0A448}.pre,.bar .pre{background:#C9A4FF}
.layout{display:grid;grid-template-columns:250px minmax(0,1fr);gap:40px;align-items:start;padding-top:28px;padding-bottom:80px}
aside{position:sticky;top:16px;max-height:calc(100vh - 32px);overflow:auto;padding-right:4px;scrollbar-width:thin}
aside .raid{margin:0 0 6px}
aside .rname{display:flex;justify-content:space-between;align-items:baseline;gap:8px;padding:6px 10px;border-radius:8px;color:#EAEFF5;text-decoration:none;font:700 15px Manrope,sans-serif}
aside .rname small{font:400 13px "Source Sans 3",sans-serif;color:#8C97A8}
aside .rname:hover{background:#181E26}
aside ol{list-style:none;margin:2px 0 10px;padding:0 0 0 10px;border-left:1px solid #262E39;margin-left:10px;display:none}
aside .raid.open ol{display:block}
aside ol a{display:block;padding:3px 10px;border-radius:6px;color:#8C97A8;text-decoration:none;font-size:14.5px;line-height:1.35}
aside ol a:hover{color:#EAEFF5;background:#181E26}
aside a.on{color:#EAEFF5}aside ol a.on{background:#1E252E;box-shadow:inset 2px 0 0 #38B2A0}
aside .raid.on>.rname{color:#5EC3B3}
.content{max-width:780px}
h2{font:700 26px/1.2 Manrope,sans-serif;margin:0 0 4px;scroll-margin-top:16px}
.raidsec{margin:0 0 56px}.raidsec>.size{color:#8C97A8;margin:0 0 14px}
.raidnotes{margin:0 0 18px}.raidnotes p,.raidnotes li{color:#C9D1DC;margin:0 0 8px}.raidnotes ul{padding-left:18px;margin:0}
.jump{display:none;flex-wrap:wrap;gap:6px;margin:0 0 18px}
.jump a{font-size:14px;color:#C9D1DC;text-decoration:none;border:1px solid #313B48;border-radius:999px;padding:3px 11px;background:#181E26}
.boss{background:#181E26;border:1px solid #313B48;border-radius:12px;padding:20px 22px;margin:0 0 14px;scroll-margin-top:16px}
.bhead{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:0 0 4px}
.boss h3{font:700 19px/1.25 Manrope,sans-serif;margin:0}
.bhead a{color:#5D687A;text-decoration:none;font-size:14px}.bhead a:hover{color:#8C97A8}
.kind{color:#8C97A8;font-size:14.5px;margin:0 0 10px}
.plan{border-left:3px solid #38B2A0;background:#1E252E;border-radius:0 8px 8px 0;padding:12px 14px;margin:10px 0 12px;color:#EAEFF5}
.plan p{margin:0}.plan p+p{margin-top:8px}.plan .lead{color:#5EC3B3}
.facts{margin:0;padding-left:18px}.facts li{color:#C9D1DC;margin:0 0 7px}.facts li::marker{color:#5D687A}
.hide-live .facts li[data-t~=live],.hide-confirmed .facts li[data-t~=confirmed],.hide-reported .facts li[data-t~=reported],.hide-pre .facts li[data-t~=pre]{display:none}
details{margin:8px 0 0;border-top:1px solid #313B48;padding-top:16px}
summary{cursor:pointer;font:700 18px Manrope,sans-serif}
table{border-collapse:collapse;width:100%;font-size:14px;margin-top:12px}
td{text-align:left;padding:6px 8px;border-bottom:1px solid #262E39;vertical-align:top;color:#C9D1DC}
td:first-child{white-space:nowrap;color:#8C97A8}td a{overflow-wrap:anywhere}
.foot{color:#8C97A8;font-size:14px;margin-top:32px}.foot a{color:#8C97A8}
.mbar{display:none}
@media(max-width:900px){
.shell{padding:0 16px}.layout{display:block;padding-top:0}aside{display:none}
.mbar{display:block;position:sticky;top:0;z-index:3;background:#0F1318;border-bottom:1px solid #313B48;padding:10px 16px}
.mbar .chips{display:flex;gap:8px;overflow-x:auto}
.mbar select{width:100%;margin-top:8px;background:#181E26;color:#EAEFF5;border:1px solid #313B48;border-radius:8px;padding:8px 10px;font:600 15px "Source Sans 3",sans-serif}
.mbar a{flex:none;color:#C9D1DC;text-decoration:none;font-weight:600;font-size:15px;padding:4px 10px;border-radius:999px;border:1px solid #313B48}
.mbar a.on{border-color:#38B2A0;color:#EAEFF5}
.raidsec:first-child{padding-top:24px}h2,.boss{scroll-margin-top:118px}.jump{display:flex}}
@media(max-width:600px){.raidrow{grid-template-columns:minmax(0,1fr) 2.5em}.raidrow .bar{grid-column:1/-1;grid-row:2}.boss{padding:16px}}
"""

# The page's one script: the sidebar and the phone bar follow the scroll (the boss and raid in view are marked, that
# raid's boss list opens), and the tag chips in the header show or hide the facts carrying that tag.
JS = """(()=>{const links=[...document.querySelectorAll('aside a[href^="#"],.mbar a')];
const secs=[...document.querySelectorAll('.boss,.raidsec')];let cur=null;
const bar=document.querySelector('.mbar');const mark=()=>{const lim=(bar&&bar.offsetHeight||0)+60;let boss=null,raid=null;for(const s of secs){if(s.getBoundingClientRect().top<lim){if(s.classList.contains('raidsec')){raid=s;boss=null}else boss=s}}
raid=raid||secs.find(s=>s.classList.contains('raidsec'));const key=(boss||raid||secs[0]).id+'|'+(raid?raid.id:'');if(key===cur)return;cur=key;
for(const a of links){const id=a.getAttribute('href').slice(1);a.classList.toggle('on',id===(boss&&boss.id)||(a.closest('.mbar')&&raid&&id===raid.id))}
for(const r of document.querySelectorAll('aside .raid')){const on=raid&&r.dataset.raid===raid.id;r.classList.toggle('on',!!on);r.classList.toggle('open',!!on)}
const m=document.querySelector('.mbar a.on');if(m)m.parentElement.scrollLeft=m.offsetLeft-16;
if(sel)sel.value=boss?boss.id:''};const sel=document.querySelector('.mbar select');
if(sel)sel.addEventListener('change',()=>{if(sel.value)location.hash=sel.value});
addEventListener('scroll',mark,{passive:true});mark();
for(const b of document.querySelectorAll('.key button')){b.addEventListener('click',()=>{const on=b.getAttribute('aria-pressed')!=='true';
b.setAttribute('aria-pressed',String(on));document.body.classList.toggle('hide-'+b.dataset.t,!on)})}})();"""

SCRIPT_HASH = "sha256-" + base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
CSP = ("default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       f"script-src '{SCRIPT_HASH}'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

HEAD = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>{title}</title><meta name="description" content="{desc}">' + ICON_LINKS + '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Manrope:wght@700'
        '&family=Source+Sans+3:wght@400;600&display=swap"><style>' + CSS + "</style></head><body>")


def split_name(name: str) -> tuple[str, str]:
    """'Hyjal Summit (20-player, 13 bosses)' → ('Hyjal Summit', '20-player, 13 bosses')."""
    m = re.match(r"^(.*?)\s*\((.+)\)\s*$", name)
    return (m.group(1), m.group(2)) if m else (name, "")


def tags_of(text: str) -> str:
    return " ".join(TAGS[t] for t in TAGS if f"**[{t}]**" in text)


def raid_row(r: Raid) -> str:
    k = tag_counts(r)
    tot = sum(k.values())
    bars = "".join(f'<i class="{TAGS[t]}" style="width:{100 * n / tot:.1f}%" title="{n} {html.escape(t)}"></i>' for t, n in k.items() if n) if tot else ""
    return (f'<a class="raidrow" href="#{r.slug}"><b>{html.escape(split_name(r.name)[0])}</b><span class="bar">{bars}</span>'
            f"<em>{tot}</em></a>")


def raid_notes(r: Raid) -> str:
    paras = "".join(f"<p>{inline(b)}</p>" for b in r.notes if not b.startswith("- "))
    bullets = [b for b in r.notes if b.startswith("- ")]
    lst = ("<ul class=\"facts\">" + "".join(f'<li data-t="{tags_of(b)}">{inline(_bullet(b))}</li>' for b in bullets) + "</ul>") if bullets else ""
    return f'<div class="raidnotes">{paras}{lst}</div>' if paras or lst else ""


def boss_card(b: Boss) -> str:
    plan = ('<div class="plan">' + "".join(f"<p>{'<b class=lead>Plan.</b> ' if i == 0 else ''}{inline(p)}</p>" for i, p in enumerate(b.plan)) + "</div>") if b.plan else ""
    kind = "".join(f'<p class="kind"><b>Type:</b> {inline(k)}</p>' for k in b.kind)
    facts = ('<ul class="facts">' + "".join(f'<li data-t="{tags_of(f)}">{inline(f)}</li>' for f in b.facts) + "</ul>") if b.facts else ""
    return (f'<section class="boss" id="{b.slug}"><div class="bhead"><h3>{html.escape(b.name)}</h3>'
            f'<a href="#{b.slug}" aria-label="Link to {html.escape(b.name, quote=True)}">#</a></div>{kind}{plan}{facts}</section>')


def page(notes: Notes, home: str = "/", home_label: str = "Home") -> str:
    names = [split_name(r.name) for r in notes.raids]
    sub = " · ".join(x for x in (", ".join(n for n, _ in names), f"Updated {notes.updated}" if notes.updated else "") if x)
    key = "".join(f'<button type="button" aria-pressed="true" data-t="{TAGS[t]}">{chip(t)}{html.escape(w)}</button>' for t, w in TAG_WORDS.items())
    side, mbar, opts, body = [], [], [], []
    for r, (name, size) in zip(notes.raids, names, strict=True):
        bosses = "".join(f'<li><a href="#{b.slug}">{html.escape(b.name)}</a></li>' for b in r.bosses)
        side.append(f'<div class="raid" data-raid="{r.slug}"><a class="rname" href="#{r.slug}">{html.escape(name)}'
                    + "</a>" + (f"<ol>{bosses}</ol>" if bosses else "") + "</div>")
        mbar.append(f'<a href="#{r.slug}">{html.escape(name)}</a>')
        if r.bosses:
            opts.append(f'<optgroup label="{html.escape(name, quote=True)}">'
                        + "".join(f'<option value="{b.slug}">{html.escape(b.name)}</option>' for b in r.bosses) + "</optgroup>")
        jump = ('<div class="jump">' + "".join(f'<a href="#{b.slug}">{html.escape(b.name)}</a>' for b in r.bosses) + "</div>") if len(r.bosses) > 1 else ""
        body.append(f'<section class="raidsec" id="{r.slug}"><h2>{html.escape(name)}</h2>' + (f'<p class="size">{html.escape(size)}</p>' if size else "")
                    + raid_notes(r) + jump + "".join(boss_card(b) for b in r.bosses) + "</section>")
    if notes.sources:
        rows = "".join(f"<tr><td>{html.escape(w)}</td><td>{inline(s, bare_links=True)}</td></tr>" for w, s in notes.sources)
        body.append(f"<details><summary>Sources ({len(notes.sources)})</summary><table>{rows}</table></details>")
    body.append(f'<p class="foot"><a href="{html.escape(home, quote=True)}">{html.escape(home_label)}</a></p>')
    desc = "Raid boss plans and notes for " + ", ".join(n for n, _ in names) + "." if names else notes.title
    return (HEAD.replace("{title}", html.escape(notes.title)).replace("{desc}", html.escape(desc, quote=True))
            + f'<header class="top"><div class="shell"><div class="brand"><a href="{html.escape(home, quote=True)}">{html.escape(home_label)}</a></div>'
            + f"<h1>{html.escape(notes.title)}</h1>" + (f'<p class="sub">{html.escape(sub)}</p>' if sub else "")
            + '<div class="raidrows">' + "".join(raid_row(r) for r in notes.raids) + "</div>"
            + f'<div class="key">{key}</div></div></header>'
            + (f'<nav class="mbar" aria-label="Raids"><div class="chips">{"".join(mbar)}</div>'
               + (f'<select aria-label="Boss"><option value="">Pick a boss</option>{"".join(opts)}</select>' if opts else "") + "</nav>" if mbar else "")
            + f'<div class="shell layout"><aside aria-label="Raids and bosses">{"".join(side)}</aside>'
            + '<main class="content">' + "".join(body) + f"</main></div><script>{JS}</script></body></html>")


def empty_page(home: str = "/") -> str:
    return (HEAD.replace("{title}", "Raid boss notes").replace("{desc}", "Raid boss notes")
            + '<header class="top"><div class="shell"><h1>No boss notes here</h1>'
            + "<p class=\"sub\">There are no raid boss notes for this game yet.</p>"
            + f'<p class="foot"><a href="{html.escape(home, quote=True)}">Home</a></p></div></header></body></html>')


# ---------------------------------------------------------------- where the text comes from

_file_cache: dict[Path, tuple[float, Notes]] = {}


def from_file(profile_root: Path) -> Notes | None:
    """The checkout's profiles/<game>/boss_notes.md, parsed again only when its mtime changes; None = no file."""
    path = Path(profile_root) / FILE
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _file_cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    notes = parse(path.read_text(encoding="utf-8")[:MAX_BYTES])
    _file_cache[path] = (mtime, notes)
    return notes


class Remote:
    """The notes from OIBOT_BOSS_NOTES_URL: the last good copy, refreshed in the background at most every REFRESH_S
    (a request never waits on GitHub, except the very first one, up to its timeout)."""

    def __init__(self, url: str):
        self.url, self.notes, self.at, self.task = url, None, 0.0, None

    async def fetch(self) -> None:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=8, follow_redirects=True) as hc:
                r = await hc.get(self.url)
            if r.status_code == 200 and r.text.strip():
                self.notes = await asyncio.to_thread(parse, r.text[:MAX_BYTES])
            else:
                log.warning("boss notes: %s answered %s", self.url, r.status_code)
        except Exception as e:  # noqa: BLE001 — keep the last good copy
            log.warning("boss notes: fetch failed (%s)", type(e).__name__)
        finally:
            self.at = time.monotonic()

    async def get(self) -> Notes | None:
        if self.notes is None and not self.at:
            await self.fetch()
        elif time.monotonic() - self.at > REFRESH_S and (self.task is None or self.task.done()):
            self.at = time.monotonic()
            self.task = asyncio.create_task(self.fetch())
        return self.notes


_remote: dict[str, Remote] = {}


def url_for(profile_root: Path) -> str | None:
    """OIBOT_BOSS_NOTES_URL when it names this profile's folder (…/profiles/<name>/boss_notes.md), else None: a URL
    for one game never feeds another game's guilds."""
    url = (os.environ.get(URL_ENV) or "").strip()
    return url if url.startswith("https://") and f"/profiles/{Path(profile_root).name}/" in url else None


async def current(profile_root: Path) -> Notes | None:
    """The notes to show for one game profile: the URL's copy when OIBOT_BOSS_NOTES_URL names this profile and has
    answered once, else the checkout's file."""
    url = url_for(profile_root)
    if url:
        rem = _remote.setdefault(url, Remote(url))
        notes = await rem.get()
        if notes is not None:
            return notes
    return await asyncio.to_thread(from_file, profile_root)


def has_notes(profile_root: Path) -> bool:
    return (Path(profile_root) / FILE).exists() or url_for(profile_root) is not None
