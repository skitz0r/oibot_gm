"""The Events page's routes (phase 4, design §7a) — thin callers of event_view's builders, officers only (the page is an
officer page, as /api/rosters is), each run in a thread. GET /api/events stays the live stream; the page reloads on the
existing topics `run:` (any run saved), `member` and `config` (a schedule edited).

- GET /api/event-list?history_offset=0 → event_view.event_list
- GET /api/event-new → event_view.new_event_options (the New event page's raids, lineups to copy, lock choices, the
  guild's date)
- GET /api/event/{key} → event_view.event_json (any part's key answers as its event; finished and cancelled too): each
  open raid's board is the officers' layout — nothing is solved for a view — with its Auto-fill groups line
  (event_board.AutoFill.state; the page hears `run:<raid key>` when an auto-fill starts or ends)
- GET /api/event/{key}/activity → event_activity.activity_json (the event page's Bot activity tab: every DM the bot sent
  for the event and what came back; reads only)
- POST /api/event/{key}/dms/{id} → the DMs tab's Send / Don't send on a batch held for an officer's OK (dm_ok,
  RaidMixin.send_hold / drop_hold)
- POST /api/event/{key}/clear → More › Clear the board: every open raid's groups back to Not placed (pins stay), through
  consequences.clear_board_box (`preview` → {box}; `seen` → 409 with the fresh box; refused → 400 with the refusal box)
- POST /api/event/{key}/end → More › End the event on an event still open for signup once it has started
  (consequences.close_open_box → RaidMixin.close_open_run; quiet). POST /api/event/{key}/delete → More › Delete event on a
  cancelled event (consequences.delete_box → RaidMixin.delete_event). Both: `preview` → {box}; `seen` (required) → 409
  with the fresh box; refused → 400 with the refusal box.
- POST /api/event/{key}/board → Post board (design 2026-11-27-post-board): `preview` → {box} (consequences.board_post_box:
  the title, one select, one tick, Back · Post — no sentences); `seen` + `channel` (+ `ping`: the tick) →
  BoardPostMixin.post_board (first post, update, or move; `ping` → one message mentioning everyone on the roster, `ping_jobs` → everyone with an assignment mentioned in the assignments' post); POST /api/event/{key}/board/remove → More › Remove board post (BoardPostMixin.remove_board_post); POST
  /api/event/{key}/board/message → Message the roster (consequences.roster_message_box, BoardPostMixin.message_roster)
- POST /api/event/{key}/edit → Edit event's one draft for the start, the raids and the settings (event_edit): `draft` → its
  dates and changes, `preview` → the Save box, `seen` → the write (RaidMixin.edit_event)
- GET /api/event/coming/{sid}/{occurrence} → event_view.coming_json; 404 {error, key} when the night has an event now
  (`key`: the page goes there) or is no longer on its schedule (`key` null).
- POST /api/run/{key}/switch → one Role switches row (rc.event_switches): before the lock RaidMixin.set_answer (Join
  as that spec, on the first raid: the whole evening; a notice), after it RaidMixin.send_plan of that one seat on its
  raid (the ask). `preview` → {box}; `seen` → 409 with the fresh box; a changed plan → 409 with the fresh switches.
  Before the lock `scope` = a raid's key | "event" (the box's choice, issue 15: each raid the row helps, then the
  whole event): a raid's key is RaidMixin.set_raid_switch on that raid alone.
- POST /api/run/{key}/play-as → the board ⋮ menu's switch for raid `key` alone (consequences.raid_switch_box;
  RaidMixin.play_as: on an event of one raid it switches their answer)."""
from __future__ import annotations

import asyncio

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .. import consequences as cq
from .. import event_activity, event_board, event_edit, event_view
from .. import ops as ops_mod
from .. import raid_views as rv
from .. import raidcycle as rc
from ..constants import CONFIRM_WORDS
from ..registry import CHANNEL_WHEN, RegistryError
from .api_setup import channel_names

# a link to an event that isn't one any more: its record is gone, or (a raid taken out of a lineup) it is no event of its own
NO_EVENT = "This event is no longer on the Events list."
# the Role switches route's refusals (each a refusal box)
SWITCH_OVER = "This event is over, so nobody can switch roles on it."
PICK_A_ROW = "Pick someone from the list of role switches."
SWITCH_GONE = "That switch is no longer on the list. The list now shows what is short."
NOBODY_ASKED = "Nobody could be asked, so nothing was sent."
PICK_A_SPEC = "Pick a spec from the member's menu on the board."


