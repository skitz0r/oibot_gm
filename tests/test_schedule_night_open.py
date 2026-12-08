"""Two events on one night (the final fix wave of §5.67 phase 4). open_schedule only looked OPEN_HORIZON_DAYS ahead, so
a schedule's night further out opened as a one-off with no schedule stamp, and when the schedule's own sheet came due
the scheduler opened a SECOND run at the same minute and posted a second sheet. Now: a schedule's night is that
schedule's whatever the distance; since the owner's tweaks (2026-11-24, A) it opens by hand however far ahead it is, as
that schedule's run, and the schedule never opens it again. Since the owner's warn-don't-block decision (2026-12-08), a
one-off asked on such a night (or a pickup template's event) opens BESIDE that night's event with a warning
(rc.open_beside) on every surface, and the scheduler opens its night beside a one-off already there, with one ops info
line naming both."""
from __future__ import annotations

import asyncio
from datetime import timedelta

from conftest import weekly
from test_event_identity import _scheduler
from test_flows_raid import channel, harness, officer  # noqa: F401 — the wizard fixtures
from test_raid_night import H, web_bot  # noqa: F401 — the routes' fixture

from oibot_gm import configops
from oibot_gm import raidcycle as rc
from oibot_gm.configops import ConfigOp
from oibot_gm.wizard import FLOWS

RID = "barrow_deeps"
OPENED = {"first_open": "2026-01-01T00:00"}


def run(coro):
    return asyncio.run(coro)


def nights(reg):
    """A weekly schedule whose night 22 days out (past the open horizon) and 8 days out (inside it) are both its own."""
    reg.set_raid_overrides(RID, OPENED, "t")
    far = (reg.now_local() + timedelta(days=22)).replace(hour=19, minute=30, second=0, microsecond=0)
    sid = weekly(reg, RID, far.strftime("%a %H:%M"))
    return sid, far, far - timedelta(days=14)


def test_a_schedule_night_past_the_horizon_is_still_that_schedules(reg):
    sid, far, _near = nights(reg)
    assert far - reg.now_local() > timedelta(days=rc.OPEN_HORIZON_DAYS)
    assert rc.open_schedule(reg, RID, far, None) == sid
    assert rc.which_run(reg, RID, far)["kind"] == "scheduled"
    assert rc.open_schedule(reg, RID, far + timedelta(hours=1), None) == rc.ADHOC_SCHEDULE, "any other time is a one-off"


def test_the_site_opens_a_far_night_as_the_schedules_and_an_ad_hoc_beside_a_schedule_night(reg, rs, web_bot):
    sid, far, near = nights(reg)
    c = web_bot.c
    p = c.post(f"/api/raid/{RID}/open/preview", json={"start": far.isoformat()}, headers=H()).json()
    assert p["schedule"] == sid and p["refusal"] is None, "no horizon: a night weeks ahead opens"
    warn = rc.NIGHT_BESIDE_ONE_OFF.format(name="Raid nights")
    p = c.post(f"/api/raid/{RID}/open/preview", json={"start": near.isoformat(), "schedule": "adhoc"}, headers=H()).json()
    assert p["refusal"] is None and p["beside"] == warn and not p["exists"]
    r = c.post(f"/api/raid/{RID}/open", json={"start": (near).isoformat(), "schedule": "adhoc"}, headers=H())
    assert r.status_code == 200, r.text
    beside = rs.events[r.json()["key"]]
    assert beside.schedule in (None, rc.ADHOC_SCHEDULE) and beside.occurrence is None, "a one-off beside the night, not the night"
    ok = c.post(f"/api/raid/{RID}/open", json={"start": far.isoformat()}, headers=H())
    assert ok.status_code == 200, ok.text
    assert rs.events[ok.json()["key"]].occurrence == rc.occurrence_stamp(reg, far) and rs.events[ok.json()["key"]].schedule == sid
    ok = c.post(f"/api/raid/{RID}/open", json={"start": (near + timedelta(hours=1)).isoformat(), "schedule": "adhoc"}, headers=H())
    assert ok.status_code == 200, ok.text
    assert rs.events[ok.json()["key"]].schedule in (None, rc.ADHOC_SCHEDULE), "a time that is not a schedule's night still opens"
    ok = c.post(f"/api/raid/{RID}/open", json={"start": near.isoformat()}, headers=H())
    assert ok.status_code == 200 and rs.events[ok.json()["key"]].occurrence == rc.occurrence_stamp(reg, near), "its own night opens beside"
    assert ok.json()["key"] != beside.key and len(rc.lives_at(rs, RID, near)) == 2


