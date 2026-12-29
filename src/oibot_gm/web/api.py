"""JSON API for the React front end (frontend/ → static/app, served at /app).

Same identity as the HTML pages (session cookie, guild membership as the whitelist). Every route acts on the guild
`web/app.py selected_reg` picked for the request (`v.reg`: the X-Oibot-Guild header, ?g=, the oibot_guild cookie, or
the first guild the person may open); live updates are scoped to it too. Mutations go through the
same Registry / raidcycle functions the Discord commands call. CSRF: every POST must carry
`X-Requested-With: oibot` — a header a cross-site form cannot set — and the session cookie is SameSite."""
from __future__ import annotations

import asyncio
import functools
import logging
import contextlib
import inspect
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional, TypeVar
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, ValidationError

from .. import comp as comp_mod, inbox, ops as ops_mod, raid_views as dr, raidcycle as rc, render, teamrun
from .. import consequences as cq
from .. import event_view, raid_page
from .. import armory as armory_mod, discord_armory, standing as standing_mod
from .api_prices import prices_meta
from .api_armory import char_extras as armory_extras
from .. import professions as professions_mod
from .. import guild_routing
from ..consequences import consequences_json, regular_remove as regular_remove_lines
from ..presets import DURATIONS, PRESETS
from ..registry import ABSENCE_REASON_MAX, DECISION_NOTE_MAX, MAX_ABSENCE_DAYS, RANKS, CharactersChanged, Member, is_superuser
from ..registry import CLASS_WORDS, MAX_SCHEDULE_ROSTERS, PLAIN_GROUPS, schedule_class, QUESTIONS_MAX, PLAIN_MODES, PLAIN_WEB, PLAIN_WHO, RAID_BOOL_FIELDS, RAID_HOURS_FIELDS, OWN_RAID_HOURS, OWN_RAID_NAME_MAX, OWN_RAID_SIZES, RAID_WEIGHT_DEFAULTS, SCHEDULE_CADENCE, SCHEDULE_KINDS, SPLIT_POLICIES, RegistryError
from ..roster import coverage as cov_mod
from .api_me import me_sheet_row
from .api_memory import own_rows
from .api_setup import discord_ready
from .app import GUILD_COOKIE, NotMember, login_href, owner_name, set_guild_cookie

HERE = Path(__file__).parent
APP_DIR = HERE / "static" / "app"

# The app's page on the front address (web/app.py on_front): the site bar and the guide's paper are IN the page, so a
# reader coming from the guide sees the same bar at once and never the old dark page while the app starts. FRONT_HEAD
# runs before anything paints (html[data-front] = App.tsx knows the address before /api/meta answers; data-skin = the
# reader's Dark choice, guide.theme); FRONT_ROOT is what #root holds until the app mounts and draws the same bar itself
# (frontend SiteBar; skin.css .sitebar). The colours are skin.css's paper and bar.
FRONT_HEAD = ('<script>(()=>{const h=document.documentElement;h.dataset.front="1";let d=false;'
              'try{d=localStorage.getItem("guide.theme")==="dark"}catch(e){}h.dataset.skin=d?"dark":"light"})()</script>'
              '<style>html[data-skin=light]{background:#E9EBE7}html[data-skin=dark]{background:#0B0C0B}</style>')
FRONT_ROOT = ('<header class="sitebar shell"><span class="sp"></span><a href="/">Strats</a><a class="on" href="/app/me">Guild</a>'
              '<span class="grow"></span><button type="button" class="thm" tabindex="-1"><i></i>Dark</button></header>')


def front_shell(index: str) -> str:
    """index.html as the front address serves it: FRONT_HEAD first in <head>, FRONT_ROOT inside #root. A page without
    those two marks is returned as it is (the app still works; it only starts as it did before)."""
    if "<head>" not in index or '<div id="root"></div>' not in index:
        return index
    return index.replace("<head>", "<head>" + FRONT_HEAD, 1).replace('<div id="root"></div>', f'<div id="root">{FRONT_ROOT}</div>', 1)
STARTED = time.time()  # fallback when the bot has no start stamp
from ..constants import CONFIRM_WORDS, LEVEL_WORDS, MARK, MARK_WORDS, PAGE_WORDS, ROLES  # noqa: E402 — the order role counts are shown in; the run vocabulary (meta)
from ..raid_buttons import RUN_WORDS  # noqa: E402 — the run verbs' labels, the Discord buttons' own
from ..registry import COMP_NOTE_MAX, DEFAULT_RAID_SIZE, RESERVED_SCHEDULE_IDS, SCHEDULE_TIMING, row_lineup, schedule_name  # noqa: E402

ASK_MAX = 1500  # help.answer reads this much of a question
RAID_NEEDS_SPEC = "A switch for one raid needs the spec they play there, with Join or Bench."  # /api/run/{key}/set with `raid`
ASK_DOWN = "The bot can't read sentences right now — use the controls on this page."  # dual interfaces §2.7, LLM down

M = TypeVar("M", bound=BaseModel)


# ---- request bodies (S8): the few POSTs that need a field use a model; a missing/bad field is a 400, not a 500
class LabelBody(BaseModel):
    label: str


class StartBody(BaseModel):
    start: str


class UidStartBody(BaseModel):
    uid: int
    start: str


class PlacementBody(BaseModel):
    roster: str
    answer: Optional[str] = None


class InstanceBody(BaseModel):
    instance: str


class IdBody(BaseModel):
    id: str


def parse(d: dict, model: type[M]) -> M:
    """Validate a JSON body against a model; a ValidationError becomes a 400 naming the field."""
    try:
        return model.model_validate(d)
    except ValidationError as e:
        first = e.errors()[0] if e.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", ())) or "body"
        raise HTTPException(400, f"{loc}: {first.get('msg', 'invalid')}")


def as_int(value, what: str = "id") -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HTTPException(400, f"{what} must be a number")


def need_owner(v) -> None:
    """Owner-only endpoints: 403 for everyone else (officers included)."""
    if not v.owner:
        raise HTTPException(403, "Owner only.")


log = logging.getLogger(__name__)


def public_info(bot, reg) -> dict:
    """What anyone may see (the homepage, the not-a-member page, GET /api/public): the guild's name, its public blurb,
    the Discord invite and whether applications are open, plus the server's icon. Nothing personal, no member names."""
    if reg is None:
        return {"name": "oibot_GM", "about": None, "invite_url": None, "recruiting": False, "icon": None}
    cfg = reg.config
    guild = bot.get_guild(cfg.discord_guild_id)
    icon = getattr(guild, "icon", None) if guild is not None else None
    return {"name": cfg.name, "about": cfg.about or None, "invite_url": cfg.invite_url or None, "recruiting": bool(cfg.recruitment.open),
            "icon": str(icon.with_size(128).url) if icon is not None and hasattr(icon, "with_size") else None}


def public_card(bot, reg) -> dict:
    """public_info plus the guild key: one card on the several-guild homepage, the not-a-member page and the selector."""
    return {**public_info(bot, reg), "key": reg.key, "test": bool(getattr(reg.config, "test_server", False))}


def schedule_choice_label(reg, key: str) -> str:
    """An applicant's schedule id as words: 'Barrow Deeps · Tuesdays and Thursdays 7:30 PM'."""
    sid = reg.config.schedule_aliases.get(str(key), str(key))
    try:
        sc = reg.schedule_entry(sid)
    except RegistryError:
        return reg.series_label(key)  # a removed schedule: "A removed Barrow Deeps schedule", never the key
    rid = sc["raid"]
    title = sc.get("name") or None  # phase 3: every schedule has a name of its own
    return f"{reg.raid_def(rid).get('name', rid)} · " + (f"{title}: " if title else "") + reg.schedule_label(rid, sc)


def recruitment_json(reg) -> dict:
    cfg = reg.config
    return {"open": cfg.recruitment.open, "apply_first": cfg.recruitment.apply_first, "note": cfg.recruitment.note or "", "invite_url": cfg.invite_url or "",
            "questions": [q.model_dump() for q in cfg.recruitment.questions], "member_role_ids": [str(r) for r in cfg.member_role_ids],
            "questions_max": QUESTIONS_MAX}


def application_json(reg, a) -> dict:
    """One application for the officers' Applications page / MCP: full answers, `prior` ("Applied before: declined 12 Mar
    by Jonny — full on healers"), every earlier verdict (`history`), what Accept did about the member role (`role_note`,
    D31) and, while open, THE consequence sentences of each verdict (discord_registry.application_consequence — the
    Discord decide screen prints the same)."""
    from ..discord_registry import application_consequence

    out = {"uid": str(a.discord_id), "display_name": a.display_name, "label": a.label, "cls": a.cls, "spec": a.spec, "offspec": a.offspec,
           "schedules": [schedule_choice_label(reg, s) for s in a.schedules], "answers": list(a.answers), "availability": a.availability,
           "about": a.about, "logs_url": a.logs_url, "source": a.source, "status": a.status,
           "created": reg.local12(a.created_at), "decided": reg.local12(a.decided_at) if a.decided_at else None,
           "decided_by": a.decided_by, "note": a.decision_note, "prior": reg.prior_decision_line(a), "role_note": a.role_note,
           "history": [{"label": h.get("label"), "status": h.get("status"), "by": h.get("by"), "note": h.get("note"),
                        "when": reg.local12(h["at"]) if h.get("at") else None} for h in a.history]}
    if a.status == "open":
        from ..configops import render

        out["consequence"] = {k: [render(x, reg, "web").removeprefix("-# ") for x in application_consequence(reg, a, k == "accept")] for k in ("accept", "decline")}
    return out


# §2.9: an officer write while Discord can't confirm the roles (the last-known "yes" of the past 6 h keeps reads going)
STALE_OFFICER = "Discord can't confirm your officer role right now — reading works, changes wait. Try again in a moment."
HISTORY_PAGE = 8  # past runs per raid in /api/rosters (the Test bench's cards); GET /api/runs pages the rest
from .api_ops import PREVIEW_TTL  # noqa: E402,F401 — the preview tokens live in api_ops (the structured ops path)


_TZ_GROUPS: list[dict] | None = None


def timezone_groups(current: str | None = None) -> list[dict]:
    """Every timezone the host knows, grouped by region as the TimezoneWizard groups them — [{group, items: [{value, label}]}]
    (Mantine's grouped Select data): value = the IANA name the setting stores, label = the city in words. UTC on its own;
    a current zone outside the regions (a legacy alias) is kept under Other so the select can show it."""
    global _TZ_GROUPS
    from ..flows_config import TZ_REGIONS, city_words, tz_cities

    if _TZ_GROUPS is None:
        _TZ_GROUPS = [{"group": "UTC", "items": [{"value": "UTC", "label": "UTC (no daylight saving)"}]}] + [
            {"group": r, "items": [{"value": z, "label": city_words(z)} for z in tz_cities(r)]} for r in TZ_REGIONS if tz_cities(r)]
    known = {i["value"] for g in _TZ_GROUPS for i in g["items"]}
    if current and current not in known:
        return [*_TZ_GROUPS, {"group": "Other", "items": [{"value": current, "label": current}]}]
    return _TZ_GROUPS


def about_max() -> int:
    from ..flows_config import ABOUT_MAX

    return ABOUT_MAX


