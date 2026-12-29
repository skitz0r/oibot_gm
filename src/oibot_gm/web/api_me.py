"""The member inbox on the web (dual interfaces phase 2 B, design §5.40) and the officers' on-behalf routes.

The Me page answers its own sheets and asks here, through the SAME verbs as the sheet's buttons and the DM cards — the
person is the actor (`by_id` = their Discord id decides "their own", never a name): Join / Bench / No thanks
(RaidMixin.set_answer), Can't make it with a note (call_out), a fill or pre-lock ask (answer_fill_for), a Confirm /
Can't ask (answer_placement_for). Every reply is the receipt (rc.answer_receipt: the state, not the action), and a
refusal is the verb's own sentence ("Already answered (yes, by Kestrel at 5:12 PM)."). Notices (D26) are read and
marked read here.

Officers: GET /api/admin/inbox (a member's asks and notices — MCP member_inbox), GET /api/admin/actions (the on-behalf
union rc.member_actions with each action's consequence — the site's row ⋮ menu, the same list the SetWizard shows) and
POST /api/admin/action (inbox.do_member_action — the verbs every surface shares; a stale `rev` is a 409 naming what
changed)."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import assignments
from .. import consequences as cq
from .. import inbox
from .. import raidcycle as rc
from .. import teamrun
from ..constants import CONFIRM_WORDS
from ..consequences import later_places_sentence, leave_follow_consequence
from ..registry import RegistryError

NOT_TEAM = "This event takes answers on its signup sheet."
QUEUE_NOTE = "You'll go to the back of the queue if you change. Change anyway?"


def cant_consequence(reg, ev, seated: bool, lead_seated: bool = False, held: list = ()) -> str:
    """The Me page's Can't make it… confirm, from code (the Confirm rule, design §5.57): a member's own callout
    (RaidMixin.call_out) — a rostered seat is released and the bench asked when automatic asks are on. On a first raid,
    `held` (rc.held_later: the locked later raids they hold a seat on) adds that every one of those places goes too,
    named (consequences.later_places_sentence — /raid out's form says the same; design §5.62)."""
    if ev.follows:  # leaving after the lead: the follow-on alone, the lead's answer stands
        return " ".join(leave_follow_consequence(reg, ev, seated, lead_seated))
    run = rc.run_on(reg, ev)
    also = (" " + later_places_sentence(reg, list(held))) if held else ""
    if seated:
        return f"Your seat for {run} is released, and the officers see it as a callout.{also} {rc.refill_sentence(reg, ev)}"
    return f"You go to No thanks for {run}, and the officers see it as a callout.{also}"


def sheet_row_extras(reg, ev, m, rs=None) -> dict:
    """What the Me page's My sheets row needs to be actionable (rendered from server state only): may_answer (open: Join /
    Bench / No thanks), may_cant (locked and rostered: Can't make it… with a note) and cant_consequence (its confirm's
    sentences), queue_note (ad hoc and joined: a change away from Join asks once), receipt (rc.answer_receipt, plain).
    A follow-on is never answered on its own: may_leave (on the night and not leaving: Leave after the lead), may_stay
    (leaving: I'm staying) and leave_consequence (the leave confirm's sentences)."""
    s = ev.signups.get(str(m.discord_id)) if m else None
    locked = ev.state == "locked"
    seated = bool(m and locked and ev.seat_of(m))
    adhoc = rc.first_come_shown(reg, ev)  # the queue note follows the event's own seating (Edit event), not its kind
    lead = rc.lead_of(rs, ev) if rs is not None and ev.follows else None
    lead_seated = bool(m and lead is not None and lead.seat_of(m))  # a follow-on's Can't: are they rostered on the lead?
    held = rc.held_later(rs, ev, m) if rs is not None and m else []  # a first raid's Can't frees every later seat too
    # a follow-on (design §5.62): never answered on its own; Leave after the lead / I'm staying instead
    live = ev.state in ("open", "locked")
    leaving = bool(m and ev.follows and m.discord_id in ev.leaving)
    on_night = seated or bool(m and ev.follows and s is not None and s.status == "in")
    squad = rc.raid_team(reg, ev)  # its own two answers instead (team_answer)
    return {"may_answer": (ev.state == "open" and not squad and rc.on_bench_side(reg, ev, m) and not ev.follows) if m else False,
            "may_cant": (seated or (locked and s is not None and s.status == "in")) and not ev.follows and not squad,
            "may_leave": bool(ev.follows and live and on_night and not leaving),
            "may_stay": leaving and live,
            "leave_consequence": " ".join(leave_follow_consequence(reg, ev, seated, lead_seated)) if ev.follows else None,
            "cant_consequence": cant_consequence(reg, ev, seated, lead_seated, held) if locked else None,
            "queue_note": QUEUE_NOTE if adhoc and ev.state == "open" and s is not None and s.status == "in" else None,
            "receipt": rc.answer_receipt(reg, ev, m).replace("**", "") if m else None}


def team_answer(reg, rs, ev, m, s, seat) -> dict | None:
    """A Raid team event's own answers on the site (Jon, 2026-12-28), None on any other: {yes, no (each button's words, null when it
    does nothing now), consequence (Can't make it's confirm once they hold a seat, else null)}. Before the roster is posted
    they say whether they can make it; after, the rostered confirm their seat or give it up, and someone who gave it up can
    come back. The roster post's buttons are the same verb (RaidMixin.team_press)."""
    if m is None or ev.follows or not rc.raid_team(reg, ev) or ev.state not in ("open", "locked"):
        return None
    status = s.status if s else None
    if ev.state == "open":
        return {"yes": teamrun.YES if status == "out" else None, "no": teamrun.NO if status == "in" else None, "consequence": None}
    seated = m.discord_id in teamrun.seated_ids(rs, ev)
    return {"yes": teamrun.YES if (seated and str(m.discord_id) not in ev.confirms) or (status == "out" and not seated) else None,
            "no": teamrun.NO if seated or status == "in" else None,
            "consequence": "Your seat opens, and the officers are told. You can come back while the seat is still open." if seated else None}


def me_sheet_row(reg, rs, ev, m, uid: int) -> dict:
    """One My sheets row of GET /api/me (and each live raid's answer row on the members' event page): the viewer's own
    answer on `ev`, its badge in words, the run's state, and sheet_row_extras (what makes it actionable). `m` = the
    viewer's record (None before they register), `uid` their Discord id."""
    s = ev.signups.get(str(uid))
    team = reg.config.team(ev.team) or {"key": ev.team}
    rd = reg.raid_def(team.get("instance")) if team.get("instance") else {}
    seat = ev.seat_of(m) if m and ev.state != "open" else None
    return {"key": ev.key, "raid": rd.get("name") or team.get("name", ev.team), "starts_at": ev.starts_at, "when": reg.local12(ev.starts_at), "state": ev.state,
            "status": s.status if s else None, "label": rc.LABELS.get(s.status, s.status) if s else None, "character": s.character if s else None, "note": s.note if s else None,
            "rostered": bool(seat), "roster": (seat[0] + 1) if seat else None, "kind": rc.run_kind(reg, ev),
            # the badge in words ("not rostered" for a joiner the lock left out — never "Join" on a locked run) and the run's state
            "badge": rc.answer_word(ev, s.status if s else None, (seat[0] + 1) if seat else None, rc.raid_team(reg, ev)), "state_word": rc.state_word(reg, ev),
            "regular": bool(m) and any(mm.discord_id == m.discord_id for mm, _c in rc.run_regulars(reg, ev)) and not rc.is_test_run(reg, ev),
            "confirms": rc.run_confirms(reg, ev), "then": rc.follow_words_of(reg, ev) or None, "lead_raid": rc.lead_name_of(reg, ev) or None,
            "team": team_answer(reg, rs, ev, m, s, seat),
            # what they play in THIS raid when an officer switched them for it alone (issue 15; rc.plays_words): a sentence
            "plays": rc.plays_words(reg, ev, s),
            # what they keep up on this event, every roster they are on, in any state (assignments.mine): plain names
            "jobs": assignments.jobs_of(reg, ev, uid),
            **sheet_row_extras(reg, ev, m, rs)}


def install_me_api(app: FastAPI, bot, *, who, body, find_live, resolve_member, role_ids_of=None) -> None:
    def me_of(v):
        m = v.reg.members.get(v.uid)
        if m is None or not m.active():
            raise HTTPException(400, "You're not registered yet. Register a character first in the Me page's character table.")
        return m

    def run_of(v, key: str):
        rs = bot.raids.store(v.reg)
        return rs, find_live(v.reg, rs, key)

    def receipt(v, ev, m, line: str | None = None) -> dict:
        r = rc.answer_receipt(v.reg, ev, m)
        # the site's words (rc.site_words): never a Discord time stamp
        return {"message": rc.site_words(v.reg, r), "receipt": r, "line": rc.site_words(v.reg, line or "")}

    @app.post("/api/me/run/{key}/team")
    async def me_team(request: Request, key: str):
        """My own I'll be there / Can't make it on a Raid team event {yes: true | false}: RaidMixin.team_press, the roster
        post's buttons' verb. A signup event refuses it (NOT_TEAM)."""
        v, d = await body(request)
        m = me_of(v)
        rs, ev = run_of(v, key)
        if not isinstance(d.get("yes"), bool) or not rc.raid_team(v.reg, ev):
            return JSONResponse({"error": NOT_TEAM}, status_code=400)
        try:
            line = await bot.team_press(v.reg, rs, ev, m, d["yes"], source="me_page")
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}

    @app.post("/api/me/run/{key}/answer")
    async def me_answer(request: Request, key: str):
        """My own Join / Tentative / Bench / No thanks on a sheet {status in|maybe|sub|out, character?}: RaidMixin.set_answer as myself (the
        sheet button's verb). After lock every answer of my own is refused like the sheet refuses it (rc.LOCKED_JOIN,
        2026-11-27: No thanks too) — my way out is Can't make it (POST /api/me/run/{key}/out). Two devices: the last
        press wins and each reply is the receipt of the state at that moment."""
        v, d = await body(request)
        m = me_of(v)
        rs, ev = run_of(v, key)
        status = d.get("status")
        if status not in rc.STATUSES:
            return JSONResponse({"error": f"status must be one of {', '.join(rc.STATUSES)}"}, status_code=400)
        if ev.state == "locked":
            return JSONResponse({"error": rc.LOCKED_JOIN}, status_code=400)
        try:
            line = await bot.set_answer(v.reg, rs, ev, m, status, (d.get("character") or None), m.display_name, by_id=v.uid, said_from="me_page")
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return receipt(v, ev, m, line)

    @app.post("/api/me/run/{key}/pug")
    async def me_pug(request: Request, key: str):
        """A pug's first answer (Jon, 2026-12-08) {status in|maybe|sub, cls, spec, offspec?, preview?}: someone with no
        record, no member role and no officer rights. `preview` answers the confirm sentences
        (consequences.pug_join_consequence) and writes nothing; else Registry.add_pug, then the sheet's own verb."""
        v, d = await body(request)
        rs, ev = run_of(v, key)
        status, cls, spec = d.get("status"), str(d.get("cls") or ""), str(d.get("spec") or "")
        if status not in ("in", "maybe", "sub"):
            return JSONResponse({"error": "status must be one of in, maybe, sub"}, status_code=400)
        roles = role_ids_of(v.reg, v.uid) if role_ids_of else ()
        if not v.reg.may_join_as_pug(v.uid, officer=v.officer, role_ids=roles):
            return JSONResponse({"error": "You answer as a member. Register a character on the Me page first."}, status_code=400)
        if ev.state != "open":
            return JSONResponse({"error": rc.LOCKED_JOIN}, status_code=400)
        if cls not in v.reg.profile.classes or spec not in v.reg.profile.classes.get(cls, {}):
            return JSONResponse({"error": "Pick a class and one of its specs."}, status_code=400)
        if d.get("preview"):
            return {"sentences": cq.pug_join_consequence(v.reg, ev, cls, spec, status)}
        try:
            m, _c = v.reg.add_pug(v.uid, v.name, cls, spec, d.get("offspec") or None)
            line = await bot.set_answer(v.reg, rs, ev, m, status, None, m.display_name, by_id=v.uid, said_from="me_page")
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return receipt(v, ev, m, line)

    @app.post("/api/me/run/{key}/out")
    async def me_out(request: Request, key: str):
        """My Can't make it {note?}: RaidMixin.call_out as myself — a callout (hours before; late after the lock), a
        rostered seat freed, the note for the officers only (never the public sheet)."""
        v, d = await body(request)
        m = me_of(v)
        rs, ev = run_of(v, key)
        note = str(d.get("note") or "").strip()[:300] or None
        try:
            line = await bot.call_out(v.reg, rs, ev, m, note, m.display_name, by_id=v.uid, source="me_page")
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return receipt(v, ev, m, line)

    @app.post("/api/me/run/{key}/stay")
    async def me_stay(request: Request, key: str):
        """I'm staying: undo leaving after the lead on a follow-on (design §5.62) —
        RaidMixin.stay_for_follow as myself; not leaving → the verb's refusal."""
        v, _d = await body(request)
        m = me_of(v)
        rs, ev = run_of(v, key)
        try:
            line = await bot.stay_for_follow(v.reg, rs, ev, m, m.display_name, by_id=v.uid, via="web")
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return receipt(v, ev, m, line)

    @app.post("/api/me/fill/{key}")
    async def me_fill(request: Request, key: str):
        """My answer to a fill / swap / pre-lock ask on run `key` {answer yes|no}: RaidMixin.answer_fill_for as myself (the
        DM card's verb; its card is edited to the outcome). Nothing open → the verb's refusal."""
        v, d = await body(request)
        m = me_of(v)
        rs, ev = run_of(v, key.removeprefix("fill:"))
        if d.get("answer") not in ("yes", "no"):
            return JSONResponse({"error": "answer: yes or no"}, status_code=400)
        try:
            line = await bot.answer_fill_for(v.reg, rs, ev, m, d.get("answer") == "yes", m.display_name, by_id=v.uid)
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return receipt(v, ev, m, line)

    @app.post("/api/me/ask/{ask_id}")
    async def me_ask(request: Request, ask_id: str):
        """My Confirm / Can't make it on a locked run {answer yes|no}: `ask_id` = the ask's id from GET /api/me
        ("place:<run key>"), a run key or its roster key → RaidMixin.answer_placement_for as myself (the check-and-set
        on the loop; a seat released or an ask already answered is refused from one place)."""
        v, d = await body(request)
        m = me_of(v)
        rs = bot.raids.store(v.reg)
        ref = ask_id.removeprefix("place:")
        ev = rs.events.get(ref) or rs.for_team(ref)
        if ev is None:
            return JSONResponse({"error": "That event is closed, so this ask no longer needs an answer."}, status_code=400)
        if d.get("answer") not in ("yes", "no"):
            return JSONResponse({"error": "answer: yes or no"}, status_code=400)
        try:
            line = await bot.answer_placement_for(v.reg, v.uid, ev.team, d.get("answer") == "yes", m.display_name, by_id=v.uid)
        except (RegistryError, ValueError, KeyError) as e:
            return JSONResponse({"error": str(e) or "bad request"}, status_code=400)
        return receipt(v, ev, m, line)

    @app.post("/api/me/notices/read")
    async def me_notices_read(request: Request):
        """Mark my notices read {ids?: [...]} (none = all)."""
        v, d = await body(request)
        ids = d.get("ids")
        if ids is not None and not isinstance(ids, list):
            return JSONResponse({"error": "ids: a list"}, status_code=400)
        n = v.reg.mark_read(v.uid, [str(i) for i in ids] if ids is not None else None)
        return {"message": f"{n} notice(s) marked read", "notices": inbox.notices_of(v.reg, v.uid)}

    # ---- officers: someone's inbox, and anything a member can do recorded for them (B5)
    @app.get("/api/admin/inbox")
    async def admin_inbox(request: Request, member: str = ""):
        """A member's open asks (wherever they wait) and notices, as their Me page shows them (officers; MCP member_inbox)."""
        v = await who(request, officer=True)
        m = resolve_member(v.reg, member)
        rs = bot.raids.store(v.reg)
        return {"uid": str(m.discord_id), "display_name": m.display_name, "dm": not m.dm_opt_out,
                "asks": inbox.asks_of(v.reg, rs, m.discord_id), "notices": inbox.notices_of(v.reg, m.discord_id)}

    @app.get("/api/admin/actions")
    async def admin_actions(request: Request, run: str = "", member: str = ""):
        """What an officer may record for `member` on `run` now (rc.member_actions — the SetWizard's list), each with the
        consequence sentence from code; `rev` = the member's state the list was drawn from (POST /api/admin/action)."""
        v = await who(request, officer=True)
        m = resolve_member(v.reg, member)
        rs, ev = run_of(v, run)
        acts = [{**a, "consequence": inbox.action_consequence(v.reg, ev, m, a["key"], by_id=v.uid),
                 # "Join as <alt>": the sentence for each character, so the site never edits one (design §2.3)
                 **({"by_character": {c: inbox.action_consequence(v.reg, ev, m, a["key"], c, by_id=v.uid) for c in a["characters"]}}
                    if a.get("needs") == "character" else {})}
                for a in rc.member_actions(v.reg, ev, m)] if rc.on_bench_side(v.reg, ev, m) else []
        s = ev.signups.get(str(m.discord_id))
        # the board ⋮ menu's switches for THIS raid alone (issue 15): each other spec their answer's character plays and
        # the way back, words from the server (rc.raid_switch_options); [] on a raid of one, a locked one or no answer
        plays = rc.raid_switch_options(v.reg, rs, ev, m) if rc.on_bench_side(v.reg, ev, m) else []
        return {"uid": str(m.discord_id), "display_name": m.display_name, "run": ev.key, "actions": acts, "rev": rc.member_state_rev(ev, m),
                "now": f"{rc.LABELS.get(s.status, s.status)} as {s.character}" if s else "no answer yet", "raid_switches": plays}

    @app.post("/api/admin/action")
    async def admin_action(request: Request):
        """Record one on-behalf action {run, member, action, character?, spec?, note?, rev?, preview?, seen?} —
        inbox.do_member_action, the verbs the SetWizard and every other surface call. A `rev` that no longer matches the
        member's state is a 409 saying what they changed to ('Kestrel is now Bench as Kestrel (since 5:12 PM)'), nothing
        written. The Events page's Answer for someone and the row ⋮ menu ask first (design §7b): `preview` → {box}
        (consequences.member_action_box, its fp covering the member's state), nothing written; `seen` = the box's fp →
        409 with the fresh box when it changed while open."""
        v, d = await body(request, officer=True)
        m = resolve_member(v.reg, d.get("member") if d.get("member") not in (None, "") else d.get("uid"))
        rs, ev = run_of(v, str(d.get("run") or ""))
        key = str(d.get("action") or "")
        if d.get("preview") or d.get("seen"):
            spec = str(d.get("spec") or "").strip() or None
            try:  # the box refuses what the write would (no longer applies, a spec it doesn't play, a seated switch)
                fresh = cq.member_action_box(v.reg, ev, m, key, d.get("character") or None, spec, by_id=v.uid, rev=rc.member_state_rev(ev, m), rs=rs)
            except (RegistryError, ValueError) as e:
                return JSONResponse({"error": str(e), "box": cq.refusal_box_for(str(e))}, status_code=400)
            if d.get("preview"):
                return {"box": fresh}
            if str(d["seen"]) != fresh["fp"]:
                return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        if d.get("rev") and d["rev"] != rc.member_state_rev(ev, m):
            return JSONResponse({"error": rc.member_change_words(v.reg, ev, m) + ".", "rev": rc.member_state_rev(ev, m)}, status_code=409)
        try:
            line = await inbox.do_member_action(bot, v.reg, rs, ev, m, key, character=(d.get("character") or None), note=d.get("note"),
                                                spec=(str(d.get("spec") or "").strip() or None), by=v.name, by_id=v.uid, via=v.via)
        except (RegistryError, ValueError) as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"message": rc.site_words(v.reg, line)}  # the guild's 12-hour words, never a Discord time stamp
