"""Raid team events (Jon, 2026-12-28): a schedule or a one-off with no signup sheet. Every raider is expected unless an
absence covers the day or another event holds them; Post roster fixes the board as it stands and posts it; I'll be there /
Can't make it on that post (silence keeps the seat, a seat given back is theirs again while it is open); the confirmation
reminder by an officer or once by the clock; and a raider who never answered and is left off misses nothing."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from conftest import first_slot, mark_raiders
from test_board_post import (BOARD, BoardBot, _opened, recorded, scenario, shown, site,  # noqa: F401
                             thread_partials)
from test_board_post_surfaces import _open, officer, one_raid  # noqa: F401
from test_event_channels import sched
from test_event_threads import SIGNUP
from test_raid_night import H, run
from test_bench_last import DPS, base_eight, people

from oibot_gm import consequences as cq
from oibot_gm import event_view, schedule_view, teamrun
from oibot_gm import raidcycle as rc
from oibot_gm.board_post import CONFIRM_OFF, CONFIRM_ON
from oibot_gm.registry import RegistryError, team_args
from oibot_gm.web import api_me

BD = "barrow_deeps"
TEAM = {"raid_team": True, "confirm_buttons": True}


def team_event(reg, rs, bot, **fields):
    ms = base_eight(reg) + people(reg, 4, DPS)
    sid = sched(reg)
    reg.set_schedule(sid, {**TEAM, **fields}, "t")
    ev = run(bot.open_run_and_post(reg, rs, BD, first_slot(reg, BD), by="t", schedule=sid))
    return rs.events[ev.key], ms


def place(rs, ev, ms):
    ev.layout = [[m.display_name for m in ms[:5]], [m.display_name for m in ms[5:10]]]
    rs.save(ev, "board (test)")
    return rs.events[ev.key]


def posted(reg, rs, bot, **fields):
    ev, ms = team_event(reg, rs, bot, **fields)
    place(rs, ev, ms)
    scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara"))
    return rs.events[ev.key], ms


def row(ev, m):
    s = ev.signups.get(str(m.discord_id))
    return (s.status, s.source) if s else None


def seats(ev):
    return {rc.player_uid(ev, p) for p in ev.seated()}


def last_post(bot, rs, ev):
    return bot.rooms[BOARD].msgs[rs.events[ev.key].board_posts[-1]]


# ---------------------------------------------------------------- who is expected

def test_every_raider_is_expected_and_no_sheet_goes_up(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    assert ev.message_id is None and not bot.rooms[SIGNUP].sent, "no signup sheet"
    assert not bot.dms and not ev.cards, "no health card and no DM"
    assert {row(ev, m) for m in ms} == {("in", "assumed")}
    assert not rc.auto_lock(reg, ev) and not rc.run_confirms(reg, ev) and not rc.run_first_come(reg, ev)


def test_an_absence_a_seat_elsewhere_and_their_own_answer(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    day = ev.start.astimezone(reg.tz).date().isoformat()
    reg.add_absence(ms[0].discord_id, day, day, "trip", by="t")
    run(bot.after_absence(reg, ms[0], day, day, by="t"))
    ev = rs.events[ev.key]
    assert row(ev, ms[0]) == ("out", "absence")
    # another raid that night whose roster is posted holds ms[1]
    other = rc.open_run(reg, rs, "onyxias_lair", ev.start + timedelta(hours=1), by="t")
    run(bot.set_answer(reg, rs, other, ms[1], "in", None, "x", by_id=ms[1].discord_id))
    other.layout = [[ms[1].display_name]]
    rs.save(other, "board")
    run(bot.lock_run(reg, rs, rs.events[other.key], by="t", fill=False))
    # their own word stands whatever the bot works out
    run(bot.set_answer(reg, rs, ev, ms[2], "out", None, "x", by_id=ms[2].discord_id))
    teamrun.sync(reg, rs, rs.events[ev.key])
    ev = rs.events[ev.key]
    assert row(ev, ms[1]) == ("out", "elsewhere") and "Onyxia" in ev.signups[str(ms[1].discord_id)].note
    assert row(ev, ms[2]) == ("out", "member") and row(ev, ms[3]) == ("in", "assumed")
    a = reg.clear_absence(ms[0].discord_id, day)
    run(bot.after_absence_cleared(reg, ms[0], a))
    assert row(rs.events[ev.key], ms[0]) == ("in", "assumed"), "back among the expected"
    n = len(rs.events[ev.key].log)
    assert teamrun.sync(reg, rs, rs.events[ev.key]) is False and len(rs.events[ev.key].log) == n, "nothing changed: nothing written"


def test_the_raiders_are_who_a_raid_team_expects(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    mark_raiders(reg, ms[0].discord_id)
    teamrun.sync(reg, rs, rs.events[ev.key])
    assert set(rs.events[ev.key].signups) == {str(ms[0].discord_id)}


def test_a_one_off_is_a_raid_team_too(reg, rs):
    bot = BoardBot(reg, rs)
    ms = base_eight(reg)
    ev = run(bot.open_run_and_post(reg, rs, BD, reg.now_local().replace(microsecond=0) + timedelta(days=2, minutes=7), by="t",
                                   raid_team={"raid_team": True, "confirm_remind_hours": 4, "confirm_buttons": True}))
    assert rc.raid_team(reg, ev) and ev.message_id is None and rc.run_kind(reg, ev) == "adhoc"
    assert {row(ev, m) for m in ms} == {("in", "assumed")}
    assert rc.run_weights(reg, ev)["signup_order"] == 0 and teamrun.remind_hours(reg, ev) == 4
    assert team_args({"confirm_buttons": True}) == {}, "a Signups one-off holds none of it"


def test_the_scheduler_opens_it_a_week_ahead_with_no_signup_channel_and_never_locks_it(reg, rs):
    bot = BoardBot(reg, rs)
    reg.config.signup_channel_id = None
    people(reg, 3, DPS)
    sid = sched(reg)
    reg.set_schedule(sid, TEAM, "t")
    assert reg.schedule_def(BD, sid)["signup_lead_hours"] == 168
    run(bot.scheduler_tick_guild(reg))
    ev = next(e for e in rs.live() if e.schedule == sid)
    old, reg.now_local = reg.now_local, lambda: ev.start - timedelta(hours=1)
    try:
        run(bot.scheduler_tick_guild(reg))
    finally:
        reg.now_local = old
    ev = rs.events[ev.key]
    assert ev.state == "open" and not ev.health_posted and not bot.dms


def test_switching_a_schedule_back_to_signups_finds_its_own_timing(reg, rs):
    sid = sched(reg)
    reg.set_schedule(sid, {"lock_hours_before": 30, "auto_lock_fill": True}, "t")
    reg.set_schedule(sid, {"raid_team": True}, "t")
    assert reg.schedule_def(BD, sid)["auto_lock"] is False
    reg.set_schedule(sid, {"raid_team": False}, "t")
    sd = reg.schedule_def(BD, sid)
    assert not sd["raid_team"] and sd["lock_hours_before"] == 30 and sd["auto_lock_fill"] is True


# ---------------------------------------------------------------- Post roster

def test_post_roster_fixes_the_board_as_it_stands_and_carries_the_buttons(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    assert ev.state == "locked" and seats(ev) == {m.discord_id for m in ms[:10]}, "nobody added"
    msg = last_post(bot, rs, ev)
    assert msg.embed.footer.text.startswith("✅ 0 of 10 said they'll be there")
    labels = [i.item.label for i in msg.view.children] if getattr(msg, "view", None) else None
    assert labels in (None, ["I'll be there", "Can't make it"])
    assert not bot.dms
    assert cq.board_post_box(reg, rs, ev, [], BOARD)["title"] == "Update roster post"


def test_nothing_is_locked_when_there_is_nowhere_to_post(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    reg.config.board_channel_id = reg.config.signup_channel_id = None
    with pytest.raises(RegistryError):
        run(bot.post_board(reg, rs, rs.events[ev.key], by="Kara"))
    assert rs.events[ev.key].state == "open"


def test_lock_and_unlock_are_not_verbs_of_a_raid_team(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    assert cq.lock_box(reg, ev, rs)["sentences"] == [cq.LOCK_TEAM]
    assert rc.unlock_refusal(reg, rs, ev) == rc.UNLOCK_TEAM
    with pytest.raises(RegistryError, match="no signup sheet"):
        run(bot.repost_sheet(reg, rs, ev, bot.rooms[SIGNUP]))


# ---------------------------------------------------------------- the two buttons

def press(bot, reg, rs, ev, m, yes):
    return scenario(bot, lambda: bot.team_press(reg, rs, rs.events[ev.key], m, yes, source="sheet"))


def test_post_roster_asks_to_confirm_when_its_box_says_so(reg, rs, officer):
    """Jon, 2026-12-29: the box's tick opens on the event's own setting; a press sets it on the event, never on its
    schedule, and a later press takes the buttons off again."""
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot, confirm_buttons=False)
    place(rs, ev, ms)
    box = lambda: cq.board_post_box(reg, rs, rs.events[ev.key], [], BOARD)  # noqa: E731
    assert box()["confirm"] == {"label": cq.BOARD_CONFIRM, "value": False}
    line = scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara", confirm=True))
    assert CONFIRM_ON in line and rc.confirm_buttons(reg, rs.events[ev.key]) and box()["confirm"]["value"]
    assert last_post(bot, rs, ev).embed.footer.text.startswith("✅ 0 of 10")
    assert not reg.schedule_def(BD, rs.events[ev.key].schedule).get("confirm_buttons"), "the schedule keeps its own"
    line = scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara", confirm=True))
    assert CONFIRM_ON not in line, "nothing changed, nothing said"
    h = _open(reg, rs, bot)
    run(h.press(f"{cq.BOARD_CONFIRM}: Yes"))
    assert rc.confirm_buttons(reg, rs.events[ev.key]), "a flip writes nothing"
    run(h.press("Post"))
    assert CONFIRM_OFF in h.text and not rc.confirm_buttons(reg, rs.events[ev.key])
    assert "✅" not in (last_post(bot, rs, ev).embed.footer.text or "")


def test_a_refused_post_leaves_the_buttons_as_they_were(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot, confirm_buttons=False)
    with pytest.raises(rc.BoardChanged):
        run(bot.post_board(reg, rs, ev, by="Kara", seen="old", fp=lambda f: "new", confirm=True))
    assert not rc.confirm_buttons(reg, rs.events[ev.key])


def test_a_signup_events_box_asks_nobody_to_confirm(reg, rs):
    bot = BoardBot(reg, rs)
    ev, _ms = one_raid(reg, rs, bot)
    assert "confirm" not in cq.board_post_box(reg, rs, rs.events[ev.key], [], BOARD)


def test_ill_be_there_ticks_the_name(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    said = press(bot, reg, rs, ev, ms[0], True)
    assert "You said you'll be there." in said
    msg = last_post(bot, rs, ev)
    assert shown(msg).count("✅") == 1 and msg.embed.footer.text.startswith("✅ 1 of 10")
    with pytest.raises(RegistryError, match="not on this roster"):
        press(bot, reg, rs, ev, ms[10], True)


def test_cant_make_it_after_ill_be_there_opens_the_seat_and_back_again_takes_it(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    press(bot, reg, rs, ev, ms[0], True)
    said = press(bot, reg, rs, ev, ms[0], False)
    ev = rs.events[ev.key]
    assert "Your seat is open" in said and ms[0].discord_id not in seats(ev) and str(ms[0].discord_id) not in ev.confirms
    assert row(ev, ms[0])[0] == "out" and len(ev.callouts) == 1 and not bot.dms
    said = press(bot, reg, rs, ev, ms[0], True)
    ev = rs.events[ev.key]
    assert ms[0].discord_id in seats(ev) and str(ms[0].discord_id) in ev.confirms and "You said you'll be there." in said


def test_a_seat_somebody_took_is_not_taken_back(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    press(bot, reg, rs, ev, ms[0], False)
    ev = rs.events[ev.key]
    rc.seat_player(reg, ev, ev.signups[str(ms[10].discord_id)])
    rs.save(ev, "filled")
    said = press(bot, reg, rs, ev, ms[0], True)
    ev = rs.events[ev.key]
    assert ms[0].discord_id not in seats(ev) and row(ev, ms[0]) == ("in", "member")
    assert "available" in said and "An officer can roster you again." in said


def test_an_officer_taking_the_seat_takes_the_tick(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    press(bot, reg, rs, ev, ms[0], True)
    run(bot.set_answer(reg, rs, rs.events[ev.key], ms[0], "out", None, "Kara", by_id=1, as_officer=True))
    assert not rs.events[ev.key].confirms


# ---------------------------------------------------------------- the reminder

def test_the_reminder_pings_only_who_has_not_answered_once_an_hour(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    press(bot, reg, rs, ev, ms[0], True)
    box = cq.confirm_reminder_box(reg, rs, rs.events[ev.key], lambda c: "#board")
    assert box["sentences"][1] == "It pings the 9 people on the roster who have not answered."
    said = run(bot.remind_unconfirmed(reg, rs, rs.events[ev.key], by="Kara"))
    assert said == "The reminder is posted in #board and pings 9 people." and not bot.dms
    text = bot.rooms[BOARD].sent[-1]["content"]
    assert f"<@{ms[0].discord_id}>" not in text and f"<@{ms[1].discord_id}>" in text
    with pytest.raises(RegistryError, match="next one can go out"):
        run(bot.remind_unconfirmed(reg, rs, rs.events[ev.key], by="Kara"))


@pytest.mark.parametrize("locked_before,sends", [(10, True), (2, False)])
def test_the_clocks_reminder_goes_once_unless_the_roster_went_up_later(reg, rs, locked_before, sends):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot, confirm_remind_hours=4)
    ev.locked_at = (ev.start - timedelta(hours=locked_before)).isoformat()
    rs.save(ev, "t")
    n = len(bot.rooms[BOARD].sent)
    run(bot.team_minute(reg, rs, ev, ev.start - timedelta(hours=5)))
    assert len(bot.rooms[BOARD].sent) == n, "not yet"
    old, reg.now_local = reg.now_local, lambda: ev.start - timedelta(hours=3)
    try:
        for _ in range(3):
            run(bot.team_minute(reg, rs, rs.events[ev.key], ev.start - timedelta(hours=3)))
    finally:
        reg.now_local = old
    assert len(bot.rooms[BOARD].sent) == n + (1 if sends else 0)


def test_refusals_of_the_reminder(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    assert teamrun.remind_refusal(reg, rs, ev) == teamrun.REMIND_NO_POST
    rc.reschedule(reg, rs, ev, timing={"confirm_buttons": False}, by="t")
    assert teamrun.remind_refusal(reg, rs, ev) == teamrun.REMIND_OFF


# ---------------------------------------------------------------- loot attendance and edits

def test_someone_expected_and_left_off_misses_nothing(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = posted(reg, rs, bot)
    ev.state = "done"
    assert reg._attendance_row(ms[11], ev) is None, "never asked, never rostered"
    assert reg._attendance_row(ms[0], ev)["outcome"] == "rostered"


def test_the_roster_posts_settings_change_on_the_event_and_never_on_a_signups_one(reg, rs):
    bot = BoardBot(reg, rs)
    ev, _ = team_event(reg, rs, bot)
    rc.reschedule(reg, rs, ev, timing={"confirm_remind_hours": 6, "roster_ping": True}, by="t")
    t = rc.run_timing(reg, ev)
    assert t["confirm_remind_hours"] == 6 and t["roster_ping"] is True
    assert cq.board_post_box(reg, rs, ev, [], BOARD)["ping"]["value"] is True
    plain = rc.open_run(reg, rs, "onyxias_lair", ev.start + timedelta(days=1), by="t")
    with pytest.raises(RegistryError):
        rc.reschedule(reg, rs, plain, timing={"confirm_buttons": True}, by="t")


# ---------------------------------------------------------------- the site

def test_the_event_page_reads_a_raid_team_event(reg, rs, site):
    ev, ms = team_event(reg, rs, site.bot, confirm_remind_hours=24)
    day = ev.start.astimezone(reg.tz).date().isoformat()
    reg.add_absence(ms[0].discord_id, day, day, "trip", by="t")
    teamrun.sync(reg, rs, rs.events[ev.key])
    place(rs, rs.events[ev.key], ms[1:])
    j = site.c.get(f"/api/event/{ev.key}", headers=H()).json()
    facts = {f["label"]: f["value"] for f in j["details"]}
    assert j["raid_team"] and j["chip"] == "roster not posted" and j["boxes"]["lock"] is None and not j["actions"]["lock"]
    assert facts["Expected"] == "Every raider" and facts["Confirmation buttons"] == "On" and facts["Confirmation reminder"] == "24 hours before"
    assert facts["Roster post"] == "Not posted" and not {"Locks", "Sheet opened", "Signup sheet", "Reminder", "Lock by itself"} & set(facts)
    assert j["signups"]["joined"] == 11 and j["signups"]["guests"] == 0 and [r["uid"] for r in j["signups"]["rows"]["away"]] == [str(ms[0].discord_id)] and not j["signups"]["rows"]["out"]
    assert j["parts"][0]["placed_words"] == "10 of 11 available placed"
    assert j["board_post"]["button"] == "Post roster" and j["board_post"]["remind"] is None
    assert j["edit"]["fields"] == list(event_view.TEAM_EDIT_FIELDS) and set(j["timing"]) >= set(rc.TEAM_EDIT)
    url = f"/api/event/{ev.key}/board"
    b = site.c.post(url, json={"preview": True}, headers=H()).json()["box"]
    r = scenario(site.bot, lambda: asyncio.to_thread(site.c.post, url, json={"seen": b["fp"], "channel": b["channel"]["value"]}, headers=H()))
    assert r.status_code == 200, r.text
    j = site.c.get(f"/api/event/{ev.key}", headers=H()).json()
    facts = {f["label"]: f for f in j["details"]}
    assert j["chip"] == "roster posted" and facts["Confirmed"]["value"] == "0 of 10 said they'll be there" and "/channels/" in facts["Roster post"]["href"]
    assert j["board_post"] == {"button": "Update roster post", "remove": "Remove roster post", "message": "Message the roster", "remind": "Send confirmation reminder"}
    assert j["edit"]["fields"] == list(rc.TEAM_EDIT)
    url = f"/api/run/{ev.key}/remind"
    b = site.c.post(url, json={"preview": True}, headers=H()).json()["box"]
    assert b["title"] == "Send confirmation reminder" and b["verb"]
    assert site.c.post(url, json={"seen": "old"}, headers=H()).status_code == 409
    assert "pings 10 people" in site.c.post(url, json={"seen": b["fp"]}, headers=H()).json()["message"]


def test_a_one_off_opens_as_a_raid_team_from_new_event(reg, rs, site):
    ms = people(reg, 12, DPS)
    start = (reg.now_local() + timedelta(days=3)).replace(hour=18, minute=30, second=0, microsecond=0)
    body = {"when": start.strftime("%Y-%m-%d %H:%M"), "schedule": "", "rosters": 1, "lineup": [], "team": {"confirm_buttons": True, "confirm_remind_hours": 12}}
    p = site.c.post(f"/api/raid/{BD}/open/preview", json=body, headers=H()).json()
    facts = {f["label"]: f["value"] for f in p["facts"]}
    assert facts["Expected"] == "Every raider" and facts["Confirmation reminder"] == "12 hours before" and "One signup sheet" not in facts
    assert facts["Priority"] != "First to join" and not p["notes"]
    r = site.c.post(f"/api/raid/{BD}/open", json=body, headers=H())
    assert r.status_code == 200 and "sheet" not in r.json()["message"], r.text
    ev = rs.events[r.json()["key"]]
    assert rc.raid_team(reg, ev) and teamrun.remind_hours(reg, ev) == 12 and len(ev.by_status("in")) == len(ms) and ev.message_id is None
    body["team"]["confirm_remind_hours"] = "soon"
    assert site.c.post(f"/api/raid/{BD}/open", json=body, headers=H()).status_code == 400


def test_a_members_own_two_answers_on_the_site(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    row_ = lambda m: api_me.me_sheet_row(reg, rs, rs.events[ev.key], m, m.discord_id)  # noqa: E731
    r = row_(ms[0])
    assert r["team"] == {"yes": None, "no": "Can't make it", "consequence": None} and not r["may_answer"] and r["badge"] == "available"
    press(bot, reg, rs, ev, ms[0], False)
    assert row_(ms[0])["team"]["yes"] == "I'll be there" and row_(ms[0])["badge"] == "can't make it"
    press(bot, reg, rs, ev, ms[0], True)
    place(rs, rs.events[ev.key], ms)
    scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara"))
    t = row_(ms[0])["team"]
    assert t["yes"] and t["no"] and t["consequence"] and not row_(ms[0])["may_cant"]
    assert row_(ms[11])["team"]["yes"] is None, "not rostered: nothing to confirm"


def test_the_schedule_page_and_its_boxes_name_no_sheet(reg, rs):
    sid = sched(reg)
    reg.set_schedule(sid, {**TEAM, "confirm_remind_hours": 24}, "t")
    j = schedule_view.schedule_json(reg, rs, sid)
    assert j["raid_team"] and not j["timing"] and {f["label"] for f in j["details"]} >= {"Expected", "Confirmation buttons", "Ping the roster"}
    entry = reg.schedule_entry(sid)
    for b in (cq.schedule_create_box(reg, entry), cq.schedule_save_box(reg, rs, sid, ["raid_team"]), cq.schedule_pause_box(reg, rs, sid),
              cq.schedule_resume_box(reg, rs, sid), *j["boxes"].values()):
        assert not [s for s in b["sentences"] if "sheet" in s.lower()], b
    t, occ = next((t, o) for s, t, o in event_view.coming_nights(reg, rs, reg.now_local()) if s["id"] == sid)
    c = event_view.coming_json(reg, rs, sid, occ, reg.now_local())
    assert c["chip"] == "not open yet" and c["box"]["verb"] == "Open the event" and not [s for s in c["box"]["sentences"] if "sheet" in s]
    assert cq.open_box_for(reg, BD, rc.open_preview(reg, rs, BD, t.isoformat(), sid))["fp"] == c["box"]["fp"], "the open route prints the same box"


def test_plain_text_sets_the_kind_opens_one_and_reminds(reg, rs):
    from oibot_gm import configops as co

    bot = BoardBot(reg, rs)
    sid = sched(reg)
    op = lambda **k: co.ConfigOp(**k)  # noqa: E731
    ops = [op(op="schedule_set", target=sid, field="raid_team", value="true"), op(op="schedule_set", target=sid, field="confirm_remind_hours", value="24")]
    said = " ".join(co.describe(reg, o) for o in ops)
    assert "Raid team" in said and "24 hours before" in said
    for o in ops:
        co.apply(reg, o, "t", True)
    assert reg.schedule_def(BD, sid)["raid_team"] is True
    people(reg, 12, DPS)
    at = (reg.now_local() + timedelta(days=4)).replace(hour=18, minute=30).strftime("%Y-%m-%d %H:%M")
    o = op(op="run_open", target=BD, value=at, path="raid_team, confirm_buttons")
    assert "Raid team event" in co.describe(reg, o) and "sheet" not in co.describe(reg, o)
    assert "sheet" not in run(co.apply_async(reg, o, "Kara", True, bot=bot, by_id=1))
    ev = next(e for e in rs.live() if rc.raid_team(reg, e))
    assert "isn't posted yet" in co.describe(reg, op(op="run_remind", target=ev.key))


def test_a_move_tells_the_rostered_and_nobody_the_bot_only_expected(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = team_event(reg, rs, bot)
    assert rc.answered_ids(rs.events[ev.key]) == []
    place(rs, rs.events[ev.key], ms)
    scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara"))
    assert set(rc.answered_ids(rs.events[ev.key])) == {m.discord_id for m in ms[:10]}
    said = cq.reschedule_consequence(reg, rs, rs.events[ev.key], ev.start + timedelta(hours=1), None)
    assert said[1:] == ["10 people get a notice.", "The roster post shows the new time."]


def test_the_site_says_roster_never_board_and_ticks_who_confirmed(reg, rs, site):
    from oibot_gm import board_post
    bot = site.bot
    ev, ms = posted(reg, rs, bot)
    assert board_post.in_event_words(reg, ev, board_post.BOARD_POSTED).startswith("The roster is posted")
    assert rc.fill_state_text(reg, ev) == "Every seat is filled."
    scenario(bot, lambda: bot.team_press(reg, rs, ev, ms[0], True, source="site"))
    scenario(bot, lambda: bot.team_press(reg, rs, rs.events[ev.key], ms[1], False, source="site"))
    ev = rs.events[ev.key]
    assert rc.fill_state_text(reg, ev) == "1 seat is open. An officer can place someone on the board."
    j = site.c.get(f"/api/event/{ev.key}", headers=H()).json()
    assert j["parts"][0]["sheet"]["ticks"] == [ms[0].display_name]
    assert j["board_post"]["remind"] == teamrun.REMIND