def _refused(why) -> JSONResponse:
    """A refusal as the box shows it: the verb's own sentence, only Back."""
    why = why.args[0] if isinstance(why, BaseException) and why.args and isinstance(why.args[0], str) else str(why)
    return JSONResponse({"error": why, "box": cq.refusal_box_for(why)}, status_code=400)


def install_events_api(app: FastAPI, bot, *, who, body, ev_json) -> None:
    @app.get("/api/event-list")
    async def event_list(request: Request, history_offset: int = 0):
        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        return await asyncio.to_thread(event_view.event_list, v.reg, rs, v.reg.now_local(), history_offset)

    @app.get("/api/event-new")
    async def event_new(request: Request):
        """The New event page's choices (event_view.new_event_options): the guild's date, the raids, the lineups to copy,
        the lock choices. Its preview and Open are POST /api/raid/{rid}/open(/preview)."""
        v = await who(request, officer=True)
        return await asyncio.to_thread(event_view.new_event_options, v.reg, channel_names(bot, v.reg))

    @app.get("/api/event/coming/{sid}/{occurrence}")
    async def event_coming(request: Request, sid: str, occurrence: str):
        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        try:
            return await asyncio.to_thread(event_view.coming_json, v.reg, rs, sid, occurrence, v.reg.now_local())
        except event_view.ComingGone as e:
            return JSONResponse({"error": str(e), "key": e.key}, status_code=404)

    @app.get("/api/event/{key}")
    async def event_get(request: Request, key: str):
        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:  # a dropped raid answers as nothing: no event of its own and no part of one
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        af = event_board.autofill_of(bot)  # the board is the officers' layout: nothing solves here, Auto-fill groups' line only
        return await asyncio.to_thread(event_view.event_json, v.reg, rs, ev, v.uid,
                                       sheet=lambda p, rosters=None, open_seats=True: ev_json(v.reg, rs, p, rosters=rosters, open_seats=open_seats),
                                       autofill=lambda p: af.state(v.reg, p), names=channel_names(bot, v.reg))

    @app.get("/api/event/{key}/activity")
    async def event_activity_get(request: Request, key: str):
        """The event page's Bot activity tab (event_activity.activity_json): every DM the bot sent for the event and
        what came back. Reads only; nothing here sends."""
        v = await who(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        return await asyncio.to_thread(event_activity.activity_json, v.reg, rs, ev)

    @app.post("/api/event/{key}/dms/{hold_id}")
    async def event_dm_hold(request: Request, key: str, hold_id: str):
        """The DMs tab's Send and Don't send on a batch waiting for an officer's OK (dm_ok): {action: "send" | "drop",
        ids: [member id] (Send: the people kept, all when absent)}. The page asks first with the row's `confirm` words.
        `key` is the raid the batch is on (the row's `key`). Refused → 400 with the sentence."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        ids = [int(x) for x in d["ids"]] if isinstance(d.get("ids"), list) else None
        try:
            if d.get("action") == "drop":
                line = await bot.drop_hold(v.reg, rs, ev, hold_id, by=v.name)
            elif d.get("action") == "send":
                line = await bot.send_hold(v.reg, rs, ev, hold_id, by=v.name, ids=ids)
            else:
                return JSONResponse({"error": "Pick Send or Don't send."}, status_code=400)
        except RegistryError as e:
            return _refused(e)
        return {"message": line}

    @app.post("/api/event/{key}/clear")
    async def event_clear(request: Request, key: str):
        """More › Clear the board: every OPEN raid of the event emptied back to Not placed — hand and Auto-fill
        placements alike, pins untouched — one whole-board write per raid (RaidMixin.save_board with the board's rev).
        `preview` → {box} (consequences.clear_board_box); `seen` = its fp (a board changed meanwhile → 409 with the
        fresh box); a refusal (locked, nothing placed) → 400 with its box. Nobody is told."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        fresh = cq.clear_board_box(v.reg, rs, ev)
        if d.get("preview"):
            return {"box": fresh} if fresh["verb"] else JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if fresh["verb"] is None:
            return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if d.get("seen") and str(d["seen"]) != fresh["fp"]:
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        first = rc.first_part(rs, ev)
        for p in [p for p in rc.event_parts(rs, first) if p.state == "open"]:
            try:
                await bot.save_board(v.reg, rs, p, [[] for _ in rc.board_layout(v.reg, p)], rev=rc.board_rev(v.reg, p), by=v.name, via=v.via)
            except rc.BoardChanged:
                again = cq.clear_board_box(v.reg, rs, ev)
                return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": again}, status_code=409)
        await ops_mod.audited(bot.ops, v.reg, v.name, f"cleared the board of {rv.run_title(v.reg, first)}", via=v.via, by_id=v.uid)
        return {"message": cq.CLEARED}

    async def _boxed(request: Request, key: str, make, go):
        """A More item asked first with the server's box: `preview` → {box}; a refusal → 400 with its box; `seen` = the
        box's fp (required) → 409 with the fresh box when the event changed meanwhile; else `go(v, rs, ev)` → {message}."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        fresh = make(v.reg, rs, ev)
        if fresh["verb"] is None:
            return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if d.get("preview"):
            return {"box": fresh}
        if str(d.get("seen") or "") != fresh["fp"]:
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        try:
            return {"message": await go(v, rs, ev)}
        except RegistryError as e:
            return _refused(e)

    @app.post("/api/event/{key}/end")
    async def event_end_open(request: Request, key: str):
        """More › End the event on an event still open for signup once it has started (nobody locked it — the owner,
        2026-12-13): consequences.close_open_box, then RaidMixin.close_open_run. Quiet: the sheet card is edited to its
        final state; nothing is posted, pinged or DMed, and no ops line goes out."""
        return await _boxed(request, key, cq.close_open_box, lambda v, rs, ev: bot.close_open_run(v.reg, rs, ev, by=v.name))

    @app.post("/api/event/{key}/delete")
    async def event_delete(request: Request, key: str):
        """More › Delete event on a cancelled event (the owner, 2026-12-13): consequences.delete_box, then
        RaidMixin.delete_event — its run files and Me page notices go; Discord is left as it is."""
        return await _boxed(request, key, cq.delete_box, lambda v, rs, ev: bot.delete_event(v.reg, rs, ev, by=v.name))

    def board_options(reg) -> list[dict]:
        """The Post board box's channels: the server's text channels as the other channel pickers list them."""
        return [{"value": str(cid), "label": f"#{name}"} for cid, name in channel_names(bot, reg).items()]

    @app.post("/api/event/{key}/board")
    async def event_board_post(request: Request, key: str):
        """Post board (design 2026-11-27-post-board): `preview` → {box} (consequences.board_post_box — its title, the
        one select, no sentences); `seen` = its fp (a post put up, moved or removed, or a raid ended meanwhile → 409 with
        the fresh box) with `channel` (the pick, a channel id) → BoardPostMixin.post_board: the first post, an update in
        place, or a move. `confirm` (a Raid team event) sets its confirmation buttons. A refusal (ended, no channel, the bot can't post there) → 400 with its one-sentence box."""
        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        first = rc.first_part(rs, ev)
        fresh = cq.board_post_box(v.reg, rs, first, board_options(v.reg), bot.board_where(v.reg, first))
        if d.get("preview"):
            return {"box": fresh} if fresh["verb"] else JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if fresh["verb"] is None:
            return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if str(d.get("seen") or "") != fresh["fp"]:  # required: a press is always of the box on screen
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        raw = str(d.get("channel") or "").strip()
        if raw and not raw.isdigit():
            return _refused(CHANNEL_WHEN)

        def fp_now(f) -> str:  # the box as it is under the post lock: another officer's press may have got there first
            return cq.board_post_box(v.reg, rs, f, board_options(v.reg), bot.board_where(v.reg, f))["fp"]
        try:
            line = await bot.post_board(v.reg, rs, first, channel=int(raw) if raw else None, by=v.name, by_id=v.uid, via=v.via,
                                        seen=str(d["seen"]), fp=fp_now, ping=bool(d.get("ping")), ping_jobs=bool(d.get("ping_jobs")),
                                        confirm=bool(d["confirm"]) if d.get("confirm") is not None else None)
        except rc.BoardChanged:
            again = cq.board_post_box(v.reg, rs, first, board_options(v.reg), bot.board_where(v.reg, first))
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": again}, status_code=409)
        except RegistryError as e:
            return _refused(e)
        return {"message": line}

    @app.post("/api/event/{key}/board/message")
    async def event_roster_message(request: Request, key: str):
        """Message the roster (Jon, 2026-12-13): `preview` → {box} (consequences.roster_message_box: where the words go,
        who is pinged, its one text field); `seen` = its fp (the roster or the post changed meanwhile → 409 with the
        fresh box) with `text` → BoardPostMixin.message_roster: the officer's words in the roster thread, mentioning
        everyone on the roster. A refusal (no board post, nobody rostered, over, empty) → 400 with its one-sentence box."""
        from ..board_post import ROSTER_MESSAGE
        from ..discord_pool import channel_name

        v, d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        fresh = cq.roster_message_box(v.reg, rs, ev, lambda cid: channel_name(bot, cid))
        if fresh["verb"] is None:
            return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if d.get("preview"):
            return {"box": fresh}
        if str(d.get("seen") or "") != fresh["fp"]:
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        try:
            line = await bot.message_roster(v.reg, rs, ev, str(d.get("text") or ""), by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            why = str(e)
            return JSONResponse({"error": why, "box": cq.refusal_box(ROSTER_MESSAGE, why)}, status_code=400)
        return {"message": line}

    @app.post("/api/event/{key}/board/remove")
    async def event_board_remove(request: Request, key: str):
        """More › Remove board post: BoardPostMixin.remove_board_post (every raid's message deleted, the updates stop).
        No post → 400 with its one-sentence box."""
        v, _d = await body(request, officer=True)
        rs = bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        try:
            line = await bot.remove_board_post(v.reg, rs, ev, by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            return _refused(e)
        return {"message": line}

    @app.post("/api/event/{key}/edit")
    async def event_edit_route(request: Request, key: str):
        """Edit event's one draft: {start? (guild wall time), timing? (POST /api/run/{key}/reschedule's settings), lineup?
        (the WHOLE lineup, its first raid first)}. `draft` → event_edit.draft_view (dates, changes, who is told);
        `preview` → {box} (event_edit.edit_box), refused → 400 with the refusal box; nothing written by either. The Save
        carries `seen` = the box's fp: changed since → 409 with the fresh box. It goes through RaidMixin.edit_event."""
        v, d = await body(request, officer=True)
        reg, rs = v.reg, bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        timing, lineup = d.get("timing") or None, d.get("lineup")
        if timing is not None and not isinstance(timing, dict):
            return _refused(rc.TIMING_UNKNOWN)
        if lineup is not None and (not isinstance(lineup, list) or not all(isinstance(e, dict) for e in lineup)):
            return JSONResponse({"error": "Name the event's raids, its first raid first, each with its rosters."}, status_code=400)
        try:
            start = rc.move_start(reg, d["start"]) if d.get("start") not in (None, "") else None
            if d.get("draft"):
                return await asyncio.to_thread(event_edit.draft_view, reg, rs, ev, start, timing, lineup)
            fresh = event_edit.edit_box(reg, rs, ev, start, timing, lineup)
            if fresh["verb"] is None:
                return JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
            if d.get("preview"):
                return {"box": fresh}
            if str(d.get("seen") or "") != fresh["fp"]:
                return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
            said = await bot.edit_event(reg, rs, ev, start=start, timing=timing, lineup=lineup, by=v.name, by_id=v.uid, via=v.via)
        except RegistryError as e:
            if d.get("draft"):  # a start the clocks skip or repeat: the form says so and keeps the draft
                return {"refusal": str(e), "steps": None, "times": [], "changes": [], "told": None, "warnings": [], "links": [], "priority": None}
            return _refused(e)
        return {"message": " ".join(said)}

    @app.post("/api/run/{key}/switch")
    async def event_switch(request: Request, key: str):
        """Switch / Answer for them / Ask on one Role switches row: {uid, character, spec, part, seat, option, rev, seen?,
        preview?}. The row must still be on the list (rc.event_switches), else 409 with the fresh `switches` and nothing
        written. Before the lock → set_answer(Join, character, spec) on the first raid (the answer is one for the
        evening; the member gets a notice, nobody a DM). After the lock a ROSTERED person's row switches their seat at
        once and tells nobody (2026-11-27: set_raid_switch on `part` for an event of several raids, else set_answer
        with their answer and the spec); a row for someone not rostered is an offer of an open seat → send_plan(rev,
        picks {seat: option}, seats [seat]) on `part`: that one ask, a DM with Yes and No (or the Me page with DMs off). `preview` → {box}; `seen` =
        the box's fp → 409 with the fresh box when it changed. The switch is written to the run's log and the ops feed
        with who made it (ops.audited, `via`). Answers {message, switches}."""
        v, d = await body(request, officer=True)
        reg, rs = v.reg, bot.raids.store(v.reg)
        ev = rs.events.get(key)
        if ev is None or ev.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        first = rc.first_part(rs, ev)
        part = rs.events.get(str(d.get("part") or "")) or first
        if not rc.same_event(part, first) or part.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        if first.state not in ("open", "locked") or part.state not in ("open", "locked"):
            return _refused(SWITCH_OVER)
        try:
            m = reg.members.get(int(d.get("uid")))
        except (TypeError, ValueError):
            m = None
        character, spec = str(d.get("character") or "").strip(), str(d.get("spec") or "").strip()
        c = next((c for c in m.active() if c.label == character), None) if m else None
        if m is None or c is None or not spec:
            return _refused(PICK_A_ROW)
        try:
            rc.spec_role(reg, c, spec)
        except RegistryError as e:
            return _refused(e)

        async def fresh_switches():
            return await asyncio.to_thread(rc.event_switches, reg, rs, first, viewer=v.uid)

        def gone(switches, error: str = SWITCH_GONE):
            return JSONResponse({"error": error, "switches": switches}, status_code=409)

        if first.state == "open":
            now = await fresh_switches()
            row = next((r for r in now["rows"] if (r["uid"], r["character"], r["spec"]) == (str(m.discord_id), character, spec)), None)
            if row is None:  # the raid stopped being short, or someone else covers it now
                return gone(now)
            # the box's scope choice (issue 15): a raid's key = that raid alone, "event" = the answer for every raid; a
            # press without one is the row's own default (the box it showed)
            scope = str(d.get("scope") or row.get("scope") or "event")
            helps = [p for k in row.get("helps") or [row["part"]] if (p := rs.events.get(k)) is not None]
            try:
                fresh = row["box"] if scope == (row.get("scope") or "event") else (await asyncio.to_thread(
                    lambda: rc.switch_box_for(reg, rs, helps[0] if helps else first, m, character, spec, viewer=v.uid, scope=scope, helps=helps)))[0]
            except RegistryError as e:
                return _refused(e)
            picked = (fresh.get("scope") or {}).get("value")
            on = rs.events.get(picked) if picked and picked != "event" else None
            if d.get("preview"):
                return {"box": fresh}
            if d.get("seen") and str(d["seen"]) != fresh["fp"]:
                return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
            try:
                if on is not None:  # one raid the row helps, picked in the box
                    line = await bot.set_raid_switch(reg, rs, on, m, character, spec, v.name, by_id=v.uid, via=v.via)
                else:
                    line = await bot.set_answer(reg, rs, first, m, "in", character, v.name, by_id=v.uid, spec=spec, via=v.via)
            except (RegistryError, ValueError) as e:
                return _refused(e)
            return {"message": rc.site_words(reg, line), "switches": await fresh_switches()}  # local12 words, never a Discord stamp
        try:
            seat, option = int(d.get("seat")), int(d.get("option"))
        except (TypeError, ValueError):
            return _refused(PICK_A_ROW)
        if m.discord_id == v.uid:  # after the lock a switch is an ask: never one to the officer pressing it
            return _refused(PICK_A_ROW)
        plan = await asyncio.to_thread(rc.role_plan, reg, rs, part)
        opt = plan.seats[seat].options[option] if 0 <= seat < len(plan.seats) and 0 <= option < len(plan.seats[seat].options) else None
        same = opt is not None and len(opt) == 1 and (opt[0].discord_id, opt[0].character, opt[0].spec) == (m.discord_id, character, spec)
        if str(d.get("rev") or "") != plan.rev or not same:
            return gone(await fresh_switches(), str(rc.PlanChanged(plan)))
        fresh, _button = rc.switch_box_for(reg, rs, part, m, character, spec, plan_rev=plan.rev, viewer=v.uid, swap=opt[0].swap)
        if d.get("preview"):
            return {"box": fresh}
        if d.get("seen") and str(d["seen"]) != fresh["fp"]:
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        if opt[0].swap and part.seat_of(m) is not None:  # someone rostered: their seat switches at once, quietly (2026-11-27)
            try:
                if rc.multi_raid(rs, part):  # rows after the lock are a raid's own
                    line = await bot.set_raid_switch(reg, rs, part, m, character, spec, v.name, by_id=v.uid, via=v.via)
                else:
                    sg = first.signups.get(str(m.discord_id))
                    line = await bot.set_answer(reg, rs, first, m, sg.status if sg is not None and sg.status in ("in", "maybe", "sub") else "in",
                                                character, v.name, by_id=v.uid, spec=spec, via=v.via, as_officer=True, switch=True)
            except (RegistryError, ValueError) as e:
                return _refused(e)
            return {"message": rc.site_words(reg, line), "switches": await fresh_switches()}
        try:
            sent, plan = await bot.send_plan(reg, rs, part, rev=plan.rev, by=v.name, picks={seat: option}, seats=[seat])
        except rc.PlanChanged as e:
            return gone(await fresh_switches(), str(e))
        except (RegistryError, ValueError) as e:
            return _refused(e)
        if sent:
            part.log.append(f"switch: {v.name} asked {m.display_name} to play {spec}")
            rs.save(part, f"switch ask to {m.display_name} by {v.name}")
            await ops_mod.audited(bot.ops, reg, v.name, f"asked {m.display_name} to play {spec} on {rv.run_title(reg, part)}", via=v.via, by_id=v.uid)
        names = ", ".join(a.display_name for a in sent)
        return {"message": f"Asked {names}." if sent else NOBODY_ASKED, "switches": await fresh_switches()}

    @app.post("/api/run/{key}/play-as")
    async def raid_play_as(request: Request, key: str):
        """The board ⋮ menu's "Play as Holy in this raid" / "Play as Shadow again in this raid" (issue 15): a role switch
        for raid `key` alone {uid, character, spec, preview?, seen?} — rc.raid_switch_options lists them on GET
        /api/admin/actions. `preview` → {box} (consequences.raid_switch_box); `seen` = its fp → 409 with the fresh box
        when it changed; a refusal (ended, no answer, a spec the character doesn't play) → 400 with its box.
        The write is RaidMixin.play_as (that raid alone on an event of several raids, their answer on an event of one):
        the run's log and the ops feed name who made it, the member gets one notice before the lock. Answers {message}."""
        v, d = await body(request, officer=True)
        reg, rs = v.reg, bot.raids.store(v.reg)
        part = rs.events.get(key)
        if part is None or part.dropped:
            return JSONResponse({"error": NO_EVENT}, status_code=404)
        try:
            m = reg.members.get(int(d.get("uid")))
        except (TypeError, ValueError):
            m = None
        character, spec = str(d.get("character") or "").strip(), str(d.get("spec") or "").strip()
        if m is None or not character or not spec:
            return _refused(PICK_A_SPEC)
        first = rc.first_part(rs, part)
        rev = rc.event_rev(reg, rs, first) + rc.member_state_rev(part, m)
        try:
            fresh = await asyncio.to_thread(lambda: cq.raid_switch_box(reg, rs, part, m, character, spec, own=m.discord_id == v.uid, rev=rev, board=True))
        except RegistryError as e:
            return _refused(e)
        if d.get("preview"):
            return {"box": fresh}
        if d.get("seen") and str(d["seen"]) != fresh["fp"]:
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        try:
            line = await bot.play_as(reg, rs, part, m, character, spec, v.name, by_id=v.uid, via=v.via)
        except (RegistryError, ValueError) as e:
            return _refused(e)
        return {"message": rc.site_words(reg, line)}