def test_the_new_event_page_opens_a_one_off_beside_an_event_already_open(reg, rs, web_bot):
    """New event at a minute a live one-off already holds: no 'already open' refusal; the preview answers as a one-off
    beside it (OPEN_BESIDE in `warnings`), and Open with beside: true makes a second event."""
    reg.set_raid_overrides(RID, OPENED, "t")
    at = (reg.now_local() + timedelta(days=3)).replace(hour=21, minute=15, second=0, microsecond=0)
    first = rc.open_run(reg, rs, RID, at, by="t", schedule=rc.ADHOC_SCHEDULE)
    c = web_bot.c
    p = c.post(f"/api/raid/{RID}/open/preview", json={"start": at.isoformat(), "schedule": "adhoc", "lineup": []}, headers=H()).json()
    warn = rc.OPEN_BESIDE.format(other="Another Barrow Deeps event")
    assert p["refusal_box"] is None and p["warnings"] == [warn] and p["beside"] == warn, p
    assert len(warn.split()) <= 20
    assert p["links"] == [{"text": "Another Barrow Deeps event", "to": f"/events/{first.key}", "card": None}], "the other event is a link to its page"
    plain = c.post(f"/api/raid/{RID}/open", json={"start": at.isoformat(), "schedule": "adhoc"}, headers=H())
    assert plain.json()["key"] == first.key, "without beside, Open still points at the event there (plain text and MCP)"
    r = c.post(f"/api/raid/{RID}/open", json={"start": at.isoformat(), "schedule": "adhoc", "beside": True}, headers=H())
    assert r.status_code == 200 and r.json()["key"] != first.key and len(rc.lives_at(rs, RID, at)) == 2


def test_plain_text_opens_a_far_night_and_an_ad_hoc_beside_a_schedule_night(reg, rs):
    _sid, far, near = nights(reg)
    far_op = ConfigOp(op="run_open", target=RID, value=far.strftime("%Y-%m-%d %H:%M"))
    adhoc_op = ConfigOp(op="run_open", target=RID, field="adhoc", value=near.strftime("%Y-%m-%d %H:%M"))
    assert "too far ahead" not in configops.describe(reg, far_op)
    assert rc.NIGHT_BESIDE_ONE_OFF.format(name="Raid nights") in configops.describe(reg, adhoc_op)
    from test_raid_night import NightBot

    bot = NightBot(reg, rs)
    run(configops.apply_async(reg, adhoc_op, "Jon", True, bot=bot))
    assert [e.occurrence for e in rs.events.values()] == [None], "a one-off beside the night"
    run(configops.apply_async(reg, far_op, "Jon", True, bot=bot))
    assert sorted(str(e.occurrence) for e in rs.events.values()) == sorted(["None", rc.occurrence_stamp(reg, far)])


def test_discord_warns_on_a_pickup_template_on_a_schedule_night_and_offers_a_far_one(reg, rs, officer, channel):  # noqa: F811
    _sid, far, near = nights(reg)
    reg.set_schedule("pug", {"kind": "pickup", "name": "Pickup"}, "t", raid=RID)
    h, bot = harness(reg, rs)

    async def go():
        await FLOWS["raid_open"](h.command(), reg)
        await h.pick("Pick the raid", RID)
        await h.press("One-off event")
        await h.press("Pickup — pick a time")
        await h.submit(h.modal, day=near.date().isoformat(), hour=str(near.hour), minute=str(near.minute))
        assert rc.NIGHT_BESIDE_ONE_OFF.format(name="Raid nights") in h.text
        assert "Open" in h.buttons(), "a warning: Open stays"
        await h.press("Change")
        await h.press("One-off event")
        await h.press("Own settings — pick a day and time")
        assert far.date().isoformat() in [o.value for o in h.modal._items["day"].options]
        await h.submit(h.modal, day=far.date().isoformat(), hour=str(far.hour), minute=str(far.minute))
        assert "The sheet opens now" in h.text, "a one-off at a schedule's night is that schedule's run: box 11"
        assert "too far ahead" not in h.text and "Open the sheet" in h.buttons(), "no horizon: the far night offers Open"
    run(go())
    assert not rs.events


