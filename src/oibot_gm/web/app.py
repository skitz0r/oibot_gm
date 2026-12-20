"""FastAPI app factory: Discord OAuth, icon/emblem/card images, the JSON API (api.py) and the React app at /app.
The old server-rendered pages are gone; their URLs redirect into the app.

Env: OIBOT_WEB_BIND (host:port, unset = web off), OIBOT_WEB_URL (public base, e.g. https://gm.earlyandoften.gg),
DISCORD_CLIENT_ID / DISCORD_CLIENT_SECRET (OAuth2), OIBOT_WEB_SECRET (cookie signing),
OIBOT_WEB_SESSION_EPOCH (unix time or ISO datetime: every session issued before it is logged out),
OIBOT_WEB_DEV_USER (a Discord id: skip OAuth on localhost while developing).

Several guilds (design §5.32 "Web"): every request acts on ONE guild, `selected_reg`: an explicit choice (the
`X-Oibot-Guild` header the app sends, or `?g=<key>` on EventSource / images / deep links) is honoured or refused, never
switched; else the `oibot_guild` cookie (a preference, re-checked every request); else the first guild the person can
open in `Guilds.ordered()`. One guild configured = exactly the old single-guild site."""
from __future__ import annotations

import asyncio
import hashlib
import html
import logging
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from itsdangerous import BadSignature, URLSafeSerializer
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import boss_guide, boss_notes, guild_routing, render
from ..site_head import ICON_DIR as SITE_ICON_DIR
from ..site_head import ICON_FILES, ICON_LINKS, SITE_NAME, og, titled

