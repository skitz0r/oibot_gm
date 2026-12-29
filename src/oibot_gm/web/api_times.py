"""The site's routes for an event with a choice of times (design §5.71; timechoice.py is the record, discord_times.py
the card and Confirm). Officers: the list, New, one choice with its plan, the held times, a time added or removed, a
hand placement, Auto-fill, Reset Assignments, Confirm plan and Cancel these times (each behind its box). A member: their own answer
(GET /api/me/times, POST …/answer). Every write redraws the Discord card."""
from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .. import consequences as cq
from .. import discord_armory
from .. import discord_times as dt
from .. import timechoice as tc
from ..constants import CONFIRM_WORDS, PAGE_WORDS
from ..registry import RegistryError
from ..wizard import resolve_local

NO_CHOICE = "These times are no longer on the Events list."
BAD_TIME = "Pick a day and a time for each time offered."


def _when(reg, text) -> datetime:
    """'YYYY-MM-DD HH:MM' guild time from the picker → the real instant (DST-safe)."""
    try:
        naive = datetime.strptime(str(text or "").strip()[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        raise RegistryError(BAD_TIME) from None
    return resolve_local(naive, reg.tz)[0]


def install_times_api(app: FastAPI, bot, *, who, body, publish, resolve_member) -> None:
    def heard(guild_key: str, key: str) -> None:
        publish(f"run:times:{key}", guild_key)  # the Events page listens to "run:" already

    tc.LISTENERS[:] = [f for f in tc.LISTENERS if getattr(f, "__name__", "") != "heard"] + [heard]

    def find(reg, key: str):
        return dt.store(bot, reg).choices.get(key)

    def gone() -> JSONResponse:
        return JSONResponse({"error": NO_CHOICE}, status_code=404)

    def refused(e: Exception) -> JSONResponse:
        return JSONResponse({"error": str(e.args[0] if e.args else e)}, status_code=400)

    def confirm_box(reg, c) -> dict:
        from .. import event_view
        from .api_setup import channel_names

        names = channel_names(bot, reg)
        _warnings, beside = dt.clash(bot, reg, c) if c.state == "open" else ([], {})
        return cq.times_confirm_box(reg, c, lambda cid: event_view.channel_label(names, cid), beside=beside)

    def full(reg, c, uid) -> dict:
        """The plan's view with its boxes and, per held time, the Channels section of its event (event_view.channel_section:
        the same fields and options as New event's)."""
        from .. import event_view
        from .api_setup import channel_names

        v = tc.view(reg, c, uid)
        names = channel_names(bot, reg)
        from ..registry import new_channel_name_for

        raid_name = reg.raid_def(c.instance).get("name", c.instance)
        for row in v["times"]:
            t = c.time(row["id"])
            name = new_channel_name_for(raid_name, tc.start_of(t).astimezone(reg.tz)) if t is not None else None
            row["channel_section"] = event_view.channel_section(reg, row["channels"], names, back=c.event_channels, back_words="channel_plans", name_default=name) if row["held"] and not row["posted"] and c.state == "open" else None
        v["boxes"] = {"confirm": confirm_box(reg, c), "cancel": cq.times_cancel_box(reg, c)}
        # people the plan puts on two events at once, then people placed on a time they did not pick
        v["warnings"] = (dt.clash(bot, reg, c)[0] + tc.not_picked(reg, c)[0]) if c.state == "open" else []
        v["card_posted"] = bool(c.message_id)
        v["today"] = reg.now_local().strftime("%Y-%m-%d")  # Edit plan's Answers close: the calendar's first day
        # Edit plan: the card's channel, and the channels of every event the plan opens (Edit event's four)
        v["card_channel"] = str(c.channel_id) if c.message_id and c.channel_id else None
        v["card_channel_label"] = event_view.channel_label(names, c.channel_id) if v["card_channel"] else None
        v["channel_section"] = {**event_view.channel_section(reg, c.event_channels, names, made=False), "title": PAGE_WORDS["plan_channels"]} if c.state == "open" else None
        v["history"] = tc.history_rows(reg, c)  # the History section (officers: this route is theirs)
        v["members"] = tc.answerable(reg, c)  # Answer for someone; the Answers section's Not answered reads it too
        for row in v["members"]:  # Member / Guest as the Members page has it: None for a puppet or before the guild roster is read
            m = reg.members.get(int(row["uid"]))
            row["test"] = bool(m and m.test)
            row["standing"] = None if m is None or m.test else discord_armory.guild_standing(reg, m)[0]
        return v

    @app.get("/api/times")
    async def times_list(request: Request):
        v = await who(request, officer=True)
        cs = dt.store(bot, v.reg)
        return {"rows": tc.list_rows(v.reg, cs), "past": tc.past_rows(v.reg, cs)}  # past: Events › History

    @app.get("/api/times-new")
    async def times_new(request: Request):
        v = await who(request, officer=True)
        reg = v.reg
        return {"today": reg.now_local().strftime("%Y-%m-%d"), "max_times": tc.MAX_TIMES,
                "raids": [{"id": rid, "name": reg.raid_def(rid).get("name", rid), "size": int(reg.raid_def(rid).get("size") or 0)} for rid in reg.profile.raids]}

    @app.post("/api/times")
    async def times_post(request: Request):
        """Offer times: {raid, starts: ['YYYY-MM-DD HH:MM', …], closes: the same or null, channel: a channel id for
        the card or null = the signup channel} → {key, message}."""
        v, d = await body(request, officer=True)
        try:
            starts = [_when(v.reg, s) for s in (d.get("starts") or [])]
            closes = _when(v.reg, d["closes"]) if d.get("closes") else None
            ch = str(d.get("channel") or "")
            if ch and not ch.isdigit():
                raise RegistryError(dt.NOT_OUR_CHANNEL)
            c, posted = await dt.post(bot, v.reg, str(d.get("raid") or ""), starts, closes, v.name, v.uid, via=v.via, channel_id=int(ch) if ch else None)
        except RegistryError as e:
            return refused(e)
        return {"key": c.key, "message": f"{tc.raid_name(v.reg, c)}: {len(c.times)} times are offered." + ("" if posted else f" {dt.NO_CHANNEL}")}

    @app.get("/api/times/{key}")
    async def times_one(request: Request, key: str):
        v = await who(request, officer=True)
        c = find(v.reg, key)
        if c is None:
            return gone()
        return await asyncio.to_thread(full, v.reg, c, v.uid)

    @app.get("/api/me/times")
    async def my_times(request: Request):
        """What a member answers: every open choice of times with its times, their own answer and their characters."""
        v = await who(request)
        m = v.reg.members.get(v.uid) if v.uid else None
        out = []
        for c in dt.store(bot, v.reg).live():
            mine = c.answers.get(str(v.uid))
            out.append({"key": c.key, "raid_name": tc.raid_name(v.reg, c), "state_words": tc.state_words(v.reg, c), "closed": tc.closed(c),
                        "times": [{"id": t.id, "when": v.reg.local12(t.starts_at)} for t in c.times],
                        "mine": {"character": mine.character, "spec": mine.spec, "times": mine.times} if mine else None})
        return {"rows": out, "characters": tc.characters(v.reg, m) if m else []}

    @app.post("/api/times/{key}/answer")
    async def times_answer(request: Request, key: str):
        """An answer: {times: [id…], character?, spec?}; with `member` (an officer only) it is that member's answer."""
        v, d = await body(request)
        c = find(v.reg, key)
        if c is None:
            return gone()
        officer = bool(d.get("member"))
        if officer and not v.officer:
            return JSONResponse({"error": "Officers only."}, status_code=403)
        m = resolve_member(v.reg, d["member"]) if officer else v.reg.members.get(v.uid)
        if m is None:
            return JSONResponse({"error": dt.NOT_REGISTERED}, status_code=400)
        try:
            a = await dt.answer(bot, v.reg, c, m, d.get("character") or None, [str(x) for x in (d.get("times") or [])], spec=d.get("spec") or None, by=v.name, officer=officer)
        except RegistryError as e:
            return refused(e)
        n = len(a.times)
        who_ = f"{m.display_name} as {a.character}" if officer and m.display_name != a.character else a.character
        return {"message": f"{who_}: {n} of {len(c.times)} times." if n else f"{who_}: none of the times."}

    async def write(request: Request, key: str, fn, args):
        v, d = await body(request, officer=True)
        c = find(v.reg, key)
        if c is None:
            return gone()
        try:
            await asyncio.to_thread(fn, v.reg, dt.store(bot, v.reg), c, *args(v.reg, d), v.name)
        except RegistryError as e:
            return refused(e)
        await dt.refresh_card(bot, v.reg, c)
        return {"view": await asyncio.to_thread(full, v.reg, c, v.uid)}

    async def plain(request: Request, key: str, do):
        """One write whose arguments need the request (`do(v, c, d)`), answered as `write` answers."""
        v, d = await body(request, officer=True)
        c = find(v.reg, key)
        if c is None:
            return gone()
        try:
            await do(v, c, d)
        except RegistryError as e:
            return refused(e)
        await dt.refresh_card(bot, v.reg, c)
        return {"view": await asyncio.to_thread(full, v.reg, c, v.uid)}

    @app.post("/api/times/{key}/held")
    async def times_held(request: Request, key: str):
        return await write(request, key, tc.set_held, lambda reg, d: ([str(x) for x in (d.get("held") or [])],))

    @app.post("/api/times/{key}/time")
    async def times_time(request: Request, key: str):
        """{add: 'YYYY-MM-DD HH:MM'} or {remove: id}."""
        v, d = await body(request, officer=True)
        c = find(v.reg, key)
        if c is None:
            return gone()
        try:
            if d.get("remove"):
                await asyncio.to_thread(tc.remove_time, v.reg, dt.store(bot, v.reg), c, str(d["remove"]), v.name)
            else:
                await asyncio.to_thread(tc.add_time, v.reg, dt.store(bot, v.reg), c, _when(v.reg, d.get("add")), v.name)
        except RegistryError as e:
            return refused(e)
        await dt.refresh_card(bot, v.reg, c)
        return {"view": await asyncio.to_thread(full, v.reg, c, v.uid)}

    @app.post("/api/times/{key}/move")
    async def times_move(request: Request, key: str):
        """{uid, to, group, index}: `to` a held time id ("" or null = not placed), `group` its group (0-based; absent =
        the first with room), `index` the place in it (absent = the end; a person there is swapped with)."""
        def num(x):
            return int(x) if isinstance(x, int) and not isinstance(x, bool) else None

        async def placed(v, c, d):
            to = d.get("to")
            await asyncio.to_thread(lambda: tc.move(v.reg, dt.store(bot, v.reg), c, int(d.get("uid") or 0), None if to is None else str(to), v.name,
                                                    group=num(d.get("group")), index=num(d.get("index"))))
        return await plain(request, key, placed)

    @app.post("/api/times/{key}/clear")
    async def times_clear(request: Request, key: str):
        """Reset Assignments: everyone back to Not placed."""
        return await write(request, key, tc.clear, lambda reg, d: ())

    @app.post("/api/times/{key}/edit")
    async def times_edit(request: Request, key: str):
        """Edit plan, any of: {name} (empty = the raid's name again), {channels: {sheet_channel, officers_channel,
        loot_log_channel, board_channel}} (every event the plan opens; an empty value = the guild's), {card_channel}
        (the card is posted there and the old one deleted), {closes: 'YYYY-MM-DD HH:MM'} (empty = answers stay open until the
        plan is confirmed). A part left out stays."""
        async def saved(v, c, d):
            await dt.edit_plan(bot, v.reg, c, v.name, name=str(d["name"] or "") if "name" in d else None,
                               channels=d["channels"] if isinstance(d.get("channels"), dict) else None,
                               card=str(d["card_channel"]) if d.get("card_channel") else None,
                               closes=(_when(v.reg, d["closes"]) if d["closes"] else "") if "closes" in d else None)
        return await plain(request, key, saved)

    @app.post("/api/times/{key}/post")
    async def times_post_as(request: Request, key: str):
        """{time, post: "sheet" | "roster"}: what Confirm posts for that held time (timechoice.POSTS)."""
        return await write(request, key, tc.set_post, lambda reg, d: (str(d.get("time") or ""), str(d.get("post") or "")))

    @app.post("/api/times/{key}/ping")
    async def times_ping(request: Request, key: str):
        """{time, on}: whether that Roster time's post pings everyone on the roster."""
        return await write(request, key, tc.set_ping, lambda reg, d: (str(d.get("time") or ""), d.get("on") is True))

    @app.post("/api/times/{key}/channels")
    async def times_channels(request: Request, key: str):
        """{time, channels: {sheet_channel, officers_channel, loot_log_channel, board_channel}}: the channels that
        time's event will use (an empty value = the plan's, else the guild's). Refused as an event's own channels are."""
        from ..registry import SCHEDULE_CHANNELS, channel_value, new_channel_args

        async def saved(v, c, d):
            t = d.get("channels") if isinstance(d.get("channels"), dict) else {}
            own = {k: x for k in SCHEDULE_CHANNELS if (x := channel_value(t.get(k)))}
            own.update(new_channel_args(t))  # a channel the bot makes for that time's event
            check = getattr(bot, "channel_setting_refusal", None)
            if own and check is not None and (why := await check(v.reg, own)):
                raise RegistryError(why)
            await asyncio.to_thread(tc.set_channels, v.reg, dt.store(bot, v.reg), c, str(d.get("time") or ""), own, v.name)
        return await plain(request, key, saved)

    @app.post("/api/times/{key}/fill")
    async def times_fill(request: Request, key: str):
        """Auto-fill: everyone not placed by hand is spread over the held times."""
        return await write(request, key, tc.auto_fill, lambda reg, d: ())

    async def boxed(request: Request, key: str, make, act):
        v, d = await body(request, officer=True)
        c = find(v.reg, key)
        if c is None:
            return gone()
        fresh = make(v.reg, c)
        if d.get("preview") or fresh["verb"] is None:
            return {"box": fresh} if fresh["verb"] else JSONResponse({"error": fresh["sentences"][0], "box": fresh}, status_code=400)
        if d.get("seen") and str(d["seen"]) != fresh["fp"]:
            return JSONResponse({"error": CONFIRM_WORDS["changed"], "box": fresh}, status_code=409)
        try:
            line = await act(bot, v.reg, c, v.name, v.uid, via=v.via)
        except RegistryError as e:
            return JSONResponse({"error": str(e), "box": cq.refusal_box(fresh["title"], str(e))}, status_code=400)
        return {"message": f"{line}.", "events": list(c.events.values())}

    @app.post("/api/times/{key}/confirm")
    async def times_confirm(request: Request, key: str):
        return await boxed(request, key, confirm_box, dt.confirm)

    @app.post("/api/times/{key}/post-now")
    async def times_post_now(request: Request, key: str):
        """{time, preview | seen}: Post this roster now — that held time opens as its event, the plan stays open."""
        try:
            d = await request.json()
        except Exception:  # noqa: BLE001 — an empty body: `boxed` refuses it the usual way
            d = {}
        tid = str((d or {}).get("time") or "")

        def make(reg, c) -> dict:
            from .. import event_view
            from .api_setup import channel_names

            names = channel_names(bot, reg)
            beside = dt.clash(bot, reg, c)[1] if c.state == "open" else {}
            return cq.times_post_now_box(reg, c, tid, lambda cid: event_view.channel_label(names, cid), beside={k: v for k, v in beside.items() if k == tid})

        async def act(bot_, reg, c, by, uid, via="web"):
            return await dt.post_now(bot_, reg, c, tid, by, uid, via=via)
        return await boxed(request, key, make, act)

    @app.post("/api/times/{key}/keep-open")
    async def times_keep_open(request: Request, key: str):
        """{time, on}: whether that Roster time keeps its event's signups open (no lock)."""
        return await write(request, key, tc.set_keep_open, lambda reg, d: (str(d.get("time") or ""), d.get("on") is True))

    @app.post("/api/times/{key}/cancel")
    async def times_cancel(request: Request, key: str):
        return await boxed(request, key, cq.times_cancel_box, dt.cancel)