def test_the_scheduler_opens_its_night_beside_a_one_off_already_there(reg, rs, monkeypatch):
    """The reviewer's dupprobe, then the owner's warn-don't-block decision (2026-12-08): a one-off on a schedule's night,
    then the schedule's sheet comes due. The night opens beside it, once, and ops hears one info line naming both."""
    sid, far, _near = nights(reg)
    one_off = rc.open_run(reg, rs, RID, far, by="t", schedule=rc.ADHOC_SCHEDULE)
    assert one_off.occurrence is None, "the premise: an unstamped one-off on the night"
    bot, opened = _scheduler(reg, rs)
    infos: list[str] = []

    async def emit(cfg, level, text, *a, **k):
        if level == "info":
            infos.append(text)
    monkeypatch.setattr(bot.ops, "emit", emit)
    # before it opens, an open by hand of the night says the same: a warning, never a refusal
    assert rc.open_refusal(reg, rs, RID, far, None) is None
    assert rc.open_beside(reg, rs, RID, far, None) == rc.NIGHT_BESIDE.format(other="A one-off Barrow Deeps event", name="Raid nights")
    lead = float(reg.schedule_def(RID, sid)["signup_lead_hours"])
    due = far - timedelta(hours=lead) + timedelta(minutes=5)
    monkeypatch.setattr(reg, "now_local", lambda: due)
    run(bot.scheduler_tick_guild(reg))
    run(bot.scheduler_tick_guild(reg))
    at = [e for e in rs.live() if e.start == far]
    assert len(opened) == 1 and len(at) == 2, "the night opened once, beside the one-off"
    assert rs.events[opened[0]].occurrence == rc.occurrence_stamp(reg, far)
    night = [w for w in infos if "beside" in w and "opened its night" in w]
    assert len(night) == 1, infos
    assert night[0].startswith("Raid nights") and one_off.key not in night[0]


def test_two_schedules_at_one_minute_both_open_through_the_scheduler(reg, rs, monkeypatch):
    """Two schedules of one raid at the same minute are two runs by design, and the scheduler opens both with no
    warning."""
    sid, far, _near = nights(reg)
    weekly(reg, RID, far.strftime("%a %H:%M"), sid="alt")
    bot, opened = _scheduler(reg, rs)
    warns: list[str] = []

    async def emit(cfg, level, text, *a, **k):
        if level == "warn":
            warns.append(text)
    monkeypatch.setattr(bot.ops, "emit", emit)
    lead = float(reg.schedule_def(RID, sid)["signup_lead_hours"])
    monkeypatch.setattr(reg, "now_local", lambda: far - timedelta(hours=lead) + timedelta(minutes=5))
    run(bot.scheduler_tick_guild(reg))
    at = [rs.events[k] for k in opened if rs.events[k].start == far]
    assert sorted(e.schedule for e in at) == sorted([sid, "alt"]) and not [w for w in warns if "did not open its night" in w]


def test_a_one_off_under_a_newer_schedule_run_at_the_minute_is_still_named(reg, rs, monkeypatch):
    """The re-review: live_at answers only the NEWEST live run at a minute, so a one-off sitting under a newer
    schedule-stamped run there was missed. Every live run at the minute is read: the night's warning names it, and the
    night opens beside both."""
    sid, far, _near = nights(reg)
    weekly(reg, RID, far.strftime("%a %H:%M"), sid="alt")
    one_off = rc.open_run(reg, rs, RID, far, by="t", schedule=rc.ADHOC_SCHEDULE)  # made before the fix
    one_off.created_at = "2026-11-01T00:00:00+00:00"  # and earlier than the schedule run below (one second can hold both)
    rs.save(one_off, "older")
    alt = rc.open_run(reg, rs, RID, far, by="t", schedule="alt")  # newer, stamped, same minute
    assert rc.live_at(rs, RID, far) is alt, "the premise: the newest hides the one-off"
    assert rc.one_off_at(rs, RID, far) is one_off
    assert rc.open_refusal(reg, rs, RID, far, sid) is None
    assert rc.open_beside(reg, rs, RID, far, sid) == rc.NIGHT_BESIDE.format(other="A one-off Barrow Deeps event", name="Raid nights")
    bot, opened = _scheduler(reg, rs)
    infos: list[str] = []

    async def emit(cfg, level, text, *a, **k):
        if level == "info":
            infos.append(text)
    monkeypatch.setattr(bot.ops, "emit", emit)
    lead = float(reg.schedule_def(RID, sid)["signup_lead_hours"])
    monkeypatch.setattr(reg, "now_local", lambda: far - timedelta(hours=lead) + timedelta(minutes=5))
    run(bot.scheduler_tick_guild(reg))
    assert len(opened) == 1 and len([e for e in rs.live() if e.start == far]) == 3, "the night opened beside both"
    assert len([w for w in infos if "opened its night" in w and w.startswith("Raid nights")]) == 1, infos