def install_api(app: FastAPI, bot, *, viewer, privilege, guild_choices, live_officer=None) -> None:
    @contextlib.asynccontextmanager
    async def solving(reg, key: str):
        """The run's solver single-flight (RaidMixin.solving — shared with chat, MCP, the scheduler and the cards);
        a second caller gets a 409 instead of queueing. Keyed (guild, run key)."""
        try:
            async with bot.solving(reg, key):
                yield
        except rc.SolverBusy as e:
            raise HTTPException(409, str(e))

    async def who(request: Request, officer: bool = False):
        v = await viewer(request)
        if v is None:
            raise HTTPException(401, "login required")
        if officer and not v.officer:
            if getattr(v, "stale_write", False):  # §2.9: the roles are the last-known ones — reads go on, officer writes wait
                raise HTTPException(503, STALE_OFFICER, headers={"Retry-After": "5"})
            raise HTTPException(403, "Officers only.")
        request.state.reg, request.state.via = v.reg, v.via  # the guild and surface an unexpected error's ops line goes to (_api_errors)
        return v

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        """Every mutation on the API is logged (who, what, status) — the file is the audit trail next to the ops feed."""
        response = await call_next(request)
        if request.method != "GET" and request.url.path.startswith("/api/"):
            try:
                v = await viewer(request)
            except Exception:  # noqa: BLE001 — not logged in / not a member: still worth a line
                v = None
            via = getattr(v, "via", "web")
            # two guilds share out/oibot.log; POST /api/guild names the guild it switched TO
            g = getattr(request.state, "oibot_guild", None) or getattr(getattr(v, "reg", None), "key", None)
            log.info("api %s %s uid=%s status=%s%s%s", request.method, request.url.path, getattr(v, "uid", None), response.status_code,
                     f" guild={g}" if g else "", "" if via == "web" else f" via={via}")
        return response

    # ---- resolvers: the MCP server (and any client) may name people and runs the way officers do
    def resolve_member(reg, ref, what: str = "member"):
        """A member from a Discord id, a display name or a character name (case-insensitive; a unique prefix or
        substring also works). Ambiguous → 400 listing the candidates; unknown → 400."""
        raw = str(ref if ref is not None else "").strip()
        if not raw:
            raise HTTPException(400, f"{what} required")
        if raw.lstrip("<@!>").isdigit():
            m = reg.members.get(int(raw.strip("<@!>")))
            if not m:
                raise HTTPException(400, "unknown member")
            return m
        n = raw.lower()
        exact = [m for m in reg.members.values() if m.display_name.lower() == n]
        if len(exact) == 1:
            return exact[0]
        hit = reg.find(raw)
        if hit:
            return hit[0]
        loose = [m for m in reg.members.values() if n in m.display_name.lower() or any(c.name and n in c.name.lower() for c in m.characters)]
        if len(loose) == 1:
            return loose[0]
        if loose:
            raise HTTPException(400, f"{raw}: which one? " + ", ".join(sorted(m.display_name for m in loose)[:12]))
        raise HTTPException(400, f"unknown member {raw}")

    def member_ref(d: dict):
        """The body names a member as `uid` (the site) or `member` (name / character / id)."""
        return d.get("member") if d.get("member") not in (None, "") else d.get("uid")

    def find_live(reg, rs, ref: str):
        """A live run from its key, its roster key, or the raid it is for (id or name; 'tonight's Barrow Deeps').
        Several live runs for that raid → 400 listing their keys; nothing live → 404."""
        key = (ref or "").strip()
        ev = rs.events.get(key) or rs.for_team(key)
        if ev and ev.state not in ("done", "cancelled"):
            return ev
        n = key.lower()
        raids = [rid for rid in reg.profile.raids if rid.lower() == n or reg.raid_def(rid).get("name", rid).lower() == n]
        if not raids:
            raids = [rid for rid in reg.profile.raids if n and (n in rid.lower() or n in reg.raid_def(rid).get("name", rid).lower())]
        evs = [e for e in rs.live() if e.instance in raids] if len(raids) == 1 else []
        if len(evs) == 1:
            return evs[0]
        if len(evs) > 1:
            raise HTTPException(400, f"{reg.raid_def(raids[0]).get('name', raids[0])} has several live events: " + ", ".join(dr.run_title(reg, e) for e in evs) + ". Say which one.")
        if len(raids) > 1:
            raise HTTPException(400, f"{key}: which raid? " + ", ".join(raids))
        raise HTTPException(404, "That event is closed." if key in rs.events else "There is no live event by that name." + (" Live now: " + ", ".join(dr.run_title(reg, e) for e in rs.live()) + "." if rs.live() else ""))

    async def body(request: Request, officer: bool = False):
        if request.headers.get("x-requested-with") != "oibot":
            raise HTTPException(403, "Missing request marker.")
        v = await who(request, officer=officer)
        try:
            d = await request.json()
        except ValueError:
            d = {}
        return v, (d if isinstance(d, dict) else {})

    async def run(request: Request, fn, officer: bool = False):
        """Apply a mutation and answer {message}; RegistryError/ValueError → 400 with the reason. Anything else is a bug:
        500 with configops.GENERIC_ERROR for the person and an ops error line (the owner's DM) with the details — never
        a type name in a reply (dual interfaces §2.7, configops.user_error)."""
        from ..configops import GENERIC_ERROR, report_error

        v, d = await body(request, officer=officer)
        try:
            msg = await asyncio.to_thread(fn, v, d)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001 — refusals read as written; bugs read as GENERIC_ERROR
            text = await report_error(bot.ops, v.reg.config, e, f"[{v.via}] {v.name} {request.url.path}")
            return JSONResponse({"error": text}, status_code=500 if text == GENERIC_ERROR else 400)
        await ops_mod.audited(bot.ops, v.reg, v.name, msg, via=v.via, by_id=v.uid)  # '[web] Jon: …' / '[mcp] Jon: …'
        return {"message": msg}

    @app.exception_handler(Exception)
    async def _api_errors(request: Request, exc: Exception):
        """A route that raised anything else under /api/: the person (and an MCP tool, whose ToolError repeats the
        `error` text) reads configops.user_error, never a traceback; the owner gets the details through ops."""
        from ..configops import GENERIC_ERROR, user_error

        if not request.url.path.startswith("/api/"):
            raise exc
        text = user_error(exc)
        if text == GENERIC_ERROR:
            log.exception("api %s failed", request.url.path, exc_info=exc)
            try:
                state = getattr(request, "state", None)
                reg = getattr(state, "reg", None)
                cfg = reg.config if reg is not None else None
                if cfg is not None:  # the surface tag comes from the viewer when one was resolved, so an MCP call is tagged as MCP
                    via = getattr(state, "via", None) or ("mcp" if request.headers.get("authorization") else "web")
                    await bot.ops.emit(cfg, "error", f"[{via}] {request.url.path}: {type(exc).__name__}: {str(exc)[:300]}", exc=exc)
            except Exception:  # noqa: BLE001 — the reply still goes out
                log.exception("ops emit failed")
        return JSONResponse({"error": text}, status_code=500 if text == GENERIC_ERROR else 400)

    async def maybe_await(value):
        """Bot verbs are coroutines when they talk to Discord; registry verbs are plain. Callers don't care which."""
        return await value if inspect.isawaitable(value) else value

    def table_rows(rows) -> list[dict]:
        """The character table as the registry verb takes it: one dict per row, `main` and `slot` both present
        (the Me page sends `slot: main|alt`, the Members page sends `main: bool`)."""
        out = []
        for row in rows or []:
            if not isinstance(row, dict):
                raise HTTPException(400, "rows must be objects")
            main = bool(row.get("main")) if "main" in row else row.get("slot") == "main"
            out.append({**row, "main": main, "slot": "main" if main else "alt"})
        return out

    def sheets_touched(reg, keys) -> str:
        """announce_absence's touched run keys as words — the same words the chat reply uses (configops.sheets_words)."""
        from ..configops import sheets_words

        return sheets_words(reg, bot, keys)

    async def refused(v, request: Request, e: Exception):
        """A people verb's refusal as JSON: CharactersChanged → 409 with the member's current table (the editor marks the
        rows whose base moved); a RegistryError → 400 with its words; anything else → 500 GENERIC_ERROR + the owner's ops
        line (configops.report_error — never a type name in a reply)."""
        from ..configops import GENERIC_ERROR, report_error

        if isinstance(e, CharactersChanged):
            m = e.member
            rs = bot.raids.store(v.reg)
            return JSONResponse({"error": str(e), "uid": str(m.discord_id), "characters_rev": v.reg.characters_rev(m),
                                 "characters": [char_json(v.reg, c, seat_runs(v.reg, rs, m)) for c in m.active()]}, status_code=409)
        text = await report_error(bot.ops, v.reg.config, e, f"[{v.via}] {v.name} {request.url.path}")
        return JSONResponse({"error": text}, status_code=500 if text == GENERIC_ERROR else 400)

    def absence_end(d: dict) -> str | None:
        """The end day of an absence body: `end` (ISO), or `days` (From + For how long — presets.DURATIONS, the
        Discord wizard's list) counted from `start`, inclusive."""
        if d.get("days") not in (None, ""):
            from datetime import date as _date

            try:
                days = int(d["days"])
                start = _date.fromisoformat(str(d.get("start") or "").strip())
            except (TypeError, ValueError):
                raise RegistryError("Dates are YYYY-MM-DD and days a whole number.")
            if days < 1:
                raise RegistryError("An absence is at least one day.")
            return (start + timedelta(days=days - 1)).isoformat()
        return d.get("end") or None

    async def absence_route(request: Request, v, d: dict, m):
        """POST an absence for `m` (the Me page for yourself, the Members page for someone): {start, end | days, reason,
        preview}. Preview = everything the verb refuses (overlap, reason cap, span) + what it does to each live sheet —
        the words the Discord wizard's confirm screen prints; nothing written."""
        from .. import discord_people

        reg = v.reg
        try:
            end = absence_end(d)
            if d.get("preview"):
                s, e = await asyncio.to_thread(reg.check_absence, m, d.get("start") or "", end, d.get("reason") or None)
                rs0 = bot.raids.store(reg)
                lines = discord_people.absence_lines(reg, rs0, m, s, e)
                # `sentences` = THE confirm words above Add the absence (consequences.absence_consequence: "your" on the Me page)
                said = cq.absence_consequence(reg, rs0, m, s, e, by_id=v.uid) if m is not None else lines
                return {"preview": True, "span": reg.span_label(s, e), "start": s, "end": e, "lines": lines, "sentences": said,
                        "sheets": [{"key": ev.key, "effect": what} for ev, what in rc.absence_effects(reg, rs0, m, s, e)],
                        "message": f"preview — nothing saved: {m.display_name if m else v.name} away {reg.span_label(s, e)}" + ("".join(f"\n{ln}" for ln in lines) or " · no live sheet on those days")}
            mm, a, touched = await discord_people.record_absence(bot, reg, m.discord_id if m else v.uid, d.get("start") or "", end, d.get("reason") or None, v.name,
                                                                 by_id=v.uid, display_name=m.display_name if m else v.name, via=v.via)
        except Exception as e:  # noqa: BLE001 — refusals read as written
            return await refused(v, request, e)
        who = "" if mm.discord_id == v.uid else f"{mm.display_name} "
        return {"message": f"{who}away {reg.span_label(a.start, a.end)}" + sheets_touched(reg, touched), "sheets": list(touched or []), "span": reg.span_label(a.start, a.end)}

    async def clear_absence(request: Request, v, uid: int, start: str, preview: bool = False):
        """I'm back (discord_people.im_back): the absence goes, the sheets it had answered for them re-open; the lines
        say what changed. `preview`: those lines and `sentences` (the confirm's words), nothing written."""
        from .. import discord_people

        reg = v.reg
        m = reg.members.get(uid)
        if not m:
            raise HTTPException(400, "unknown member")
        if preview:
            a = next((x for x in m.absences if x.start == str(start).strip()), None)
            if a is None:
                return JSONResponse({"error": f"No absence starting {reg.day_label(str(start).strip())}."}, status_code=400)
            lines = discord_people.absence_clear_lines(reg, bot.raids.store(reg), m, a)
            # `sentences` = THE I'm back confirm (consequences.back_consequence: "your" on the Me page, the name on Members)
            return {"preview": True, "lines": lines, "span": reg.span_label(a.start, a.end),
                    "sentences": cq.back_consequence(reg, bot.raids.store(reg), m, a.start, by_id=v.uid),
                    "message": f"preview — nothing saved: {m.display_name} back, {reg.span_label(a.start, a.end)} cleared" + "".join(f"\n{ln}" for ln in lines)}
        try:
            a, lines = await discord_people.im_back(bot, reg, uid, start, v.name, by_id=v.uid, via=v.via)
        except Exception as e:  # noqa: BLE001
            return await refused(v, request, e)
        head = f"{m.display_name} back: cleared {reg.span_label(a.start, a.end)}"
        await ops_mod.audited(bot.ops, reg, v.name, head + (" — " + "; ".join(lines) if lines else ""), via=v.via, by_id=v.uid)
        return {"message": "\n".join([head, *lines]), "lines": lines}

    async def change_absence_route(request: Request, v, d: dict, m):
        """POST a changed absence for `m`: {old (the start on file), start, end | days, reason, preview}. Preview = what the
        verb refuses + consequences.change_consequence (the dropped days open again, the added days are answered);
        nothing written. Otherwise discord_people.change_absence."""
        from .. import discord_people

        reg = v.reg
        if m is None:
            return JSONResponse({"error": "They have nothing on file."}, status_code=400)
        old = str(d.get("old") or "").strip()
        try:
            end = absence_end(d)
            if d.get("preview"):
                s, e = await asyncio.to_thread(functools.partial(reg.check_absence, m, d.get("start") or "", end, d.get("reason") or None, ignore=old))
                said = cq.change_consequence(reg, bot.raids.store(reg), m, old, s, e, by_id=v.uid)
                return {"preview": True, "span": reg.span_label(s, e), "start": s, "end": e, "lines": said[1:], "sentences": said,
                        "message": f"preview — nothing saved: {m.display_name} away {reg.span_label(s, e)}"}
            mm, _old, a, touched, _lines = await discord_people.change_absence(bot, reg, m.discord_id, old, d.get("start") or "", end, d.get("reason") or None,
                                                                              v.name, by_id=v.uid, via=v.via)
        except Exception as e:  # noqa: BLE001 — refusals read as written
            return await refused(v, request, e)
        who = "" if mm.discord_id == v.uid else f"{mm.display_name} "
        return {"message": f"{who}away {reg.span_label(a.start, a.end)}" + sheets_touched(reg, touched), "sheets": list(touched or []), "span": reg.span_label(a.start, a.end)}

    def absence_rows(v, members, first: str | None, last: str | None, all_: bool) -> dict:
        """The Absences page's rows (officers: everyone visible; a member: their own): upcoming by default, every one with
        `all_`, or those touching [first, last] (the calendar's month, with `nights` = event_view.nights_between)."""
        reg = v.reg
        today = reg.now_local().date().isoformat()
        out = {"today": today, "tz": reg.config.timezone}
        if first and last:
            try:
                lo, hi = (date.fromisoformat(first).isoformat(), date.fromisoformat(last).isoformat())
            except ValueError:
                raise HTTPException(400, "Dates are YYYY-MM-DD.")
            pick = lambda m: [a for a in m.absences if a.start <= hi and a.end >= lo]  # noqa: E731
            out["nights"] = event_view.nights_between(reg, bot.raids.store(reg), reg.now_local(), lo, hi)
        else:
            pick = (lambda m: m.absences) if all_ else (lambda m: m.upcoming_absences(today))  # noqa: E731
        rows = [{"uid": str(m.discord_id), "display_name": m.display_name, "cls": m.main.cls if m.main else None, "start": a.start, "end": a.end,
                 "span": reg.span_label(a.start, a.end), "reason": a.reason, "by": a.by, "current": a.start <= today <= a.end, "test": bool(m.test)}
                for m in members for a in pick(m)]
        out["rows"] = sorted(rows, key=lambda r: (r["start"], r["display_name"]))
        return out

    def people_actor(v, rows: list[dict], preview: bool) -> None:
        """D8: a rank or a confirmation is a decision about a person — from MCP it needs X-Oibot-Actor naming an officer
        (web/app.py mcp_actor validated it); the owner's token alone may read, preview and edit the rest of a table."""
        if preview or v.via != "mcp" or getattr(v, "actor", None):
            return
        if any(isinstance(r, dict) and (r.get("rank") or r.get("confirm")) for r in rows or []):
            raise HTTPException(403, f"A rank or a confirmation is a decision a person makes: from MCP it needs the X-Oibot-Actor header naming "
                                     f"an officer of {v.reg.config.name} (set OIBOT_MCP_ACTOR to their Discord id) — the owner's token alone can "
                                     "read, preview and edit the rest of a character table.")

    async def save_table(request: Request, v, uid: int, rows: list[dict], *, officer: bool, rev: str | None, preview: bool, name: str | None = None):
        """THE character verb over HTTP (discord_people.save_characters): {message, lines, ripple} or the refusal."""
        from .. import discord_people

        people_actor(v, rows, preview)
        try:
            res = await discord_people.save_characters(bot, v.reg, uid, rows, v.name, by_id=v.uid, officer=officer, rev=rev or None, via=v.via, preview=preview, name=name)
        except Exception as e:  # noqa: BLE001
            return await refused(v, request, e)
        m = v.reg.members.get(uid)
        return {**res, "preview": preview, "characters_rev": v.reg.characters_rev(m) if m else None}

    def visible(v, m) -> bool:
        """A test puppet shows only to the officers who may change it (Registry.puppet_refusal: the live rehearsal's tester
        or the owner; any officer while no test run is live) — real members always."""
        return not m.test or v.reg.puppet_refusal(m, v.uid) is None

    @app.exception_handler(HTTPException)
    async def _json_errors(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=exc.headers)
        from fastapi.exception_handlers import http_exception_handler

        return await http_exception_handler(request, exc)

    def on_front(request: Request) -> bool:
        """/api/meta `front`: this request came in on the front address (web/app.py on_front) — the app then wears the
        site bar and the guide's look (frontend SiteBar, skin.css)."""
        f = getattr(app.state, "on_front", None)
        return bool(f and f(request))

    # ---- read
    async def meta_json(v) -> dict:
        reg = v.reg
        from ..roster.solver import group_caps as solver_caps
        label = reg.profile.label
        return {
            "guild": reg.config.name, "tz": reg.config.timezone, "zone": reg.zone_words,
            # the server selector (design §5.32 "Web"): the selected guild, every guild this person may open with their
            # role there, and `moved` = the name of the guild the browser had selected that they can no longer open
            "guild_key": reg.key, "guilds": await guild_choices(v) if v.via == "web" else [{"key": reg.key, "name": reg.config.name, "icon": None, "role": "owner"}],
            "moved": v.moved, "profile": label, "game": label.split(": ", 1)[-1],
            "classes": {c: {s: a.get("role") for s, a in specs.items()} for c, specs in reg.profile.classes.items()},
            "icons": {k: dict(reg.profile.icons.get(k, {})) for k in ("classes", "roles", "specs")},
            "raids": [{"id": rid, "name": rd.get("name", rid), "size": int(rd.get("size") or 20), "lockout_days": int(reg.raid_def(rid).get("lockout_days", 7))} for rid, rd in reg.profile.raids.items()],
            "viewer": {"uid": str(v.uid), "name": v.name, "officer": v.officer, "owner": v.owner},
            "labels": dict(rc.LABELS),
            # the run's vocabulary, defined once in Python (design §5.56 phase 2) — the page keeps no copy of its own: state
            # words, the run verbs' labels (raid_buttons.RUN_WORDS — the Discord buttons'), the confirmation marks with their
            # words (constants.MARK / MARK_WORDS — "waiting" = no answer yet), how an ask reaches someone and its answers, the
            # coverage levels' words, and the run's sentences
            "run_states": dict(rc.RUN_STATE_WORDS), "run_labels": dict(RUN_WORDS),
            "marks": {("waiting" if k is None else k): {"mark": MARK[k], "words": MARK_WORDS[k]} for k in MARK},
            "ask_kinds": dict(rc.ASK_HOW), "ask_answers": {("waiting" if k is None else k): w for k, w in rc.ASK_ANSWER_WORDS.items()},
            "level_words": dict(LEVEL_WORDS),
            "run_words": {"no_confirmations": rc.NO_CONFIRMATIONS, "first_come": rc.FIRST_COME, "bank": dict(rc.BANK_WORDS),
                          "not_answered": dict(rc.NOT_ANSWERED_WORDS), "auto_asks_paused": rc.AUTO_ASKS_PAUSED,
                          "pins": dict(rc.PIN_WORDS), "leftovers": rc.LEFTOVERS},
            # phase 4's pages (constants.PAGE_WORDS: the value words of Events, New event, Schedules, Raids), the confirmation
            # box's fixed words (Back, Keep editing, Discard edits, the "changed" line) and the leave guard's sentence
            # templates ({name}, {n}: the page fills them) — a page file never holds its own copy
            "page_words": PAGE_WORDS, "confirm_words": {**CONFIRM_WORDS, "refused": cq.REFUSAL_TITLES["other"]}, "leave": dict(cq.LEAVE_TEMPLATE),
            # the ids no new schedule takes (registry.RESERVED_SCHEDULE_IDS): a schedule editor never holds its own copy
            "reserved_schedule_ids": list(RESERVED_SCHEDULE_IDS),
            # the vocabulary the pages used to hard-code (C3): answer statuses in order, split philosophies, role order,
            # per-group role caps from the profile, class colours from render.py (tuned for dark surfaces)
            "statuses": list(rc.STATUSES), "split_policies": list(SPLIT_POLICIES), "roles": list(ROLES),
            "group_caps": solver_caps(reg.profile.comp_rules),
            "class_colours": dict(render.CLASS),
            # professions (design §5.60): the version's list (empty when it has none), the skill cap and the trade slots;
            # `makes` = the profession holds recipes (professions.has_recipes: the game's list where the version has one —
            # R7, Mining's smelting — else ProfessionDef.makes); `recipe_list` = recipes are picked from the game's list (§5.64)
            "professions": {"list": [{"id": d.id, "name": d.name, "group": d.group, "icon": d.icon, "makes": professions_mod.has_recipes(reg, d.id)}
                                     for d in reg.profile.professions.values()],
                            "skill_cap": reg.profile.profession_rules["skill_cap"], "trade_slots": reg.profile.profession_rules["trade_slots"],
                            "recipe_list": reg.profile.has_recipe_list},
            "started_at": float(getattr(bot, "started_at", STARTED)),
            # absences: the Discord wizard's For how long list (presets.DURATIONS) and the verb's caps, so the web modals can't drift
            "durations": [{"days": d, "label": label} for d, label in DURATIONS], "max_absence_days": MAX_ABSENCE_DAYS, "absence_reason_max": ABSENCE_REASON_MAX,
            "ranks": list(RANKS),
            # the DM toggle's one sentence each way (design B2; inbox.DM_ON/OFF_SENTENCE — /me view and /me dms say the same)
            "dm_sentences": {"on": inbox.DM_ON_SENTENCE, "off": inbox.DM_OFF_SENTENCE},
            # Settings edit mode (dual interfaces §3.5): the timezone is PICKED from these groups (a searchable select, never a
            # typed IANA name — the TimezoneWizard's regions), and the about text's cap (flows_config.ABOUT_MAX) for the counter
            "timezones": timezone_groups(reg.config.timezone), "about_max": about_max(),
            # the cadence presets the raid wizard offers (presets.PRESETS), for the schedule editor's quick picks
            "cadence_presets": [{"key": k, "name": n, "signup_lead_hours": o, "nudge_hours_before": nu, "lock_hours_before": lo, "confirm_hours_before": c}
                                for k, n, o, nu, lo, c in PRESETS],
            # §2.9: Discord reachable for this guild (Config disables channel / role editing while not); `stale` = this
            # viewer's membership is the last-known "yes" (reads go on, officer writes refuse)
            "discord": {"ready": discord_ready(bot, reg), "stale": bool(getattr(v, "stale", False))},
            # §5.55: the Me page shows its Leveling guide tab when the game version has guides.yaml (zone tables for the explorer)
            "guides": bool((getattr(reg.profile, "guides", None) or {}).get("zones")),
            # armory link §5.1: the version has an armory and the host its Blizzard keys — Config › Settings shows the guild card
            "armory": armory_mod.available(reg),
            # auction prices (spec §4.4, §4.6): whether prices show and how recent they are for this reader; the item link
            # template (integrations.yaml wowhead_item_url, {id} filled by the page) — links ride the template alone
            "prices": prices_meta(reg, bool(v.owner)), "item_url": reg.profile.item_url,
        }

    @app.get("/api/meta")
    async def meta(request: Request):
        v = await who(request)
        out = JSONResponse({**await meta_json(v), "front": on_front(request)})
        if v.moved:  # landed on another guild: remember it, so the notice shows once
            set_guild_cookie(out, v.reg.key)
        return out

    @app.get("/api/guilds")
    async def guilds_list(request: Request):
        """The guilds this caller may act on (design §5.32 "MCP"). The MCP bearer (valid and local; no guild needed):
        every configured guild, with its Discord ids — the MCP server resolves a guild name to its key from this and
        computes its own default (the bot never reads OIBOT_MCP_GUILD). A web session: the guilds the person may open,
        with their role there (the selector's own list stays /api/meta.guilds)."""
        import os as _os

        from .app import MCP_TOKEN_ENV, mcp_authorized

        if request.headers.get("authorization"):
            if not mcp_authorized(request, _os.environ.get(MCP_TOKEN_ENV) or None, bot):
                raise HTTPException(401, "login required")
            from .api_agents import busy_json

            # `busy`: D33's raid guard per served guild, computed here — the apply job defers a restart while any guild is busy;
            # the host's token also sees parked guilds, marked `detached` (never a job's target: mcp_server.Api.guilds drops them)
            row = lambda r, parked: {"key": r.key, "name": r.config.name, "discord_guild_id": str(r.config.discord_guild_id),  # noqa: E731
                                     "owner_discord_id": str(r.config.owner_discord_id) if r.config.owner_discord_id else None,
                                     "game_profile": r.config.game_profile,
                                     **({"detached": True, "detached_at": r.config.detached_at} if parked else {"busy": busy_json(bot, r)})}
            parked = bot.registries.detached_list() if hasattr(bot.registries, "detached_list") else []
            return {"guilds": [row(r, False) for r in bot.registries.ordered()] + [row(r, True) for r in parked]}
        v = await who(request)
        out = {"guilds": await guild_choices(v)}
        if is_superuser(v.uid) and hasattr(bot.registries, "detached_list"):  # a host superuser also sees the parked guilds (never anyone else)
            out["detached"] = [{"key": r.key, "name": r.config.name, "detached_at": r.config.detached_at} for r in bot.registries.detached_list()]
        return out

    @app.post("/api/guild")
    async def choose_guild(request: Request):
        """The server selector: {key} → that guild becomes this browser's selection (the oibot_guild cookie) when the
        person may open it, and the answer is its meta; otherwise 403 not_member and nothing changes."""
        if request.headers.get("x-requested-with") != "oibot":
            raise HTTPException(403, "Missing request marker.")
        try:
            d = await request.json()
        except ValueError:
            d = {}
        key = str((d or {}).get("key") or "").strip() if isinstance(d, dict) else ""
        if not key:
            raise HTTPException(400, "key required")
        v = await viewer(request, guild=key)
        if v is None:
            raise HTTPException(401, "login required")
        if v.via != "web":
            raise HTTPException(400, "the MCP server names its guild on every call")
        request.state.oibot_guild = v.reg.key
        out = JSONResponse({**await meta_json(v), "front": on_front(request)})
        set_guild_cookie(out, v.reg.key)
        return out

    def run_label(reg, rs, team_key: str) -> dict:
        """Placement asks are keyed by the run's roster key; people see the raid name and the start time instead (B3)."""
        evs = sorted((e for e in rs.live() if e.team == team_key), key=lambda e: e.starts_at)
        if not evs:  # the run has ended (or its file is gone): its name and 12-hour start, never the key (UI audit:
            # the Members page read "confirm BD-0917-1919?" — the key's tail is the 24-hour start)
            past = sorted((e for e in rs.events.values() if e.team == team_key), key=lambda e: e.starts_at)
            if not past:
                return {"raid": "an event that has ended", "when": "", "key": None}
            ev = past[-1]
            return {"raid": reg.raid_def(ev.instance).get("name", ev.instance) if ev.instance else "an event", "when": t12(reg, ev.starts_at), "key": None}
        ev = evs[0]
        return {"raid": reg.raid_def(ev.instance).get("name", ev.instance) if ev.instance else "an event", "when": t12(reg, ev.starts_at), "key": ev.key}

    def seat_runs(reg, rs, m) -> dict[str, list[str]]:
        """character label -> the locked live runs it holds a seat on (from the run files: rc.rostered_runs), as a
        person reads them: raid name + 12-hour start (dr.run_title), never the run key (its tail is the 24-hour start)."""
        out: dict[str, list[str]] = {}
        for ev, char in (rc.rostered_runs(reg, rs, m) if m else []):
            out.setdefault(char, []).append(dr.run_title(reg, ev))
        return out

    def char_json(reg, c, runs: dict[str, list[str]] | None = None) -> dict:
        """`rosters` = the runs this character is rostered on (seat_runs), shown by the delete confirmations;
        `regular_on` = the recurring schedules it is a regular of, in words ('Barrow Deeps · Raid nights')."""
        role = reg.profile.spec(c.cls, c.spec).role
        off = reg.profile.spec(c.cls, c.offspec).role if c.offspec else None
        return {"label": c.label, "name": c.name, "surname": c.surname, "cls": c.cls, "spec": c.spec, "offspec": c.offspec, "is_main": c.is_main,
                "status": c.status, "rank": c.rank, "rosters": list((runs or {}).get(c.label, [])), "role": role, "off_role": off,
                "flex": list(c.flex), "regular_on": [reg.series_label(k) for k in c.rosters],
                "professions": [{**e, "specialization": professions_mod.specialization_of(reg, p)} for e, p in zip(reg.professions_entries(c), c.professions)],
                **armory_extras(reg, c)}  # armory link §5.4: `armory`, `profession_sync`, `flags`

    def regulars_json(reg, m) -> list[dict]:
        """A member's regular series: {series, label, character, cls, spec, role} (the Me page's My regular raids)."""
        return [{"series": k, "label": reg.series_label(k), "character": c.label, "cls": c.cls, "spec": c.spec, "role": reg.profile.spec(c.cls, c.spec).role}
                for k, c in (reg.regular_series_of(m) if m else [])]

    def absence_json(reg, a) -> dict:
        return {"start": a.start, "end": a.end, "reason": a.reason, "span": reg.span_label(a.start, a.end)}  # `span` = the days in words (the clock rule); ISO is for the clear call

    @app.get("/api/me")
    async def me(request: Request):
        v = await who(request)
        reg, m = v.reg, v.member
        rs = bot.raids.store(reg)
        sheets = [me_sheet_row(reg, rs, ev, m, v.uid) for ev in rs.live()]  # My raids and absences: one row per live raid (api_me.me_sheet_row)
        primary, flex = reg.roles_of(m) if m else (None, [])
        today = reg.now_local().date().isoformat()
        standing = discord_armory.guild_standing(reg, m)[0] if m and not m.test else None  # Member / Guest + in-game rank, as Members shows it
        grank = discord_armory.roster_standing(reg, m)[1] if standing else None
        return {
            "display_name": m.display_name if m else v.name, "registered": m is not None,
            "characters_rev": reg.characters_rev(m) if m else None, "rank": m.rank if m else None,  # the table's base (a stale save is refused, 409)
            "standing": standing, "guild_rank": discord_armory.rank_words(grank, reg),
            "must_apply": must_apply(v),  # a newcomer: the page points to the Discord application instead of the character table
            "characters": [char_json(reg, c, seat_runs(reg, rs, m)) for c in (m.active() if m else [])],
            "roles": {"primary": primary, "flex": list(flex)},
            "absences": [absence_json(reg, a) for a in (m.upcoming_absences(today) if m else [])],
            "dm": not (m.dm_opt_out if m else False),
            "dm_sentence": inbox.DM_OFF_SENTENCE if (m and m.dm_opt_out) else inbox.DM_ON_SENTENCE,
            "sheets": sheets,
            "regulars": regulars_json(reg, m),  # the recurring raids they're a regular of (Step down on the Me page)
            # every open ask wherever it waits (`channel` dm | web): Confirm / Can't, fill, swap, pre-lock (inbox.asks_of), and
            # the notices (D26: outcomes that are never a DM) — the Me page's AskCards and its inbox
            "asks": inbox.asks_of(reg, rs, v.uid),
            "notices": inbox.notices_of(reg, v.uid),
            # their OWN application (design §3.3 D): open → waiting, decided → the decision; components/MyApplication.tsx
            "application": reg.application_state(v.uid),
            # what the bot remembers them saying (design §5.61), by their Discord id; `memory_on` = some channel remembers
            "memories": own_rows(reg, v.uid), "memory_on": bool(reg.memory_channels()),
        }

    # ---- member self-service
    APPLY_FIRST_WEB = "New here? Apply in Discord first: press Apply to Join on the registration card, or use /apply."

    def role_ids_of(reg, uid: int) -> list[int]:
        """The viewer's Discord role ids from the gateway cache (the member-role bypass of `must_apply`)."""
        guild = bot.get_guild(reg.config.discord_guild_id) if hasattr(bot, "get_guild") else None
        m = guild.get_member(uid) if guild is not None and hasattr(guild, "get_member") else None
        return [r.id for r in getattr(m, "roles", []) or []]

    def must_apply(v) -> bool:
        return v.reg.must_apply(v.uid, officer=v.officer, role_ids=role_ids_of(v.reg, v.uid))

    @app.post("/api/me/characters")
    async def me_characters(request: Request):
        """One save for your table {rows, rev, preview}: the same verb as the Members page, /me char, plain text and MCP
        (discord_people.save_characters — validated on a copy, rank and confirm refused for a member, the ripple into
        sheets and seats). `preview` writes nothing and answers the ripple sentences. A newcomer applies in Discord first."""
        v, d = await body(request)
        if must_apply(v):
            return JSONResponse({"error": APPLY_FIRST_WEB}, status_code=400)
        try:
            rows = table_rows(d.get("rows"))
        except HTTPException as e:
            return JSONResponse({"error": e.detail}, status_code=400)
        res = await save_table(request, v, v.uid, rows, officer=False, rev=d.get("rev"), preview=bool(d.get("preview")))
        verb = one_verb(d.get("rows"))  # the rows as sent (table_rows adds main / slot to every row)
        if d.get("preview") and verb and isinstance(res, dict):
            # a row's Retire / Delete / Make main on the Me page: THE people confirm in "your" voice (the same words
            # /me char prints), never [] — a delete always asks first
            m = v.reg.members.get(v.uid)
            try:
                res["sentences"] = cq.people_consequence(v.reg, bot.raids.store(v.reg), m, verb, by_id=v.uid, label=rows[0]["label"])
            except RegistryError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
        elif d.get("preview") and isinstance(res, dict) and "sentences" in res:
            # a row carrying professions (the Me page's Professions… editor, design §5.60): THE professions confirm in
            # "your" voice after the ripple, so the editor never saves on an empty preview
            m = v.reg.members.get(v.uid)
            said = list(res.get("sentences") or [])
            try:
                for row in rows:
                    if isinstance(row.get("professions"), list) and row.get("label"):
                        said += cq.people_consequence(v.reg, bot.raids.store(v.reg), m, "professions", by_id=v.uid, label=row["label"],
                                                      professions=row["professions"])
            except RegistryError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            res["sentences"] = said
        return res

    def one_verb(rows) -> str | None:
        """The one-row verbs the Me page's row ⋮ sends ({label, retire | delete | main: true}), else None (an edit)."""
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or not rows[0].get("label"):
            return None
        hits = [k for k in ("retire", "delete", "main") if rows[0].get(k) is True]
        return hits[0] if len(hits) == 1 and set(rows[0]) <= {"label", hits[0]} else None

    @app.post("/api/me/main")
    async def me_main(request: Request):
        """Make one of your characters the main (the rank moves with it): a one-row table save."""
        v, d = await body(request)
        label = parse(d, LabelBody).label
        return await save_table(request, v, v.uid, [{"label": label, "main": True}], officer=False, rev=d.get("rev"), preview=bool(d.get("preview")))

    @app.post("/api/me/character/delete")
    async def me_delete(request: Request):
        """Delete (or with retire: true, retire) one of your characters — a one-row table save, so a seat it holds is
        handed back and the bench asked; `preview` says so first."""
        v, d = await body(request)
        label = parse(d, LabelBody).label
        row = {"label": label, "retire": True} if d.get("retire") else {"label": label, "delete": True}
        return await save_table(request, v, v.uid, [row], officer=False, rev=d.get("rev"), preview=bool(d.get("preview")))

    @app.post("/api/me/absence")
    async def me_absence(request: Request):
        """Your absence: {start, days | end, reason, preview} — From + For how long like the Discord wizard."""
        v, d = await body(request)
        return await absence_route(request, v, d, v.reg.members.get(v.uid))

    @app.post("/api/me/absence/clear")
    async def me_absence_clear(request: Request):
        """I'm back: the absence goes, and the sheets it had answered No thanks on re-open for you (the lines say which)."""
        v, d = await body(request)
        return await clear_absence(request, v, v.uid, parse(d, StartBody).start, bool(d.get("preview")))

    @app.post("/api/me/absence/change")
    async def me_absence_change(request: Request):
        """Change your absence: {old, start, days | end, reason, preview}."""
        v, d = await body(request)
        return await change_absence_route(request, v, d, v.reg.members.get(v.uid))

    @app.get("/api/me/absences")
    async def me_absences(request: Request, all: bool = False, first: str | None = Query(None, alias="from"), last: str | None = Query(None, alias="to")):
        """Your own absences for the Absences page (the same rows as the officers' list, yours only); `from` + `to` = a
        month of the calendar, with its raid nights."""
        v = await who(request)
        m = v.reg.members.get(v.uid)
        return absence_rows(v, [m] if m else [], first, last, all)

    @app.post("/api/me/placement")
    async def me_placement(request: Request):
        v, d = await body(request)
        b = parse(d, PlacementBody)
        yes = b.answer == "yes"
        try:
            line = await bot.answer_placement_for(v.reg, v.uid, b.roster, yes, v.name, by_id=v.uid)
        except (RegistryError, ValueError, KeyError) as e:
            return JSONResponse({"error": str(e) or "bad request"}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/me/regular/remove")
    async def me_regular_remove(request: Request):
        """Step down from a series' regulars (D7: a member may step down; volunteering is a request to officers).
        The same registry verb as an officer's removal (Registry.regular_remove)."""
        def go(v, d):
            key = str(d.get("series") or "").strip()
            v.reg.regular_remove(v.uid, key, v.name)
            return f"stepped down from {v.reg.series_label(key)}"
        return await run(request, go)

    def regular_target(reg, d) -> str:
        """The schedule a regulars write is on: `schedule` = its id (the Schedules page — no raid needed; an older
        "<raid>:<schedule>" from a page not reloaded reads through the aliases), else `raid`'s only recurring schedule."""
        sid = str(d.get("schedule") or "").strip().lower()
        sid = reg.config.schedule_aliases.get(sid, sid)
        if sid:
            return sid
        rid = str(d.get("raid") or "").strip()
        if rid not in reg.profile.raids:
            n = rid.lower()
            hits = [r for r in reg.profile.raids if reg.raid_def(r).get("name", r).lower() == n]
            if len(hits) != 1:
                raise RegistryError(f"unknown raid {rid or '?'} (one of {', '.join(reg.profile.raids)})")
            rid = hits[0]
        mine = [s["id"] for s in reg.schedules(rid) if schedule_class(s["kind"]) == "recurring"]
        if len(mine) != 1:
            raise RegistryError(f"name the schedule: {', '.join(mine)}" if mine else f"{reg.raid_def(rid).get('name', rid)} has no recurring schedule")
        return mine[0]

    ADD_NO_PREVIEW = "Adding a regular asks nothing first, so there is nothing to preview."

    def is_removal(d) -> bool:
        return d.get("on", True) in (False, "false", "off", "remove", 0)

    @app.post("/api/admin/raid/regulars")
    async def admin_regulars(request: Request):
        """Officers add or remove a regular of a recurring schedule: {schedule (its id; none = the raid's only recurring
        one), raid (only without `schedule`), member | uid, character (default their main), on (true = add, false =
        remove), rev?, preview?, seen?}. The one path for the Schedules page, Discord's /roster add|remove
        wizards (same verbs), plain text's op=regular and MCP set_regular. `rev` = the member record's characters_rev the
        page drew (the regulars' rows carry it): when their record changed since, nothing is written and the answer is
        409 (the page reloads and asks again). A removal's box (consequences.regular_remove_box, Task 1 #18): `preview` →
        {box}; `seen` = the box's fp → 409 with the fresh box when it changed, nothing written."""
        v, d = await body(request, officer=True)
        if d.get("preview") and not is_removal(d):  # a preview never writes: an add asks nothing first, so it has no box
            return JSONResponse({"error": ADD_NO_PREVIEW, "box": cq.refusal_box_for(ADD_NO_PREVIEW)}, status_code=400)
        if is_removal(d) and (d.get("preview") or d.get("seen")):
            def fresh():
                reg = v.reg
                return cq.regular_remove_box(reg, resolve_member(reg, member_ref(d)), regular_target(reg, d), rs=bot.raids.store(reg))
            try:
                box = await asyncio.to_thread(fresh)
            except RegistryError as e:
                return JSONResponse({"error": str(e), "box": cq.refusal_box_for(str(e))}, status_code=400)
            if d.get("preview"):
                return {"box": box}
            if str(d["seen"]) != box["fp"]:
                return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": box}, status_code=409)

        def go(v, d):
            reg = v.reg
            key = regular_target(reg, d)
            m = resolve_member(reg, member_ref(d))
            if d.get("rev") and str(d["rev"]) != reg.characters_rev(m):
                raise CharactersChanged(m)
            if is_removal(d):
                reg.regular_remove(m.discord_id, key, v.name)
                return f"{m.display_name} is no longer a regular of {reg.series_label(key)}"
            mm, c, warn = reg.regular_add(m.discord_id, key, v.name, str(d.get("character") or "").strip() or None)
            return f"{mm.display_name} ({c.label}) is a regular of {reg.series_label(key)}" + "".join(f" — warning: {w}" for w in warn)
        changed: list[str] = []

        def checked(v, d):
            try:
                return go(v, d)
            except CharactersChanged as e:
                changed.append(str(e))
                raise
        r = await run(request, checked, officer=True)
        return JSONResponse({"error": changed[0]}, status_code=409) if changed else r  # a stale rev: 409, as every stale write

    @app.post("/api/me/dm")
    async def me_dm(request: Request):
        """My DMs on / off — Registry.set_dm, the verb /me dms, the Members page, plain text and MCP share."""
        return await run(request, lambda v, d: v.reg.set_dm(v.uid, bool(d.get("on")), v.reg.members[v.uid].display_name if v.uid in v.reg.members else v.name))

    # ---- runs: the officer panel (sheets per raid, the board, lock, confirmations)
    def t12(reg, value) -> str:
        """'Wed 9 Dec 4:00 PM' in guild time (12-hour clock everywhere the site shows a run time)."""
        return reg.local12(value)  # THE formatter (Registry.local12); nothing here composes a clock of its own

    def clock12(reg, value) -> str:
        return reg.local12(value, "%I:%M %p")

    def rel(reg, value) -> str:
        t = datetime.fromisoformat(str(value)) if not isinstance(value, datetime) else value
        secs = (t - reg.now_local()).total_seconds()
        if secs < -3600:
            return "started"
        if secs < 3600:
            return f"in {max(1, int(secs // 60))} min"
        if secs < 48 * 3600:
            return f"in {int(secs // 3600)} h"
        return f"in {int(secs // 86400)} days"

    def schedule_json(reg, rid: str, s: dict) -> dict:
        """One schedule for the pages: its stored settings (machine form, for the editors), what it inherits, and every
        time a person reads already in words (`label`, `slot_labels`, `time_label`, `next`) — no page formats a clock."""
        sd = reg.schedule_def(rid, s["id"])
        size = int(sd.get("size") or 20)
        cls = schedule_class(s["kind"])
        key = s["id"]
        return {"id": s["id"], "name": s.get("name") or s["id"], "kind": s["kind"], "class": cls, "class_label": CLASS_WORDS[cls],
                "series": key if cls == "recurring" else None, "regulars": len(reg.regulars(key)) if cls == "recurring" else 0,
                "source": dict(sd["schedule"]["source"]), "own_weights": dict(sd["schedule"].get("own_weights") or {}), "weights": dict(sd["weights"]),
                "active": bool(s.get("active", True)), "rosters": int(s.get("rosters") or 1),
                "seats": size * int(s.get("rosters") or 1), "slots": list(s.get("slots") or []), "slot_labels": [reg.slot_label(x) for x in s.get("slots") or []],
                "days": list(s.get("days") or []), "time": s.get("time") or "", "time_label": reg.time_label(s.get("time")) if s.get("time") else "",
                "label": reg.schedule_label(rid, s), "own": dict(sd["schedule"]["own"]),
                # its lineup's raids (the first is `rid`) and the rev an edit sends back as revs["config:schedule:<id>"]
                "raids": [e["raid"] for e in row_lineup(rid, s)], "rev": reg.config_rev(f"schedule:{s['id']}"),
                "effective": {k: sd[k] for k in SCHEDULE_CADENCE}, "follow": s.get("follow"), "follow_words": reg.follow_words(s.get("follow")),
                "lineup": row_lineup(rid, s),  # the whole lineup for the editor's later-raid rows (a later `starts` only when its own)
                **schedule_words(reg, rid, s)}

    def schedule_words(reg, rid: str, s: dict) -> dict:
        """What the Raids page's schedule row and editor say, from code (dual interfaces §3.4 RD-10, §3.5 RD-11): `next` =
        the runs that WILL open (empty while paused — never a contradiction), `next_if_active` = the runs it would open,
        `pause_sentence` / `resume_sentence` (the Pause / Resume confirm), `removal_sentence` (Registry.schedule_removal_effects),
        `rosters_copy` {n: rc.rosters_copy} for the rosters-per-run select."""
        from ..configops import schedule_pause_sentence

        rs = bot.raids.store(reg)
        runs = [t12(reg, t) for t in rc.next_runs_of(reg, rid, s)] if s.get("kind") != "pickup" else []
        active = bool(s.get("active", True))
        try:
            removal = reg.schedule_removal_effects(s["id"], rs).sentence()
        except RegistryError as e:
            removal = str(e)
        return {"next": runs if active else [], "next_if_active": runs,
                "pause_sentence": schedule_pause_sentence(reg, rid, s["id"], True, rs), "resume_sentence": schedule_pause_sentence(reg, rid, s["id"], False, rs),
                "removal_sentence": removal,
                "rosters_copy": {str(n): rc.rosters_copy(reg, rid, s["id"], n, rs) for n in range(1, MAX_SCHEDULE_ROSTERS + 1)}}

    def signup_json(s, pins: dict) -> dict:
        return {"uid": str(s.discord_id), "display_name": s.display_name, "character": s.character, "cls": s.cls, "spec": s.spec, "offspec": s.offspec, "role": s.role, "status": s.status,
                "label": rc.LABELS.get(s.status, s.status), "source": s.source, "note": s.note, "pin": pins.get(str(s.discord_id))}

    def roster_summary(reg, r) -> dict:
        try:
            cov = cov_mod.compute(reg.profile, r.selected, r)
            return comp_mod.groups_summary(reg, r.selected, r, cov)
        except Exception:  # noqa: BLE001
            return comp_mod.groups_summary(reg, r.selected, None, None)

    def seat_json(p, conf: dict, uids: dict, signed: dict | None = None) -> dict:
        c = conf.get(p.signup_name) or {}
        return {"display_name": p.signup_name, "character": p.character or p.signup_name, "cls": p.cls, "spec": p.spec, "role": p.role, "uid": c.get("uid") or uids.get(p.signup_name), "answer": c.get("answer"), "signed_at": (signed or {}).get(p.signup_name)}

    def board_json(reg, ev, rosters, conf_rows, open_seats: bool = True) -> dict:
        """The bank + groups the officers drag on: one entry per roster, groups of seats, aura summary per roster."""
        conf = {c["display_name"]: c for c in conf_rows}
        uids = {s.display_name: str(s.discord_id) for s in ev.signups.values()}
        signed = {s.display_name: s.updated_at for s in ev.signups.values()}  # when they answered; the bank sorts on it
        team = reg.config.team(ev.team) or {}
        size = int(team.get("size") or reg.raid_def(ev.instance).get("size") or 20)
        boards = []
        # each roster's empty seats a minimum wants, as roles: the page draws role icon + "open seat"; None on the Events
        # page's board before the lock (the officers' half-made board: its empty places are not what the lock leaves open)
        opens = rc.open_seat_roles(reg, ev, rosters) if open_seats else [None] * len(rosters)
        for i, r in enumerate(rosters):
            by = {p.signup_name: p for p in r.selected}
            boards.append({"n": i + 1, "rostered": len(r.selected), "synergy": r.synergy_value or None, "advisories": list(r.advisories[:6]),
                           "groups": [[seat_json(by[m], conf, uids) for m in g if m in by] for g in r.groups], "summary": roster_summary(reg, r),
                           "open": opens[i]})
        bench = rosters[0].benched if rosters else []
        # joiners the full roster(s) left out (listed apart from the Bench answers), and whether the leftovers + bench +
        # pool could make another run: one line, no action
        live = ev.state not in ("done", "cancelled")
        left = rc.leftovers(reg, ev, rosters) if live else []
        another = rc.another_run_hint(reg, ev, rosters, rc.run_split_reason(reg, ev)) if left else None
        # the Bench answers no group holds, in answer order (players_for's order): the bank's second section on the
        # Events board. Once locked (2026-11-27: an officer may put a Bench answer on the roster) the bank is the
        # joiners who are not rostered NOW and the Bench section the Bench answers who are not — read from the answers,
        # so someone taken off the roster waits in the list their answer names
        held = {m for r in rosters for g in r.groups for m in g}
        maybe = {s.display_name for s in ev.by_status("maybe")}
        off = [p for p in rc.players_for(reg, ev, tentative=True) if p.signup_name not in held] if ev.state in ("open", "locked") else []
        # the Tentative answers no group holds (2026-11-28): the bank's third section, placed only by an officer's hand
        tentative = [p for p in off if p.signup_name in maybe]
        off = [p for p in off if p.signup_name not in maybe]
        benched = [p for p in off if p.status == "bench"]
        if ev.state == "locked":
            bench = [p for p in off if p.status == "signed"]
        return {"n_groups": rc.groups_per_roster(reg, size), "group_size": int(reg.profile.comp_rules["group_size"]), "size": size,
                "bank": [seat_json(p, conf, uids, signed) for p in bench], "bench": [seat_json(p, conf, uids, signed) for p in benched],
                "tentative": [seat_json(p, conf, uids, signed) for p in tentative], "rosters": boards,
                "balance": rc.balance_words([r.synergy_value for r in rosters]),  # a split's rosters compared in words (never the numbers)
                "leftovers": [p.signup_name for p in left], "another": another}

    def split_json(reg, ev) -> dict:
        """How many runs the joiners support and, when the headcount allows more than the tank/healer minimums do, why
        (structured for the builder's icons, plus the plain line for MCP and the help context)."""
        rd = reg.raid_def(ev.instance)
        size = rc.run_size(reg, ev)
        players = rc.players_for(reg, ev)
        rb = reg.role_bounds(ev.instance, size)
        reason = rc.split_reason(reg, players, size, rb, want=rc.run_rosters(reg, ev))
        return {"strategy": ev.split_strategy or rd.get("split_policy", "balanced"), "policy": rd.get("split_policy", "balanced"),
                "runs": rc.how_many_rosters(reg, players, size, rb, want=rc.run_rosters(reg, ev)), "reason": reason, "reason_text": rc.split_reason_text(reason) if reason else None}

    def ask_json(reg, a) -> dict:
        found = reg.find(a.character)
        return {"uid": str(a.discord_id), "display_name": a.display_name, "kind": a.kind, "character": a.character, "spec": a.spec, "cls": found[1].cls if found else None,
                "role": a.role, "reason": a.reason, "why": a.why, "pair": str(a.pair) if a.pair is not None else None, "vacates": a.vacates}

    def plan_json(reg, plan) -> dict:
        """rc.role_plan as data: each seat (role, "" = a plain seat after lock) with its options — [0] the suggestion,
        then alternates; an option is one ask or a tied swap + backfill — plus what stays short and the `rev` a send carries."""
        return {"phase": plan.phase, "short": plan.short, "have": plan.have, "need": plan.need, "full": plan.full, "expected": plan.expected, "waiting": plan.waiting,
                "seats": [{"role": st.role, "options": [[ask_json(reg, a) for a in opt] for opt in st.options]} for st in plan.seats],
                "short_after": plan.short_after, "still_short": rc.still_short_words(plan), "rev": plan.rev, "lines": rc.plan_lines(reg, plan),
                "room": plan.room if plan.phase == "fill" else None, "batch_lines": rc.batch_preview(plan),
                # read-only (never a seat or an ask): the Tentative answers who could cover a short role
                "tentative_lines": rc.tentative_cover_lines(plan)}

    def ev_json(reg, rs, ev, full: bool = True, rosters=None, open_seats: bool = True) -> dict:
        t = reg.config.team(ev.team) or {"key": ev.team, "size": reg.raid_def(ev.instance).get("size", 20)}
        live = ev.state not in ("done", "cancelled")
        rd = reg.raid_def(ev.instance)
        day = ev.start.astimezone(reg.tz).date().isoformat()
        base = {"key": ev.key, "run": ev.team, "name": t.get("name") or t["key"], "size": rc.run_size(reg, ev), "instance": ev.instance, "raid": rd.get("name", ev.instance),
                "starts_at": ev.starts_at, "when": t12(reg, ev.starts_at), "rel": rel(reg, ev.start), "state": ev.state, "live": live, "fill_state": ev.fill_state,
                "counts": {st: len(ev.by_status(st)) for st in rc.STATUSES}, "rostered": len(ev.seated()) if ev.all_rosters else 0, "n_rosters": len(ev.all_rosters), "schedule": ev.schedule, "rosters_expected": rc.run_rosters(reg, ev),
                "kind": rc.run_kind(reg, ev), "series": rc.run_series(reg, ev), "series_name": reg.series_label(rc.run_series(reg, ev)) if rc.run_series(reg, ev) else None,
                "confirms": rc.run_confirms(reg, ev), "test": rc.is_test_run(reg, ev),
                # follow-on runs (design §5.62): the pair's run keys, the follow-on in words on the lead,
                # the lead on the follow-on, and who leaves after the lead
                "follows": ev.follows, "followed_by": ev.followed_by,
                "follow": ({"raid": reg.raid_def(ft["instance"]).get("name", ft["instance"]), "rosters": int(ft.get("rosters") or 1), "key": ev.followed_by,
                            "when": t12(reg, rc.follow_start(reg, ev.instance, ev.start)),
                            # `at` = the clock alone when it starts the lead's day (the lead's card already says the day)
                            "at": (clock12(reg, fs) if (fs := rc.follow_start(reg, ev.instance, ev.start)).astimezone(reg.tz).date() == ev.start.astimezone(reg.tz).date() else t12(reg, fs))}
                           if (ft := rc.follow_dict(reg, ev)) else None),
                "lead": ({"raid": rc.lead_name_of(reg, ev), "key": ev.follows} if ev.follows else None),
                "leaving": [reg.members[u].display_name for u in ev.leaving if u in reg.members],
                # the run's identity (phase 3): which raid of its run this is, the run it belongs to (its first raid's
                # key), the schedule night it stands for, and the raids it plays ([{raid, rosters, starts}], minutes after
                # the first raid); `start_local` = its start in guild wall time for the Reschedule picker (a machine field)
                "part": rc.part_no(ev), "event": rc.event_id(ev), "occurrence": ev.occurrence,
                "lineup": rc.run_lineup(reg, rs, ev), "start_local": reg.local(ev.start, "%Y-%m-%dT%H:%M"),
                "cancel_tells_channel": rc.cancel_tells_channel(rs, ev),
                "run_title": dr.run_title(reg, ev),  # the run named once, as Discord names it (a confirm's title)
                "state_word": rc.state_word(reg, ev)}  # the state in words (meta.run_states), History and the drawer print it
        if not full:
            return base
        from ..raid_views import run_times

        soft, hard, confirm = run_times(reg, ev, t)
        conf_rows = rc.confirmations(reg, ev) if ev.all_rosters else []
        # `rosters`: given by a caller that drew its own; else the roster (locked) or the officers' layout (open)
        board_rosters = (rosters if rosters is not None else ev.all_rosters if ev.state != "open" and ev.all_rosters
                         else rc.board_rosters(reg, ev, rc.board_layout(reg, ev), rc.run_size(reg, ev)))
        # a Raid team event's ticks on the board: the rostered who said they'll be there (its first raid holds them)
        said = rc.first_part(rs, ev).confirms if rc.confirm_buttons(reg, ev) else {}
        ticks = [p.signup_name for p in ev.seated() if str(rc.player_uid(ev, p)) in said] if said else []
        absences = [{"display_name": m.display_name, "start": a.start, "end": a.end, "reason": a.reason, "signed": str(m.discord_id) in ev.signups}
                    for m in reg.members.values() for a in m.absences if a.start <= day <= a.end]
        busy = rc.conflicts(rs, ev) if live else {}
        plan = rc.role_plan(reg, rs, ev) if live else None  # the planner's suggestions (computed on view, never stored), once per run
        return {**base, "ticks": ticks,
                "timeline": {"nudge": t12(reg, soft) if rc.team_setting(t, "reminders") != "none" else None, "lock": t12(reg, hard),
                             "confirm": (clock12(reg, confirm) if confirm.date() == ev.start.astimezone(reg.tz).date() else t12(reg, confirm)) if rc.run_confirms(reg, ev) else None,
                             "locked_at": clock12(reg, ev.locked_at) if ev.locked_at else None},
                "week": week_json(reg, ev, t, soft, hard, confirm),
                "signups": [signup_json(s, ev.pins) for s in sorted(ev.signups.values(), key=lambda s: (rc.STATUSES.index(s.status) if s.status in rc.STATUSES else 9, s.updated_at))],
                # officer-facing: who the bot expects an answer from and hasn't heard from — a recurring run's regulars
                # (every main while its series has none: `expected_from` says which); an ad hoc run expects nobody
                "not_answered": [{"uid": str(m.discord_id), "display_name": m.display_name, "character": c.label, "cls": c.cls, "spec": c.spec, "role": reg.profile.spec(c.cls, c.spec).role}
                                 for m, c in rc.not_answered(reg, ev)] if live else [],
                "expected_from": rc.expected_from(reg, ev),
                "regulars": rc.regular_answers(reg, ev),  # each regular and what they answered (status None = no answer)
                "absences": absences, "double_booked": [reg.members[u].display_name for u in busy if u in reg.members],
                "needs": rc.needs(reg, ev, t) if live else None,
                "board": board_json(reg, ev, board_rosters, conf_rows, open_seats), "has_layout": bool(ev.layout), "rev": rc.board_rev(reg, ev),
                "split": split_json(reg, ev) if live else {"strategy": ev.split_strategy or rd.get("split_policy", "balanced"), "policy": rd.get("split_policy", "balanced"), "runs": 1, "reason": None, "reason_text": None},
                "confirmations": conf_rows,
                "fill_asks": [{"uid": str(a.discord_id), "display_name": a.display_name, "kind": a.kind, "character": a.character, "spec": a.spec, "role": a.role, "reason": a.reason, "why": a.why, "answer": a.answer,
                               "expires_at": a.expires_at, "deadline": t12(reg, a.expires_at) if a.expires_at else None, "pair": a.pair, "phase": a.phase, "approved_by": a.approved_by,
                               "answered_by": a.answered_by, "channel": a.channel, "pending": a.pending} for a in ev.fill_asks],
                # the planner's suggestions (computed on view, never stored): what an officer's Ask / Suggest would send
                "plan": plan_json(reg, plan) if plan is not None else None,
                "callouts": [{"display_name": c.display_name, "hours_before": c.hours_before, "late": c.late, "note": c.note} for c in ev.callouts],
                "log": list(ev.log),  # the machine form; `log_rows` = the same lines with stamps in words, officer-only marked
                "log_rows": rc.log_rows(reg, ev),
                "health": health_json(reg, ev, t) if ev.state == "open" else None,
                # the confirm sentences for cancel / clear / release and the board's moves, from code (consequences.py): the browser
                # prints, never composes. Not the lock's: a person's lock is the lock box (POST /lock preview, issue 14), and the
                # fill rule sentence would describe a lock a person no longer gets by default
                "consequences": {k: v for k, v in consequences_json(reg, ev, rs).items() if k != "lock"},
                # where the run lives in Discord (sheet, updates thread, loot thread) and its loot council in one line (design §2.5)
                "links": links_json(reg, ev), "loot": loot_json(reg, ev),
                **night_json(reg, rs, ev, t, plan)}

    def week_json(reg, ev, t, soft, hard, confirm) -> list[dict]:
        """The run's week as a run card's strip (the Test bench's SheetCard, design §5.56): the steps it takes, in time order — sheet opens
        (when it did), reminder (when the run takes one), locks (when it did, once locked), confirm by (when the rostered
        are asked) and the raid — each {step (RaidCard.tsx's HOUR_WORDS key, or "raid"), when (words), at (ISO, for the
        strip's spacing and its now mark), done}. Nothing here is a sentence; the page names the steps."""
        now = reg.now_local()
        opened = datetime.fromisoformat(ev.created_at) if ev.created_at else ev.start - timedelta(hours=float(reg.raid_def(ev.instance)["signup_lead_hours"]))
        locked = datetime.fromisoformat(ev.locked_at) if ev.locked_at else hard
        steps = [("signup_lead_hours", opened)]
        if rc.team_setting(t, "reminders") != "none" and soft > opened:
            steps.append(("nudge_hours_before", soft))
        steps.append(("lock_hours_before", locked))
        if rc.run_confirms(reg, ev):
            steps.append(("confirm_hours_before", confirm))
        rows = [{"step": k, "when": t12(reg, at), "at": at.isoformat(), "done": k == "signup_lead_hours" or at <= now or (k == "lock_hours_before" and ev.state != "open")}
                for k, at in sorted(steps, key=lambda x: x[1])]
        return rows + [{"step": "raid", "when": t12(reg, ev.start), "at": ev.start.isoformat(), "done": ev.start <= now}]

    def night_json(reg, rs, ev, t, plan=None) -> dict:
        """The raid-night state the SheetCard renders (dual interfaces phase 2, design §2.5 / B4–B8): every one computed
        from the run, words already written (no clock or sentence composed in the browser)."""
        live = ev.state not in ("done", "cancelled")
        locked = ev.state == "locked" and bool(ev.all_rosters)
        failed = None
        if ev.lock_error and ev.state == "open":
            failed = f"Lock failed {t12(reg, ev.lock_tried_at)} — the sheet stays open, retrying: {ev.lock_error}" if ev.lock_tried_at else f"Lock failed — {ev.lock_error}"
        remind_no = (teamrun.remind_refusal(reg, rs, ev) if rc.raid_team(reg, ev) else rc.remind_refusal(reg, ev)) if locked else None
        end_no = rc.end_refusal(ev)
        reopen_no = rc.reopen_refusal(reg, ev) if ev.state in ("done", "cancelled") else None
        first_locked = rc.first_part(rs, ev).state == "locked"  # Unlock is offered while the event's first raid is locked
        unlock_no = rc.unlock_refusal(reg, rs, ev) if first_locked else None
        start_no = rc.start_now_refusal(reg, rs, ev) if first_locked else None  # Start now: the same while, before the start
        return {"lock_error": failed,
                "fill_state_text": rc.fill_state_text(reg, ev),
                "short_why": rc.short_why(reg, ev),  # the clause after the short line's role icons (asks out / who hasn't answered)
                "early_warning": rc.early_warning(reg, rs, ev, plan) if ev.state == "open" else False,
                "spec_switches": rc.spec_switches(reg, ev) if locked else [],
                "regulars_not_rostered": rc.regulars_not_rostered(reg, ev) if locked else [],
                "confirm_by": t12(reg, ev.confirm_by) if ev.confirm_by else None,
                "confirmations_sent_at": t12(reg, ev.confirmations_sent_at) if ev.confirmations_sent_at else None,
                "confirmations_pending": locked and rc.run_confirms(reg, ev) and not ev.confirmations_sent_at,
                "asks_on_site": rc.asks_on_site(reg, ev) if live else 0,
                "autofill_paused": bool(ev.autofill_paused), "autofill_paused_by": ev.autofill_paused_by,
                "reminded_at": t12(reg, ev.reminded_at) if ev.reminded_at else None, "reminded_by": ev.reminded_by,
                "may_remind": locked and remind_no is None, "remind_note": remind_no,
                "may_end": end_no is None, "end_note": end_no,
                "may_reopen": ev.state == "done" and reopen_no is None, "reopen_note": reopen_no,
                "may_unlock": first_locked and unlock_no is None, "unlock_note": unlock_no,
                "may_start": first_locked and start_no is None,
                "closed_at": t12(reg, ev.closed_at) if ev.closed_at else None}

    def discord_url(reg, channel_id, message_id=None) -> str | None:
        if not channel_id:
            return None
        return f"https://discord.com/channels/{reg.config.discord_guild_id}/{channel_id}" + (f"/{message_id}" if message_id else "")

    def run_sessions(reg, ev) -> list:
        return [s for s in getattr(bot, "events", {}).values() if getattr(s, "guild", None) == reg.key and getattr(s, "run_key", None) == ev.key]

    def links_json(reg, ev) -> dict:
        sessions = run_sessions(reg, ev)
        thread = next((s.raid_thread_id for s in sessions if s.raid_thread_id), None)
        card = ev.cards.get("lock:0") or ev.cards.get("health")
        updates = rc.updates_thread_of(bot.raids.store(reg), ev)  # one thread for every raid of the event (its first raid's)
        return {"sheet": discord_url(reg, ev.channel_id, ev.message_id) if ev.message_id else None,
                "card": discord_url(reg, ev.cards_channel_id, card) if card and ev.cards_channel_id else None,  # the lock card (the raid-night hub), else the health card
                "thread": discord_url(reg, updates),  # the event's updates thread (design §2.5 links{sheet,card,thread})
                "updates": discord_url(reg, updates), "loot": discord_url(reg, thread)}

    def loot_json(reg, ev) -> dict:
        """The run's loot council at a glance (the SheetCard / lock card hub): open or not, its thread, awards recorded,
        picks waiting for Confirm, reasons owed. Loot › Tonight has the whole council (GET /api/loot)."""
        sessions = run_sessions(reg, ev)
        if not sessions:
            return {"open": False, "councils": 0, "thread": None, "awards": 0, "pending": 0, "reasons": 0, "may_open": ev.state == "locked"}
        from ..raid_views import boss_progress

        prog = boss_progress(reg, ev)  # "Bosses 3 / 6" on the run card (design §3.5 L12): the slowest council's kills
        return {"open": True, "councils": len(sessions), "thread": discord_url(reg, next((s.raid_thread_id for s in sessions if s.raid_thread_id), None)),
                "awards": sum(1 for s in sessions for a in s.awards if not a.void), "pending": sum(len(s.proposals) for s in sessions),
                "reasons": sum(len(s.pending_reasons) for s in sessions), "may_open": False,
                "bosses": {"done": prog["done"], "total": prog["total"], "all_down": prog["all_down"],
                           "text": f"Bosses {prog['done']}" + (f" / {prog['total']}" if prog["total"] else "")
                                   + (" · all down — End the event on the loot council" if prog["all_down"] else "")} if prog else None}

    def health_json(reg, ev, t) -> dict:
        """The open sheet's health card as data (MCP get_run, the help context): headcount against the seats the run
        expects, per role have/need/level with who could cover a shortfall, and the party buffs nobody on it provides."""
        h = rc.health_data(reg, ev, t)
        arts = {b.id: getattr(b, "art", None) for b in reg.profile.party_buffs()}
        n, size, _legacy, subs = h["headcount"]
        return {"headcount": {"in": n, "seats": size, "bench": subs, "level": h["headcount_level"]},
                "roles": [{k: r[k] for k in ("role", "have", "need", "level", "hint")} for r in h["roles"]],
                "hints": rc.cover_hints(h["roles"]),  # who could cover the short roles, one line each ("not on the sheet" said once)
                "no_provider": [b["name"] for b in h["buffs"] if not b["providers"]],
                # the page draws these as icon-only chips (the iconography rule: the name is the tooltip, never a label)
                "no_provider_buffs": [{"id": b["id"], "abbr": b["abbr"], "colour": b["colour"], "name": b["name"], "art": arts.get(b["id"])} for b in h["buffs"] if not b["providers"]],
                "unanswered": len(h["unresponsive"]), "not_answered": list(h["unresponsive"]),
                "expected_from": h.get("expected_from"), "rosters": h["rosters"]}

    def rosters_data(reg) -> dict:
        rs = bot.raids.store(reg)
        now = reg.now_local()
        events = sorted(rs.events.values(), key=lambda e: e.starts_at)
        out = []
        for rid in reg.profile.raids:
            rd = reg.raid_def(rid)
            evs = [e for e in events if e.instance == rid]
            live = [ev_json(reg, rs, e) for e in evs if e.state not in ("done", "cancelled")]
            closed = [e for e in reversed(evs) if e.state in ("done", "cancelled")]
            past = [ev_json(reg, rs, e, full=False) for e in closed[:HISTORY_PAGE]]  # the rest: GET /api/runs (paged)
            fo = reg.first_open(rid)
            scheds = reg.schedules(rid)
            # each active schedule's next three runs whatever the horizon (rc.upcoming_rows): the exact instant
            # (`start_iso`, what the row's Open carries back), `can_open` + `why` (the server's sentence when it can't),
            # `needs_channel` once its sheet is due and no signup channel can take it — the scheduler opens nothing then
            upcoming = rc.upcoming_rows(reg, rs, rid, now)
            series = rc.series_outlook(reg, rid)  # one card per recurring series: its regulars (one member per line on the page) against the minimums, level, forecast
            for se in series:  # each regular's remove: THE sentence from code (consequences.regular_remove) and their record's rev
                for x in se.get("regulars") or []:
                    m = reg.members.get(int(x["uid"]))
                    if m is not None:
                        x["remove"], x["rev"] = " ".join(regular_remove_lines(reg, m, se["key"])), reg.characters_rev(m)
            out.append({"id": rid, "name": rd.get("name", rid), "size": int(rd.get("size") or 20), "slots": list(rd["slots"]), "slot_labels": [reg.slot_label(x) for x in rd["slots"]], "lockout_days": int(rd["lockout_days"]),
                        "schedules": [{"id": s["id"], "name": s["name"], "kind": s["kind"], "class": schedule_class(s["kind"]), "label": reg.schedule_label(rid, s), "active": bool(s.get("active", True))} for s in scheds],
                        "series": series,
                        # a removed schedule's regulars: the clear's sentence from code and the member record's rev (a stale clear is a 409)
                        "orphan_regulars": [{"key": k, "label": reg.series_label(k), "uid": str(m.discord_id), "display_name": m.display_name, "character": c.label, "cls": c.cls, "spec": c.spec,
                                             "clear": " ".join(regular_remove_lines(reg, m, k)), "rev": reg.characters_rev(m)}
                                            for k, m, c in reg.orphan_regulars() if (reg.first_raid(k) or next(iter(reg.profile.raids))) == rid],  # a removed schedule's: under the first raid
                        "opened": bool(fo and fo <= now), "first_open": reg.local12(fo) if fo else None, "first_open_words": reg.local12(fo) if fo else "",
                        # the Raids card's "When it runs" block, from the same fields (design §5.54 / §5.56)
                        "live_runs": live_runs_of(reg, rs, rid), "next_run": next_run_of(reg, rs, rid),
                        "open": [e for e in live if e["state"] == "open"], "locked": [e for e in live if e["state"] != "open"], "past": past, "past_total": len(closed),
                        "upcoming": upcoming, "signup_channel": bool(reg.config.signup_channel_id) or any(rc.schedule_sheet_channel(reg, rid, s["id"]) for s in scheds)})
        orphans = [ev_json(reg, rs, e, full=False) for e in events if e.instance not in reg.profile.raids and e.state not in ("done", "cancelled")][:6]
        # who can be made a regular (the Schedules page's regulars pickers): real members with active characters
        people = [{"uid": str(m.discord_id), "display_name": m.display_name,
                   "characters": [{"label": c.label, "cls": c.cls, "spec": c.spec, "role": reg.profile.spec(c.cls, c.spec).role, "is_main": c.is_main}
                                  for c in sorted(m.active(), key=lambda c: (not c.is_main, c.label.lower()))]}
                  for m in sorted(reg.members.values(), key=lambda m: m.display_name.lower()) if not m.test and m.active()]
        return {"raids": out, "orphans": orphans, "people": people, "tz": reg.config.timezone}

    @app.get("/api/rosters")
    async def rosters(request: Request):
        v = await who(request, officer=True)
        return await asyncio.to_thread(rosters_data, v.reg)

    @app.get("/api/runs")
    async def runs_history(request: Request, raid: str | None = None, offset: int = 0, limit: int = 20):
        """Past runs (done / cancelled), newest first, paged beyond /api/rosters' first HISTORY_PAGE (officers):
        `raid` = one raid id (default every raid), `offset` / `limit` (≤ 50). Rows are ev_json's short form; a row opens
        the read-only run drawer through GET /api/run/{key}."""
        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        if raid and raid not in v.reg.profile.raids:
            return JSONResponse({"error": f"unknown raid {raid}"}, status_code=404)
        closed = sorted([e for e in rs.events.values() if e.state in ("done", "cancelled") and (not raid or e.instance == raid)],
                        key=lambda e: e.starts_at, reverse=True)
        offset, limit = max(0, int(offset)), max(1, min(50, int(limit)))
        page = closed[offset:offset + limit]
        return {"runs": [ev_json(v.reg, rs, e, full=False) for e in page], "total": len(closed), "offset": offset, "limit": limit,
                "more": offset + limit < len(closed)}

    @app.get("/api/readiness")
    async def readiness(request: Request, raid: str | None = None):
        """Pool readiness per raid (officers): what the analytics card draws plus the words behind it — headcount,
        roles with who could cover, buffs nobody brings, the desired comp with its reasons, short / over lists and the
        pool plan (comp.readiness; no solver). `raid` = one raid id; default every raid of the profile."""
        from .. import comp

        v = await who(request, officer=True)
        ids = [raid] if raid else list(v.reg.profile.raids)
        if raid and raid not in v.reg.profile.raids:
            return JSONResponse({"error": f"unknown raid {raid} (one of {', '.join(v.reg.profile.raids)})"}, status_code=404)
        rs = bot.raids.store(v.reg)
        reg = v.reg

        def one(rid: str) -> dict:
            # the Readiness page's minimums (D16): the guild's stored ones with their reasons, what a run reads (Registry.minimums),
            # and the raid section rev an edit-mode Save sends back (revs["config:raids:<id>"])
            size = int(reg.raid_def(rid).get("size") or DEFAULT_RAID_SIZE)
            r = comp.readiness(reg, rid, rs)
            live = {e.key: e for e in rs.live()}
            for sr in r.get("series") or []:  # a forecast row's run already open: the page links it instead of "Open this run early"
                sid = str(sr.get("id") or sr.get("key") or "")
                for f in sr.get("forecast") or []:
                    try:
                        hit = rc.event_of_occurrence(rs, sid, rc.occurrence_stamp(reg, datetime.fromisoformat(f["start"])), reg=reg) if sid else None
                    except (KeyError, ValueError):
                        hit = None
                    f["open_key"] = hit.key if hit is not None and hit.key in live else None
            buffs = {b.id: b for b in reg.profile.buffs}  # the page draws missing buffs as icon-only chips (name in the tooltip)
            r["missing_buffs"] = [{**x, "abbr": getattr(buffs.get(x["id"]), "abbr", x["name"][:3]), "colour": getattr(buffs.get(x["id"]), "colour", "#888"),
                                   "art": getattr(buffs.get(x["id"]), "art", None)} for x in r["missing_buffs"]]
            # the Raids page's Readiness view (phase 4): who could play, and the make-up's minimums (Registry.minimums alone)
            # with how many the guild has — never a buff-derived want under "Minimum"
            return {**r, "view": raid_page.readiness_view(reg, rid, r, players),
                    "minimums": dict((reg.config.raids.get(rid) or {}).get("minimums") or {}),
                    "minimum": reg.minimums(rid, size), "rev": reg.config_rev(f"raids:{rid}"),
                    "comp_groups": list((reg.config.raids.get(rid) or {}).get("comp_groups") or [])}
        players = await asyncio.to_thread(comp_mod.pool_players, reg)
        rows = await asyncio.to_thread(lambda: [one(rid) for rid in ids])
        slots = [{"value": r, "label": reg.comp_slot_words(r), "kind": "role"} for r in ROLES]
        for cls, specs in reg.profile.classes.items():
            slots.append({"value": cls, "label": reg.comp_slot_words(cls), "kind": "class"})
            slots += [{"value": f"{cls}:{sp}", "label": reg.comp_slot_words(f"{cls}:{sp}"), "kind": "spec"} for sp in specs]
        return {"raids": rows, "slots": slots, "note_max": COMP_NOTE_MAX}

    @app.get("/api/config/summary")
    async def config_summary_route(request: Request):
        """The effective configuration in words (configops.config_summary) — the Config page's Overview tab, /gm config
        show's fields and MCP config_summary print the same sections. Officers; the owner also gets the Host section.
        Mentions are rendered as names for the site."""
        from ..configops import config_summary, render

        v = await who(request, officer=True)
        audience = "owner" if v.owner else "officer"
        sections = await asyncio.to_thread(config_summary, v.reg, bot, audience)
        chans = list(bot.guild_channels(v.reg) or []) if getattr(bot, "guild_channels", None) else []
        surface = "mcp" if v.via == "mcp" else "web"
        return {"audience": audience, "sections": [{"key": s.key, "title": s.title, "lines": [render(x, v.reg, surface, chans) for x in s.lines]} for s in sections]}

    @app.post("/api/ask")
    async def ask_route(request: Request):
        """TellTheBot's question half (dual interfaces §3.4 OFF-20): a thin face of the help answer (HelpMixin.help_answer →
        help.answer, the asker's snapshot built by help.py). An officer gets the officer snapshot, anyone else the member one
        (decided here from the viewer, never by the browser). A message that asks the bot to DO something answers
        `{act: true}` for an officer (the box then previews it as a change on POST /api/ops/change `text`); outside the ask
        audience `{answer: null, guide: true}`. The LLM off → 503 with the words the box shows."""
        v, d = await body(request)
        q = str(d.get("question") or d.get("text") or "").strip()
        if not q:
            return JSONResponse({"error": "Ask something first."}, status_code=400)
        if len(q) > ASK_MAX:
            return JSONResponse({"error": f"That's {len(q)} characters; a question holds {ASK_MAX}."}, status_code=400)
        from .. import conversation  # the box's own last exchanges, never stored (design §5.51)

        return await ask_core(v, q, conversation.context_block(conversation.exchanges_from_client(d.get("conversation"), v.uid)))

    async def ask_core(v, q: str, convo: str):
        """The help answer for one message (the box's and the Bot page's): `{act: true}` for an officer's request to act,
        `{answer}`, `{answer: None, guide: True, message}` outside the ask audience, or the error JSONResponse."""
        from ..configops import GENERIC_ERROR, report_error
        from ..discord_help import ACT

        provider = getattr(getattr(bot, "ctx", None), "provider", None)
        answer_fn = getattr(bot, "help_answer", None)
        if provider is None or answer_fn is None:
            return JSONResponse({"error": ASK_DOWN}, status_code=503)
        officer = bool(v.officer)
        try:
            from .. import memory as mem

            recall = getattr(bot, "recall_memories", None)
            judged = await recall(v.reg, q, None) if recall is not None and v.reg.may_ask(v.uid, officer) else []
            mem_kw = {"memory": mem.memory_block(judged, mem.guild_tz(v.reg))} if judged else {}
            from ..answer_loop import entry_kw  # the answers log's entry point

            ans = await answer_fn(v.reg, v.uid, officer, q, may_act=officer, public=False, link=False, **({"conversation": convo} if convo else {}), **mem_kw,
                                  **entry_kw(v.reg.key, "site"))
        except Exception as e:  # noqa: BLE001 — never a type name in a reply
            text = await report_error(bot.ops, v.reg.config, e, f"[{v.via}] {v.name} /api/ask")
            return JSONResponse({"error": text}, status_code=500 if text == GENERIC_ERROR else 400)
        if ans == ACT:
            return {"act": True, "answer": None}
        if ans is None:
            from .api_ops import ASK_GUIDE

            return {"answer": None, "guide": True, "message": ASK_GUIDE.format(audience=v.reg.config.ask_audience)}
        return {"answer": ans, "officer_view": officer}

    def live_event(reg, key: str):
        rs = bot.raids.store(reg)
        ev = find_live(reg, rs, key)
        return rs, ev, (rc.run_team(reg, ev))

    def box_refused(why, status: int = 400, *, box: dict | None = None, done: bool = False):
        """A refusal as the confirmation box shows it (design §7b): the verb's own sentence, its title, only Back. `why`:
        the sentence or the RegistryError carrying it (its first argument keeps an rc.Refusal's kind); `box` = the
        verb's own refusal box when it has one. `done` (F5): the refusal says only that the verb's outcome is already
        true (Unlock on an open event, Lock on a locked one, Cancel on a cancelled one, Start now on a started one) —
        `done: true` on the answer and its box, and the page closes the box and reloads instead of showing it."""
        if isinstance(why, BaseException):
            why = why.args[0] if why.args and isinstance(why.args[0], str) else str(why)
        b = dict(box) if box is not None else cq.refusal_box_for(why)
        return JSONResponse({"error": str(why), "box": {**b, "done": True} if done else b, **({"done": True} if done else {})}, status_code=status)

    def box_stale(d: dict, fresh: dict):
        """`seen` (a box's fp) carried by a write: when the box built NOW differs, nothing is written and the fresh box
        comes back (409) for the page to show above CONFIRM_WORDS['changed']; None = go ahead (no `seen`: MCP, plain text)."""
        from ..constants import CONFIRM_WORDS

        seen = str(d.get("seen") or "").strip()
        if not seen or seen == fresh.get("fp"):
            return None
        return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)

    @app.get("/api/run/{key}")
    async def run_get(request: Request, key: str):
        """One run in full (the sheet, board, confirmations, fill asks, absences that day, log). Closed runs too, by key."""
        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None:
            ev = find_live(v.reg, rs, key)
        return await asyncio.to_thread(ev_json, v.reg, rs, ev)

    def solver_text(e: Exception) -> str:
        """A RuntimeError from the solver as one sentence an officer can act on (H2)."""
        fn = getattr(rc, "solver_error_text", None)
        s = fn(e) if fn else ("no roster satisfies the rules: check the raid's tank/healer minimums against who joined, pins that overfill a group, and keep-apart pairs" if ("INFEASIBLE" in str(e) or "no roster found" in str(e)) else f"the solver failed: {e}")
        return s[:1].upper() + s[1:]

    def board_reply(reg, ev):
        """A board write's answer, which the page draws at once: open seats only on a locked roster, as the page load
        sends them (event_view._part_view) — an officers' half-made board's empty places are not seats the lock leaves."""
        t = rc.run_team(reg, ev)
        locked = ev.state != "open" and bool(ev.all_rosters)
        rosters = ev.all_rosters if locked else rc.board_rosters(reg, ev, rc.board_layout(reg, ev), rc.run_size(reg, ev))
        return {"board": board_json(reg, ev, rosters, rc.confirmations(reg, ev) if ev.all_rosters else [], open_seats=locked),
                "needs": rc.needs(reg, ev, t), "rev": rc.board_rev(reg, ev)}

    def stale(v, ev):
        return JSONResponse({"error": "Someone else changed this board a moment ago — it has been reloaded; check it and try again.", **board_reply(v.reg, ev)}, status_code=409)

    def board_written(v, ev, was_open: bool, line: str) -> dict:
        """The board after a write; after lock the line says who is rostered / off the roster now (rc.board_line; before
        lock the drag speaks for itself)."""
        return board_reply(v.reg, ev) if was_open else {**board_reply(v.reg, ev), "message": line}

    NO_MOVES = PAGE_WORDS["no_moves"]  # the page's greyed Undo my moves says the same (event_view `undo_why`)

    @app.post("/api/run/{key}/layout")
    async def run_layout(request: Request, key: str):
        """The board after a drag: before lock it is saved as the layout the lock will use; after lock it is the roster,
        written through the quiet path (rc.apply_layout_locked: nobody asked, DMed or told). The write is
        RaidMixin.save_board — the verb MCP and plain text use; a stale `rev` is refused (409). `undo`: Undo my moves
        before the lock, the officer's one-step Undo after it (consequences.undo_box_for says which)."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        groups = [[str(n) for n in g] for g in (d.get("groups") or [])]
        strategy = (d.get("strategy") or "").strip() or None  # Use this split: the layout and its strategy in ONE write (design B6)
        if strategy and strategy not in SPLIT_POLICIES:
            return JSONResponse({"error": f"strategy must be one of {', '.join(SPLIT_POLICIES)}"}, status_code=400)
        was_open = ev.state == "open"
        if d.get("undo") or d.get("preview") or d.get("seen"):
            # Undo my moves (§7b): the server counts the viewer's own moves (ev.placed_by) and drops exactly those; the
            # box's fingerprint covers the board and those moves, so a box shown before anyone moved again is refused
            if ev.state not in ("open", "locked"):
                return box_refused(cq._closed_sentence(ev.state))
            fresh = cq.undo_box_for(v.reg, ev, v.uid)
            if fresh is None:
                return box_refused(NO_MOVES if was_open else PAGE_WORDS["no_undo_locked"])
            if d.get("preview"):
                return {"box": fresh}
            if (r := box_stale(d, fresh)) is not None:
                return r
            try:
                line = await bot.undo_moves(v.reg, rs, ev, v.uid, v.name, rev=rc.undo_rev(v.reg, ev, v.uid), via=v.via)
            except rc.BoardChanged:
                return stale(v, ev)
            return board_written(v, ev, was_open, line)
        try:  # a whole-board write (Clear, Use this split) is only safe on the board its author was looking at
            line = await bot.save_board(v.reg, rs, ev, groups, rev=d.get("rev") or None, by=v.name, via=v.via, strategy=strategy, undo_id=v.uid)
        except rc.BoardChanged:
            return stale(v, ev)
        return board_written(v, ev, was_open, line)

    @app.post("/api/run/{key}/remove_roster")
    async def run_remove_roster(request: Request, key: str):
        """Remove roster N (the owner, 2026-12-14): the last roster of a locked raid goes, its people wait in Not rostered,
        nobody is told (RaidMixin.remove_roster). `preview` → {box} (consequences.remove_roster_box); `seen` = that box's
        fp → 409 with the fresh box when the board changed while it was open."""
        v, d = await body(request, officer=True)
        rs, ev, _t = live_event(v.reg, key)
        fresh = cq.remove_roster_box(v.reg, ev)
        if fresh is None:
            return box_refused(PAGE_WORDS["no_roster_to_remove"])
        if d.get("preview"):
            return {"box": fresh}
        if (r := box_stale(d, fresh)) is not None:
            return r
        try:
            line = await bot.remove_roster(v.reg, rs, ev, v.name, rev=rc.board_rev(v.reg, ev), via=v.via)
        except rc.BoardChanged:
            return stale(v, ev)
        except rc.NoRosterToRemove as e:
            return box_refused(e)
        return board_written(v, ev, False, line)

    @app.post("/api/run/{key}/add_roster")
    async def run_add_roster(request: Request, key: str):
        """Add roster N (the owner, 2026-12-14): an empty roster joins a locked raid, its seats held from the automatic
        asks, nobody told (RaidMixin.add_roster). `preview` → {box} (consequences.add_roster_box); `seen` as remove_roster."""
        v, d = await body(request, officer=True)
        rs, ev, _t = live_event(v.reg, key)
        fresh = cq.add_roster_box(v.reg, ev)
        if fresh is None:
            return box_refused(PAGE_WORDS["no_roster_to_add"])
        if d.get("preview"):
            return {"box": fresh}
        if (r := box_stale(d, fresh)) is not None:
            return r
        try:
            line = await bot.add_roster(v.reg, rs, ev, v.name, rev=rc.board_rev(v.reg, ev), via=v.via)
        except rc.BoardChanged:
            return stale(v, ev)
        except rc.NoRosterToAdd as e:
            return box_refused(e)
        return board_written(v, ev, False, line)

    @app.post("/api/run/{key}/move")
    async def run_move(request: Request, key: str):
        """One drag, applied to the board as it is NOW: {member, to: {r, g, i} | null (= bank), state}. Two officers
        dragging at once merge; nothing is overwritten. After the lock it is the quiet path, as a whole-board write is
        (nobody asked, DMed or told). `state` = the state the board was rendered in (open | locked): when the run's state differs (the
        scheduler locked it mid-drag) the move is refused with 409 + the current board, never applied as a post-lock
        roster edit (design B6). Before the lock a drop on the bank only un-places the name (RaidMixin.board_move: no pin).
        The officer is recorded per name moved, for Undo my moves. A LOCKED event's moves ask first (§7b): `preview` →
        {box} (consequences.board_move_box: move, roster, swap, substitute or release, nothing written); `seen` = that
        box's fp → 409 {error, box (the fresh one), board…} when the board changed while it was open, 400 with the
        refusal box when the move can't be made."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        name, to = str(d.get("member") or ""), d.get("to")
        seen = (d.get("state") or "").strip() or None
        if seen and seen not in ("open", "locked"):
            return JSONResponse({"error": "state is open or locked (the state the board was drawn in)"}, status_code=400)
        n = rc.groups_per_roster(v.reg, rc.run_size(v.reg, ev))
        target = None if not to else (as_int(to.get("r"), "to.r") * n + as_int(to.get("g"), "to.g"), as_int(to.get("i", 99), "to.i"))
        if d.get("preview") or d.get("seen"):
            fresh = cq.board_move_box(v.reg, ev, name, target)
            if d.get("preview"):
                return {"box": fresh}
            if fresh["verb"] is None:
                return JSONResponse({"error": fresh["sentences"][0], "box": fresh, **board_reply(v.reg, ev)}, status_code=400)
            if str(d["seen"]) != fresh["fp"]:
                from ..constants import CONFIRM_WORDS

                return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh, **board_reply(v.reg, ev)}, status_code=409)
        was_open = ev.state == "open"
        try:
            line = await bot.board_move(v.reg, rs, ev, name, target, by=v.name, via=v.via, expect_state=seen, by_id=v.uid)
        except rc.BoardChanged as e:
            return JSONResponse({"error": str(e), "state": ev.state, **board_reply(v.reg, ev)}, status_code=409)
        except ValueError as e:
            return JSONResponse({"error": str(e)[:1].upper() + str(e)[1:], **board_reply(v.reg, ev)}, status_code=409)
        return board_written(v, ev, was_open, line)

    # ---- live updates: one event stream per open page, tagged with the page's guild; a run save anywhere (site,
    # Discord, scheduler) wakes that guild's pages only — two guilds with the same run key never wake each other
    subscribers: dict[asyncio.Queue, tuple[str, bool]] = {}  # queue -> (guild key, the page's viewer is an officer)

    def publish(topic: str, guild: str | None = None, *, officers: bool = False) -> None:
        """topic: `run:<key>` | `autofill:<run key>` | `loot:<run key>` | `test:<run key>` | `member` | `config` | `ops` | `agents` | `policy` | `listen` | `memory` | `guides` | `prices`. `guild` None = every
        page (process-wide news: the agents' job status); otherwise only that guild's pages. `officers`: only pages an
        officer opened (the test feed: what it names is officers' business). Safe from worker threads."""
        def fan_out():
            for q, (g, officer) in list(subscribers.items()):
                if (guild is None or g == guild) and (officer or not officers) and q.qsize() < 50:
                    q.put_nowait(topic)
        try:
            bot.loop.call_soon_threadsafe(fan_out)
        except Exception:  # noqa: BLE001 — loop not running yet / shutting down
            pass

    def run_saved(guild_key: str, run_key: str) -> None:
        publish(f"run:{run_key}", guild_key)

    def reg_saved(reg, kind: str, lines) -> None:
        publish(kind, reg.key)

    def ops_line(guild_key: str | None = None) -> None:
        publish("ops", guild_key)

    def loot_saved(guild_key: str, session_id: str, run_key: str) -> None:
        publish(f"loot:{run_key}", guild_key)  # LootSession.save / archive (design §2.4: every save publishes through listeners)

    app.state.publish = publish  # the agents API and the tests reach the one fan-out through here
    from .. import event_board as event_board_mod, ops as ops_mod, registry as registry_mod
    from ..loot import session as loot_session_mod

    def test_event(guild_key: str, run_key: str) -> None:
        publish(f"test:{run_key}", guild_key, officers=True)  # the test feed (testfeed.FEED): the Test bench card and its test runs reload

    from .. import discord_bot as discord_bot_mod, memory as mem, testfeed

    def membership_changed(guild_key: str) -> None:
        publish("member", guild_key)  # a server snapshot found someone joined, left or changed roles: the Members page reloads

    def listen_verdict(guild_key: str) -> None:
        publish("listen", guild_key, officers=True)  # a listening verdict was recorded (§5.59): the Ops page's Recent decisions reload

    def memory_changed(guild_key: str) -> None:
        publish("memory", guild_key)  # a memory kept or forgotten (§5.61): the Ops page's Memory tab and the Me page reload (rows filtered server-side)

    def autofill_heard(guild_key: str, run_key: str) -> None:
        publish(f"run:{run_key}", guild_key)  # an Auto-fill groups started or ended (event_board.AutoFill): the Events page reloads

    def autofill_step(guild_key: str, run_key: str) -> None:
        publish(f"autofill:{run_key}", guild_key, officers=True)  # a preview's search found a better board: the open preview box draws it (from the search's thread)

    for hooks, fn in ((rc.RUN_LISTENERS, run_saved), (event_board_mod.AUTOFILL_LISTENERS, autofill_heard),
                      (event_board_mod.STEP_LISTENERS, autofill_step), (registry_mod.SAVE_LISTENERS, reg_saved), (ops_mod.LISTENERS, ops_line),
                      (loot_session_mod.LOOT_LISTENERS, loot_saved), (testfeed.LISTENERS, test_event), (discord_bot_mod.MEMBERSHIP_LISTENERS, membership_changed),
                      (discord_bot_mod.LISTEN_LISTENERS, listen_verdict), (mem.MEMORY_LISTENERS, memory_changed)):
        hooks[:] = [f for f in hooks if getattr(f, "__name__", "") != fn.__name__] + [fn]  # one per process, the newest app wins

    def test_lookup(guild_key: str, run_key: str):
        """(reg, ev) for a saved run, so the test feed can observe a TEST run (testfeed.install)."""
        reg = bot.registries.by_key.get(guild_key) if getattr(bot, "registries", None) is not None else None
        ev = bot.raids.store(reg).events.get(run_key) if reg is not None else None
        return (reg, ev) if ev is not None else None

    def channel_name(cid):
        ch = bot.get_channel(int(cid)) if cid and hasattr(bot, "get_channel") else None
        return getattr(ch, "name", None)

    testfeed.install(test_lookup, channel_name)

    @app.get("/api/events")
    async def events(request: Request):
        """Server-sent events: `data: run:<key> | member | config | ops` whenever that changes. Pages reload on the topics they show."""
        from fastapi.responses import StreamingResponse

        v = await who(request)  # honours ?g= (EventSource can't send headers): the stream is that guild's
        q: asyncio.Queue = asyncio.Queue()
        subscribers[q] = (v.reg.key, bool(v.officer))

        async def stream():
            try:
                yield "retry: 3000\n\n"
                while not await request.is_disconnected():
                    try:
                        key = await asyncio.wait_for(q.get(), timeout=20)
                        yield f"data: {key}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"  # keeps the tunnel from idling the connection out
            finally:
                subscribers.pop(q, None)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/run/{key}/split")
    async def run_split(request: Request, key: str):
        """Preview a fresh layout (nothing saved): one roster, or a split under a strategy. `avoid` = previous previews to differ from."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        if ev.state != "open":
            return JSONResponse({"error": cq.PROPOSE_LOCKED}, status_code=400)
        strategy = d.get("strategy") or ev.split_strategy or v.reg.raid_def(ev.instance)["split_policy"]
        if strategy not in SPLIT_POLICIES:
            return JSONResponse({"error": f"strategy must be one of {', '.join(SPLIT_POLICIES)}"}, status_code=400)
        avoid = d.get("avoid") if isinstance(d.get("avoid"), list) else None
        async with solving(v.reg, ev.key):  # the run key, never the URL ref: an alias must hit the same single-flight
            try:
                layout, rosters = await asyncio.to_thread(rc.split_preview, v.reg, rs, ev, strategy, avoid or None)
            except RuntimeError as e:
                return JSONResponse({"error": solver_text(e)}, status_code=409)
            except Exception as e:  # noqa: BLE001
                return JSONResponse({"error": f"solver: {e}"}, status_code=400)
        syn = [r.synergy_value for r in rosters]
        ev.last_proposal = {"layout": layout, "strategy": strategy, "rev": rc.board_rev(v.reg, ev), "by": v.name, "by_id": v.uid, "at": rc.now(), "kind": "split"}
        await asyncio.to_thread(rs.save, ev, f"split preview ({strategy}) by {v.name}")  # plain text's "use it" finds it after a restart
        sp = split_json(v.reg, ev)  # why there aren't more rosters, when the roles are what holds it back
        # the numbers stay data (MCP); a person reads `balance` — how the rosters compare, in words (rc.balance_words)
        return {"strategy": strategy, "layout": layout, "board": board_json(v.reg, ev, rosters, []), "synergy": syn, "total": sum(syn), "gap": (max(syn) - min(syn)) if syn else 0,
                "balance": rc.balance_words(syn), "reason": sp["reason"], "reason_text": sp["reason_text"]}

    @app.post("/api/run/{key}/strategy")
    async def run_strategy(request: Request, key: str):
        """Remember the split philosophy on the run (Auto-fill, the board's picture and the lock use it — rc.run_strategy).
        {strategy, preview?, seen?}: `preview` → {box} (consequences.strategy_box: the pick box, the change, or the
        refusal), nothing written; `seen` = the fp of the box pressed (a changed board → 409 with the fresh box). Refused
        once the roster is locked (STRATEGY_LOCKED, a refusal box)."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        strategy = str(d.get("strategy") or "")
        if d.get("preview"):
            return {"box": cq.strategy_box(v.reg, ev, strategy or None)}
        if strategy not in SPLIT_POLICIES:
            return JSONResponse({"error": "unknown strategy"}, status_code=400)
        if (why := cq.strategy_refusal(v.reg, ev)):
            return box_refused(why)
        if d.get("seen"):
            fresh = cq.strategy_box(v.reg, ev, strategy)
            if fresh["verb"] is None:
                return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
            if (r := box_stale(d, fresh)) is not None:
                return r
        async with solving(v.reg, ev.key):  # the run key, never the URL ref: an alias must hit the same single-flight
            ev.split_strategy = strategy
            rs.save(ev, f"split strategy {strategy}")
        publish(f"run:{ev.key}", v.reg.key)
        return {"message": f"{v.reg.raid_def(ev.instance).get('name', ev.instance)} is split by {cq.strategy_name(strategy)} now."}

    @app.post("/api/run/{key}/autofill")
    async def run_autofill(request: Request, key: str):
        """Auto-fill groups (the owner's tweaks C; event_board.AutoFill): ONE run of the lock's own solve for this raid,
        written into its board as placements (hand placements and kept-off pins kept; a previous Auto-fill's replaced).
        Answers at once with the working words and the board as it is now: the page shows them until the board updates
        (`run:<key>`). A refusal (locked, nobody joined, a lock solving now) → 400 with its sentence. `rev` (the Test
        bench card's Place the rest, as before): the board the officer pressed it on — a board changed since is a 409
        with the current board, nothing solved. `wait: true` (MCP, the Test bench card) waits for the end and answers
        with what happened: autofill_done and the board, or the sentence of an auto-fill that wrote nothing (409, the board).
        The site's button (the owner's pick C, 2026-12-12) asks first: `preview: true` (and `fresh: true` for Start over)
        waits for the same solve, writes nothing and answers {preview: {board, names, sentences, token, fresh}} — the
        board it would write, each group's plan name (solver.plan_names), the Confirm-rule sentences
        (consequences.autofill_sentences); `apply: <token>` writes that preview when nothing it read changed (409 with
        the sentence otherwise)."""
        from .. import consequences as cq
        from .. import event_board
        from ..roster import solver as solver_mod

        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        af = event_board.autofill_of(bot)
        if d.get("apply"):
            said = await af.apply(v.reg, rs, ev, str(d["apply"]), by=v.name, by_id=v.uid, via=v.via)
            if said is not None:
                return JSONResponse({"error": said, **board_reply(v.reg, ev)}, status_code=409)
            return {"message": PAGE_WORDS["autofill_done"], **board_reply(v.reg, ev)}
        if d.get("rev") and str(d["rev"]) != rc.board_rev(v.reg, ev):
            return stale(v, ev)
        if d.get("preview"):
            try:
                task = af.start(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via, preview=True, fresh=bool(d.get("fresh")))
            except RegistryError as e:
                return JSONResponse({"error": str(e), **board_reply(v.reg, ev)}, status_code=400)
            said = await task
            pv = af.previews.get((v.reg.key, ev.key))
            if said is not None or pv is None:
                return JSONResponse({"error": said or PAGE_WORDS["autofill_changed"], **board_reply(v.reg, ev)}, status_code=409)
            size = rc.run_size(v.reg, ev)
            k = rc.groups_per_roster(v.reg, size)
            players = rc.players_for(v.reg, ev)
            names: list[str] = []
            for i in range(0, len(pv.layout), k):
                names += solver_mod.plan_names(v.reg.profile, players, pv.layout[i:i + k]) or []
            rosters = rc.board_rosters(v.reg, ev, pv.layout, size)
            before = rc.board_layout(v.reg, ev)
            return {"preview": {"board": board_json(v.reg, ev, rosters, [], open_seats=False), "names": names,
                                "sentences": cq.autofill_sentences(before, pv.layout, ev.state == "locked"),
                                "token": pv.token, "fresh": pv.fresh}, **board_reply(v.reg, ev)}
        try:
            task = af.start(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e), **board_reply(v.reg, ev)}, status_code=400)
        if not d.get("wait"):
            return {"message": PAGE_WORDS["autofill_working"], **board_reply(v.reg, ev)}
        said = await task
        if said is not None:
            return JSONResponse({"error": said, **board_reply(v.reg, ev)}, status_code=409)
        return {"message": PAGE_WORDS["autofill_done"], **board_reply(v.reg, ev)}

    @app.get("/api/run/{key}/autofill/steps")
    async def run_autofill_steps(request: Request, key: str, run: int | None = None, since: int = 0):
        """The better boards an Auto-fill preview's search has found so far (event_board.Steps), for the preview box to
        draw while it waits (it hears `autofill:<key>` and asks for what it hasn't drawn). `run` = the preview the box
        drew from (a different one starts over from 0), `since` = how many it has. → {run, working, steps: [{layout,
        names (each group's plan name), done (share of the work spent), at (seconds since the press)}]}."""
        from .. import event_board
        from ..roster import solver as solver_mod

        v = await who(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        af = event_board.autofill_of(bot)
        k = (v.reg.key, ev.key)
        st = af.steps.get(k)
        working = k in af.tasks and af.kinds.get(k) is True
        if st is None:
            return {"run": None, "working": working, "steps": []}
        boards = list(st.boards)[max(0, since) if run == st.run else 0:]
        per = rc.groups_per_roster(v.reg, rc.run_size(v.reg, ev))
        players = rc.players_for(v.reg, ev)
        out = []
        for b in boards:
            names: list[str] = []
            for i in range(0, len(b["layout"]), per):
                names += solver_mod.plan_names(v.reg.profile, players, b["layout"][i:i + per]) or []
            out.append({**b, "names": names})
        return {"run": st.run, "working": working, "steps": out}

    @app.post("/api/run/{key}/pin")
    async def run_pin(request: Request, key: str):
        """Pin someone to the roster / keep them on the bench for the lock — inbox.pin_member, the one pin write (the
        board's row menu, the SetWizard and plain text's pin): saved, audited, the Discord sheet's pin footer re-rendered."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        pin = d.get("pin")
        m = resolve_member(v.reg, member_ref(d))
        if pin not in ("in", "out", None):
            return JSONResponse({"error": "pin must be in, out or null"}, status_code=400)
        if str(m.discord_id) not in ev.signups:
            return JSONResponse({"error": "they haven't answered this sheet"}, status_code=400)
        try:
            line = await inbox.pin_member(bot, v.reg, rs, ev, m, pin, by=v.name, by_id=v.uid, via=v.via)
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/run/{key}/assign")
    async def run_assign(request: Request, key: str):
        """One assignment press on the event page (spec §5) — RaidMixin.assign, the one write every surface calls. Body
        {roster (default 0), field (row:<id> | kit:<id> | bless:* | bless:<Class> | label), member?, value?, text?}. Saved
        at once, no confirm box (nothing is sent). → {message, assignments: that roster's assignments.view}; a refusal
        is 422 with its one sentence. `roster` is a whole number from 0 (a bool, a float, a string or a negative is
        refused). The one route that returns a raid verb's line NOT through rc.site_words, on purpose: the line quotes
        an officer's label as typed, and site_words would strip the `**` in it."""
        from .. import assignments

        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        r = d.get("roster")
        if r is None:
            r = 0
        if isinstance(r, bool) or not isinstance(r, int) or r < 0:
            return JSONResponse({"error": "Choose the roster by its number."}, status_code=422)
        try:
            line = await bot.assign(v.reg, rs, ev, r, str(d.get("field") or ""), str(d.get("member") or ""),
                                    str(d.get("value") or ""), str(d.get("text") or ""), by=v.name, by_id=v.uid, via=v.via)
        except assignments.AssignError as e:
            return JSONResponse({"error": str(e)}, status_code=422)
        return {"message": line, "assignments": await asyncio.to_thread(assignments.view, v.reg, ev, r)}

    @app.post("/api/run/{key}/set")
    async def run_set(request: Request, key: str):
        """Officer sets someone's answer (Join / Bench / No thanks) or swaps their character — RaidMixin.set_answer: after
        the lock the quiet path (Join records the answer and a rostered seat follows it, No thanks frees the seat;
        nobody asked, DMed or told, no fill ask). `raid`
        (with `spec`, status in / sub; issue 15): a switch for that raid of the event alone (rc.event_raid names it:
        key, raid id or name) through RaidMixin.set_raid_switch — their answer stays for the other raids."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        m = resolve_member(v.reg, member_ref(d))
        status = d.get("status")
        if status not in rc.STATUSES:
            return JSONResponse({"error": f"status must be one of {', '.join(rc.STATUSES)}"}, status_code=400)
        note = str(d.get("note") or "").strip()[:300] or None
        if note and status != "out":
            return JSONResponse({"error": "a note goes with No thanks (status out): it is the reason they can't make it"}, status_code=400)
        try:  # set_answer / call_out refresh the sheet and cards and write the ops line themselves; the reply is Discord-flavoured
            if note or (status == "out" and d.get("callout")):  # a callout (/raid out's verb): with a reason (officers only), or MCP's No thanks
                line = await bot.call_out(v.reg, rs, ev, m, note, v.name, by_id=v.uid,
                                          source=v.via if v.uid == m.discord_id else "officer")  # Callout.source
            elif d.get("raid"):  # a role switch for ONE raid of the event (issue 15; MCP set_answer's `raid`)
                spec = str(d.get("spec") or "").strip()
                if status == "out" or not spec:
                    return JSONResponse({"error": RAID_NEEDS_SPEC}, status_code=400)
                part = rc.event_raid(v.reg, rs, ev, str(d["raid"]))
                sg = part.signups.get(str(m.discord_id))
                character = d.get("character") or (sg.character if sg else None) or (m.main.label if m.main else "")
                line = await bot.set_raid_switch(v.reg, rs, part, m, character, spec, v.name, by_id=v.uid, via=v.via, status=status)
            else:
                spec = str(d.get("spec") or "").strip() if status != "out" else ""  # a role switch (MCP set_answer's spec)
                line = await maybe_await(bot.set_answer(v.reg, rs, ev, m, status, d.get("character") or None, v.name, by_id=v.uid, as_officer=True,
                                                        **({"spec": spec, "via": v.via} if spec else {})))
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}  # the guild's 12-hour words, never a Discord time stamp

    def lock_fill_asked(d: dict) -> bool:
        """The lock's fill choice a person's press carries (`fill`, issue 14): absent = False, the box's unticked
        Auto-fill empty roster slots — a person's lock rosters the board as it stands unless they ask it to fill."""
        return d.get("fill") in (True, "true", 1, "1", "yes")

    @app.post("/api/run/{key}/lock")
    async def run_lock(request: Request, key: str):
        """Lock the event (RaidMixin.lock_run). {preview?, seen?, fill?}: `fill` = the box's choice (default False: as the
        board stands); `preview` → {box} (consequences.lock_box for that `fill`), nothing written; `seen` = the box's fp
        the officer pressed on — when the box built now differs (someone joined, the run changed, the other choice)
        nothing is locked and the fresh box comes back (409). A run that ended or was cancelled, named by its key,
        answers with its refusal box (400), so a Lock box left open on it says so instead of failing. A lock as it stands
        with nobody on a raid's board goes through (F3): the box warned, and that raid's roster locks empty."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key) or find_live(v.reg, rs, key)
        asked = lock_fill_asked(d)
        fresh = cq.lock_box(v.reg, ev, rs, fill=asked)
        if fresh["verb"] is None and not (d.get("preview") and fresh.get("choice")):  # closed, kept off, or an empty board
            return box_refused(fresh["sentences"][0], box=fresh, done=ev.state == "locked")
        if d.get("preview"):
            return {"box": fresh}
        if (r := box_stale(d, fresh)) is not None:
            return r
        fill = cq.lock_fill(v.reg, ev, rs, asked)
        try:  # lock_run holds the run's solver single-flight and board lock itself
            line = await bot.lock_run(v.reg, rs, ev, by=v.name, fill=fill, by_person=True)
        except RegistryError as e:  # rc.SolverBusy (someone else is locking it), or no longer open
            if ev.state == "locked":  # another press or the clock locked it meanwhile: the lock happened
                return box_refused(cq.lock_box(v.reg, ev, rs)["sentences"][0], 409, done=True)
            return JSONResponse({"error": str(e)}, status_code=409)
        except RuntimeError as e:  # lock_run catches the solver itself; this is the belt to its braces
            return JSONResponse({"error": solver_text(e)}, status_code=409)
        if ev.lock_error:
            return JSONResponse({"error": solver_text(RuntimeError(ev.lock_error))}, status_code=409)
        await ops_mod.audited(bot.ops, v.reg, v.name, line, via=v.via, by_id=v.uid)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/run/{key}/lock/preview")
    async def run_lock_preview(request: Request, key: str):
        """The lock box's Preview lock (design B6): the roster(s) the lock would build NOW for the box's choice `fill`
        (default False: the board as it stands, no solve; True: RaidMixin.lock_preview's solve — rc.split_preview with
        the run's strategy, the board and the pins; nothing saved but ev.last_proposal), as the board shows it, plus the
        box for that choice and the leftovers. 409 when the solver is busy on this run or no roster satisfies the rules
        (the sentence says which); an empty board as it stands previews as the empty roster it locks."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        if ev.state != "open":
            return JSONResponse({"error": "already locked"}, status_code=400)
        fill = cq.lock_fill(v.reg, ev, rs, lock_fill_asked(d))
        try:
            rosters = await bot.lock_preview(v.reg, rs, ev, by=v.name, by_id=v.uid, fill=fill)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        left = rc.leftovers(v.reg, ev, rosters)
        return {"board": board_json(v.reg, ev, rosters, []), "box": cq.lock_box(v.reg, ev, rs, fill=lock_fill_asked(d)),
                "leftovers": [p.signup_name for p in left], "strategy": (ev.last_proposal or {}).get("strategy"), "rev": rc.board_rev(v.reg, ev)}

    def send_batch_json(reg, plan) -> list[dict]:
        try:
            return [ask_json(reg, a) for a in rc.send_batch(plan)[0]]
        except RegistryError:  # the cap is full: nothing can go out now (plan.batch_lines says why)
            return []

    @app.post("/api/run/{key}/fill/preview")
    async def run_fill_preview(request: Request, key: str):
        """What would be asked, without sending — before and after lock the planner's plan (`plan`: each seat's
        suggestion with its code-written reason and alternates, what stays short, `batch_lines`, the `rev` a send must
        carry) and `batch`: exactly what a send with that rev and no picks DMs now (rc.send_batch — after lock at most
        FILL_MAX_OPEN out, never a swap without its backfill)."""
        v, _ = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        plan = await asyncio.to_thread(rc.role_plan, v.reg, rs, ev)
        waiting = [a.display_name for a in ev.fill_asks if a.pending]
        short = plan.short if ev.state == "open" else rc.needs(v.reg, ev, t)
        return {"short": short, "waiting": waiting, "batch": send_batch_json(v.reg, plan), "plan": plan_json(v.reg, plan)}

    @app.post("/api/run/{key}/fill")
    async def run_fill(request: Request, key: str):
        """Send. With `rev` (the plan fingerprint the preview returned) → RaidMixin.send_plan with the officer's
        `picks` ({seat index: option index}; 0 = the suggestion): exactly the batch the preview showed; a plan that
        changed since is refused (409, the current plan in the reply — nothing sent). Without `rev`: refused before
        lock (400), and after lock refused with 409 "preview first" when the batch holds a role swap (an officer sees
        every swap before it goes out); a same-role-only batch is sent directly (the fill engine's batch, swaps off)."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        rev = str(d.get("rev") or "").strip()
        if not rev and ev.state != "open":
            batch = await asyncio.to_thread(rc.fill_batch, v.reg, rs, ev, t)  # what an officer's blind send would ask
            if any(a.swap for a in batch):
                plan = await asyncio.to_thread(rc.role_plan, v.reg, rs, ev)
                return JSONResponse({"error": "preview first — this batch holds a role swap; preview (send=false) and send with the returned rev",
                                     "plan": plan_json(v.reg, plan)}, status_code=409)
        if ev.state == "open" or rev:
            if not rev:
                return JSONResponse({"error": "preview the suggestions first — a send carries the plan's rev"}, status_code=400)
            try:
                seats = [int(i) for i in d["seats"]] if isinstance(d.get("seats"), list) else None  # only those seats (MCP fill_seats)
                sent, plan = await bot.send_plan(v.reg, rs, ev, rev=rev, by=v.name, picks=d.get("picks") or None, **({"seats": seats} if seats is not None else {}))
            except rc.PlanChanged as e:
                return JSONResponse({"error": str(e), "plan": plan_json(v.reg, e.plan)}, status_code=409)
            except (RegistryError, ValueError) as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            return {"message": (("asked " + ", ".join(f"{a.display_name} ({'swap' if a.swap else a.kind})" for a in sent)) if sent else ("nothing to ask" if not plan.asks else "nobody could be reached (DMs off)")) + rc.held_back_words(plan)}
        sent, nd = await bot.run_fill(v.reg, rs, ev, t, by=v.name, approved_by=v.name, swaps=False)  # same-role asks only: a swap needs the preview
        if sent:
            await bot.post_run_update(v.reg, ev, "🧩 " + "\n🧩 ".join(dr.ask_line(v.reg, bot.ico, a) for a in sent))
        return {"message": ("asked " + ", ".join(f"{a.display_name} ({'swap' if a.swap else a.kind})" for a in sent)) if sent else ("nothing to fill" if not (nd["headcount"] or nd["roles"]) else "nobody left to ask")}

    @app.post("/api/run/{key}/cancel")
    async def run_cancel(request: Request, key: str):
        """Cancel the run — the one verb every surface calls (RaidMixin.cancel_run): {reason?, notify?}. Nobody is DMed
        (the DM rule): the sheet is edited to its final state, every open ask card says Cancelled, `notify` (default true)
        posts one fixed line in the event's thread on the sheet (never the reason, which stays in the updates thread and the ops feed).
        A done / cancelled run is refused. The returned line says what was done."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key) or find_live(v.reg, rs, key)
        notify = d.get("notify", True) not in (False, "false", "no", 0, "0")
        if d.get("preview") or d.get("seen"):  # {preview} → the box; {seen} → refused with the fresh box when it changed
            fresh = cq.cancel_box(v.reg, ev, rs)
            if fresh["verb"] is None:  # finished or cancelled
                return box_refused(fresh["sentences"][0], box=fresh, done=ev.state == "cancelled")
            if d.get("preview"):
                return {"box": fresh}
            if (r := box_stale(d, fresh)) is not None:
                return r
        try:  # cancel_run re-renders the sheet and cards, closes every open ask and writes the audit line itself
            line = await maybe_await(bot.cancel_run(v.reg, rs, ev, v.name, (d.get("reason") or "").strip()[:300] or None, notify=notify, by_id=v.uid, via=v.via))
        except (RegistryError, ValueError) as e:
            return box_refused(e, done=ev.state == "cancelled")
        return {"message": rc.site_words(v.reg, line)}

    def event_of(reg, rs, key: str):
        """A run a reschedule / lineup route names: any raid of it (its key), a live one; closed → the verb's own refusal."""
        ev = rs.events.get(key)
        return ev if ev is not None else find_live(reg, rs, key)

    @app.post("/api/run/{key}/reschedule")
    async def run_reschedule(request: Request, key: str):
        """Move a run and / or give it its own settings (RaidMixin.reschedule_event — plain text's run_reschedule and
        MCP's reschedule_run share it): {start?: aware ISO or guild wall time 'YYYY-MM-DD HH:MM' (the datetime-local
        picker; DST-safe, a skipped or doubled wall time refused), timing?: {setting: value} (rc.EVENT_TIMING: the sheet
        timing, confirm, first_come, weights {key: 0-6}, split_policy — a strategy for the raid `key` names, or {raid key:
        strategy}; and the event's own channels sheet_channel / officers_channel / loot_log_channel / board_channel, a channel id or empty,
        which are not timing: they change until the event ends and move what is posted), edit? (the Events page's Edit event: the box is titled Change … with Save and its diff lines), preview?,
        seen?, rev?}. Officers, decided live by the verb. `preview` → {sentences (consequences.reschedule_consequence), rev
        (rc.event_rev), box}; nothing written. `seen` = the fp of the box pressed: a box built now with another fp → 409
        with the fresh box. A write carrying `rev` is refused (409, with the fresh rev) when the run changed since. A
        refusal → 400 {error, box}."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = event_of(v.reg, rs, key)
        timing = d.get("timing") or None
        if timing is not None and not isinstance(timing, dict):
            return JSONResponse({"error": rc.TIMING_UNKNOWN}, status_code=400)
        timing = rc.named_split(rs, ev, timing)  # a bare split names the raid of the route's key
        edit = bool(d.get("edit"))
        try:
            start = rc.move_start(v.reg, d["start"]) if d.get("start") not in (None, "") else None
            if d.get("preview"):
                fresh = cq.reschedule_box(v.reg, rs, ev, start, timing, edit=edit)
                if fresh["verb"] is None:  # the verb's refusal, as its box (Edit event's titled as the event)
                    return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
                lines = await bot.reschedule_event(v.reg, rs, ev, start=start, timing=timing, by=v.name, by_id=v.uid, via=v.via, preview=True)
                return {"sentences": lines, "rev": rc.event_rev(v.reg, rs, ev), "box": fresh}
            if d.get("seen"):
                fresh = cq.reschedule_box(v.reg, rs, ev, start, timing, edit=edit)
                if fresh["verb"] is None:
                    return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
                if (r := box_stale(d, fresh)) is not None:
                    return r
            lines = await bot.reschedule_event(v.reg, rs, ev, start=start, timing=timing, by=v.name, by_id=v.uid, via=v.via, rev=str(d.get("rev") or "") or None)
        except RegistryError as e:
            if str(e) == rc.RUN_CHANGED:
                return JSONResponse({"error": str(e), "rev": rc.event_rev(v.reg, rs, ev)}, status_code=409)
            return box_refused(e)
        return {"message": " ".join(lines)}

    @app.post("/api/run/{key}/lineup")
    async def run_lineup_edit(request: Request, key: str):
        """Change a run's raids before the lock (RaidMixin.edit_lineup — plain text's run_lineup and MCP's edit_lineup
        share it): {lineup: [{raid, rosters, starts?}] — the WHOLE lineup, its first raid first; preview?, rev?}.
        Officers, decided live by the verb. `preview` → {sentences (consequences.lineup_consequence), rev}; nothing
        written. A write carrying `rev` is refused (409) when the run changed since. A refusal → 400 {error}."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = event_of(v.reg, rs, key)
        lineup = d.get("lineup")
        if not isinstance(lineup, list) or not all(isinstance(e, dict) for e in lineup):  # never a 500 on a malformed body
            return JSONResponse({"error": "Name the event's raids, its first raid first, each with its rosters."}, status_code=400)
        try:
            if d.get("preview"):
                lines = await bot.edit_lineup(v.reg, rs, ev, lineup, by=v.name, by_id=v.uid, via=v.via, preview=True)
                return {"sentences": lines, "rev": rc.event_rev(v.reg, rs, ev), "box": cq.lineup_box(v.reg, rs, ev, lineup)}
            if d.get("seen"):
                fresh = cq.lineup_box(v.reg, rs, ev, lineup)
                if fresh["verb"] is None:
                    return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
                if (r := box_stale(d, fresh)) is not None:
                    return r
            lines = await bot.edit_lineup(v.reg, rs, ev, lineup, by=v.name, by_id=v.uid, via=v.via, rev=str(d.get("rev") or "") or None)
        except RegistryError as e:
            if str(e) == rc.RUN_CHANGED:
                return JSONResponse({"error": str(e), "rev": rc.event_rev(v.reg, rs, ev)}, status_code=409)
            return box_refused(e)
        return {"message": " ".join(lines)}

    @app.post("/api/run/{key}/reopen")
    async def run_reopen(request: Request, key: str):
        """Reopen a run ENDED by mistake, within the hour (design B6; RaidMixin.reopen_run). A cancelled run is refused
        (owner decision D19 — open a new one), as is one past the hour or its scheduled close."""
        v, _ = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None:
            return JSONResponse({"error": f"no event {key}"}, status_code=404)
        try:
            line = await bot.reopen_run(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/run/{key}/remind")
    async def run_remind(request: Request, key: str):
        """Remind the unconfirmed (D15; RaidMixin.remind): the Confirm / Can't DM again for every unanswered ask, against
        the EXISTING ask; once per hour per run (409 with the time it may go again). Asks first (§7b): `preview` → {box}
        (consequences.remind_box, nothing sent); `seen` = its fp → 409 with the fresh box when it changed while open
        (someone answered, another officer reminded), 400 with the refusal box when it can't go."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        if d.get("preview") or d.get("seen"):
            fresh = cq.remind_box(v.reg, ev, rs)
            if d.get("preview"):
                return {"box": fresh}
            if fresh["verb"] is None:
                return box_refused(fresh["sentences"][0])
            if (r := box_stale(d, fresh)) is not None:
                return r
        try:
            line = await bot.remind(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        return {"message": rc.site_words(v.reg, line)}

    async def live_body(request: Request):
        """body(officer=True) with the officer's rights decided NOW (live_officer, PRIV_LIVE), as End's route
        (api_loot.writer) decides them: an officer demoted since the login's lookup can't unlock or start an event."""
        v, d = await body(request, officer=True)
        if live_officer is not None and not await live_officer(v):
            raise HTTPException(403, "Officers only.")
        return v, d

    ANSWER_WITHIN_S = 1.5  # F5: the unlock answers once its state is written; its Discord edits go on behind the answer

    @app.post("/api/run/{key}/unlock")
    async def run_unlock(request: Request, key: str):
        """Unlock a locked event (issue 14; RaidMixin.unlock_run): back to open signup with its rosters on the board,
        every raid of it, Auto Lock off; nobody is DMed. Asks first (§7b): `preview` → {box} (consequences.unlock_box,
        nothing written); `seen` = its fp → 409 with the fresh box when it changed while open, 400 with the refusal box
        (rc.unlock_refusal) when it can't go. No `seen` (MCP): the unlock itself, its refusal a 400. Any raid's key
        answers for its event; unlock_run writes the audit line."""
        v, d = await live_body(request)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key) or find_live(v.reg, rs, key)  # an ended event, named by its key, answers with its refusal box
        fresh = cq.unlock_box(v.reg, ev, rs)
        if fresh["verb"] is None:
            return box_refused(fresh["sentences"][0], done=fresh["sentences"][0] == rc.UNLOCK_OPEN)
        if d.get("preview"):
            return {"box": fresh}
        if (r := box_stale(d, fresh)) is not None:
            return r
        try:
            line = await bot.unlock_run(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via, answer_within=ANSWER_WITHIN_S)
        except RegistryError as e:
            return box_refused(e, 409, done=bool(e.args) and e.args[0] == rc.UNLOCK_OPEN)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/run/{key}/start")
    async def run_start(request: Request, key: str):
        """Start a locked event now (issue 14; RaidMixin.start_now): its start becomes this minute, later raids move with
        it, every confirm-by stays; nobody is DMed. Asks first (§7b): `preview` → {box} (consequences.start_now_box,
        nothing written); `seen` = its fp → 409 with the fresh box when it changed while open, 400 with the refusal box
        (rc.start_now_refusal) when it can't go. No `seen` (MCP): the start itself, its refusal a 400. Any raid's key
        answers for its event; start_now writes the audit line."""
        v, d = await live_body(request)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key) or find_live(v.reg, rs, key)  # an ended event, named by its key, answers with its refusal box
        fresh = cq.start_now_box(v.reg, ev, rs)
        if fresh["verb"] is None:
            return box_refused(fresh["sentences"][0], done=fresh["sentences"][0] == rc.START_NOW_STARTED)
        if d.get("preview"):
            return {"box": fresh}
        if (r := box_stale(d, fresh)) is not None:
            return r
        try:
            line = await bot.start_now(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return box_refused(e, 409, done=bool(e.args) and e.args[0] == rc.START_NOW_STARTED)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/run/{key}/pause")
    async def run_pause(request: Request, key: str):
        """Pause / resume the fill engine for this run: {paused: bool} (D18; RaidMixin.set_autofill_paused). Paused, the
        scheduler / a freed seat / an answer send nothing on their own; an officer's Fill still sends."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        if "paused" not in d:
            return JSONResponse({"error": "paused: true (pause) or false (resume)"}, status_code=400)
        try:
            line = await bot.set_autofill_paused(v.reg, rs, ev, d.get("paused") in (True, "true", 1, "1", "yes"), by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/run/{key}/withdraw")
    async def run_withdraw(request: Request, key: str):
        """Withdraw a sent ask (D15; RaidMixin.withdraw_sent_ask): {member} — their ask still out closes, the tied half
        is released, both DM cards say "Never mind". `asked_at` (the Bot activity tab's row): THAT ask, not their first
        one out. 400 when nothing is out for them, or that ask closed meanwhile (one sentence)."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        m = resolve_member(v.reg, member_ref(d))
        row = str(d.get("asked_at") or "").strip() or None
        try:
            line = await bot.withdraw_sent_ask(v.reg, rs, ev, m.discord_id, by=v.name, by_id=v.uid, via=v.via,
                                               **({"asked_at": row} if row else {}))
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}

    def open_args(reg, rid: str, d: dict) -> tuple[str | None, str | None]:
        """The open / preview body → (when, schedule) for rc.open_when: `start` (the preview's exact ISO instant, aware) wins
        over `when` ('YYYY-MM-DD HH:MM' guild wall time from the picker, resolved DST-safely); neither = the next run."""
        return ((d.get("start") or d.get("when") or "").strip() or None), ((d.get("schedule") or "").strip() or None)

    def follow_arg(reg, rid: str, d: dict) -> dict | None:
        """The open / preview body's `follow` ({raid, rosters} or 'barrow_deeps x2'; None / '' = none) → the follow-on,
        checked in code (configops.follow_of_op: a RegistryError sentence; design §5.62)."""
        from ..configops import follow_of_op

        return follow_of_op(reg, rid, d.get("follow")) if d.get("follow") not in (None, "") else None

    LATER_SHAPE = "Name the later raids, each with its rosters."

    def lineup_arg(reg, rid: str, d: dict) -> list[dict] | None:
        """The open / preview body's `lineup` (the LATER raids, [{raid, rosters, starts?}]; None / [] = none, `follow`
        or the schedule's own) → checked in code: each raid known and not the first raid itself (design §5.62); the
        whole lineup's rules (at most four, a raid once, the starts in order) are rc.open_run's."""
        later = d.get("lineup")
        if later in (None, "", []):
            return None
        from ..configops import later_raids_refusal

        if not isinstance(later, list) or not all(isinstance(e, dict) for e in later):
            raise RegistryError(LATER_SHAPE)
        why = later_raids_refusal(reg, rid, later)
        if why:
            raise RegistryError(why)
        return [dict(e) for e in later]

    ROSTERS_RANGE = "A raid in an event holds 1 to 4 rosters."

    def one_off_args(d: dict) -> tuple[float | None, int | None]:
        """The New event page's one-off choices (Task 7): `timing.lock_hours_before` (one of event_view.NEW_EVENT_LOCKS)
        and `rosters` (the first raid's, 1 to 4) → (lock hours, rosters), None each when not sent. Applied to a one-off
        only: a schedule's night keeps its schedule's own (the route decides)."""
        t = d.get("timing")
        lock = None
        if t not in (None, "", {}):
            h = t.get("lock_hours_before") if isinstance(t, dict) else None
            if isinstance(h, bool) or not isinstance(h, (int, float)) or h not in event_view.NEW_EVENT_LOCKS:
                raise RegistryError(event_view.LOCK_CHOICE_REFUSAL)
            lock = float(h)
        n = d.get("rosters")
        if n in (None, ""):
            return lock, None
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_SCHEDULE_ROSTERS:
            raise RegistryError(ROSTERS_RANGE)
        return lock, n

    def auto_lock_args(d: dict) -> dict:
        """The one-off open form's Auto Lock and auto-fill (issue 14): `timing.auto_lock` / `timing.auto_lock_fill`,
        true or false → {setting: bool} for those sent. Anything else is refused in one sentence."""
        t = d.get("timing")
        out = {}
        for k in ("auto_lock", "auto_lock_fill", "extra_rosters"):
            if isinstance(t, dict) and k in t:
                if not isinstance(t[k], bool):
                    raise RegistryError(rc.SWITCH_EMPTY)
                out[k] = t[k]
        return out

    def channel_args(d: dict) -> dict:
        """The one-off open form's own channels (design 2026-11-27-event-channels): `channels` {sheet_channel,
        officers_channel, loot_log_channel, board_channel}, a channel id (or empty: the guild's) → {field: id as text} for those that
        name one. A value that is no channel is refused in one sentence (registry.CHANNEL_WHEN)."""
        from ..registry import SCHEDULE_CHANNELS, channel_value, new_channel_args

        t = d.get("channels")
        out = {k: v for k in SCHEDULE_CHANNELS if isinstance(t, dict) and k in t and (v := channel_value(t[k]))}
        out.update(new_channel_args(t))  # a channel the bot makes for it (registry.NEW_CHANNEL_FIELDS)
        return out

    def team_arg(d: dict) -> dict:
        """The New event form's Raid team (registry.TEAM_FIELDS): `team` {confirm_buttons, confirm_remind_hours,
        roster_ping} → its settings with raid_team on; {} for a signup event (no `team`)."""
        from ..registry import team_args

        t = d.get("team")
        return team_args({**t, "raid_team": True}) if isinstance(t, dict) else {}

    OPEN_UNREAD = cq.OPEN_UNREAD
    open_box = cq.open_box_for  # the one box /raid open prints too

    @app.post("/api/raid/{rid}/open/preview")
    async def raid_open_preview(request: Request, rid: str):
        """What Open would do, nothing written (design B4; rc.open_preview — the /raid open wizard says the same):
        {kind: scheduled | adhoc, schedule, schedule_name, occurrence, start (ISO: carry it back to Open), label (12-hour guild
        time), when_note (the DST line), exists, channel, rules, past, follow, follow_line} + the New event page's "What this
        makes" (event_view.new_event_view: facts, lineup, notes, refusal_box — only when `lineup` was sent). Body as Open's: {when? | start?, schedule?,
        follow?, lineup?, rosters?, timing?}. A time that is a schedule's night answers with THAT schedule's lineup when
        `lineup` was sent (the New event page's builder is not used for it); a time an event already holds answers, for the
        New event page, as a one-off beside it (`beside` = the warning; Open sends beside: true). A refusal answers with its box (400)."""
        v, d = await body(request, officer=True)
        if rid not in v.reg.profile.raids:
            return JSONResponse({"error": "unknown raid"}, status_code=400)
        when, sid = open_args(v.reg, rid, d)
        rs = bot.raids.store(v.reg)
        try:
            fw = follow_arg(v.reg, rid, d)
            later = lineup_arg(v.reg, rid, d)
            lock_h, first_n = one_off_args(d)
            timing = {**auto_lock_args(d), **({"lock_hours_before": lock_h} if lock_h is not None else {})}
            p = rc.open_preview(v.reg, rs, rid, when, sid, follow=fw, lineup=later, first_rosters=first_n)
            if "lineup" in d and p.get("exists"):  # New event at a minute an event already holds: a one-off beside it (a warning)
                p = rc.open_preview(v.reg, rs, rid, p["start"], rc.ADHOC_SCHEDULE, lineup=later, first_rosters=first_n, beside=True)
            elif "lineup" in d and p.get("schedule") not in (None, rc.ADHOC_SCHEDULE):  # a schedule's night: its own lineup
                p = rc.open_preview(v.reg, rs, rid, p["start"], p["schedule"])
        except RegistryError as e:
            return box_refused(e)
        try:
            own_args = channel_args(d)
            squad = team_arg(d)
        except RegistryError as e:
            return box_refused(e)
        own = own_args.get("sheet_channel")  # the New event form's own sheet channel: a one-off posts there
        one_off = p.get("schedule") in (None, rc.ADHOC_SCHEDULE) and not p.get("exists")
        if own and one_off:
            p["channel"] = int(own)
        ch = bot.get_channel(int(p["channel"])) if p.get("channel") else None
        p["channel_name"] = getattr(ch, "name", None)
        from ..registry import made_posts, new_channel_name_for

        # the name a channel made for it would take (the New event page's Name field shows it until one is typed)
        if p.get("start"):
            start = datetime.fromisoformat(str(p["start"]))
            p["new_channel_name"] = new_channel_name_for(v.reg.raid_def(rid).get("name", rid), start.astimezone(v.reg.tz))
        made = own_args.get("new_channel") and one_off
        if squad:  # a Raid team posts its roster, not a sheet: its own channel, else the sheet's
            board = (own_args.get("board_channel") if one_off else None) or v.reg.config.board_channel_id or p.get("channel")
            bch = bot.get_channel(int(board)) if board else None
            p["posts_in"] = f"#{bch.name}" if getattr(bch, "name", None) else None
        if made and (not squad or "board_channel" in made_posts(own_args)):
            p["posts_in"] = f"#{own_args.get('new_channel_name') or p.get('new_channel_name')}"
        # where the sheet goes, in one sentence from code (the confirm prints it; the page composes none)
        p["posts"] = (f"The sheet posts in a new channel, #{own_args.get('new_channel_name') or p.get('new_channel_name')}." if made
                      else f"The sheet posts in #{p['channel_name'] or 'the signup channel'}." if p.get("channel")
                      else "No signup channel is set, so the sheet waits until one is.")
        try:
            p["box"] = open_box(v.reg, rid, p)
        except (RegistryError, KeyError, ValueError, TypeError):
            p["box"] = None
        if "lineup" in d:  # only the New event page sends a lineup: every other caller's preview stays as it was
            p.update(event_view.new_event_view(v.reg, rs, rid, p, first_n or 1, squad or None, timing))
        return p

    @app.post("/api/raid/{rid}/open")
    async def raid_open(request: Request, rid: str):
        """Open a sheet now: the raid's next run (of `schedule` when given, else of any schedule), or a picked time —
        `start` (the preview's exact instant) or `when` ('YYYY-MM-DD HH:MM' guild time from the picker; DST-safe through
        rc.open_when / wizard.resolve_local, never replace(tzinfo=)). With `schedule`: that schedule's settings (a pickup
        template); without: the upcoming run at exactly that time if there is one, else a one-off (ad hoc). `occurrence`
        (from the preview; None for a one-off): the schedule's run Open is expected to make — refused (409) with a fresh
        preview when the time now resolves to another. `rosters` / `timing.lock_hours_before` / `timing.auto_lock` /
        `timing.auto_lock_fill` (the New event page): the first raid's rosters, the lock, Auto Lock and its auto-fill of a
        ONE-OFF, and `channels` {sheet_channel, officers_channel, loot_log_channel, board_channel} its own channels; a schedule's night
        keeps its schedule's own. `beside` (a one-off only): a new one-off even where a live event already starts (the
        preview's warning said so). A refusal answers with its
        box (400)."""
        v, d = await body(request, officer=True)
        reg = v.reg
        if rid not in reg.profile.raids:
            return JSONResponse({"error": "unknown raid"}, status_code=400)
        when, sid = open_args(reg, rid, d)
        try:
            fw = follow_arg(reg, rid, d)
            later = lineup_arg(reg, rid, d)
            lock_h, first_n = one_off_args(d)
            auto = auto_lock_args(d)
            chans = channel_args(d)
            if chans:
                auto["channels"] = chans
            if squad := team_arg(d):
                auto["raid_team"] = squad
            start, sid, _note = rc.open_when(reg, rid, when, sid)
            rc.refuse_past_start(reg, start, reg.now_local())  # a mistyped year would open a run the scheduler may close at once
            if later:  # the whole lineup's rules (a raid twice, more than four, starts in order) before anything is written
                reg.lineup_offsets([{"raid": rid, "rosters": 1}, *later])
        except RegistryError as e:
            return box_refused(e)
        one_off = {**{k: x for k, x in (("lock_hours", lock_h), ("first_rosters", first_n)) if x is not None}, **auto}
        if one_off and rc.which_run(reg, rid, start, sid)["schedule"] != rc.ADHOC_SCHEDULE:
            one_off = {}  # a schedule's night (or a pickup template) opens with its schedule's own rosters and timing
        if "occurrence" in d:
            w = rc.which_run(reg, rid, start, sid)  # the run is (schedule, occurrence): both must be the preview's
            asked = (str(d.get("schedule") or "").strip().lower() or None, (d.get("occurrence") or "").strip() or None)
            if w["occurrence"] != asked[1] or (asked[0] is not None and w["schedule"] != asked[0]):
                return JSONResponse({"error": "That time now opens a different event than the preview showed — check it and open again.",
                                     "preview": rc.open_preview(reg, bot.raids.store(reg), rid, start.isoformat(), sid)}, status_code=409)
        rs = bot.raids.store(reg)
        if d.get("seen"):  # Open the sheet now asks first (§7b): a box whose facts changed is refused with the fresh one
            try:
                fresh = open_box(reg, rid, rc.open_preview(reg, rs, rid, start.isoformat(), sid, follow=fw, lineup=later))
            except RegistryError as e:
                return box_refused(e)
            except (KeyError, ValueError, TypeError):  # never a 500: the open screen's facts can't be read again
                return box_refused(OPEN_UNREAD)
            if (r := box_stale(d, fresh)) is not None:
                return r
        try:  # what /raid open does: open (or find) the run, post the sheet, write the ops line
            beside = bool(d.get("beside")) and sid == rc.ADHOC_SCHEDULE
            ev = await maybe_await(bot.open_run_and_post(reg, rs, rid, start, v.name, follow=later[0] if later and len(later) == 1 else (None if later else fw),
                                                         schedule=sid, **({"lineup": later} if later and len(later) > 1 else {}), **one_off,
                                                         **({"beside": True} if beside else {})))
        except (RegistryError, ValueError) as e:
            return box_refused(e)
        return {"message": f"Opened {dr.run_title(reg, ev)}" + ("" if ev.message_id or rc.raid_team(reg, ev) else " (no signup channel set — sheet not posted)")
                + (f", then {words}" if (words := rc.follow_words_of(reg, ev)) else ""), "key": ev.key}  # the run's own follow-on, never the request's

    @app.post("/api/admin/placement")
    async def admin_placement(request: Request):
        """Officer answers a Confirm / Can't make it ask on someone's behalf (what the test bench's may_answer_for
        allows on the buttons): same verb and ripple as the member pressing it."""
        v, d = await body(request, officer=True)
        m = resolve_member(v.reg, member_ref(d))
        rs, ev, t = live_event(v.reg, str(d.get("run") or d.get("roster") or ""))
        yes = d.get("answer") in ("yes", True, "true")
        try:  # the member's Confirm / Can't make it buttons' own verb (plain text's confirm_for uses it too)
            line = await bot.answer_placement_for(v.reg, m.discord_id, ev.team, yes, v.name, by_id=v.uid)
        except (RegistryError, ValueError, KeyError) as e:
            return JSONResponse({"error": str(e) or "bad request"}, status_code=400)
        await ops_mod.audited(bot.ops, v.reg, v.name, f"answered for {m.display_name}: {line}", via=v.via, by_id=v.uid)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/admin/fill-answer")
    async def admin_fill_answer(request: Request):
        """Officer answers a FILL ask (the seat / swap question the fill engine DMed) on someone's behalf:
        {run, member, yes} → RaidMixin.answer_fill_for, the fill DM buttons' own verb (tied partner released on a no,
        the next batch asked, thread line, sheet and cards)."""
        v, d = await body(request, officer=True)
        m = resolve_member(v.reg, member_ref(d))
        rs, ev, t = live_event(v.reg, str(d.get("run") or ""))
        if "yes" not in d:
            return JSONResponse({"error": "yes: true (they take it) or false (they can't)"}, status_code=400)
        try:
            line = await bot.answer_fill_for(v.reg, rs, ev, m, d.get("yes") in (True, "true", "yes", 1), v.name, by_id=v.uid)
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        await ops_mod.audited(bot.ops, v.reg, v.name, f"answered a fill ask for {m.display_name}: {line}", via=v.via, by_id=v.uid)
        return {"message": rc.site_words(v.reg, line)}

    def channel_ref(reg, value) -> int | None:
        """A channel given as an id, <#id> or a name (#raids) → its id; None when empty. Unknown / ambiguous → 400."""
        raw = str(value or "").strip()
        if not raw:
            return None
        if raw.strip("<#>").isdigit():
            return int(raw.strip("<#>"))
        want = raw.lstrip("#").lower()
        hits = [c for c in bot.guild_channels(reg) if c["name"].lower() == want]
        if len(hits) != 1:
            raise HTTPException(400, f"no channel named #{want}" if not hits else f"#{want}: several channels match")
        return int(hits[0]["id"])

    @app.post("/api/run/{key}/sheet")
    async def run_sheet(request: Request, key: str):
        """Re-post a live sheet (/raid sheet's verb, RaidMixin.repost_sheet): {channel?} = a channel id or name,
        default the signup channel. The sheet's buttons and later refreshes follow the new message."""
        v, d = await body(request, officer=True)
        rs, ev, t = live_event(v.reg, key)
        cid = channel_ref(v.reg, d.get("channel")) or rc.channel_of(v.reg, ev, "sheet_channel")  # the event's own sheet channel, else the guild's
        if not cid:
            return JSONResponse({"error": "no signup channel is set: name the channel to post in"}, status_code=400)
        channel = bot.get_channel(int(cid))
        if channel is None:
            return JSONResponse({"error": "I can't see that channel"}, status_code=400)
        try:
            line = await bot.repost_sheet(v.reg, rs, ev, channel)  # refuses a channel of another server
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        await ops_mod.audited(bot.ops, v.reg, v.name, line, via=v.via, by_id=v.uid)
        return {"message": rc.site_words(v.reg, line)}

    # ---- the test bench (dual interfaces phase 2, B9): /api/test/* are the same verbs as /gm test … (SetupMixin.test_seed /
    # test_answer / test_compose / test_comp / test_bench_clear, RaidMixin.open_test_run) and MCP's test_bench; GET
    # /api/test is the bench's state, GET /api/test/feed the live feed (testfeed.FEED: every card, puppet DM, step and
    # answer of a test run; SSE topic `test:<run key>`). /api/admin/test stays as the old one-route form.
    def test_runs(reg, rs) -> list:
        return [e for e in rs.live() if rc.is_test_run(reg, e)]

    def test_run_row(reg, e) -> dict:
        return {"key": e.key, "raid": e.instance, "title": f"{reg.raid_def(e.instance).get('name', e.instance)} · {t12(reg, e.starts_at)}",
                "state": e.state, "when": t12(reg, e.starts_at), "joined": len(e.by_status("in")), "rostered": len(e.seated()) if e.all_rosters else 0,
                "posted": bool(e.message_id), "asks": len(bot.puppet_asks(reg, e)) if e.state != "open" and hasattr(bot, "puppet_asks") else 0}

    def test_target(reg, rs, ref) -> rc.RaidEvent:
        """The test run a request names (key, roster key or raid), else the only live test run; a real run is refused."""
        if ref not in (None, ""):
            ev = find_live(reg, rs, str(ref))
            if not rc.is_test_run(reg, ev):
                raise HTTPException(400, f"{dr.run_title(reg, ev)} is a real event: test members answer test events only.")
            return ev
        live = test_runs(reg, rs)
        if not live:
            raise HTTPException(400, "No test event is live. Open one first.")
        if len(live) > 1:
            raise HTTPException(400, "Several test events are live: " + ", ".join(dr.run_title(reg, e) for e in live) + ". Say which one.")
        return live[0]

    async def test_seed_do(v, d) -> dict:
        count = as_int(d.get("count", 20), "count")  # 0 = the whole built-in roster; above it is capped to it
        line = await bot.test_seed(v.reg, count, v.name, via=v.via, by_id=v.uid)
        return {"message": line, "members": len(v.reg.test_members())}

    async def test_run_do(v, d) -> dict:
        from .. import testfeed

        reg, rs = v.reg, bot.raids.store(v.reg)
        rid = str(d.get("raid") or "")
        if rid not in reg.profile.raids:
            return JSONResponse({"error": f"unknown raid; options: {', '.join(reg.profile.raids)}"}, status_code=400)
        try:  # tempo: a presets.TEMPOS name or minutes to the start; without it the four marks (the old form)
            _label, start_in, nudge_in, lock_in, confirm_in = testfeed.tempo_of(d.get("tempo"), start_in=d.get("start_in"), nudge_in=d.get("nudge_in"),
                                                                                lock_in=d.get("lock_in"), confirm_in=d.get("confirm_in"))
        except (ValueError, TypeError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        try:  # RaidMixin.open_test_run: the wizard's and plain text's opener; from the site it needs the signup channel (no channel of its own)
            ev, _posted = await bot.open_test_run(reg, rs, rid, start_in=start_in, nudge_in=nudge_in, lock_in=lock_in, confirm_in=confirm_in,
                                                  dm=bool(d.get("dm_open") or d.get("dm")), by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": f"The test event {test_run_row(reg, ev)['title']} is open. It locks in {start_in - lock_in} min and starts in {start_in} min.",
                "key": ev.key, "week": tempo_week(start_in, nudge_in, lock_in, confirm_in)}

    async def test_answer_do(v, d) -> dict:
        reg, rs = v.reg, bot.raids.store(v.reg)
        ev = test_target(reg, rs, d.get("run"))
        m = resolve_member(reg, member_ref(d)) if member_ref(d) not in (None, "") else None
        try:
            done = await bot.test_answer(reg, rs, ev, member=m, status=str(d.get("status") or "in") if m else None,
                                         join=as_int(d.get("join", 0), "join"), bench=as_int(d.get("bench", 0), "bench"), out=as_int(d.get("out", 0), "out"),
                                         tentative=as_int(d.get("tentative", 0), "tentative"),
                                         yes=as_int(d.get("yes", 0), "yes"), no=as_int(d.get("no", 0), "no"), by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": ("; ".join(done)) if done else "nobody left to answer (seed more, or they've all answered)", "key": ev.key, "answered": len(done)}

    async def test_clear_do(v, d) -> dict:
        from ..flows_misc import TEST_BENCH_EMPTY, test_clear_consequence

        lines = test_clear_consequence(v.reg, bot.raids.store(v.reg))  # the decide screen's words: the browser never composes them
        if d.get("preview"):
            return {"consequence": lines, "empty": lines == [TEST_BENCH_EMPTY]}
        line = await bot.test_bench_clear(v.reg, v.name, via=v.via, by_id=v.uid)  # the verb writes its own audit line
        return {"message": line, "consequence": lines}

    async def test_compose_do(v, d) -> dict:
        reg, rs = v.reg, bot.raids.store(v.reg)
        try:
            line = await bot.test_compose(reg, rs, d.get("add") or [], [int(u) for u in d.get("remove") or []], v.name, via=v.via, by_id=v.uid)
        except (RegistryError, ValueError, TypeError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": line}

    async def test_comp_do(v, d) -> dict:
        reg, rs = v.reg, bot.raids.store(v.reg)
        try:
            ev = await bot.test_comp(reg, rs, str(d.get("raid") or ""), v.name, v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": f"Comp sandbox {dr.run_title(reg, ev)}: {len(reg.test_members())} test members joined; Auto-fill groups on its event page shows the best comp from them", "key": ev.key}

    TEST_ACTIONS = {"seed": test_seed_do, "run": test_run_do, "answer": test_answer_do, "clear": test_clear_do, "compose": test_compose_do, "comp": test_comp_do}

    def in_minutes(n: int) -> str:
        return "now" if n <= 0 else f"in {n} min"

    def tempo_week(start_in: int, nudge_in: int, lock_in: int, confirm_in: int, opened: bool = True) -> list[dict]:
        """A test tempo as the run's week (the RunStrip's steps, week_json's keys): the sheet opens now, the reminder, the
        lock and the confirm-by time counted from now, then the raid — `when` in words ('in 8 min'). `opened=False` = the
        bench's preview of a run not opened yet: no step is done (the strip reads "sheet opens · now")."""
        now = datetime.now().astimezone()
        marks = [("signup_lead_hours", 0), ("nudge_hours_before", start_in - nudge_in), ("lock_hours_before", start_in - lock_in),
                 ("confirm_hours_before", start_in - confirm_in), ("raid", start_in)]
        return [{"step": k, "when": in_minutes(n), "at": (now + timedelta(minutes=n)).isoformat(), "done": opened and n <= 0} for k, n in marks]

    def test_title(reg, rs, key: str) -> str:
        """A test run's title for the feed: '<raid> · <12-hour start>' (test_run_row's), or words for one already gone."""
        ev = rs.events.get(key) if rs is not None else None
        return test_run_row(reg, ev)["title"] if ev is not None and ev.instance else "a test event that has ended"

    @app.get("/api/test")
    async def test_state(request: Request):
        """The bench as the site's Test bench card shows it: puppets, live test runs, whether a test run can open from
        the site (the signup channel, named), the tempos, the seed presets and the clear consequence (from code)."""
        from ..flows_misc import SEED_COUNTS, seed_all_words, test_clear_consequence
        from ..presets import DEFAULT_TEMPO, TEMPOS

        v = await who(request, officer=True)
        reg, rs = v.reg, bot.raids.store(v.reg)
        from ..discord_raid import bench_channel_refusal

        sid = reg.config.signup_channel_id
        get_channel = getattr(bot, "get_channel", None) or (lambda _id: None)
        ch = get_channel(int(sid)) if sid else None
        n = len(reg.test_roster())
        return {"members": len(reg.test_members()), "max": reg.TEST_MAX, "roster": n,
                # the presets and the whole bench in words ("the guild's 30 from the signup list"): the browser keeps no count
                "seed": [{"count": c, "label": str(c)} for c in SEED_COUNTS if c < n] + [{"count": 0, "label": seed_all_words(reg)}],
                "runs": [test_run_row(reg, e) for e in test_runs(reg, rs)],
                "signup_channel": {"set": bool(sid), "name": getattr(ch, "name", None)},
                "open_refusal": bench_channel_refusal(reg, get_channel),  # the same words open_test_run refuses with
                # each tempo's week in the run strip's shape (RunStrip: {step, when, at, done}, week_json) — the bench draws the
                # run's week in the server's words, never a line the browser assembles
                "tempos": [{"id": k, "label": t[0], "start_in": t[1], "nudge_in": t[2], "lock_in": t[3], "confirm_in": t[4], "week": tempo_week(*t[1:], opened=False)}
                           for k, t in TEMPOS.items()],
                "default_tempo": DEFAULT_TEMPO, "clear_consequence": test_clear_consequence(reg, rs)}

    @app.get("/api/test/feed")
    async def test_feed(request: Request, run: str | None = None, after: int = 0):
        """The test feed: every card, puppet DM, scheduler step and answer of the guild's test runs, oldest first
        (`run` = one run's; `after` = only events newer than that seq), each with its run's `title` ('<raid> · <start>',
        never the key); `titles` = run key → title. In this process only — nothing is stored."""
        from .. import testfeed

        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        runs = testfeed.FEED.runs(v.reg.key)
        titles = {k: test_title(v.reg, rs, k) for k in runs}
        events = [{**e, "title": titles.get(e["run"]) or test_title(v.reg, rs, e["run"])} for e in testfeed.FEED.events(v.reg.key, run or None, after=int(after or 0))]
        return {"events": events, "runs": runs, "titles": titles}

    @app.post("/api/test/seed")
    async def test_seed(request: Request):
        """{count}: 5 / 10 / 20 / 0 = the whole bench (existing puppets are kept)."""
        v, d = await body(request, officer=True)
        return await test_seed_do(v, d)

    @app.post("/api/test/run")
    async def test_run(request: Request):
        """{raid, tempo (quick | standard | slow, or minutes to the start), dm}: open a test run now — refused without a
        signup channel (the site has no channel of its own), naming the setting."""
        v, d = await body(request, officer=True)
        return await test_run_do(v, d)

    @app.post("/api/test/answer")
    async def test_answer(request: Request):
        """{run?, member?, status?} one puppet (in | sub | out on the sheet; yes | no answers their open ask), or a random
        mix {join, bench, out, yes, no}. Test runs only."""
        v, d = await body(request, officer=True)
        return await test_answer_do(v, d)

    @app.post("/api/test/clear")
    async def test_clear(request: Request):
        """{preview: true} → the consequence lines (the confirm reads them); otherwise cancel every test run and delete
        every puppet."""
        v, d = await body(request, officer=True)
        return await test_clear_do(v, d)

    @app.post("/api/test/compose")
    async def test_compose(request: Request):
        """{add: [{cls, spec, offspec?, count}], remove: [puppet uid]}: the bench by composition."""
        v, d = await body(request, officer=True)
        return await test_compose_do(v, d)

    @app.post("/api/test/comp")
    async def test_comp(request: Request):
        """{raid}: the comp sandbox (every puppet joined to a test run two weeks out, never posted)."""
        v, d = await body(request, officer=True)
        return await test_comp_do(v, d)

    @app.post("/api/admin/test")
    async def admin_test(request: Request):
        """The test bench in one route: {action: seed | run | answer | clear | compose | comp, …} — the /api/test/* bodies."""
        v, d = await body(request, officer=True)
        fn = TEST_ACTIONS.get(str(d.get("action") or ""))
        if fn is None:
            return JSONResponse({"error": "action must be seed, run, answer, clear, compose or comp"}, status_code=400)
        return await fn(v, d)

    def live_runs_of(reg, rs, rid: str) -> list[dict]:
        """The raid's runs open or locked right now, soonest first, in words for the Raids card's "When it runs" block
        (a test run never: its card is on the Members page's Test bench): {key, when, state, state_word, schedule} — `schedule` = the schedule's name,
        "one-off" for an event from no schedule (an event opened from a schedule an officer opens names that schedule)."""
        out = []
        for ev in sorted((e for e in rs.live() if e.instance == rid and not e.test), key=lambda e: e.starts_at):
            sched = next((s for s in reg.schedules(rid) if s["id"] == rc.run_schedule_id(reg, ev)), None)
            name = schedule_name(sched) if sched else "one-off" if rc.run_kind(reg, ev) == "adhoc" else "its schedule"
            out.append({"key": ev.key, "when": t12(reg, ev.starts_at), "state": ev.state, "state_word": rc.RUN_STATE_WORDS.get(ev.state, ev.state), "schedule": name})
        return out

    def next_run_of(reg, rs, rid: str) -> dict | None:
        """The raid's next scheduled run across its ACTIVE recurring schedules (a pickup template opens nothing on its
        own) that has no sheet yet — a run already open or locked is listed above it, a closed one is past: {when,
        schedule, opens} (`opens` = when its sheet opens on its own); None when no active schedule has a run coming."""
        rows = [u for u in rc.upcoming_rows(reg, rs, rid) if not u["closed"]]
        return {"when": rows[0]["start"], "schedule": rows[0]["schedule_name"], "opens": rows[0]["opens"]} if rows else None

    # ---- raids: rules per raid (officers read, owner edits)
    @app.get("/api/raids")
    async def raids(request: Request):
        v = await who(request, officer=True)
        reg = v.reg
        z = ZoneInfo(reg.config.timezone)
        now = reg.now_local()
        rs = bot.raids.store(reg)
        out = []
        for rid in reg.profile.raids:
            eff, over, fo = reg.raid_def(rid), reg.raid_override(rid), reg.first_open(rid)
            ws, we = reg.lockout_window(rid, now)
            out.append({"id": rid, "name": eff.get("name", rid), "own": reg.is_own_raid(rid), "size": int(eff.get("size") or 20), "lockout_days": eff["lockout_days"], "duration_hours": eff["duration_hours"],
                        "slots": list(eff["slots"]), "slot_labels": [reg.slot_label(x) for x in eff["slots"]],
                        # sheet timing is each schedule's own (C7): on `schedules`, never on the raid
                        "weights": dict(eff["weights"]), "split_policy": eff.get("split_policy", "balanced"), "notes": eff.get("notes") or "",
                        # D16: the guild's own minimums as stored (with their reasons), and what every run reads (Registry.minimums)
                        "minimums": dict((reg.config.raids.get(rid) or {}).get("minimums") or {}), "minimum": reg.minimums(rid),
                        "overridden": sorted(k for k in over if k not in ("minimums", "weights", *SCHEDULE_TIMING)) + [f"weight_{k}" for k in (over.get("weights") or {})],
                        "comp_groups": over.get("comp_groups") or [],
                        "first_open_local": fo.astimezone(z).strftime("%Y-%m-%dT%H:%M") if fo else "", "first_open_words": reg.local12(fo) if fo else "", "opened": bool(fo and fo <= now),
                        "window": [reg.local12(ws), reg.local12(we)], "live": sum(1 for e in rs.live() if e.instance == rid),
                        "live_runs": live_runs_of(reg, rs, rid), "next_run": next_run_of(reg, rs, rid),
                        "schedules": [schedule_json(reg, rid, s) for s in reg.schedules(rid)], "rev": reg.config_rev(f"raids:{rid}"),
                        # what a reset carries back (revs["config:raid_all:<id>"]): the raid AND the schedules it removes
                        "reset_rev": reg.config_rev(f"raid_all:{rid}"),
                        # the Raids page (phase 4): Rules, Priority and the Reset box, in words (raid_page.raid_row)
                        "page": raid_page.raid_row(reg, rs, rid)})
        return {"raids": out, "tz": reg.config.timezone, "owner": v.owner, "weight_keys": list(RAID_WEIGHT_DEFAULTS), "split_policies": list(SPLIT_POLICIES),
                "schedule_kinds": list(SCHEDULE_KINDS), "schedule_cadence": list(SCHEDULE_CADENCE), "max_rosters": MAX_SCHEDULE_ROSTERS,
                # Add a raid (design §5.70): the sizes and run lengths its two selects offer, and the longest name
                "own_sizes": list(OWN_RAID_SIZES), "own_hours": list(OWN_RAID_HOURS), "own_name_max": OWN_RAID_NAME_MAX}

    # ---- auras: the buff matrix with the guild's learned facts (owner edits; officers read)
    @app.get("/api/auras")
    async def auras(request: Request):
        v = await who(request, officer=True)
        reg = v.reg
        prof, base = reg.profile, reg.base_profile
        specs = [{"cls": c, "spec": sp, "role": a.get("role"), "key": f"spec:{sp}"} for c, ss in prof.classes.items() for sp, a in ss.items()]
        fams = []
        for fid, f in prof.families.items():
            over = reg.config.families.get(fid, {})
            fams.append({"id": fid, "name": f.name, "value": dict(f.value), "status": f.status, "note": f.note, "overridden": sorted(over), "declared": fid in base.families or fid in reg.config.families,
                         "buffs": [b.id for b in prof.buffs if b.family_id == fid]})
        buffs = []
        for b in prof.buffs:
            if b.kind != "aura" or not b.providers:
                continue  # procs and placeholders don't take part in grouping
            over = reg.config.buffs.get(b.id, {})
            buffs.append({"id": b.id, "name": b.short, "abbr": b.abbr, "colour": b.colour, "art": b.art, "providers": list(b.providers), "scope": b.scope, "kind": b.kind, "slot": b.slot,
                          "family": b.family_id, "strength": b.strength, "status": b.status, "note": b.note, "overridden": sorted(over), "choices": list(b.choices)})
        return {"families": fams, "buffs": buffs, "value_keys": list(reg.VALUE_KEYS), "specs": specs, "scopes": list(reg.BUFF_SCOPES), "statuses": list(reg.STATUSES), "owner": v.owner,
                "rev": reg.config_rev("buffs"), "reset_sentence": reg.aura_reset_sentence()}  # rev: an edit-mode Save sends it back as revs["config:buffs"]

    # ---- members: every member's characters and absences; officers edit them like their own Me page
    ASK_CHANNEL = {"dm": "asked by DM", "web": "waits on their Me page"}  # how an open Confirm ask reaches them (the ask's channel)

    def live_asks(reg, rs, m) -> list[dict]:
        """A member's open Confirm asks on LIVE runs only (an ask on a run that ended or went is not something to chase):
        {roster, answer, raid, when, key (the run's, to link to it), words (rc.run_on — '<raid> on <day>'), line (the
        standing line: '<raid> on <day> waits for their Confirm'), how (dm | web), how_words}."""
        out = []
        for a in m.placement_asks:
            if a.get("answer") is not None:
                continue
            ev = next((e for e in sorted(rs.live(), key=lambda e: e.starts_at) if e.team == a["roster"]), None)
            if ev is None:
                continue
            how = "web" if a.get("channel") == "web" or m.dm_opt_out else "dm"
            words = rc.run_on(reg, ev)
            out.append({"roster": a["roster"], "answer": None, "raid": reg.raid_def(ev.instance).get("name", ev.instance) if ev.instance else "an event",
                        "when": t12(reg, ev.starts_at), "key": ev.key, "words": words, "line": f"{words} waits for their Confirm",
                        "how": how, "how_words": ASK_CHANNEL[how]})
        return out

    @app.get("/api/members")
    async def members(request: Request):
        """Every member (characterless ones too — an officer may still record an absence, switch DMs or see a pending
        ask), their characters, rank (D25: the member's, on the main), DM setting, upcoming absences and the table's base
        rev. Test puppets only for the officers who may change them (the live rehearsal's tester, the owner).
        Design §5.58: `left` = when the bot noticed they are not in the Discord server (Member.left_at, in words; null
        while they are) with `left_line` and `remove_consequence` (Remove record's sentence); `test` (a puppet); `asks` =
        open Confirm asks on live runs only (live_asks); `attendance` = Registry.attendance_text once a finished run counts
        for them (null before: nothing to say); `away` = the standing line of their current or next absence ("away until
        Fri 6 Nov" / "away Tue 20 Oct to Fri 30 Oct") and `away_now`; the payload's `rank_choices` = the ranks an officer
        gives (never alt) and `own` = the refusals on the viewer's own record (consequences.OWN_RANK; {} for the owner)."""
        from ..discord_registry import remove_record_consequence

        v = await who(request, officer=True)
        reg = v.reg
        ms = sorted((m for m in reg.members.values() if visible(v, m)), key=lambda m: m.display_name.lower())
        # The badges (owner / officer) read ONE snapshot of the server (bot.refresh_members: a list request per server per
        # MEMBERS_LIST_AGE_S, refreshed in the background once stale, awaited only the first time) instead of one REST fetch
        # per member per minute, so a cold visit renders at once; the snapshot's age is bounded like every other read (§2.9).
        guild = bot.get_guild(reg.config.discord_guild_id) if hasattr(bot, "get_guild") and reg.config.discord_guild_id else None
        refresh = getattr(bot, "refresh_members", None)
        if refresh is not None and guild is not None:
            await refresh(guild, wait=False)
        privs = await asyncio.gather(*(privilege(reg, m.discord_id, guild_routing.STALE_YES_S) if not m.test else asyncio.sleep(0, "test") for m in ms))
        today = reg.now_local().date().isoformat()
        rs = bot.raids.store(reg)
        days = reg.attendance_window()
        tracked = reg.attendance_tracked(days)["first"] is not None
        rows = []
        for m, p in zip(ms, privs):
            chars = sorted(m.active(), key=lambda c: (not c.is_main, c.created_at))
            left = reg.local12(m.left_at, "%a %d %b") if m.left_at and not m.test else None
            upcoming = m.upcoming_absences(today)
            away_now = next((a for a in upcoming if a.start <= today), None)
            nxt = away_now or (min(upcoming, key=lambda a: a.start) if upcoming else None)
            away = None if nxt is None else (f"away until {reg.day_label(nxt.end)}" if nxt is away_now
                                             else f"away {reg.day_label(nxt.start)}" + (f" to {reg.day_label(nxt.end)}" if nxt.end != nxt.start else ""))
            counted = tracked and not m.test and reg.attendance(m, days, bench=True)[1] > 0
            standing = None if m.test else discord_armory.guild_standing(reg, m)[0]  # Member / Guest, Always a raider counted
            grank = discord_armory.roster_standing(reg, m)[1] if standing else None  # the in-game rank as the roster gives it
            rows.append({"uid": str(m.discord_id), "display_name": m.display_name, "verification": reg.verification(m.discord_id), "privilege": "test" if m.test else p,
                         "rank": m.rank, "standing": standing, "guild_rank": discord_armory.rank_words(grank, reg), "always_raider": m.always_raider,
                         "dm": not m.dm_opt_out, "characters_rev": reg.characters_rev(m), "test": bool(m.test),
                         "characters": [char_json(reg, c, seat_runs(reg, rs, m)) for c in chars], "absences": [absence_json(reg, a) for a in upcoming],
                         "away": away, "away_now": away_now is not None,
                         "asks": live_asks(reg, rs, m), "attendance": reg.attendance_text(m) if counted else None,
                         "left": left, "left_line": f"not in the server · noticed {left}" if left else None,
                         "remove_consequence": remove_record_consequence(reg, m) if left else None})
        own = {} if v.owner else {"rank": cq.OWN_RANK}
        return {"rows": rows, "members": len(reg.members), "tz": reg.config.timezone, "rank_choices": list(cq.RANK_CHOICES), "own": own,
                "guild_ranks": standing_mod.guild_ranks_in_use(reg)}  # the in-game rank seats them: Rank… only for a pug or a puppet

    NOT_IN_SERVER = "That person is not in the Discord server. Only someone in the server can be added."

    async def server_guild(reg):
        """The guild's Discord server with a snapshot of its members standing (bot.refresh_members), or None."""
        guild = bot.get_guild(reg.config.discord_guild_id) if hasattr(bot, "get_guild") and reg.config.discord_guild_id else None
        refresh = getattr(bot, "refresh_members", None)
        if guild is None or refresh is None or not await refresh(guild, wait=True):
            return None
        return guild

    async def newcomers(reg) -> list[tuple[int, str]] | None:
        """Everyone in the Discord server with no record (bots left out), by name; None when Discord's list can't be read."""
        guild = await server_guild(reg)
        people = bot.server_people(guild) if guild is not None and hasattr(bot, "server_people") else None
        if people is None:
            return None
        return sorted(((uid, name) for uid, name in people if uid not in reg.members), key=lambda p: p[1].lower())

    @app.get("/api/members/unregistered")
    async def members_unregistered(request: Request):
        """Add a member's list (officers): {rows [{uid, name}], empty} — the people in the Discord server who have no
        record yet. `empty` = the sentence for an empty list (everyone has one, or Discord's list can't be read now)."""
        v = await who(request, officer=True)
        people = await newcomers(v.reg)
        if people is None:
            return {"rows": [], "empty": "Discord's member list can't be read right now. Try again in a minute."}
        return {"rows": [{"uid": str(uid), "name": name} for uid, name in people],
                "empty": "" if people else "Everyone in the Discord server already has a record."}

    @app.post("/api/members/save")
    async def members_save(request: Request):
        """One save for the whole table: per member {uid | member, characters, deletes, rev} through THE character verb
        (officer: rank on the main and confirm allowed; your own rank refused). Members whose `rev` moved are refused and
        listed in `refused` (their rows stay drafted on the page); the others apply. `preview`: the ripple per member, and
        `sentences` = [{uid, display_name, sentences}] — the confirm's words (consequences.save_consequence)."""
        v, d = await body(request, officer=True)
        reg, done, ripple, refused_rows, said = v.reg, [], [], [], []
        preview = bool(d.get("preview"))
        people_actor(v, [c for row in d.get("rows") or [] if isinstance(row, dict) for c in (row.get("characters") or [])], preview)  # before any member saves
        for row in d.get("rows") or []:
            if not isinstance(row, dict):
                return JSONResponse({"error": "rows must be objects"}, status_code=400)
            try:
                m = resolve_member(reg, row["member"]) if row.get("member") else reg.members.get(as_int(row.get("uid"), "uid"))
                rows = [{"label": str(label), "delete": True} for label in row.get("deletes") or []] + table_rows(row.get("characters"))
            except HTTPException as e:
                return JSONResponse({"error": e.detail}, status_code=e.status_code)
            if not rows:
                continue
            new_name = None
            if not m:  # Add a member: a `uid` with no record yet, named as the Discord server shows them
                uid = None if row.get("member") else as_int(row.get("uid"), "uid") if row.get("uid") else None
                if uid is None:
                    continue
                new_name = dict(await newcomers(reg) or []).get(uid)
                if new_name is None:
                    refused_rows.append({"uid": str(uid), "display_name": str(row.get("display_name") or uid)[:64], "error": NOT_IN_SERVER, "stale": False})
                    continue
                m = Member(discord_id=uid, display_name=new_name)  # not stored: the save writes the record
            out = await save_table(request, v, m.discord_id, rows, officer=True, rev=row.get("rev"), preview=preview, name=new_name)
            if isinstance(out, JSONResponse):
                import json as _json

                err = _json.loads(out.body)
                refused_rows.append({"uid": str(m.discord_id), "display_name": m.display_name, "error": err.get("error"), "stale": out.status_code == 409})
                continue
            done.extend(f"{line} ({m.display_name})" for line in out["lines"])
            ripple.extend(f"{m.display_name}: {r}" for r in out["ripple"])
            if preview:  # THE Save confirm per member (consequences.save_consequence): one sentence per fate, [] = the first press saves
                said.append({"uid": str(m.discord_id), "display_name": m.display_name, "sentences": list(out.get("sentences") or [])})
        head = ("preview — nothing saved" if preview else "; ".join(done) or "no changes")
        if refused_rows and not done and not ripple and not preview:
            return JSONResponse({"error": "; ".join(f"{r['display_name']}: {r['error']}" for r in refused_rows), "refused": refused_rows}, status_code=409 if all(r["stale"] for r in refused_rows) else 400)
        return {"message": head + "".join(f"\n{r}" for r in ripple) + "".join(f"\n⛔ {r['display_name']}: {r['error']}" for r in refused_rows),
                "lines": done, "ripple": ripple, "refused": refused_rows, "preview": preview, **({"sentences": said} if preview else {})}

    @app.post("/api/members/import")
    async def members_import(request: Request):
        """A roster from a signup list (design §5.53): rows {discord_id, name, character, cls, spec, offspec?, rank?} → the
        member with that Discord id gets the character as their main (Registry.import_members — the record /register
        writes). Someone already registered is skipped and named, never changed; so is a character name someone else holds,
        a test id or a second row for one person: `skipped` carries each with its reason and the rest go in. `preview`
        answers the same lists and writes nothing. A `rank` on a row from MCP needs the actor (D8). Officers."""
        v, d = await body(request, officer=True)
        rows = d.get("rows")
        if not isinstance(rows, list):
            return JSONResponse({"error": "rows must be a list"}, status_code=400)
        preview = bool(d.get("preview"))
        people_actor(v, [r for r in rows if isinstance(r, dict)], preview)
        try:
            res = await asyncio.to_thread(v.reg.import_members, rows, v.name, by_id=v.uid, preview=preview)
        except Exception as e:  # noqa: BLE001
            return await refused(v, request, e)
        n, k = len(res["added"]), len(res["skipped"])
        skipped = f", {k} skipped" if k else ""
        head = f"preview — nothing saved: {n} to add{skipped}" if preview else f"{n} member(s) imported from a signup list{skipped}"
        if not preview and n:
            await ops_mod.audited(bot.ops, v.reg, v.name, f"imported {n} member(s) from a signup list{skipped}", via=v.via, by_id=v.uid)
        return {"message": head + "".join(f"\n{line}" for line in res["added"]) + "".join(f"\n⛔ {s['name']}: {s['why']}" for s in res["skipped"]), **res}

    @app.get("/api/member")
    async def member_get(request: Request, name: str = ""):
        """One member by display name, character name or id (`?name=`): characters, every absence on file, open asks, DM setting."""
        v = await who(request, officer=True)
        reg = v.reg
        m = resolve_member(reg, name)
        if not visible(v, m):  # another officer's rehearsal puppet: hidden like on /api/members and /api/absences
            raise HTTPException(400, "unknown member")
        rs = bot.raids.store(reg)
        primary, flex = reg.roles_of(m)
        return {"uid": str(m.discord_id), "display_name": m.display_name, "verification": reg.verification(m.discord_id), "privilege": "test" if m.test else await privilege(reg, m.discord_id),
                "test": bool(m.test), "dm": not m.dm_opt_out, "roles": {"primary": primary, "flex": list(flex)}, "rank": m.rank, "characters_rev": reg.characters_rev(m),
                "characters": [char_json(reg, c, seat_runs(reg, rs, m)) for c in sorted(m.active(), key=lambda c: (not c.is_main, c.created_at))],
                "absences": [absence_json(reg, a) for a in sorted(m.absences, key=lambda a: a.start)],
                "asks": [{"roster": a["roster"], "answer": a.get("answer"), "asked_at": a.get("asked_at"), **run_label(reg, rs, a["roster"])} for a in m.placement_asks[-5:]],
                "sheets": [{"key": e.key, "status": e.signups[str(m.discord_id)].status, "character": e.signups[str(m.discord_id)].character} for e in rs.live() if str(m.discord_id) in e.signups]}

    @app.get("/api/absences")
    async def absences(request: Request, all: bool = False, first: str | None = Query(None, alias="from"), last: str | None = Query(None, alias="to")):
        """Every upcoming absence (`?all=true` = past ones too; `from` + `to` = those touching a calendar month, with its
        raid nights), by start, with the member, the span in words, the reason and who recorded it (officers only). Test
        puppets only for the officers who may change them."""
        v = await who(request, officer=True)
        return absence_rows(v, [m for m in v.reg.members.values() if visible(v, m)], first, last, all)

    SET_VERBS = ("main", "rank", "confirm", "retire", "delete", "spec", "flex", "professions")  # the order one request applies them in

    @app.post("/api/members/set")
    async def members_set(request: Request):
        """THE one-member route (design §5.58) — every press of the Members page's ⋮ menus and its Confirm characters…
        walk, MCP set_member — as ONE character-table save through THE character verb (discord_people.save_characters:
        under the registry's lock, validated on a copy, the ripple into runs, one audit line). Body {uid | member,
        character?, rev?, preview?} plus any of: `main` (a label, or true with `character`; the rank moves with it), `rank`
        (D25: the member's, on the main; trial · raider · core · social, never alt), `confirm` (true: `character`, default
        the main), `retire` / `delete` (a label, or true with `character`), `spec` (+ `offspec`; "" clears it, absent keeps
        it; `character` default the main), `flex` (a list of roles; `character` default the main), `professions` (the character's whole
        list; [] clears; `character` default the main). Applied main, rank, confirm, retire, delete, spec, flex, professions. `preview` writes nothing and answers {sentences, rev}: THE confirm words
        (consequences.people_consequence — Discord's /roster char decide screen prints the same) after the save's own
        refusals; a refusal is a 400 with one sentence. `rev` (the characters_rev the page loaded) makes a write refuse
        with 409 when the record changed meanwhile. A `character` that isn't one of theirs is refused, never read as the
        main; your own rank and your own characters' confirm are refused (the owner aside)."""
        v, d = await body(request, officer=True)
        reg = v.reg
        try:
            m = resolve_member(reg, member_ref(d))
        except HTTPException as e:
            return JSONResponse({"error": e.detail}, status_code=e.status_code)
        preview = bool(d.get("preview"))
        rs = bot.raids.store(reg)

        def own(ref: str):
            c = next((x for x in m.active() if x.label == ref), None) or next((x for x in m.active() if x.matches(ref)), None)
            if c is None:
                raise RegistryError(f"{m.display_name} has no active character named {ref or '?'} (theirs: {', '.join(x.label for x in m.active()) or 'none'}).")
            return c

        def picked(key: str, named, main):
            """The character a verb acts on: its own label (a string value), else `character`, else the main."""
            val = d.get(key)
            c = own(val.strip()) if isinstance(val, str) and key in ("main", "retire", "delete") and val.strip() else (named or main)
            if c is None:
                raise RegistryError(f"{m.display_name} has no main yet, so name the character.")
            return c

        rows: list[dict] = []
        notes: list[str] = []
        said: list[str] = []
        try:
            ref = str(d.get("character") or "").strip()
            named = own(ref) if ref else None
            main = m.main
            if d.get("main"):
                c = picked("main", named, main)
                if not c.is_main:
                    rows.append({"label": c.label, "main": True})
                    if preview:
                        said += cq.main_consequence(reg, rs, m, c.label, by_id=v.uid)
                main, named = c, named or c
            if d.get("rank"):
                c = named or main
                if c is None:
                    raise RegistryError(f"{m.display_name} has no main yet — rank lives on the main.")
                if c is not main:
                    raise RegistryError(f"{c.label} is an alt — rank lives on the main ({main.label if main else 'none yet'}).")
                rank = str(d["rank"]).strip().lower()
                if rank not in cq.RANK_CHOICES:
                    raise RegistryError(f"A rank is {', '.join(cq.RANK_CHOICES[:-1])} or {cq.RANK_CHOICES[-1]}.")
                rows.append({"label": c.label, "rank": rank})
                if preview and not d.get("main"):  # a rank riding on a new main: the main's sentence already says it moves
                    said += cq.rank_consequence(reg, m, rank, by_id=v.uid)
            for verb in ("retire", "delete"):
                if d.get(verb):
                    c = picked(verb, named, main)
                    rows.append({"label": c.label, verb: True})
                    if preview:
                        said += cq.people_consequence(reg, rs, m, verb, by_id=v.uid, label=c.label)
            if d.get("spec"):
                c = named or main
                if c is None:
                    raise RegistryError(f"{m.display_name} has no main yet, so name the character.")
                off = (str(d.get("offspec") or "").strip() or None) if "offspec" in d else c.offspec
                rows.append({"label": c.label, "cls": c.cls, "spec": str(d["spec"]).strip(), "offspec": off})
                if preview:
                    said += cq.spec_consequence(reg, rs, m, c.label, str(d["spec"]).strip(), off, by_id=v.uid)
            if d.get("flex") is not None and "flex" in d:
                c = named or main
                if c is None:
                    raise RegistryError(f"{m.display_name} has no main yet, so name the character.")
                if not isinstance(d["flex"], list):
                    raise RegistryError("Extra roles are a list of roles.")
                roles = [str(r).strip().lower() for r in d["flex"] if str(r).strip()]
                rows.append({"label": c.label, "flex": roles})
                if preview:
                    said += cq.flex_consequence(reg, rs, m, c.label, roles, by_id=v.uid)
            if d.get("professions") is not None and "professions" in d:  # the whole list replaces; [] clears (design §5.60)
                c = named or main
                if c is None:
                    raise RegistryError(f"{m.display_name} has no main yet, so name the character.")
                if not isinstance(d["professions"], list):
                    raise RegistryError("professions is a list")
                rows.append({"label": c.label, "professions": d["professions"]})
                if preview:
                    said += cq.people_consequence(reg, rs, m, "professions", by_id=v.uid, label=c.label, professions=d["professions"])
        except Exception as e:  # noqa: BLE001
            return await refused(v, request, e)
        if not rows:
            if preview:
                return JSONResponse({"error": f"Nothing to change on {m.display_name}'s record."}, status_code=400)
            return {"message": "; ".join(notes) or f"{m.display_name}: no changes"}
        out = await save_table(request, v, m.discord_id, rows, officer=True, rev=d.get("rev"), preview=preview)
        if isinstance(out, JSONResponse):
            return out
        if preview:
            return {**out, "sentences": said, "rev": reg.characters_rev(m), "message": "preview — nothing saved: " + " ".join(said)}
        return {**out, "message": "; ".join([out["message"], *notes])}

    @app.post("/api/members/dm")
    async def members_dm(request: Request):
        """Officer switches someone's DMs on/off (the Me page's toggle, for them): Registry.set_dm. `preview` → {sentences}
        (consequences.dm_consequence; a switch already in that state is a 400 with its sentence)."""
        v, d = await body(request, officer=True)
        try:
            m = resolve_member(v.reg, member_ref(d))
        except HTTPException as e:
            return JSONResponse({"error": e.detail}, status_code=e.status_code)
        if d.get("preview"):
            try:
                return {"preview": True, "sentences": cq.dm_consequence(v.reg, m, bool(d.get("on")), by_id=v.uid)}
            except RegistryError as e:
                return JSONResponse({"error": str(e)}, status_code=400)

        def go(v, d):
            return v.reg.set_dm(m.discord_id, bool(d.get("on")), v.name)
        return await run(request, go, officer=True)

    @app.post("/api/members/raiders")
    async def members_raiders(request: Request):
        """Always a raider on or off for one member or many (officers): {uids | members, on, preview} → Registry.set_raiders,
        one commit, all or nothing. `preview` → {sentences} (consequences.raiders_consequence). From MCP it needs the actor
        (D8: it is a rank decision)."""
        v, d = await body(request, officer=True)
        refs = d.get("members") or d.get("uids")
        if not isinstance(refs, list) or not isinstance(d.get("on"), bool):
            return JSONResponse({"error": "uids must be a list, and on must be true or false."}, status_code=400)
        people_actor(v, [{"rank": True}], bool(d.get("preview")))
        ids = []
        for ref in refs:
            m = resolve_member(v.reg, ref)
            if not visible(v, m):  # another officer's rehearsal puppet
                raise HTTPException(400, "unknown member")
            ids.append(m.discord_id)
        if d.get("preview"):
            try:
                return {"preview": True, "sentences": cq.raiders_consequence(v.reg, ids, d["on"], by_id=v.uid)}
            except RegistryError as e:
                return JSONResponse({"error": str(e)}, status_code=400)
        return await run(request, lambda v, d: v.reg.set_raiders(ids, d["on"], v.name, by_id=v.uid), officer=True)

    @app.post("/api/members/absence")
    async def members_absence(request: Request):
        """Officer records an absence for someone (same verb and ripple as the member doing it): {member | uid, start,
        days | end, reason, preview}. MCP add_absence(preview=true) reads the same preview."""
        v, d = await body(request, officer=True)
        return await absence_route(request, v, d, resolve_member(v.reg, member_ref(d)))

    @app.post("/api/members/absence/clear")
    async def members_absence_clear(request: Request):
        """Officer: someone is back (same verb as the member's I'm back: the sheets re-open for them; the lines say which)."""
        v, d = await body(request, officer=True)
        m = resolve_member(v.reg, member_ref(d))
        return await clear_absence(request, v, m.discord_id, parse(d, StartBody).start, bool(d.get("preview")))

    @app.post("/api/members/absence/change")
    async def members_absence_change(request: Request):
        """Officer changes someone's absence (the same verb as the member's own): {member | uid, old, start, days | end,
        reason, preview}."""
        v, d = await body(request, officer=True)
        return await change_absence_route(request, v, d, resolve_member(v.reg, member_ref(d)))

    # ---- the owner: claimed and handed over in Discord only (design §2.1, configops.BY_DESIGN_ONLY guild_claim /
    # owner_transfer: /gm config owner); the Config page shows who owns it (settings.owner_id), never a transfer

    # ---- ops, config (read-only)
    @app.get("/api/ops")
    async def ops(request: Request, changes_limit: int = 50):
        """Bot health: status, the ops feed and the registry change lines (`changes`, newest first, since the bot started —
        the analytics channel's change log). The loot precedents and the award log live on the Loot pages now
        (GET /api/loot/precedents, /api/loot/log — design §3.1: Ops keeps bot health only)."""
        from ..discord_feed import feed_status
        from ..registry import recent_changes

        v = await who(request, officer=True)
        st, prov = bot.registries.store, getattr(getattr(bot, "ctx", None), "provider", None)
        started = float(getattr(bot, "started_at", STARTED))
        return {"head": st.head(), "push": st.push_enabled, "llm": prov.summary() if prov else "off", "feed": feed_status(bot, v.reg, off="disabled"),
                "up": int(time.time() - started), "started_at": started,
                # several guilds: data repo, LLM and uptime are the whole bot's, not this guild's (K17: absent for one)
                **({"scope": "bot"} if getattr(bot.registries, "many", False) else {}),
                "rows": [{"time": t, "level": lvl, "text": text} for t, lvl, text in reversed(bot.ops.recent_for(v.reg.key))],
                # OPS-01: errors folded into an earlier alert (no DM of their own) — the page's badge; failed ops-channel posts in a row
                "suppressed": bot.ops.suppressed_for(v.reg.key) if hasattr(bot.ops, "suppressed_for") else 0,
                "ops_failing": bot.ops.ops_channel_failing(v.reg.key) if hasattr(bot.ops, "ops_channel_failing") else 0,
                "changes": [{**c, "time_label": v.reg.local12(c["time"])} for c in recent_changes(v.reg.key, max(0, min(int(changes_limit), 200)))]}

    @app.get("/api/config")
    async def config(request: Request):
        v = await who(request, officer=True)
        import yaml

        from ..discord_pool import CHANNEL_KINDS
        from ..policy import PolicyStore
        from .api_loot import loot_log_state
        from ..registry import readable_config

        reg, cfg = v.reg, v.reg.config
        ps = PolicyStore(bot.registries.store, reg.key)
        chans = {c["id"]: c["name"] for c in bot.guild_channels(reg)}
        guild = bot.get_guild(cfg.discord_guild_id)
        if guild is not None:
            await asyncio.to_thread(reg.resolve_officer_roles, guild)  # legacy names → ids (no-op once migrated); refreshes the name cache
        # officer roles by id (ids as strings: JS numbers can't hold a snowflake); the pickable roles likewise
        guild_roles = [{"id": str(r.id), "name": r.name} for r in sorted(guild.roles, key=lambda r: -r.position) if not r.is_default() and not r.managed] if guild else []
        officer_roles = [{"id": str(rid), "name": reg.role_names.get(rid, f"role:{rid}")} for rid in cfg.officer_role_ids]
        return {"yaml": yaml.safe_dump(readable_config(cfg), sort_keys=False),  # officers read it: never the companion token records
                "docs": {d: {"text": ps.read(d), "compiled": bool(ps.compiled(d)), "summary": ((ps.compiled(d) or {}).get("summary") if isinstance(ps.compiled(d), dict) else None)} for d in ("loot", "comp", "persona")},
                # `missing`: set, but not a channel the bot can see any more (deleted, or its permissions changed)
                "channels": {k: {"id": str(getattr(cfg, attr)) if getattr(cfg, attr) else None, "name": chans.get(str(getattr(cfg, attr))),
                                 "missing": bool(getattr(cfg, attr)) and guild is not None and str(getattr(cfg, attr)) not in chans} for k, attr in CHANNEL_KINDS.items()},
                "guild_channels": bot.guild_channels(reg), "guild_roles": guild_roles,
                "settings": {"timezone": cfg.timezone, "ask_audience": cfg.ask_audience, "about": cfg.about or "", "officer_roles": officer_roles, "news_keywords": list(cfg.news_keywords),
                             "loot_log": bool(cfg.loot_log), "loot_log_state": loot_log_state(reg), "public": bool(cfg.public), "test_server": bool(cfg.test_server),
                             "raider_rank": str(cfg.raider_rank), "raider_ranks": [{"value": str(n), "label": standing_mod.raider_rank_words(n, reg)} for n in range(1, standing_mod.RANKS_MAX + 1)],
                             # by place: each in-game rank's name, "" while it has none, as far down as the roster read goes
                             "rank_names": {str(n): cfg.rank_names.get(n, "") for n in range(1, standing_mod.ranks_in_use(reg) + 1)}, "rank_name_max": standing_mod.RANK_NAME_MAX,
                             "officer_roles_pending": cfg.officer_roles_pending(), "owner_id": str(cfg.owner_discord_id) if cfg.owner_discord_id else None,
                             "owner_name": owner_name(bot, reg) if cfg.owner_discord_id else None,  # what the page prints, never the snowflake
                             "member_roles": [{"id": str(rid), "name": reg.role_names.get(rid, f"role:{rid}")} for rid in cfg.member_role_ids],
                             # OPS-01: who gets the error alerts — null = the owner (the default), [] = nobody; saved as settings field error_dm_ids
                             "error_dm_ids": None if cfg.error_dm_ids is None else [str(u) for u in cfg.error_dm_ids],
                             "error_dms": [{"id": str(u), "name": reg.members[u].display_name if u in reg.members else str(u)} for u in reg.error_dm_targets()]},
                "test_bench": {"members": len(reg.test_members()), "runs": [e.key for e in bot.raids.store(reg).live() if (cfg.roster(e.team) or {}).get("test")]}, "owner": v.owner,
                "guild": {"key": reg.key, "name": cfg.name, "discord_guild_id": str(cfg.discord_guild_id)},  # which guild answered (MCP guild_overview)
                "revs": {s: reg.config_rev(s) for s in ("settings", "recruitment", "plain")}}  # what an edit-mode Save sends back as revs["config:<section>"]

    # ---- policy documents and the manual: web/api_policy.py (install_policy_api, below)

    # ---- plain-text permissions (design §5.25): officers read, the owner edits
    def plain_json(reg) -> dict:
        from ..configops import OP_GROUP

        cfg = reg.config
        guild = bot.get_guild(cfg.discord_guild_id)
        if guild is not None:
            reg.cache_roles(guild)  # role ids → names for the "who" lines
        roles = [{"id": str(r.id), "name": r.name} for r in sorted(guild.roles, key=lambda r: -r.position) if not r.is_default() and not r.managed] if guild else []
        chans = bot.guild_channels(reg)
        return {"groups": [{"id": g, "label": label, "example": example, "who": reg.plain_who(g), "default": default, "who_text": reg.plain_who_text(g),
                            "ops": sorted(op for op, grp in OP_GROUP.items() if grp == g)} for g, (label, default, example) in PLAIN_GROUPS.items()],
                "channels": [{"id": c["id"], "name": c["name"], "category": c.get("category"), "mode": reg.plain_mode(c["id"]), "listed": c["id"] in cfg.plain.channels,
                              "role": "ops" if str(cfg.ops_channel_id) == c["id"] else "analytics" if str(cfg.analytics_channel_id) == c["id"] else None} for c in chans],
                "listed": cfg.plain.channels, "dm": cfg.plain.dm, "default": cfg.plain.default,
                "tiers": list(PLAIN_WHO), "modes": list(PLAIN_MODES), "guild_roles": roles, "owner": False,
                **listen_json(reg, chans)}

    def listen_json(reg, chans) -> dict:
        """Listening (design §5.59): the map, its words, whether the host's key is set (never the value) and the guild's
        recent verdicts — `when` in Registry.local12 words (the Clock rule) and the channel's name resolved. Memory (design
        §5.61): the map, its words, how much each channel holds and the model's state (off before the service is set)."""
        from .. import memory as mem
        from ..llm import decisions
        from ..registry import LISTEN_MODES, LISTEN_WORDS, MEMORY_MODES, MEMORY_WORDS

        names = {str(c["id"]): c["name"] for c in chans}
        recent = bot.listen_recent(reg) if hasattr(bot, "listen_recent") else []
        rows = []
        for r in recent:
            cid = str(r.get("channel") or "")
            try:
                when = reg.local12(r["at"])
            except (KeyError, TypeError, ValueError):
                when = ""
            rows.append({**r, "channel": cid, "channel_name": names.get(cid) or channel_label(cid), "when": when})
        memories = mem.MEMORIES
        try:
            counts = memories.counts(reg) if memories is not None else {}
        except Exception:  # a read never fails the page
            log.exception("memory counts failed")
            counts = {}
        return {"listen": reg.listen_channels(), "listen_modes": list(LISTEN_MODES), "listen_words": dict(LISTEN_WORDS),
                "listen_ready": decisions.key_set(), "listen_recent": rows,
                "remember": reg.memory_channels(), "memory_modes": list(MEMORY_MODES), "memory_words": dict(MEMORY_WORDS),
                "memory_counts": counts, "memory_ready": decisions.key_set(),
                "memory_model": (memories.model_state() if memories is not None else "off")}

    def channel_label(cid: str) -> str:
        ch = bot.get_channel(int(cid)) if cid.isdigit() and hasattr(bot, "get_channel") else None
        return getattr(ch, "name", None) or ""  # "" = the page says "a channel the bot can't see"

    @app.get("/api/plain-permissions")
    async def plain_get(request: Request):
        v = await who(request, officer=True)
        return {**plain_json(v.reg), "owner": v.owner, "rev": v.reg.config_rev("plain")}

    # ---- recruitment (design §5.29): the homepage's public facts, the owner's settings, the officers' applications
    @app.get("/api/public")
    async def public(request: Request):
        """Anonymous: the guild's name, blurb, invite and whether it is recruiting. Nothing personal. One guild (or none):
        exactly that shape, as always (K13); several: {"guilds": [each one's facts + key]} in Guilds.ordered() order."""
        from .app import listed

        regs = listed(bot)  # an unlisted guild (B10) is never named here
        if len(regs) <= 1:
            return public_info(bot, regs[0] if regs else None)
        return {"guilds": [public_card(bot, r) for r in regs]}

    def guild_role_refs(reg) -> list[dict]:
        guild = bot.get_guild(reg.config.discord_guild_id)
        return [{"id": str(r.id), "name": r.name} for r in sorted(guild.roles, key=lambda r: -r.position) if not r.is_default() and not r.managed] if guild else []

    @app.get("/api/recruitment")
    async def recruitment_get(request: Request):
        v = await who(request, officer=True)
        return {**recruitment_json(v.reg), "guild_roles": guild_role_refs(v.reg), "owner": v.owner, "rev": v.reg.config_rev("recruitment")}

    @app.get("/api/applications")
    async def applications(request: Request):
        """Officers: the open applications (oldest first) and the last 20 decided (newest first)."""
        v = await who(request, officer=True)
        reg = v.reg
        decided = sorted([a for a in reg.applicants.values() if a.status != "open"], key=lambda a: a.decided_at or a.created_at, reverse=True)[:20]
        return {"open": [application_json(reg, a) for a in reg.open_applicants()], "decided": [application_json(reg, a) for a in decided],
                "recruiting": reg.config.recruitment.open, "note_max": DECISION_NOTE_MAX}

    @app.post("/api/admin/application/decide")
    async def application_decide(request: Request):
        """Officers: {uid, accept, note} → the bot's decide_application (the same verdict as the Discord card: the
        applicant is DMed, the card updated, a character added on accept). Answers with the verdict line."""
        v, d = await body(request, officer=True)
        if v.via == "mcp" and not getattr(v, "actor", None):  # D8: the owner's token is not the officer who decided
            from .api_loot import ACTOR_NEEDED

            raise HTTPException(403, ACTOR_NEEDED.format(what="Accepting or declining an application", guild=v.reg.config.name))
        uid = as_int(d.get("uid"), "uid")
        if "accept" not in d:
            return JSONResponse({"error": "accept: true or false"}, status_code=400)
        note = str(d.get("note") or "").strip() or None
        a = v.reg.applicants.get(uid)
        if not a or a.status != "open":
            return JSONResponse({"error": v.reg.decided_refusal(a)}, status_code=400)  # "Already declined by Jonny (…)"
        if note and len(note) > DECISION_NOTE_MAX:
            return JSONResponse({"error": f"The note is limited to {DECISION_NOTE_MAX} characters (it goes to the applicant)."}, status_code=400)
        try:  # the verb writes the one ops line itself (settle_application → ops.audited with this surface)
            line = await maybe_await(bot.decide_application(v.reg, uid, bool(d["accept"]), v.name, note, by_id=v.uid, via=v.via))
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        line = str(line or f"application from {a.display_name} {'accepted' if d['accept'] else 'declined'}")
        done = v.reg.applicants.get(uid)
        return {"message": line, "application": application_json(v.reg, done) if done else None}

    # R-06: there is no separate Create invite route any more — the invite is created at the recruitment Save
    # (POST /api/admin/recruitment {invite_create: channel} → the `recruit invite_create` op), so none is ever orphaned.

    from .api_ops import install_ops_api  # the structured ops path + the admin routes as its translators (design §5.43)

    install_ops_api(app, bot, who=who, body=body, live_officer=live_officer, plain_json=plain_json, recruitment_json=recruitment_json,
                    guild_role_refs=guild_role_refs, need_owner=need_owner, parse=parse, InstanceBody=InstanceBody, IdBody=IdBody)

    from .api_policy import install_policy_api  # the Policy page and the manual (design §5.45)

    install_policy_api(app, bot, who=who, body=body, publish=publish)

    from .api_setup import install_setup_api  # channels, the Setup / Host cards, Remove record (design §5.46)

    install_setup_api(app, bot, who=who, body=body, need_owner=need_owner, as_int=as_int)

    from .api_agents import install_agents_api  # news, proposals, the local jobs (design §5.26)

    install_agents_api(app, bot, who=who, body=body, publish=publish)

    from .api_me import install_me_api  # the member inbox (asks, notices, own answers) and the officers' on-behalf routes (design §5.40)

    install_me_api(app, bot, who=who, body=body, find_live=find_live, resolve_member=resolve_member, role_ids_of=role_ids_of)

    from .api_armory import install_armory_api  # a character's armory link: link / unlink / the switch / Sync now, the map, the seed, move (armory link §5.4)

    install_armory_api(app, bot, who=who, body=body, publish=publish, visible=visible, char_json=char_json, resolve_member=resolve_member, live_officer=live_officer)

    from .api_prices import install_prices_api  # the price search and the owner's auction house (auction prices §4.1, §4.5)

    install_prices_api(app, bot, who=who, body=body, need_owner=need_owner, publish=publish)

    from .api_professions import install_professions_api  # the Professions page: catalog, finder, the officers' fix (design §5.60, §5.64)

    install_professions_api(app, bot, who=who, body=body, publish=publish)

    from .api_chat import install_chat_api  # the Bot page: an officer's kept conversation with the bot (design §5.51b)

    install_chat_api(app, bot, who=who, body=body, ask=ask_core)
    from .api_memory import install_memory_api  # what the bot remembers: the officers' list and Forget, a member's own (design §5.61)

    install_memory_api(app, bot, who=who, body=body, publish=publish)

    from .api_guides import install_guides_api  # the leveling-guide tool on the Me page (design §5.55)

    install_guides_api(app, bot, who=who, body=body, publish=publish, live_officer=live_officer)  # + the guild guide library (design §5.63)

    from .api_loot import install_loot_api  # the loot council, history, precedents, the award log, items, wishlists (design §3.1)

    install_loot_api(app, bot, who=who, body=body, publish=publish, find_live=find_live, resolve_member=resolve_member, live_officer=live_officer)

    from .api_events import install_events_api  # the Events page's read model (phase 4: the list, one event, a coming-up night)

    install_events_api(app, bot, who=who, body=body, ev_json=ev_json)

    from .api_times import install_times_api  # an event with a choice of times (design §5.71)

    install_times_api(app, bot, who=who, body=body, publish=publish, resolve_member=resolve_member)

    from .api_member_events import install_member_events_api  # the members' Events page: what the signup sheet shows everyone

    install_member_events_api(app, bot, who=who, role_ids_of=role_ids_of)

    from .api_schedules import install_schedules_api  # the Schedules page's read model (phase 4: the list, one schedule)

    install_schedules_api(app, bot, who=who, body=body)

    # ---- the built SPA (history-mode routes fall back to index.html)
    @app.get("/app")
    @app.get("/app/{path:path}")
    async def spa(request: Request, path: str = ""):
        if not APP_DIR.exists():
            raise HTTPException(503, "front end not built (cd frontend && npm run build)")
        target = (APP_DIR / path).resolve() if path else None
        if target and target.is_file() and APP_DIR.resolve() in target.parents:
            return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
        g = (request.query_params.get("g") or "").strip()
        try:
            v = await viewer(request)
        except NotMember as e:
            if not (g and e.guilds):
                raise
            v = await viewer(request, query=False)  # a link to a server this person isn't in: open theirs (the app says so)
        if v is None:
            from fastapi.responses import RedirectResponse

            here = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(login_href(here), status_code=307)  # the query (?g=) survives the login (K14)
        if on_front(request):
            resp = HTMLResponse(front_shell((APP_DIR / "index.html").read_text()), headers={"Cache-Control": "no-cache"})
        else:
            resp = FileResponse(APP_DIR / "index.html", headers={"Cache-Control": "no-cache"})
        if g and v.reg.key == g and v.via == "web" and request.cookies.get(GUILD_COOKIE) != g:
            set_guild_cookie(resp, g)  # a deep link selects its guild for the pages that follow
        return resp
