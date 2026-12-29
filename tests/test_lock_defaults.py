"""Jon, 2026-12-14: "The default behavior of the lock should be only to cease the ability to sign up. All other things
need to be settings. Fill requests should never DM without specific config on the schedule and event."

A schedule or a one-off that never chose them holds Fill empty seats from people who joined, Ask everyone rostered to confirm and Automated Fill
Requests OFF (registry.RAID_DEFAULTS / ADHOC_DEFAULTS). Its clock lock rosters exactly the board, even an empty one,
asks nobody to confirm and sends no fill request. The suite's own schedules (conftest.SWITCHES_ON) choose them on."""
from __future__ import annotations

from datetime import timedelta

from conftest import first_slot, join
from test_bench_last import base_eight
from test_raid_night import NightBot, run

from oibot_gm import raidcycle as rc
from oibot_gm.registry import ADHOC_DEFAULTS, RAID_DEFAULTS

RID = "barrow_deeps"
EXTRAS = ("auto_lock_fill", "confirm", "autofill")


def plain_schedule_event(reg, rs):
    """A schedule saved with nothing but its night: every switch at its default."""
    reg.set_schedule("plain", {"kind": "weekly", "slots": "Tue 19:30", "name": "Plain nights"}, "t", raid=RID)
    return rc.open_run(reg, rs, RID, first_slot(reg, RID), by="t", schedule="plain")


def test_the_extras_are_off_by_default():
    assert all(RAID_DEFAULTS[k] is False and ADHOC_DEFAULTS[k] is False for k in EXTRAS)
    assert RAID_DEFAULTS["auto_lock"] is True and ADHOC_DEFAULTS["auto_lock"] is True, "the lock itself still comes"


def test_a_schedule_and_a_one_off_that_never_chose_hold_them_off(reg, rs):
    ev = plain_schedule_event(reg, rs)
    team = rc.run_team(reg, ev)
    assert rc.auto_lock(reg, ev) and not rc.auto_lock_fill(reg, ev)
    assert not rc.run_confirms(reg, ev) and not rc.team_setting(team, "autofill")
    start = (reg.now_local() + timedelta(days=4)).replace(hour=13, minute=15, second=0, microsecond=0)
    one = rc.open_run(reg, rs, RID, start, by="t", schedule=rc.ADHOC_SCHEDULE)
    assert not rc.auto_lock_fill(reg, one) and not rc.run_confirms(reg, one)
    assert not rc.team_setting(rc.run_team(reg, one), "autofill")


def test_the_clocks_lock_only_closes_signups(reg, rs, monkeypatch):
    bot = NightBot(reg, rs)
    ev = plain_schedule_event(reg, rs)
    ms = base_eight(reg)
    join(reg, rs, ev, ms)
    ev = rs.events[ev.key]
    ev.layout = [[m.display_name for m in ms[:3]]]
    rs.save(ev, "board (test)")
    at = ev.start - timedelta(hours=rc.team_setting(rc.run_team(reg, ev), "cutoff_hard_hours")) + timedelta(minutes=1)
    monkeypatch.setattr(reg, "now_local", lambda: at)
    run(bot.scheduler_tick_guild(reg))
    ev = rs.events[ev.key]
    assert ev.state == "locked" and ev.lock_fill is False and len(ev.all_rosters) == 1
    assert {p.signup_name for p in ev.seated()} == {m.display_name for m in ms[:3]}, "exactly the board, nobody added"
    assert ev.confirm_by is None and not ev.fill_asks, "nobody asked to confirm, no fill request"
    assert not bot.dms, "nobody is DMed"
    run(bot.scheduler_tick_guild(reg))  # the next minute: open seats, but no fill requests go out
    assert not rs.events[ev.key].fill_asks and not bot.dms


def test_the_clocks_lock_of_an_empty_board_locks_it_empty(reg, rs, monkeypatch):
    bot = NightBot(reg, rs)
    ev = plain_schedule_event(reg, rs)
    join(reg, rs, ev, base_eight(reg))
    ev = rs.events[ev.key]
    at = ev.start - timedelta(hours=rc.team_setting(rc.run_team(reg, ev), "cutoff_hard_hours")) + timedelta(minutes=1)
    monkeypatch.setattr(reg, "now_local", lambda: at)
    run(bot.scheduler_tick_guild(reg))
    ev = rs.events[ev.key]
    assert ev.state == "locked" and not ev.seated() and not ev.lock_error and not bot.dms


def test_the_start_turns_the_extras_off_everywhere_once(reg, rs):
    """Jon picked "Turn off everywhere": the first start after the change turns them off on every schedule and live
    event; a later start leaves a switch an officer turned back on."""
    from conftest import weekly

    sid = weekly(reg)  # the suite's schedules hold the extras on, as the guild's saved ones do
    ev = rc.open_run(reg, rs, RID, first_slot(reg, RID), by="t", schedule=sid)
    assert rc.run_confirms(reg, ev) and rc.team_setting(rc.run_team(reg, ev), "autofill")
    changed = rc.reset_lock_extras(reg, rs)
    assert sid in changed and ev.key in changed and reg.config.lock_extras_reset
    sd = reg.schedule_def(RID, sid)
    assert not any(sd[k] for k in rc.LOCK_EXTRAS)
    team = rc.run_team(reg, ev)
    assert not rc.auto_lock_fill(reg, ev) and not rc.run_confirms(reg, ev) and not rc.team_setting(team, "autofill")
    reg.set_schedule(sid, {"autofill": True}, "t")  # an officer turns one back on
    assert rc.reset_lock_extras(reg, rs) == [] and reg.schedule_def(RID, sid)["autofill"] is True, "once only"