def test_a_warning_names_a_schedule_by_its_name_never_its_id(reg, rs):
    """The re-review: an unnamed schedule's sentence fell back to its id. registry.schedule_name reads it: its kind."""
    reg.set_raid_overrides(RID, OPENED, "t")
    near = (reg.now_local() + timedelta(days=8)).replace(hour=19, minute=30, second=0, microsecond=0)
    reg.set_schedule("zq7", {"kind": "weekly", "slots": near.strftime("%a %H:%M")}, "t", raid=RID)
    said = rc.open_beside(reg, rs, RID, near, rc.ADHOC_SCHEDULE)
    assert said and "zq7" not in said and said.startswith("This time is a night of "), said
    rc.open_run(reg, rs, RID, near, by="t", schedule=rc.ADHOC_SCHEDULE)
    said = rc.open_beside(reg, rs, RID, near, None)
    assert said and "zq7" not in said and "event opens beside it" in said, said


def test_a_night_opened_six_weeks_early_is_never_opened_again_by_the_schedule(reg, rs, monkeypatch):
    """The owner's tweak A: Open the sheet now works however far ahead the night is. The occurrence lookup keeps the
    schedule from opening that night a second time when its own sheet time comes; the run's timing is its own start's."""
    reg.set_raid_overrides(RID, OPENED, "t")
    far = (reg.now_local() + timedelta(days=42)).replace(hour=19, minute=30, second=0, microsecond=0)
    sid = weekly(reg, RID, far.strftime("%a %H:%M"))
    assert rc.open_refusal(reg, rs, RID, far, sid) is None and rc.open_row_refusal(reg, rs, RID, far, sid, far) is None
    bot, opened = _scheduler(reg, rs)
    ev = run(bot.open_run_and_post(reg, rs, RID, far, by="t", schedule=sid))
    assert ev.occurrence == rc.occurrence_stamp(reg, far) and ev.schedule == sid
    team = rc.run_team(reg, ev)
    sd = reg.schedule_def(RID, sid)
    assert team["cutoff_hard_hours"] == float(sd["lock_hours_before"]), "the lock is counted from the event's own start"
    sheets = len(bot.signup.sent)
    lead = float(sd["signup_lead_hours"])
    for at in (far - timedelta(hours=lead) + timedelta(minutes=1), far - timedelta(hours=lead) + timedelta(minutes=30)):
        monkeypatch.setattr(reg, "now_local", lambda at=at: at)
        run(bot.scheduler_tick_guild(reg))
    assert [k for k in opened if k != ev.key] == [] and [e.key for e in rs.live() if e.start == far] == [ev.key], "one run that night"
    assert len(bot.signup.sent) == sheets, "no second sheet"


def test_a_beside_warning_links_the_other_event_to_its_card_in_discord(reg, rs):
    """The warning names the other event once; Discord turns those words into a masked link to its posted card, and a
    confirm box carries the link for the site."""
    from oibot_gm import consequences as cq
    from oibot_gm.wizard import box_text, linked

    reg.set_raid_overrides(RID, OPENED, "t")
    at = (reg.now_local() + timedelta(days=3)).replace(hour=21, minute=15, second=0, microsecond=0)
    first = rc.open_run(reg, rs, RID, at, by="t", schedule=rc.ADHOC_SCHEDULE)
    first.channel_id, first.message_id = 11, 22
    warn = rc.open_beside(reg, rs, RID, at, rc.ADHOC_SCHEDULE, beside=True)
    card = f"https://discord.com/channels/{reg.config.discord_guild_id}/11/22"
    assert linked(warn) == warn.replace("Another Barrow Deeps event", f"[Another Barrow Deeps event]({card})")
    b = cq.box("Open?", ["It opens."], "Open", diff=[warn])
    assert b["links"] == [{"text": "Another Barrow Deeps event", "to": f"/events/{first.key}", "card": card}]
    assert f"]({card})" in box_text(b)