HERE = Path(__file__).parent
DISCORD_API = "https://discord.com/api/v10"
DISCORD_OAUTH = "https://discord.com/oauth2/authorize"
COOKIE = "oibot_session"
NONCE_COOKIE = "oibot_oauth"  # short-lived: binds the OAuth round trip to the browser that started it
STATE_TTL_S = 600  # a login must complete within 10 minutes of the redirect
SESSION_MAX_AGE_S = 30 * 86400
GUILD_COOKIE = "oibot_guild"  # the selected guild's key: a preference (unsigned), access re-checked on every request
GUILD_HEADER = "x-oibot-guild"  # an explicit choice: the app sends it once it has rendered a guild (a tab stays on its guild)
GUILD_COOKIE_MAX_AGE_S = 365 * 86400
UNSURE = "Discord didn't answer whether you're in that server; try again in a moment."
UNSURE_RETRY_S = 5
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")  # reads: a stale membership keeps them going (§2.9)
CONFIRM_TTL_S = 300  # the "continue as <name>" page (login finished in another browser than it started in)
CONFIRM_COOKIE = "oibot_confirm"  # binds a "continue as" ticket to the browser its page was shown in (no login CSRF)
# Defaults for every response that sets none of its own: no framing by other pages, no type sniffing, no full
# addresses in Referer. The guide, the notes and the explorer send their own CSP / X-Frame-Options and keep them.
SECURITY_HEADERS = {"Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
                    "X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "strict-origin-when-cross-origin"}
MOBILE_LOGIN_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in · """ + SITE_NAME + "</title>" + ICON_LINKS + """
<body style="margin:0;background:#171a1c;color:#e6e2d8;font:16px/1.5 system-ui,sans-serif;display:grid;place-items:center;min-height:100vh">
<div style="max-width:22rem;padding:24px;text-align:center">
<p style="font-size:20px;font-weight:700;margin:0 0 8px">Sign in with Discord</p>
<p style="color:#a3a89f;margin:0 0 20px">If the Discord app is installed it opens and asks you to authorize; otherwise you sign in on Discord's page.</p>
<a href="{url}" style="display:inline-block;font-weight:600;padding:10px 22px;border-radius:8px;background:#5865f2;color:#fff;text-decoration:none">Continue with Discord</a>
</div></body>"""
CONFIRM_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in · """ + SITE_NAME + "</title>" + ICON_LINKS + """
<body style="margin:0;background:#171a1c;color:#e6e2d8;font:16px/1.5 system-ui,sans-serif;display:grid;place-items:center;min-height:100vh">
<form method="post" action="/auth/confirm" style="max-width:22rem;padding:24px;text-align:center">
<p style="font-size:20px;font-weight:700;margin:0 0 8px">Continue as {name}?</p>
<p style="color:#a3a89f;margin:0 0 20px">Discord finished signing you in from a different app or browser than the one you started in, so please confirm this is you.</p>
<input type="hidden" name="ticket" value="{ticket}">
<button style="font:inherit;font-weight:600;padding:10px 22px;border:0;border-radius:8px;background:#38b2a0;color:#0f1416;cursor:pointer">Continue</button>
<p style="margin:16px 0 0"><a href="/auth/logout" style="color:#a3a89f">Not you? Cancel</a></p>
</form></body>"""


def web_config() -> tuple[str | None, str]:
    """(bind, public url); bind None disables the dashboard."""
    return os.environ.get("OIBOT_WEB_BIND") or None, os.environ.get("OIBOT_WEB_URL", "http://127.0.0.1:8788")


def front_url() -> str | None:
    """OIBOT_WEB_FRONT: the address where the raid guide is the front page (https://earlyandoften.gg), served by this
    same program BESIDE OIBOT_WEB_URL (the owner, 2026-12-13: gm.earlyandoften.gg stays exactly as it is while the
    base domain is built; the move later is OIBOT_WEB_URL). Unset = no such address, nothing changes. Only a bare
    http(s) origin is read; anything else is no front address."""
    raw = (os.environ.get("OIBOT_WEB_FRONT") or "").strip().rstrip("/")
    u = urlsplit(raw)
    return raw if u.scheme in ("http", "https") and u.netloc and not (u.path or u.query or u.fragment) else None


def old_url() -> str | None:
    """OIBOT_WEB_OLD: the address the site has MOVED FROM (https://gm.earlyandoften.gg), read like OIBOT_WEB_FRONT (a bare
    http(s) origin, else none). With a front address set, a page asked for on the old address is sent to the same page
    on the front one (create_app `moved`), so a link the bot posted before the move still lands. Unset = nothing moves."""
    raw = (os.environ.get("OIBOT_WEB_OLD") or "").strip().rstrip("/")
    u = urlsplit(raw)
    return raw if u.scheme in ("http", "https") and u.netloc and not (u.path or u.query or u.fragment) else None


# the pages that move with the site (old_url): the public pages and the app. Never /api, /auth, /img, /healthz or the MCP
# endpoint — a tool posting there would break on a redirect — and never the app's own files (/app/assets/…)
MOVED_PAGES = ("/", "/strats", "/schedule", "/guild")


def moved_to(path: str) -> str | None:
    """Where a page of the old address lives on the front one (the same path; /strats is the front page there), or None
    for a path that is not a page."""
    if path in MOVED_PAGES:
        return "/" if path == "/strats" else path
    if path == "/app" or (path.startswith("/app/") and not path.startswith("/app/assets/")):
        return path
    return None


def session_epoch() -> float:
    """OIBOT_WEB_SESSION_EPOCH: sessions issued before this moment are invalid (a way to log everyone out).
    A unix timestamp or an ISO datetime; unset or unparsable = no cutoff."""
    raw = (os.environ.get("OIBOT_WEB_SESSION_EPOCH") or "").strip()
    if not raw:
        return 0.0
    try:
        return float(raw)
    except ValueError:
        pass
    try:
        from datetime import datetime, timezone

        t = datetime.fromisoformat(raw)
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return 0.0


def safe_next(target: str | None) -> str:
    """Only in-app paths are valid post-login destinations (no open redirect, no protocol-relative URLs)."""
    t = (target or "").strip()
    return t if t.startswith("/app") and not t.startswith("/app//") and "\\" not in t else "/app/me"


def session_valid(s: dict | None, now: float | None = None) -> bool:
    """A signed session is honoured only with an issue time inside the 30-day window and after the revocation epoch."""
    if not s or "uid" not in s:
        return False
    try:
        iat = float(s.get("iat"))
    except (TypeError, ValueError):
        return False  # pre-hardening cookies carry no iat: log in again
    now = time.time() if now is None else now
    return iat <= now + 60 and now - iat <= SESSION_MAX_AGE_S and iat >= session_epoch()


def listed_name(reg) -> str | None:
    """The guild's name for a refusal a NON-member reads, or None when the guild is unlisted (GuildConfig.public False):
    an unlisted guild is never named to someone outside it, so its refusal reads like a key nobody serves (B10)."""
    return reg.config.name if reg is not None and getattr(reg.config, "public", True) else None


class NotMember(HTTPException):
    """A logged-in Discord user who isn't in the guild's server. The API answers 403 JSON as before; an HTML page
    request (/, /app/*) gets the friendly 'not in the Discord yet' page with the Join button instead.
    `requested` = the guild key the request named (None = it named none); `guilds` = the keys this person CAN open
    (the app switches to one of those, saying so, instead of showing the page)."""

    def __init__(self, guild: str | None, requested: str | None = None, guilds: list[str] | None = None):
        detail = (f"Your Discord account isn't a member of the {guild} server." if guild
                  else "Your Discord account isn't a member of any server this site serves.")
        super().__init__(status_code=403, detail=detail)
        self.guild, self.requested, self.guilds = guild, requested, list(guilds or [])


class DiscordUnsure(HTTPException):
    """Several guilds: Discord didn't answer whether this person is in the server the request is about (K4). Never a
    move; the API answers 503 JSON with `retry`, a page request gets a page with Try again (never raw JSON)."""

    def __init__(self):
        super().__init__(status_code=503, detail=UNSURE, headers={"Retry-After": str(UNSURE_RETRY_S)})


def set_guild_cookie(resp, key: str, secure: bool | None = None) -> None:
    """Remember the selected guild for this browser (a year; logout keeps it; path / so every page and image sees it)."""
    if secure is None:
        secure = web_config()[1].startswith("https")
    resp.set_cookie(GUILD_COOKIE, key, max_age=GUILD_COOKIE_MAX_AGE_S, httponly=True, secure=secure, samesite="lax", path="/")


PAGE_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>""" + ICON_LINKS + """<link rel="stylesheet" href="/fonts/fonts.css">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0F1318;color:#EAEFF5;font:16px/1.5 "Source Sans 3",system-ui,sans-serif}
.card{box-sizing:border-box;background:#181E26;border:1px solid #313B48;border-radius:12px;padding:28px 32px;width:calc(100% - 32px);max-width:440px;margin:16px}
.head{display:flex;align-items:center;gap:14px;margin:0 0 10px}.head img{width:56px;height:56px;border-radius:14px;flex:none}
h1{font:700 26px Manrope,sans-serif;margin:0;overflow-wrap:anywhere}p{color:#8C97A8;margin:0 0 16px}p.about{color:#C9D1DC;white-space:pre-line}p.small{font-size:14px;margin:14px 0 0}
.btns{display:flex;flex-wrap:wrap;gap:10px}.btn{display:inline-block;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600}
.join{background:#5865F2;color:#fff}.login{background:#38B2A0;color:#0B1512}.alt{background:transparent;color:#C9D1DC;border:1px solid #313B48}
a.plain{color:#8C97A8}@media(max-width:420px){.card{padding:22px 20px}.btn{flex:1 1 100%;text-align:center}}</style></head><body><div class="card">"""


# The front address's dress for a PAGE_HEAD page (the guild homepage, the public schedule, not-a-member, Discord didn't
# answer): the guide's site bar on top (boss_guide.SITE_BAR's twin with Guild lit — ONE bar, the same edge, order, switch
# and hairline as boss_guide's .top.site and the app's .sitebar; Log in or the name through
# /auth/whoami) and the guide's paper, ink and type in place of the dark card — light unless the reader chose Dark, the
# ONE choice the guide and the app keep (guide.theme). site_dress() is the only place that knows; a page is dressed by
# the route, on the front address only.
SITE_DRESS_CSS = (
    ":root{--paper:#E9EBE7;--sheet:#FBFBF9;--ink:#14171A;--ink2:#474D52;--mute:#7A8187;--hair:#CDD1CC;--bar:#14171A;color-scheme:light}"
    ":root[data-theme=dark]{--paper:#0B0C0B;--sheet:#141513;--ink:#ECEDE6;--ink2:#B4B8AF;--mute:#7E847C;--hair:#2D302B;--bar:#000;color-scheme:dark}"
    "body{display:block;place-items:normal;background:var(--paper);color:var(--ink);font:16px/1.5 Barlow,'Helvetica Neue',Arial,sans-serif}"
    ".sb{background:var(--bar);display:flex;align-items:stretch;gap:22px;height:52px;padding:0 24px}"
    ".sb a{font:600 15px/52px 'Barlow Condensed','Arial Narrow',sans-serif;letter-spacing:.14em;text-transform:uppercase;color:#fff;opacity:.6;text-decoration:none;white-space:nowrap}"
    ".sb a:hover,.sb a.on{opacity:1}.sb .grow{flex:1}.sb .who{max-width:16ch;overflow:hidden;text-overflow:ellipsis}"
    ".sb .thm{align-self:center;display:flex;align-items:center;gap:6px;height:28px;padding:0 9px;background:none;border:1px solid rgba(255,255,255,.35);color:#fff;"
    "font:500 12px 'IBM Plex Mono',ui-monospace,Menlo,monospace;letter-spacing:.04em;cursor:pointer;white-space:nowrap}"
    ".sb .thm i{width:11px;height:11px;border-radius:50%;border:1px solid currentColor;background:linear-gradient(90deg,currentColor 50%,transparent 50%)}.sb .thm[aria-pressed=true]{background:#fff;color:#000;border-color:#fff}.sb .thm:focus-visible{outline:2px solid #FFE23D;outline-offset:2px}:root[data-theme=dark] .sb{box-shadow:0 1px 0 var(--hair)}"
    ".card{background:var(--sheet);border:1px solid var(--hair);border-radius:0;margin:48px auto}.wrap{margin:32px auto}.cards .card{margin:0}"
    ".head img{border-radius:0}h1{font:700 34px/1 'Barlow Condensed','Arial Narrow',sans-serif;text-transform:uppercase;letter-spacing:.01em}"
    "h2{font:600 20px 'Barlow Condensed','Arial Narrow',sans-serif;text-transform:uppercase;letter-spacing:.03em}h2 .size{font:400 13px 'IBM Plex Mono',monospace;color:var(--mute);text-transform:none;letter-spacing:0}"
    "p,.when,a.plain{color:var(--mute)}p.about,li{color:var(--ink2)}"
    ".btn{border-radius:0;font:600 15px 'Barlow Condensed','Arial Narrow',sans-serif;letter-spacing:.08em;text-transform:uppercase}"
    ".login{background:var(--ink);color:var(--sheet)}.alt{color:var(--ink);border:1px solid var(--ink)}"
    ".tabbar label{border-radius:0;color:var(--mute);font:600 15px 'Barlow Condensed','Arial Narrow',sans-serif;letter-spacing:.08em;text-transform:uppercase}"
    "#tab-guilds:checked~.tabbar label[for=tab-guilds],#tab-test:checked~.tabbar label[for=tab-test]{color:var(--ink);border-color:var(--ink);background:var(--sheet)}"
    "@media(prefers-reduced-motion:no-preference){@view-transition{navigation:auto}}.sb{view-transition-name:sitebar}"
    "@media(max-width:700px){.sb{gap:12px;padding:0 12px;height:46px}.sb a{font-size:13px;line-height:46px;letter-spacing:.1em}.sb .who{display:none}.card{margin:20px auto}}")
SITE_DRESS_FONTS = ""  # PAGE_HEAD's /fonts/fonts.css already holds the guide's faces
SITE_DRESS_BAR = ('<header class="sb"><a href="/">Strats</a><a class="on" href="/guild">Guild</a><span class="grow"></span>'
                  '<button type="button" class="thm" aria-pressed="false"><i></i>Dark</button>'
                  '<a class="on who" href="/auth/login?next=/app/me" data-who>Log in</a></header>')
SITE_DRESS_JS = ("(()=>{const D=document,h=D.documentElement,b=D.querySelector('.thm'),w=D.querySelector('[data-who]');"
                 "const set=on=>{if(on)h.dataset.theme='dark';else delete h.dataset.theme;b.setAttribute('aria-pressed',on)};"
                 "let on=false;try{on=localStorage.getItem('guide.theme')==='dark'}catch(e){}set(on);"
                 "b.addEventListener('click',()=>{on=!on;try{localStorage.setItem('guide.theme',on?'dark':'light')}catch(e){}set(on)});"
                 "fetch('/auth/whoami',{credentials:'same-origin'}).then(r=>r.ok?r.json():0).then(j=>{if(j&&j.name){w.textContent=j.name;w.href='/app/me'}}).catch(()=>{})})()")


def site_dress(page: str) -> str:
    """A PAGE_HEAD page as the front address shows it (see SITE_DRESS_CSS). A page that is not PAGE_HEAD's comes back as
    it is. Its 'Home' link, which means the guild homepage, goes to /guild — `/` is the guide there."""
    if "</style></head><body>" not in page:
        return page
    return (page.replace("<style>", SITE_DRESS_FONTS + "<style>", 1)
            .replace("</style></head><body>", SITE_DRESS_CSS + "</style></head><body>" + SITE_DRESS_BAR + f"<script>{SITE_DRESS_JS}</script>", 1)
            .replace('<a class="plain" href="/">Home</a>', '<a class="plain" href="/guild">Guild homepage</a>')
            .replace('<a class="plain" href="/strats">', '<a class="plain" href="/">'))  # the guide is / here: no redirect hop


def join_button(invite_url: str | None) -> str:
    """The Join our Discord button, or nothing (no invite configured = no button, never a broken link)."""
    return f'<a class="btn join" href="{html.escape(invite_url, quote=True)}" rel="noopener">Join our Discord</a>' if invite_url else ""


def head_block(info: dict) -> str:
    icon = f'<img src="{html.escape(info["icon"], quote=True)}" alt="">' if info.get("icon") else ""
    return f'<div class="head">{icon}<h1>{html.escape(info["name"])}</h1></div>'


GENERIC_INFO = {"name": "oibot_GM", "about": None, "invite_url": None, "recruiting": False, "icon": None}  # no guild configured yet

# several guilds: the cards sit in a grid that stacks at phone width (the single-guild page keeps PAGE_HEAD's one card)
PAGE_HEAD_MANY = PAGE_HEAD.replace("</style></head><body><div class=\"card\">",
                                   ".wrap{box-sizing:border-box;width:100%;max-width:960px;padding:16px}.intro{text-align:center;margin:0 0 16px}"
                                   ".cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),440px));justify-content:center;gap:16px}"
                                   ".cards .card{width:auto;max-width:none;margin:0}</style></head><body><div class=\"wrap\">")


def login_href(next_path: str) -> str:
    """/auth/login with an encoded in-app `next` (a query such as ?g=<key> survives the round trip)."""
    return "/auth/login?next=" + quote(next_path, safe="/")


INVITES_CLOSED = "Invitations are closed. Ask an officer in game."  # B10: a homepage with no invite still says how to get in
INTRO_ONE = "A World of Warcraft raiding guild. Members keep their characters, schedules and raid signups here."
INTRO_MANY = "World of Warcraft raiding guilds. Members keep their characters, schedules and raid signups here."


def join_tail(info: dict) -> str:
    """The small line under the buttons: how to get in — with an invite, anyone can join (and apply inside when
    recruiting); without one, INVITES_CLOSED."""
    if info.get("invite_url"):
        return "Anyone can join the Discord; new raiders apply there with /apply." if info.get("recruiting") else "Anyone can join the Discord."
    return INVITES_CLOSED


def schedule_link(info: dict) -> str:
    """' · Raid schedule' → the guild's public /schedule page (PUB-05), when the card names a guild; then ' · Raid guide'
    → the public /strats page when the guild's game has notes (`notes`, set by guild_infos)."""
    q = html.escape(urlencode({"g": info["key"]}), quote=True) if info.get("key") else ""
    return ((f' · <a class="plain" href="/schedule?{q}">Raid schedule</a>' if q else "")
            + (' · <a class="plain" href="/strats">Raid guide</a>' if q and info.get("notes") else ""))


def landing_card(info: dict) -> str:
    """One guild's card on the several-guild homepage: icon, name, about, its own Join button and its own Log in."""
    about = f'<p class="about">{html.escape(info["about"])}</p>' if info.get("about") else ""
    login_cls = "alt" if info.get("invite_url") else "login"
    nxt = f"/app/me?g={info['key']}" if info.get("key") else "/app/me"
    return ('<div class="card">' + head_block(info) + about
            + f'<div class="btns">{join_button(info.get("invite_url"))}<a class="btn {login_cls}" href="{html.escape(login_href(nxt), quote=True)}">Log in with Discord</a></div>'
            + f'<p class="small">{join_tail(info)}{schedule_link(info)}</p>' + "</div>")


def split_test(infos: list[dict]) -> tuple[list[dict], list[dict]]:
    """The guild cards and the test servers' cards (GuildConfig.test_server, the owner 2026-12-20), each in its order."""
    return [i for i in infos if not i.get("test")], [i for i in infos if i.get("test")]


TEST_TAB = "Test servers"
TABS_CSS = (".tabs>input{position:absolute;opacity:0;pointer-events:none}"
            ".tabbar{display:flex;justify-content:center;gap:4px;margin:0 0 16px}"
            ".tabbar label{cursor:pointer;padding:6px 14px;border-radius:8px;color:#8C97A8;font-weight:600;font-size:14px;border:1px solid transparent}"
            "#tab-guilds:checked~.tabbar label[for=tab-guilds],#tab-test:checked~.tabbar label[for=tab-test]{color:#EAEFF5;border-color:#313B48;background:#181E26}"
            "#tab-guilds:focus-visible~.tabbar label[for=tab-guilds],#tab-test:focus-visible~.tabbar label[for=tab-test]{outline:2px solid #38B2A0;outline-offset:2px}"
            ".tabs>.panel.test,#tab-test:checked~.panel.guilds{display:none}#tab-test:checked~.panel.test{display:block}")


def tabbed(guilds: str, tests: str) -> str:
    """The guild cards, and a second tab holding the test servers' cards: radio buttons and CSS, no script, so the
    homepage keeps no-JS and its CSP. The guilds' tab is the one open."""
    return ('<div class="tabs"><input type="radio" name="tab" id="tab-guilds" checked><input type="radio" name="tab" id="tab-test">'
            f'<div class="tabbar"><label for="tab-guilds">Guilds</label><label for="tab-test">{TEST_TAB}</label></div>'
            f'<div class="panel guilds">{guilds}</div><div class="panel test">{tests}</div></div>')


def page_head_many(title: str, tabs: bool = False) -> str:
    """PAGE_HEAD_MANY titled; with `tabs`, the tabs' CSS too (a page with no test server is the page as it was)."""
    head = PAGE_HEAD_MANY.replace("{title}", title)
    return head.replace("</style>", TABS_CSS + "</style>", 1) if tabs else head


def landing_page(infos: list[dict] | dict) -> str:
    """The public homepage. One guild (or none yet): who we are, Join our Discord (when an invite is set), Log in with
    Discord — the page as it always was. Several: the servers side by side, each with its own Join and Log in. Test
    servers (GuildConfig.test_server) never sit beside the guild: they have a tab of their own, Guilds open."""
    if isinstance(infos, dict):
        infos = [infos]
    guilds, tests = split_test(infos)
    if tests and guilds:
        intro = INTRO_ONE if len(guilds) == 1 else INTRO_MANY
        cards = lambda xs: '<div class="cards">' + "".join(landing_card(i) for i in xs) + "</div>"  # noqa: E731
        name = guilds[0]["name"] if len(guilds) == 1 else SITE_NAME
        return (page_head_many(html.escape(titled(name)) if len(guilds) == 1 else SITE_NAME, tabs=True).replace("</title>", "</title>" + og(name, intro), 1)
                + tabbed(f'<p class="intro">{intro}</p>' + cards(guilds), cards(tests)) + "</div></body></html>")
    if len(infos) > 1:
        return (page_head_many(SITE_NAME).replace("</title>", "</title>" + og(SITE_NAME, INTRO_MANY), 1)
                + f'<p class="intro">{INTRO_MANY}</p>'
                + '<div class="cards">' + "".join(landing_card(i) for i in infos) + "</div></div></body></html>")
    info = infos[0] if infos else GENERIC_INFO
    about = f'<p class="about">{html.escape(info["about"])}</p>' if info.get("about") else ""
    login_cls = "alt" if info.get("invite_url") else "login"
    tail = join_tail(info) if infos else ""  # no guild listed (none configured yet, K22, or the only one unlisted): no join line
    return (PAGE_HEAD.replace("{title}", html.escape(titled(info["name"]))).replace("</title>", "</title>" + og(info["name"], INTRO_ONE), 1) + head_block(info)
            + f"<p>{INTRO_ONE}</p>" + about
            + f'<div class="btns">{join_button(info.get("invite_url"))}<a class="btn {login_cls}" href="/auth/login?next=/app/me">Log in with Discord</a></div>'
            + (f'<p class="small">{tail}{schedule_link(info)}</p>' if tail else "") + "</div></body></html>")


def not_member_page(infos: list[dict] | dict) -> str:
    """A logged-in Discord user who isn't in the server (several: in none of the servers): how to get in (anyone can
    join), every server's own Join button, and Log out."""
    if isinstance(infos, dict):
        infos = [infos]
    if len(infos) > 1:
        card = lambda i: ('<div class="card">' + head_block(i) + (f'<p class="about">{html.escape(i["about"])}</p>' if i.get("about") else "")  # noqa: E731
                          + (f'<div class="btns">{join_button(i.get("invite_url"))}</div>' if i.get("invite_url") else f"<p>{INVITES_CLOSED}</p>")
                          + "</div>")
        cards = lambda xs: '<div class="cards">' + "".join(card(i) for i in xs) + "</div>"  # noqa: E731
        guilds, tests = split_test(infos)
        intro = "<p class=\"intro\">You're not in any of these Discord servers yet. The site is for members of a server. Join one, then come back and log in again.</p>"
        body = tabbed(intro + cards(guilds), cards(tests)) if guilds and tests else intro + cards(infos)
        return (page_head_many("oibot_GM", tabs=bool(guilds and tests)) + body
                + '<p class="small intro"><a class="plain" href="/auth/logout">Log out</a></p></div></body></html>')
    info = infos[0] if infos else GENERIC_INFO
    how = "Join the server, then come back and log in again." if info.get("invite_url") else f"{INVITES_CLOSED} Once you're in, come back and log in again."
    return (PAGE_HEAD.replace("{title}", html.escape(info["name"])) + head_block(info)
            + f"<p>You're not in the {html.escape(info['name'])} Discord yet. The site is for members of the server. {how}</p>"
            + f'<div class="btns">{join_button(info.get("invite_url"))}</div>'
            + '<p class="small"><a class="plain" href="/auth/logout">Log out</a></p></div></body></html>')


LOGIN_SLOW = "Signing in took too long, so Discord's sign-in ran out."
LOGIN_REFUSED = "Discord didn't complete the sign-in."
LOGIN_BROKEN = "This sign-in link is no longer valid."


def login_problem_page(text: str) -> str:
    """A sign-in that didn't finish (the sweep of 2026-11-21: these were bare 400s reading "bad state" / "login took
    too long; start again"): one sentence saying what happened, and Log in."""
    return (PAGE_HEAD.replace("{title}", "oibot_GM") + '<div class="head"><h1>Not signed in</h1></div>'
            + f"<p>{html.escape(text)}</p>"
            + '<div class="btns"><a class="btn login" href="/auth/login">Log in</a></div></div></body></html>')


def unsure_page(retry_href: str) -> str:
    """A page request whose guild lookup Discord didn't answer (K4): say so, Try again (the same page), Log out."""
    return (PAGE_HEAD.replace("{title}", "oibot_GM") + '<div class="head"><h1>Discord didn&#x27;t answer</h1></div>'
            + "<p>We couldn't check whether you're in that Discord server just now. Nothing changed; try again in a moment.</p>"
            + f'<div class="btns"><a class="btn login" href="{html.escape(retry_href, quote=True)}">Try again</a></div>'
            + '<p class="small"><a class="plain" href="/auth/logout">Log out</a></p></div></body></html>')


def listed(bot) -> list:
    """The guilds that are LISTED (GuildConfig.public, B10), in Guilds.ordered() order: the only ones the homepage, the
    not-a-member page, GET /api/public and /schedule name. An unlisted guild's members still log in and see it."""
    return [r for r in bot.registries.ordered() if getattr(r.config, "public", True)]


from ..schedule_view import SCHEDULE_RUNS, schedule_sections  # noqa: E402 — the public page's rows (moved, unchanged)


def schedule_block(reg) -> str:
    parts = []
    for sec in schedule_sections(reg):
        size = f" · {int(sec['size'])}-player" if sec.get("size") else ""
        rows = []
        for r in sec["schedules"]:
            head = (f"<b>{html.escape(r['title'])}</b>: " if r.get("title") else "") + html.escape(r["label"])
            if r.get("paused"):
                nxt = "paused for now"
            elif r["runs"]:
                nxt = "next: " + ", ".join(html.escape(x) for x in r["runs"])
            else:
                nxt = ""
            rows.append(f"<li>{head}" + (f'<br><span class="when">{nxt}</span>' if nxt else "") + "</li>")
        parts.append(f'<h2>{html.escape(sec["raid"])}<span class="size">{size}</span></h2><ul>' + "".join(rows) + "</ul>")
    tz = html.escape(reg.config.timezone.replace("_", " "))
    return ("".join(parts) or "<p>No raid times set yet.</p>") + f'<p class="small">Times are guild time ({tz}). Each event gets a signup sheet in the Discord.</p>'


SCHEDULE_CSS = ("h2{font:700 18px Manrope,sans-serif;margin:18px 0 6px}h2 .size{font:400 14px 'Source Sans 3',sans-serif;color:#8C97A8}"
                "ul{margin:0;padding-left:18px}li{margin:0 0 8px;color:#C9D1DC}.when{color:#8C97A8;font-size:14px}")


def schedule_page(reg, info: dict) -> str:
    """GET /schedule?g=<key>: one listed guild's raid schedule for visitors — no login (PUB-05)."""
    head = (PAGE_HEAD.replace("{title}", html.escape(titled(info["name"] + " raid schedule")))
            .replace("</title>", "</title>" + og(info["name"] + " raid schedule"), 1)).replace("</style>", SCHEDULE_CSS + "</style>")
    return (head + head_block(info) + "<p>Raid schedule</p>" + schedule_block(reg)
            + (f'<div class="btns" style="margin-top:16px">{join_button(info.get("invite_url"))}</div>' if info.get("invite_url") else "")
            + f'<p class="small">{join_tail(info)}'
            + (' · <a class="plain" href="/strats">Raid guide</a>' if info.get("notes") and info.get("key") else "")
            + ' · <a class="plain" href="/">Home</a></p></div></body></html>')


def schedule_index_page(infos: list[dict]) -> str:
    """GET /schedule with several listed guilds and no ?g=: one card per guild, each linking to its schedule."""
    cards = lambda xs: '<div class="cards">' + "".join(  # noqa: E731
        '<div class="card">' + head_block(i) + f'<p class="small"><a class="plain" href="/schedule?{html.escape(urlencode({"g": i["key"]}), quote=True)}">Raid schedule</a></p></div>'
        for i in xs) + "</div>"
    guilds, tests = split_test(infos)
    body = tabbed('<p class="intro">Raid schedules</p>' + cards(guilds), cards(tests)) if guilds and tests else '<p class="intro">Raid schedules</p>' + cards(infos)
    return (page_head_many("oibot_GM · raid schedules", tabs=bool(guilds and tests)) + body
            + '<p class="small intro"><a class="plain" href="/">Home</a></p></div></body></html>')


def no_schedule_page() -> str:
    return (PAGE_HEAD.replace("{title}", titled("No schedule here")) + '<div class="head"><h1>No schedule here</h1></div>'
            + "<p>There's no public raid schedule at this address.</p>" + '<p class="small"><a class="plain" href="/">Home</a></p></div></body></html>')


def not_found_page() -> str:
    """The page for an address with no page behind it (the front address wears the site bar, as every PAGE_HEAD page)."""
    return (PAGE_HEAD.replace("{title}", titled("Page not found")) + '<div class="head"><h1>Page not found</h1></div>'
            + "<p>There's no page at this address.</p>"
            + '<p class="small"><a class="plain" href="/strats">Raid guide</a> · <a class="plain" href="/">Home</a></p></div></body></html>')

class Viewer:
    """Who is asking, about which guild (`reg`, the selected one). `moved` = the name of the guild the browser had
    selected that this person can no longer open (the request landed on another; the app says so), else None."""

    def __init__(self, uid: int, name: str, reg, officer: bool, owner: bool, via: str = "web", moved: str | None = None, actor: int | None = None):
        self.uid, self.name, self.reg, self.officer, self.owner, self.via, self.moved = uid, name, reg, officer, owner, via, moved
        self.member = reg.members.get(uid) if reg else None
        self.actor = actor  # MCP with X-Oibot-Actor: the officer the call acts as (D8); None for the owner's token alone and the web
        self.stale = False  # §2.9: Discord couldn't confirm the membership now — the last-known "yes" (≤ 6 h) keeps reads going; writes refuse
        self.stale_write = False  # a write on a stale membership: no officer rights for it (api.who answers 503 STALE_OFFICER)


MCP_TOKEN_ENV = "OIBOT_MCP_TOKEN"
ACTOR_HEADER = "x-oibot-actor"  # D8: the officer (a Discord id, the MCP server's OIBOT_MCP_ACTOR) an MCP decision is made by
MCP_LOCAL_ENV = "OIBOT_MCP_LOCAL_ONLY"  # on unless set to 0/false/no/off: the owner token works only from this host
LOOPBACK = frozenset({"127.0.0.1", "::1"})
# set by a proxy in front of the bot (the Cloudflare tunnel adds cf-connecting-ip / cf-ray / x-forwarded-for); a call made
# on this host by the MCP server sends none of them
PROXY_HEADERS = ("cf-connecting-ip", "cf-ray", "cf-ipcountry", "x-forwarded-for", "x-real-ip", "forwarded", "true-client-ip")
log = logging.getLogger(__name__)


def mcp_local_only() -> bool:
    return (os.environ.get(MCP_LOCAL_ENV) or "1").strip().lower() not in ("0", "false", "no", "off")


def local_request(request) -> bool:
    """Made on this machine and not relayed: a loopback client address (uvicorn rewrites it to the real client for
    proxied requests) and none of the headers a proxy adds — either alone marks a request from outside."""
    host = request.client.host if request.client else ""
    return host in LOOPBACK and not any(request.headers.get(h) for h in PROXY_HEADERS)


def bearer_ok(request, token: str | None) -> bool:
    """`Authorization: Bearer <OIBOT_MCP_TOKEN>` — the MCP server's identity (§5.24). No token configured = bearer auth
    off; the compare is constant-time so a probe learns nothing from timing."""
    if not token:
        return False
    auth = request.headers.get("authorization") or ""
    scheme, _, presented = auth.partition(" ")
    return scheme.lower() == "bearer" and bool(presented.strip()) and secrets.compare_digest(presented.strip(), token)


def mcp_authorized(request, token: str | None, bot=None) -> bool:
    """The bearer token is right AND (with OIBOT_MCP_LOCAL_ONLY on, the default) the request was made on this host: the
    right token arriving through the tunnel is refused exactly like a wrong one, and logged (never the token) because
    it means the token got out — with `bot`, also an ops ERROR line (design §3.5 M-01: the owner's error alert, throttled
    like every error). No guild needed (GET /api/guilds lists them all for the bearer)."""
    if not bearer_ok(request, token):
        return False
    if mcp_local_only() and not local_request(request):
        host = request.client.host if request.client else "?"
        via = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for") or "no proxy header"
        log.warning("refused an MCP bearer request from %s (%s): bearer access is local-only (%s)", host, via, MCP_LOCAL_ENV)
        if bot is not None:
            report_leak(bot, request, f"{host} ({via})")
        return False
    return True


def report_leak(bot, request, where: str) -> None:
    """The right MCP token arrived from outside this host: the token is out. The token is the HOST's and only the host
    can rotate it in .env, so the alert DMs the host (`bot.host_ids()`: the superusers, else a lone guild's owner) —
    throttled per 30 min (Ops.host_alert) — and the process log. Never a guild's ops channel or its error targets, and
    nothing from the request (X-Oibot-Guild comes from the untrusted caller) picks who hears it. Never the token."""
    ops = getattr(bot, "ops", None)
    if ops is None or getattr(ops, "host_alert", None) is None:
        log.error("MCP token used from outside this machine (%s) and refused", where)
        return
    hosts = getattr(bot, "host_ids", None)
    ids = list(hosts()) if hosts is not None else sorted(superusers_of())
    text = (f"✖ The MCP owner token was used from outside this machine ({where}) and refused. The token has leaked: rotate "
            "OIBOT_MCP_TOKEN in .env on the host and restart the bot.")
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        log.error("%s", text)
        return
    loop.create_task(ops.host_alert(ids, "mcp-leak", text))


def superusers_of() -> set[int]:
    from ..registry import superusers

    return set(superusers())


def guild_list_words(bot) -> str:
    return ", ".join(f"{r.key} ({r.config.name})" for r in bot.registries.ordered()) or "none configured"


def mcp_guild(request, bot):
    """The guild a bearer request acts on (design §5.32 "MCP"): the X-Oibot-Guild header (a key; a unique name only as
    an ASCII fallback — the MCP server always sends the key) → that guild; no header → the only guild; else 400 with
    the list. The bot never reads OIBOT_MCP_GUILD: a forgotten default can never act on the wrong guild."""
    ref = (request.headers.get(GUILD_HEADER) or "").strip()
    guilds = bot.registries
    if ref:
        reg = guilds.get(ref) if hasattr(guilds, "get") else guilds.by_key.get(ref)
        if reg is None:
            raise HTTPException(400, f"No guild {ref!r}. Pass guild= one of: {guild_list_words(bot)}")
        return reg
    reg = guilds.only()
    if reg is None:
        raise HTTPException(400, f"Which guild? Pass guild= one of: {guild_list_words(bot)}")
    return reg


def owner_name(bot, reg) -> str:
    """The guild owner's display name: their member record, else the gateway's user, else 'the owner'. What MCP writes
    are attributed to (`by`), the surface being the `[mcp]` prefix from `via` (design §2.6) — never the word "mcp" as a name."""
    uid = reg.config.owner_discord_id
    m = reg.members.get(uid) if uid is not None else None
    if m is not None:
        return m.display_name
    get_user = getattr(bot, "get_user", None)
    u = get_user(uid) if get_user is not None and uid is not None else None
    name = getattr(u, "display_name", None) or getattr(u, "global_name", None) or getattr(u, "name", None)
    return str(name) if name else "the owner"


def mcp_viewer(request, bot, token: str | None) -> Viewer | None:
    """The bearer identity: the OWNER OF THE CHOSEN GUILD (mcp_guild; every write is attributed to them by their display
    name, `via='mcp'` gives the audit prefix). None = not authorized (mcp_authorized); 400 = no guild chosen, an unknown
    one, or one without an owner."""
    if not mcp_authorized(request, token, bot):
        return None
    reg = mcp_guild(request, bot)
    if not reg.config.owner_discord_id:
        raise HTTPException(400, f"{reg.config.name} has no owner yet")
    return Viewer(int(reg.config.owner_discord_id), owner_name(bot, reg), reg, officer=True, owner=True, via="mcp")


def member_name(bot, reg, uid: int) -> str:
    """A person's display name: their member record, else the gateway's user, else their id."""
    m = reg.members.get(uid)
    if m is not None:
        return m.display_name
    get_user = getattr(bot, "get_user", None)
    u = get_user(uid) if get_user is not None else None
    return str(getattr(u, "display_name", None) or getattr(u, "name", None) or uid)


async def mcp_actor(request, bot, v: Viewer) -> Viewer:
    """D8 / design §2.6: an MCP call carrying X-Oibot-Actor acts as THAT person — validated now (PRIV_LIVE) as an
    officer or the owner of the chosen guild — so a decision about an award or a person is theirs ("<name> via MCP"),
    never "the owner's token". Anyone else (a member, someone outside, a malformed id) is refused with a 403; the
    header never widens what the token may do."""
    raw = (request.headers.get(ACTOR_HEADER) or "").strip()
    if not raw.isdigit():
        raise HTTPException(403, "X-Oibot-Actor must be a Discord user id (OIBOT_MCP_ACTOR).")
    uid = int(raw)
    role = await guild_routing.role_of(bot, v.reg, uid, max_age=guild_routing.PRIV_LIVE)
    if role not in ("owner", "officer"):
        raise HTTPException(403, f"X-Oibot-Actor {uid} is not an officer of {v.reg.config.name}. MCP decisions are made as an officer of the guild.")
    name = member_name(bot, v.reg, uid)
    if name == str(uid):  # no member record, no gateway user: the server member the role check just looked up
        guild = bot.get_guild(v.reg.config.discord_guild_id) if hasattr(bot, "get_guild") else None
        found = await bot.cached_member(guild, uid) if guild is not None and hasattr(bot, "cached_member") else None
        name = str(getattr(found, "display_name", None) or name)
    return Viewer(uid, name, v.reg, officer=True, owner=role == "owner", via="mcp", actor=uid)


ICON_DIR = Path(__file__).resolve().parents[3] / "out" / "icons"  # the render-CDN icon cache of the bot's checkout
ICON_CDN = "https://render.worldofwarcraft.com/us/icons/56/{name}.jpg"


def create_app(bot, *, icon_dir: Path = ICON_DIR, icon_cdn: str | None = ICON_CDN) -> FastAPI:
    """The site. `icon_dir` = where the CDN icons are cached; `icon_cdn` None = never fetch one (a missing icon is drawn
    as a generated badge) — scripts/serve_scratch.py passes both, so a scratch server writes and fetches nothing real."""
    app = FastAPI(title="oibot_GM", docs_url=None, redoc_url=None, openapi_url=None)  # no public API map
    _secret = os.environ.get("OIBOT_WEB_SECRET") or secrets.token_hex(32)
    signer = URLSafeSerializer(_secret, salt="session")
    # One salt per kind of token, so a login state or a "continue as" ticket can never read as a session (or the reverse).
    state_signer = URLSafeSerializer(_secret, salt="oauth-state")
    confirm_signer = URLSafeSerializer(_secret, salt="confirm")
    used_tickets: dict[str, float] = {}  # "continue as" ticket ids already spent -> when they expire
    _, public_url = web_config()
    front = front_url()
    front_host = urlsplit(front).netloc.lower() if front else None

    def on_front(request: Request) -> bool:
        """This request came in on the front address (its Host is OIBOT_WEB_FRONT's): the guide is `/` there, the
        guild homepage /guild. Every other host — OIBOT_WEB_URL, localhost — gets the site as it always was."""
        return bool(front_host) and (request.headers.get("host") or "").strip().lower() == front_host

    _old = old_url() if front else None
    old_host = urlsplit(_old).netloc.lower() if _old else None
    if old_host and old_host != front_host:
        @app.middleware("http")
        async def moved(request: Request, call_next):
            """The move (OIBOT_WEB_OLD → OIBOT_WEB_FRONT): a page asked for on the old address goes to the same page on
            the front one, query and all (302: the move can be taken back; a #fragment stays with the browser)."""
            if request.method in ("GET", "HEAD") and (request.headers.get("host") or "").strip().lower() == old_host:
                to = moved_to(request.url.path)
                if to is not None:
                    return RedirectResponse(front + to + (f"?{request.url.query}" if request.url.query else ""), status_code=302)
            return await call_next(request)

    def dressed(request: Request, page: str) -> str:
        """A PAGE_HEAD page for this request: site_dress()ed on the front address, as it is everywhere else."""
        return site_dress(page) if on_front(request) else page

    def origin(request: Request) -> str:
        """The address a login returns to: the one it started on (each address has its own session cookie)."""
        return front if on_front(request) else public_url

    allowed_hosts = sorted({h for h in (urlsplit(public_url).hostname, urlsplit(front).hostname if front else None,
                                        urlsplit(_old).hostname if _old else None,  # the old address still answers: its pages move, the rest replies
                                        "127.0.0.1", "localhost", *(os.environ.get("OIBOT_WEB_HOSTS") or "").split(",")) if h and h.strip()})
    if public_url.startswith("https"):
        # Behind the tunnel: answer only the configured addresses (and loopback for local tools); any other Host,
        # say a DNS-rebinding page or a stray tunnel route, gets a 400 instead of the gm site.
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip().lower() for h in allowed_hosts])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        own_csp = "content-security-policy" in resp.headers  # a page with its own policy decides its own framing
        for k, v in SECURITY_HEADERS.items():
            if k.lower() not in resp.headers and not (own_csp and k == "X-Frame-Options"):
                resp.headers[k] = v
        return resp

    app.state.on_front = on_front  # api.py: /api/meta `front` (the guild app wears the site bar and the guide's look there)
    client_id, client_secret = os.environ.get("DISCORD_CLIENT_ID"), os.environ.get("DISCORD_CLIENT_SECRET")
    # Dev login (no Discord OAuth) only when explicitly switched on AND the site is not public: never behind the tunnel.
    _bind, _url = web_config()
    dev_user = os.environ.get("OIBOT_WEB_DEV_USER") if os.environ.get("OIBOT_WEB_DEV") == "1" and not _url.startswith("https") else None

    # ---- identity
    def session(request: Request) -> dict | None:
        raw = request.cookies.get(COOKIE)
        if not raw:
            return None
        try:
            s = signer.loads(raw)
        except BadSignature:
            return None
        return s if session_valid(s) else None  # too old, or issued before OIBOT_WEB_SESSION_EPOCH → logged out

    async def guild_member(guild, uid: int, max_age: float = 300):
        """Live guild member (roles decide the tier): the bot's TTL-cached lookup (get_member, then a REST fetch)."""
        return await bot.cached_member(guild, uid, max_age)

    async def look(reg, uid: int) -> tuple[bool, str, object | None]:
        """(may open it, membership answer, Discord member): the guild's owner, or in its server now (guild_routing —
        the one definition of "belongs to"; no timeout here, a page may wait for a slow fetch as it always did). A
        lookup Discord can't answer falls back to the last-known "yes" of the past 6 hours ('stale', §2.9): reads go on."""
        answer, member = await guild_routing.member_of(bot, reg, uid, timeout=None, stale_ok=True)
        return answer in ("yes", "stale") or reg.is_owner_id(uid), answer, member

    async def accessible_keys(uid: int, skip=None) -> list[str]:
        regs = [r for r in bot.registries.ordered() if r is not skip]
        looks = await asyncio.gather(*(look(r, uid) for r in regs))
        return [r.key for r, (ok, _, _) in zip(regs, looks) if ok]

    def requested(request: Request, guild: str | None, query: bool) -> str | None:
        if guild:
            return guild
        h = (request.headers.get(GUILD_HEADER) or "").strip()
        if h:
            return h
        return (request.query_params.get("g") or "").strip() or None if query else None

    async def selected_reg(request: Request, uid: int, guild: str | None = None, query: bool = True):
        """(reg, Discord member or None, moved-from name or None) for this request (design §5.32 "Web"):
        1. an explicit choice (`guild`, the X-Oibot-Guild header, or ?g= when `query`) — honoured or refused with
           NotMember naming what the person CAN open; a request that named its guild is never switched silently;
        2. the oibot_guild cookie, when this person may open it (otherwise fall through, moved-from = its name);
        3. the first guild they may open in Guilds.ordered() — the only "first" in the web, over their own list.
        A lookup Discord didn't answer ('unknown', and no last-known "yes" within 6 h) on 1. or 2. is a 503 (DiscordUnsure),
        never a move (K4) — with one guild as with several (§2.9: an outage never reads as "not a member")."""
        regs = bot.registries.ordered()
        many = len(regs) > 1
        by_key = {r.key: r for r in regs}
        want = requested(request, guild, query)
        if want is not None:
            reg = by_key.get(want)
            if reg is not None:
                ok, answer, member = await look(reg, uid)
                if ok:
                    request.state.membership = answer
                    return reg, member, None
                if answer == "unknown":
                    raise DiscordUnsure()
            # an UNLISTED guild is refused exactly like a key nobody serves: the 403 never names it (B10, design §5.49)
            raise NotMember(listed_name(reg), requested=want, guilds=await accessible_keys(uid, skip=reg))
        moved, tried = None, None
        ck = (request.cookies.get(GUILD_COOKIE) or "").strip()
        if ck:
            tried = by_key.get(ck)
            if tried is not None:
                ok, answer, member = await look(tried, uid)
                if ok:
                    request.state.membership = answer
                    return tried, member, None
                if answer == "unknown":
                    raise DiscordUnsure()
                # an UNLISTED guild answers exactly like a key nobody serves (B10): the cookie is only what the browser
                # sends, so naming the guild here would name it to anyone who sets the cookie to its key
                moved = tried.config.name if getattr(tried.config, "public", True) else (ck if many else None)
            elif many:
                moved = ck  # a guild that isn't served any more
        rest = [r for r in regs if r is not tried]
        looks = await asyncio.gather(*(look(r, uid) for r in rest))
        for r, (ok, answer, member) in zip(rest, looks):
            if ok:
                request.state.membership = answer
                return r, member, moved
        if any(answer == "unknown" for _, answer, _ in looks):
            raise DiscordUnsure()
        raise NotMember(listed_name(regs[0]) if not many else None)

    async def viewer(request: Request, guild: str | None = None, query: bool = True) -> Viewer | None:
        """None = not logged in (or no guild configured). Raises 403 (NotMember) for a Discord user who may not open
        the selected guild: the server's membership and roles are the whitelist — there is no separate user list.
        `guild` = an explicit choice (POST /api/guild); `query=False` ignores ?g= (a deep link to someone else's server)."""
        if request.headers.get("authorization"):  # the MCP server: bearer token → the owner; a wrong token is nobody
            v = mcp_viewer(request, bot, os.environ.get(MCP_TOKEN_ENV) or None)
            if v is not None and request.headers.get(ACTOR_HEADER):
                v = await mcp_actor(request, bot, v)  # D8: the named officer, validated now
            return v
        s = session(request)
        if not s and dev_user and request.client and request.client.host in ("127.0.0.1", "::1"):
            s = {"uid": int(dev_user), "name": "dev"}
        if not s:
            return None
        uid = int(s["uid"])
        if not bot.registries.ordered():
            return None
        reg, member, moved = await selected_reg(request, uid, guild, query)
        guild_obj = bot.get_guild(reg.config.discord_guild_id)
        officer = bot.officiates(member, guild_obj) if member else True  # per guild: owning B grants nothing in A
        owner = reg.is_owner_id(uid)
        name = member.display_name if member else (reg.members[uid].display_name if uid in reg.members else s.get("name", str(uid)))
        v = Viewer(uid, name, reg, officer, owner, moved=moved)
        v.stale = getattr(request.state, "membership", None) == "stale"  # reads go on (the last-known roles)
        if v.stale and not owner and request.method not in SAFE_METHODS:
            # §2.9: officer writes refuse on a stale membership — decided HERE, once, so no route (who(officer=True), a
            # route's own `v.officer` check, authorize(officer=v.officer)) can act on roles Discord didn't confirm now.
            # live_officer may still re-decide from a live lookup. The owner's rights come from the id, not the roles.
            v.officer, v.stale_write = False, True
        return v

    async def guild_choices(v: Viewer) -> list[dict]:
        """The selector's list: every guild this person may open, in ordered() order, with their role there
        (owner | officer | member, from that server's roles). Only /api/meta pays for the other guilds' lookups."""
        from .api import public_info

        regs = bot.registries.ordered()
        others = [r for r in regs if r is not v.reg]
        looks = dict(zip((r.key for r in others), await asyncio.gather(*(look(r, v.uid) for r in others))))
        out = []
        for r in regs:
            if r is v.reg:
                role = "owner" if v.owner else "officer" if v.officer else "member"
            else:
                ok, _, member = looks[r.key]
                if not ok:
                    continue
                role = "owner" if r.is_owner_id(v.uid) else "officer" if member is not None and bot.officiates(member, bot.get_guild(r.config.discord_guild_id)) else "member"
            out.append({"key": r.key, "name": r.config.name, "icon": public_info(bot, r)["icon"], "role": role})
        return out

    async def privilege(reg, uid: int, max_age: float = guild_routing.PRIV_WEB) -> str:
        """owner | officer | member | outside — from Discord roles, never stored: guild_routing.role_of (design §2.6)."""
        return await guild_routing.role_of(bot, reg, uid, max_age=max_age)

    async def live_officer(v: Viewer) -> bool:
        """`v.officer` decided NOW (PRIV_LIVE) for a write that needs officer or owner rights — the plain-text apply
        route calls it before `authorize`, as ConfigConfirmView's Apply does. The bearer (MCP, the owner) and the owner
        need no lookup; with the guild's server itself unknown to the gateway (the bot disconnected, or no Discord at
        all) the login-time answer stands. A member Discord can't confirm right now is no officer for this write (§2.9:
        reads continue on the cache, officer writes don't)."""
        if v.via == "mcp" or v.owner or v.reg is None or bot.get_guild(v.reg.config.discord_guild_id) is None:
            return v.officer
        r = await guild_routing.resolve_role(bot, v.reg, v.uid, max_age=guild_routing.PRIV_LIVE)
        v.officer = r.officer
        return v.officer

    # ---- auth
    @app.get("/auth/login")
    async def login(request: Request, next: str = "/"):
        if not client_id:
            return HTMLResponse("<p>Login isn't configured yet (DISCORD_CLIENT_ID missing).</p>", status_code=503)
        # The signed state carries a hash of a nonce that only this browser holds (short-lived cookie): a state
        # captured elsewhere can't complete a login here, and a stale one expires with the cookie.
        nonce = secrets.token_urlsafe(24)
        state = state_signer.dumps({"next": safe_next(next), "t": time.time(), "n": hashlib.sha256(nonce.encode()).hexdigest()})
        q = urlencode({"client_id": client_id, "redirect_uri": f"{origin(request)}/auth/callback", "response_type": "code", "scope": "identify", "state": state, "prompt": "none"})
        # Phones hand a discord.com link to the Discord app only when it is TAPPED (universal / app links ignore
        # redirects), so on mobile show a button instead of redirecting: one tap, and the app's "Authorize" sheet
        # opens with the account already signed in. Desktop keeps the straight redirect.
        ua = request.headers.get("user-agent", "")
        if re.search(r"iPhone|iPad|iPod|Android|Mobile", ua):
            resp = HTMLResponse(MOBILE_LOGIN_PAGE.format(url=html.escape(f"{DISCORD_OAUTH}?{q}", quote=True)))
        else:
            resp = RedirectResponse(f"{DISCORD_OAUTH}?{q}")
        resp.set_cookie(NONCE_COOKIE, nonce, max_age=STATE_TTL_S, httponly=True, secure=public_url.startswith("https"), samesite="lax", path="/auth")
        return resp

    @app.get("/auth/callback")
    async def callback(request: Request, code: str = "", state: str = ""):
        try:
            st = state_signer.loads(state)
        except BadSignature:
            return HTMLResponse(login_problem_page(LOGIN_BROKEN), status_code=400)
        try:
            issued = float(st.get("t") or 0)
        except (TypeError, ValueError):
            issued = 0.0
        if not (0 <= time.time() - issued <= STATE_TTL_S):
            return HTMLResponse(login_problem_page(LOGIN_SLOW), status_code=400)
        nonce = request.cookies.get(NONCE_COOKIE) or ""
        same_browser = bool(nonce) and secrets.compare_digest(hashlib.sha256(nonce.encode()).hexdigest(), str(st.get("n") or ""))
        if not code:
            return HTMLResponse(login_problem_page(LOGIN_REFUSED), status_code=400)
        async with httpx.AsyncClient(timeout=15) as hc:
            tok = await hc.post(f"{DISCORD_API}/oauth2/token", data={"client_id": client_id, "client_secret": client_secret, "grant_type": "authorization_code", "code": code, "redirect_uri": f"{origin(request)}/auth/callback"})
            if tok.status_code != 200:
                return HTMLResponse(login_problem_page(LOGIN_REFUSED), status_code=400)
            me = await hc.get(f"{DISCORD_API}/users/@me", headers={"Authorization": f"Bearer {tok.json()['access_token']}"})
        u = me.json()
        name = u.get("global_name") or u["username"]
        if not same_browser:
            # Phones: the login often starts in an in-app browser and Discord finishes it in the Discord app or the
            # system browser — a different cookie jar, so the nonce isn't here. The nonce exists to stop someone being
            # signed into an account silently; an explicit "continue as <name>" does the same job, so ask instead of failing.
            # The ticket only works in THIS browser (a hashed nonce in a cookie set with the page) and only once, so a
            # ticket copied out of someone's own confirm page can't sign another person's browser into their account.
            cnonce = secrets.token_urlsafe(24)
            ticket = confirm_signer.dumps({"uid": u["id"], "name": name, "next": safe_next(st.get("next")), "t": time.time(), "k": "confirm",
                                           "cn": hashlib.sha256(cnonce.encode()).hexdigest(), "j": secrets.token_hex(8)})
            page = HTMLResponse(CONFIRM_PAGE.format(name=html.escape(name), ticket=html.escape(ticket, quote=True)))
            page.set_cookie(CONFIRM_COOKIE, cnonce, max_age=CONFIRM_TTL_S, httponly=True, secure=public_url.startswith("https"), samesite="lax", path="/auth")
            return page
        resp = RedirectResponse(safe_next(st.get("next")), status_code=303)
        resp.set_cookie(COOKIE, signer.dumps({"uid": u["id"], "name": u.get("global_name") or u["username"], "iat": time.time()}), httponly=True, secure=public_url.startswith("https"), samesite="lax", max_age=SESSION_MAX_AGE_S)
        resp.delete_cookie(NONCE_COOKIE, path="/auth")
        return resp

    @app.post("/auth/confirm")
    async def confirm(request: Request):
        """Second half of a login that finished in a different browser than it started in: the person pressed Continue."""
        from urllib.parse import parse_qs

        if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            return HTMLResponse(login_problem_page(LOGIN_BROKEN), status_code=403)  # posted from another site's page
        form = parse_qs((await request.body()).decode("utf-8", "replace"))
        try:
            t = confirm_signer.loads((form.get("ticket") or [""])[0])
        except BadSignature:
            return HTMLResponse(login_problem_page(LOGIN_BROKEN), status_code=400)
        if t.get("k") != "confirm" or not (0 <= time.time() - float(t.get("t") or 0) <= CONFIRM_TTL_S):
            return HTMLResponse(login_problem_page(LOGIN_SLOW), status_code=400)
        cn = request.cookies.get(CONFIRM_COOKIE) or ""
        if not cn or not secrets.compare_digest(hashlib.sha256(cn.encode()).hexdigest(), str(t.get("cn") or "")):
            return HTMLResponse(login_problem_page(LOGIN_BROKEN), status_code=400)  # not the browser the page was shown in
        now = time.time()
        for j, until in list(used_tickets.items()):
            if until < now:
                used_tickets.pop(j, None)
        jti = str(t.get("j") or "")
        if not jti or jti in used_tickets:
            return HTMLResponse(login_problem_page(LOGIN_BROKEN), status_code=400)  # spent already
        used_tickets[jti] = now + CONFIRM_TTL_S
        resp = RedirectResponse(safe_next(t.get("next")), status_code=303)
        resp.delete_cookie(CONFIRM_COOKIE, path="/auth")
        resp.set_cookie(COOKIE, signer.dumps({"uid": t["uid"], "name": t["name"], "iat": time.time()}), httponly=True, secure=public_url.startswith("https"), samesite="lax", max_age=SESSION_MAX_AGE_S)
        return resp

    @app.get("/auth/whoami")
    async def whoami(request: Request):
        """The signed-in person's display name, or none: what the guide's site bar asks (boss_guide.SITE_WHO), so the
        guide itself stays one page for every visitor. Nothing about a guild; never cached."""
        from fastapi.responses import JSONResponse

        s = session(request)
        return JSONResponse({"name": str(s.get("name") or "") or None if s else None}, headers={"Cache-Control": "no-store"})

    @app.get("/auth/logout")
    async def logout():
        resp = RedirectResponse("/", status_code=303)
        resp.delete_cookie(COOKIE)
        return resp

    thumb_cache: dict[str, bytes] = {}

    @app.get("/img/raid/{rid}.png")
    async def raid_thumb(request: Request, rid: str, g: str | None = None, s: str | None = None):
        """The raid emblem with that guild's size / lockout / name: ?g=<key> (Discord fetches without cookies, so every
        caller names its guild), else the cookie, else the only guild; several guilds and none named → the game
        profile's defaults (never "the first guild", K15). An UNLISTED guild (B10) is used only for its members (the
        session) or with the signature its own cards carry (`s`, raid_views.raid_thumb_sig); anyone else gets the
        defaults, exactly as for a key nobody serves — the emblem never confirms an unlisted key exists."""
        import hmac as _hmac

        from ..raid_views import raid_thumb_sig

        async def may_see(r) -> bool:
            if r is None or getattr(r.config, "public", True):
                return r is not None
            sig = raid_thumb_sig(r.key, rid)
            if s and sig and _hmac.compare_digest(s, sig):
                return True
            sess = session(request)
            if not sess:
                return False
            try:
                ok, _answer, _member = await look(r, int(sess["uid"]))
            except Exception:  # noqa: BLE001 — a lookup that fails shows the defaults
                return False
            return ok

        guilds = bot.registries
        reg = None
        for cand in (guilds.by_key.get(g or ""), guilds.by_key.get(request.cookies.get(GUILD_COOKIE) or ""), guilds.only()):
            if cand is not None and await may_see(cand):
                reg = cand
                break
        if reg is not None:
            if rid not in reg.profile.raids:
                raise HTTPException(404)
            rd, prof = reg.raid_def(rid), reg.profile.name
        else:
            profile = next((r.profile for r in guilds.ordered() if rid in r.profile.raids), None)
            if profile is None:
                raise HTTPException(404)
            rd, prof = dict(profile.raids[rid] or {}), profile.name
        key = f"{prof}:{rid}:{rd.get('name', rid)}:{rd.get('size')}:{rd.get('lockout_days')}"
        if key not in thumb_cache:
            thumb_cache[key] = await asyncio.to_thread(render.raid_thumb_png, rid, rd.get("name", rid), int(rd.get("size") or 0), int(rd.get("lockout_days") or 7))
        return Response(thumb_cache[key], media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})

    badge_cache: dict[str, bytes] = {}
    icon_dir.mkdir(parents=True, exist_ok=True)

    icon_miss: dict[str, float] = {}  # names the CDN answered 404 for → when that answer expires (1 h): scanners can't drive upstream fetches
    ICON_MISS_TTL = 3600

    @app.get("/img/icon/{name}.jpg")
    async def cdn_icon(name: str, abbr: str | None = None):
        """A game icon from the CDN, cached. With no CDN (a scratch server) a missing one is the generated badge: the
        profile's own `abbr` when the page sends it (?abbr=SA — the Assignments section), else letters from the name."""
        if not re.fullmatch(r"[a-z0-9_]{3,64}", name):
            raise HTTPException(404)
        f = icon_dir / f"{name}.jpg"
        if not f.exists() and icon_cdn is None:  # nothing is fetched here: the generated badge stands in
            label = abbr if abbr and re.fullmatch(r"[A-Za-z]{1,4}", abbr) else name.rsplit("_", 1)[-1][:2].upper()
            key = f"icon:{name}:{label}"
            if key not in badge_cache:
                badge_cache[key] = render.buff_badge_png(label, "#8A93A6", 56)
            return Response(badge_cache[key], media_type="image/png", headers={"Cache-Control": "no-store"})
        if not f.exists():
            now = time.time()
            if icon_miss.get(name, 0) > now:
                raise HTTPException(404)
            try:
                async with httpx.AsyncClient(timeout=10) as hc:
                    r = await hc.get(icon_cdn.format(name=name))
                if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
                    if len(icon_miss) > 2000:  # keep the negative cache bounded; drop what has expired
                        for k in [k for k, t in icon_miss.items() if t <= now]:
                            icon_miss.pop(k, None)
                    icon_miss[name] = now + ICON_MISS_TTL
                    raise HTTPException(404)
                f.write_bytes(r.content)
            except httpx.HTTPError:
                raise HTTPException(502)
        return Response(f.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})

    @app.get("/img/class/{cls}.png")
    async def class_icon(cls: str):
        if cls not in render.CLASS:
            raise HTTPException(404)
        key = f"class:{cls}"
        if key not in badge_cache:
            badge_cache[key] = render.class_badge_png(cls, 64)
        return Response(badge_cache[key], media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/img/role/{role}.png")
    async def role_icon(role: str):
        if role not in render.ROLE_COLOUR:
            raise HTTPException(404)
        key = f"role:{role}"
        if key not in badge_cache:
            badge_cache[key] = render.role_badge_png(role, 64)
        return Response(badge_cache[key], media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/favicon.svg", include_in_schema=False)
    @app.get("/favicon.ico", include_in_schema=False)
    @app.get("/apple-touch-icon.png", include_in_schema=False)
    @app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
    async def site_icon(request: Request):
        """The site's mark (site_head.ICON_FILES), at the root where browsers and phones look for it."""
        name = request.url.path.lstrip("/").replace("-precomposed", "")
        return Response((SITE_ICON_DIR / name).read_bytes(), media_type=ICON_FILES[name], headers={"Cache-Control": "public, max-age=86400"})

    FONT_DIR = HERE / "static" / "fonts"

    @app.get("/fonts/{name}", include_in_schema=False)
    async def site_font(name: str):
        """The site's own copy of its web fonts (scripts/fetch_fonts.py): fonts.css and the woff2 files it names, whose
        names carry their hash, so they never change and cache for a year."""
        f = FONT_DIR / name
        if "/" in name or name.startswith(".") or not f.is_file() or not (name.endswith(".woff2") or name in ("fonts.css", "OFL.txt")):
            raise HTTPException(404)
        kind = "font/woff2" if name.endswith(".woff2") else "text/css" if name.endswith(".css") else "text/plain"
        return Response(f.read_bytes(), media_type=kind, headers={"Cache-Control": "public, max-age=31536000, immutable" if kind == "font/woff2" else "public, max-age=86400"})

    @app.exception_handler(StarletteHTTPException)
    async def _not_found(request: Request, exc: StarletteHTTPException):
        """An address with no page behind it: a browser asking for a page gets a page that says so and links home; an
        API call, an image or a tool keeps the JSON answer it always had."""
        page_ask = request.method in SAFE_METHODS and "text/html" in request.headers.get("accept", "")
        if exc.status_code == 404 and page_ask and not request.url.path.startswith(("/api/", "/img/", "/auth/", "/strats/replay/")):
            return HTMLResponse(dressed(request, not_found_page()), status_code=404)
        from fastapi.exception_handlers import http_exception_handler

        return await http_exception_handler(request, exc)

    @app.get("/healthz")
    async def healthz(request: Request):
        """Liveness for launchd tooling (menubar, the apply job): the bot user, the guild count, and how many guilds' Discord
        servers the bot sees, for this machine or the MCP bearer only (anyone else reads `ok` alone). `per_guild` (each guild KEY → whether the bot sees its server) only for this machine (a
        loopback request without proxy headers) or the MCP bearer: anonymous callers through the tunnel never learn a
        guild's key (an unlisted guild's key is what its cookie would need, B10). `guilds_failed` = guild folders that
        didn't load (their names are in the log)."""
        get_guild = getattr(bot, "get_guild", None)
        regs = bot.registries.ordered() if hasattr(bot.registries, "ordered") else list(bot.registries.by_discord.values())
        per = {r.key: {"server": bool(get_guild and get_guild(r.config.discord_guild_id) is not None)} for r in regs}
        out = {"ok": True, "bot": str(bot.user) if bot.user else None, "guilds": len(regs), "servers_seen": sum(1 for x in per.values() if x["server"]),
               "guilds_failed": len(getattr(bot.registries, "load_errors", None) or [])}
        if local_request(request) or mcp_authorized(request, os.environ.get(MCP_TOKEN_ENV) or None, bot):
            out["per_guild"] = per
            return out
        return {"ok": out["ok"]}  # through the tunnel: up or not, nothing about the bot or its guilds (audit, 2026-12-15)

    from .api import public_card

    def guild_infos() -> list[dict]:
        """Every LISTED guild's public facts (public_info + key), in Guilds.ordered() order (an unlisted guild — B10,
        GuildConfig.public False — has no card for anyone; its members reach it by logging in)."""
        return [{**public_card(bot, r), "notes": boss_notes.has_notes(r.profile.root)} for r in listed(bot)]

    @app.get("/schedule", response_class=HTMLResponse)
    async def public_schedule(request: Request, g: str | None = None):
        """The public raid schedule (PUB-05): no login, words only (the next three runs per schedule, 12-hour guild
        time), nothing about members. `?g=<key>` picks a listed guild; an unknown or unlisted key is the same 404 (an
        unlisted guild is never confirmed to exist). Without `g`: the only listed guild's page (test servers left out), else an index."""
        regs = listed(bot)
        if g:
            reg = next((r for r in regs if r.key == g.strip()), None)
        else:
            own = [r for r in regs if not getattr(r.config, "test_server", False)]  # the guild's own page, not a test server's
            if len(own) == 1:
                regs = own
            if len(regs) > 1:
                return HTMLResponse(dressed(request, schedule_index_page([public_card(bot, r) for r in regs])))
            reg = regs[0] if regs else None
        if reg is None:
            return HTMLResponse(dressed(request, no_schedule_page()), status_code=404)
        info = {**public_card(bot, reg), "notes": boss_notes.has_notes(reg.profile.root)}
        return HTMLResponse(dressed(request, await asyncio.to_thread(schedule_page, reg, info)))

    @app.get("/strats", response_class=HTMLResponse)
    async def public_strats(request: Request, game: str | None = None):
        """/strats. On the front address the guide IS the front page, so /strats goes there (a #boss in the link
        stays with the browser); everywhere else the page itself, as always."""
        if on_front(request):
            return RedirectResponse("/" + (f"?{urlencode({'game': game})}" if game else ""), status_code=301)
        return await guide_page(game)

    guide_parts: dict[tuple, tuple] = {}  # (game, home, label, site, ?game) → (guide, replays, page, {spec: fragment})

    async def guide_render(root: Path, game: str | None, home: str = "/", home_label: str = "Home", site: bool = False):
        """The guide as the site serves it (boss_guide.page_parts: the page, and each spec's blocks to fetch), or None
        with no guide. Built once per guide and replays (both are replaced, not changed, when they refresh)."""
        guide = await boss_guide.current(root)
        if guide is None or not guide.raids:
            return None
        replays = await boss_guide.current_replays(root)
        key = (root.name, home, home_label, site, bool(game))
        hit = guide_parts.get(key)
        if hit and hit[0] is guide and (hit[1] is replays or not (hit[1] or replays)):
            return hit[2], hit[3]
        prof = await asyncio.to_thread(boss_guide.profile_of, root)
        classes = {c: sorted({str(s.get("role")) for s in specs.values() if s.get("role")}) for c, specs in prof.classes.items()}
        specs = {f"{c}:{s}": str(v.get("role") or "") for c, sp in prof.classes.items() for s, v in sp.items()}
        q = f"?game={root.name}" if game else ""
        pg, frags = await asyncio.to_thread(boss_guide.page_parts, guide, prof.icons, classes, specs=specs, replays=replays,
                                            replay_url="/strats/replay/{id}.json" + q, home=home, home_label=home_label, site=site,
                                            spec_url="/strats/spec/{sk}.html" + q)
        guide_parts[key] = (guide, replays, pg, frags)
        return pg, frags

    async def guide_page(game: str | None = None, home: str = "/", home_label: str = "Home", site: bool = False):
        """The public raid guide (boss_guide.py: a game profile's boss_guide.yaml) or, with no guide, the boss notes
        (boss_notes.py: boss_notes.md); both also from OIBOT_BOSS_NOTES_URL's folder. No login, and NO guild: the
        owner shares this page with anyone (2026-12-10), so it names no server and reads no guild — an old `?g=` is
        ignored. The game is the one whose profile folder has a guide or notes; `?game=<folder>` picks when several do."""
        roots = boss_guide.games()
        if game:
            roots = [r for r in roots if r.name == game.strip()]
        empty = HTMLResponse(boss_notes.empty_page(), status_code=404, headers={"Content-Security-Policy": boss_notes.CSP})
        if len(roots) != 1:
            return empty
        parts = await guide_render(roots[0], game, home, home_label, site)
        if parts is not None:
            return HTMLResponse(parts[0], headers={"Content-Security-Policy": boss_guide.CSP, "Cache-Control": "public, max-age=300"})
        notes = await boss_notes.current(roots[0])
        if notes is None or not notes.raids:
            return empty
        return HTMLResponse(boss_notes.page(notes), headers={"Content-Security-Policy": boss_notes.CSP, "Cache-Control": "public, max-age=300"})

    @app.get("/strats/spec/{sk}.html")
    async def public_strats_spec(sk: str, game: str | None = None):
        """One class and spec's blocks of the guide (its prep lists, kits and cooldowns, boss_guide.page_parts), fetched by
        the guide when that spec is picked. A spec with nothing logged answers empty; a spec the game lacks is a 404."""
        roots = boss_guide.games()
        if game:
            roots = [r for r in roots if r.name == game.strip()]
        parts = await guide_render(roots[0], game) if len(roots) == 1 else None
        prof = await asyncio.to_thread(boss_guide.profile_of, roots[0]) if parts else None
        c, _, sp = sk.partition(":")
        if parts is None or sp not in (prof.classes.get(c) or {}):
            raise HTTPException(404)
        return HTMLResponse(parts[1].get(sk, ""), headers={"Content-Security-Policy": boss_guide.CSP, "Cache-Control": "public, max-age=300"})

    @app.get("/strats/replay/{eid}.json")
    async def public_strats_replay(eid: str, game: str | None = None, kill: int = 0):
        """One kill of a boss's replay for the /strats Positions section (boss_guide.Kill: roles, classes, specs,
        tracks; no names): kill 0 is the fastest, 1 and 2 the next. The game is picked as /strats picks it."""
        from fastapi.responses import JSONResponse, Response

        roots = boss_guide.games()
        if game:
            roots = [r for r in roots if r.name == game.strip()]
        rp = (await boss_guide.current_replays(roots[0])).get(eid) if len(roots) == 1 else None
        body = boss_guide.kill_json(rp, kill) if rp is not None else None
        if body is None:
            return JSONResponse({"error": "no replay for that boss"}, status_code=404)
        return Response(body, media_type="application/json",
                        headers={"Cache-Control": "public, max-age=300"})

    @app.exception_handler(NotMember)
    async def _not_member(request: Request, exc: NotMember):
        """Wins over the generic HTTPException handler (api.py) by class. The API keeps its 403 JSON (the SPA then
        switches to a guild in `guilds`, or shows the not-a-member screen from /api/public when there is none); a page
        request gets the friendly page with every server's Join button."""
        if request.url.path.startswith("/api/"):
            from fastapi.responses import JSONResponse

            return JSONResponse({"error": exc.detail, "not_member": True, "guild": exc.requested, "guilds": exc.guilds}, status_code=403)
        return HTMLResponse(dressed(request, not_member_page(guild_infos())), status_code=403)

    @app.exception_handler(DiscordUnsure)
    async def _unsure(request: Request, exc: DiscordUnsure):
        """K4 503: the API keeps its JSON (with `retry`, the SPA offers Try again); a page request (/, /app/*) gets a
        page with Try again instead of raw JSON."""
        if request.url.path.startswith("/api/"):
            from fastapi.responses import JSONResponse

            return JSONResponse({"error": exc.detail, "retry": True}, status_code=503, headers=exc.headers)
        if request.url.path == "/":
            g = (request.query_params.get("g") or "").strip()
            retry = "/?" + urlencode({"g": g}) if g else "/"
        else:
            retry = safe_next(request.url.path + (f"?{request.url.query}" if request.url.query else ""))  # in-app paths only
        return HTMLResponse(dressed(request, unsure_page(retry)), status_code=503, headers=exc.headers)

    @app.get("/", response_class=HTMLResponse)
    async def home(request: Request, game: str | None = None):
        """The homepage; on the front address, the raid guide for everyone, signed in or not (the same page for every
        visitor, so it stays cacheable and reads no session), its corner link the guild homepage."""
        if on_front(request):
            return await guide_page(game, site=True)
        return await guild_home(request)

    @app.get("/guild", response_class=HTMLResponse)
    async def guild_home(request: Request):
        """The guild homepage (who we are, Join, Log in; a signed-in member goes on to Me): `/` everywhere but on the
        front address, and /guild on every address."""
        g = (request.query_params.get("g") or "").strip()
        try:
            v = await viewer(request)
        except NotMember as e:
            if not (g and e.guilds):
                raise
            # a link to a server this person isn't in, and they are in another: into the app, which opens one of
            # theirs and says so (spa() and the K16 notice) — never the "not in any of these servers" page
            return RedirectResponse("/app/me?" + urlencode({"g": g}), status_code=302)
        if v is None:
            return HTMLResponse(dressed(request, landing_page(guild_infos())))
        return RedirectResponse("/app/me?" + urlencode({"g": g}) if g else "/app/me", status_code=302)

    # old short addresses; the Rosters page is the Events page now (phase 4): /rosters goes to /app/rosters, where the
    # SPA's RostersRedirect reads the #run-<key> the browser keeps across this redirect and opens that run's event
    for _old, _new in (("/admin", "/app/members"), ("/admin/build", "/app/rosters"), ("/bank", "/app/members"), ("/rosters", "/app/rosters"), ("/raids", "/app/raids"), ("/config", "/app/config"), ("/ops", "/app/ops")):
        app.add_api_route(_old, (lambda new: (lambda: RedirectResponse(new, status_code=301)))(_new), methods=["GET"])

    from .api import install_api

    install_api(app, bot, viewer=viewer, privilege=privilege, guild_choices=guild_choices, live_officer=live_officer)
    return app


async def serve(bot) -> None:
    """Run uvicorn inside the bot's event loop when OIBOT_WEB_BIND is set."""
    bind, url = web_config()
    if not bind:
        print("web dashboard disabled (set OIBOT_WEB_BIND, e.g. 127.0.0.1:8788)")
        return
    import uvicorn

    host, _, port = bind.rpartition(":")
    # Trust X-Forwarded-* only from the local cloudflared, never from arbitrary clients
    config = uvicorn.Config(create_app(bot), host=host or "127.0.0.1", port=int(port), log_level="warning", proxy_headers=True, forwarded_allow_ips=os.environ.get("OIBOT_WEB_PROXY_IPS", "127.0.0.1"))
    server = uvicorn.Server(config)
    print(f"web dashboard on http://{bind} (public {url})")
    await server.serve()
