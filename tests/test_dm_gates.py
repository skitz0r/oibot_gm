"""Jon, 2026-12-14: no DM goes out about an event unless a switch on its schedule or the event itself allows it, every
such switch starts off, and nobody marked as having left the server is DMed. (An imported signup list put people on a
guild they had never joined; a schedule with no regulars (now raiders) then reminded every main, the ones who left included.)"""
from __future__ import annotations

import asyncio

from conftest import first_slot, mark_raiders
from test_parity_verbs import Bot

from oibot_gm import raidcycle as rc
from oibot_gm.registry import ADHOC_DEFAULTS, RAID_DEFAULTS

RID = "barrow_deeps"
DM_SWITCHES = ("nudge", "open_dm", "confirm", "autofill")


def run(coro):
    return asyncio.run(coro)


def plain_event(reg, rs, **switches):
    """A schedule saved with its night and only the switches named: everything else at its default."""
    reg.set_raid_overrides(RID, {"first_open": "2026-01-01T00:00"}, "t")
    reg.set_schedule("plain", {"kind": "weekly", "slots": "Tue 19:30", "name": "Plain nights", **switches}, "t", raid=RID)
    return rc.open_run(reg, rs, RID, first_slot(reg, RID), by="t", schedule="plain")


def real(reg, n: int, name: str):
    uid = 500_000_000_000_000_000 + n
    reg.add_character(uid, name, name, "Warrior", "Fury", None, True)
    return reg.members[uid]


def test_every_dm_switch_starts_off():
    assert all(RAID_DEFAULTS[k] is False and ADHOC_DEFAULTS[k] is False for k in DM_SWITCHES)
    assert rc.run_settings(RAID_DEFAULTS)["reminders"] == rc.OFF and not rc.run_settings(RAID_DEFAULTS)["open_dm"]


def test_a_schedule_that_never_chose_sends_no_reminder(reg, rs):
    ev = plain_event(reg, rs)
    real(reg, 1, "Kept")
    bot = Bot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    assert ev.nudged == [] and bot.dms == {}


def test_someone_who_left_is_not_expected_nor_dmed(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    stay, gone = real(reg, 1, "Stayer"), real(reg, 2, "Leaver")
    reg.member_left(gone.discord_id)
    pool = [m.discord_id for m, _c in rc.run_pool(reg, ev)]
    assert stay.discord_id in pool and gone.discord_id not in pool
    bot = Bot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    assert stay.discord_id in ev.nudged and gone.discord_id not in ev.nudged
    assert gone.discord_id not in set(bot.dms)


def test_no_dm_reaches_someone_who_left(reg, rs):
    gone = real(reg, 2, "Leaver")
    reg.member_left(gone.discord_id)
    bot = Bot(reg, rs)
    assert run(bot.send_member_dm(reg, gone, "hello")) is False and bot.dms == {}
    reg.member_left(gone.discord_id, left=False)  # back in the server: DMs reach them again
    assert run(bot.send_member_dm(reg, reg.members[gone.discord_id], "hello")) is True


def test_a_raider_who_left_is_not_expected(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    stay, gone = real(reg, 1, "Stayer"), real(reg, 2, "Leaver")
    for m in (stay, gone):
        mark_raiders(reg, m.discord_id)
    reg.member_left(gone.discord_id)
    assert [m.discord_id for m, _c in rc.run_raiders(reg, ev)] == [stay.discord_id]


def test_the_receipt_in_discord_carries_a_native_time(reg, rs):
    ev = plain_event(reg, rs)
    m = real(reg, 1, "Benched")
    rc.set_signup(reg, rs, ev, m, None, "sub")
    unix = int(ev.start.timestamp())
    assert f"<t:{unix}:f>" in rc.answer_receipt(reg, ev, m, stamp=True)
    assert "<t:" not in rc.answer_receipt(reg, ev, m), "the site keeps the guild's words"
