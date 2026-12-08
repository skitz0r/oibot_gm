"""The assignments in a thread on the roster post (the owner, 2026-12-08): while a board post is up, the event's
assignments go in a thread started from its first card and are kept current; with no board post nothing is posted; the
messages an earlier version put in the signup sheet's thread are taken down and posted again in the roster post's
thread; a moved post gets them in its new thread; a restart catches up an event changed before it. Nobody is DMed."""
from __future__ import annotations

from test_board_post import (BOARD, BoardBot, _assign, _opened, ids, jobs, one_raid, recorded, scenario, shown,  # noqa: F401
                             thread_partials)
from test_event_channels import threads_archive  # noqa: F401
from test_event_threads import SIGNUP
from test_raid_night import run


def test_with_no_board_post_nothing_is_posted(reg, rs):
    bot = BoardBot(reg, rs)
    reg.config.board_channel_id = None
    ev, ms = one_raid(reg, rs, bot)
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name))
    first = rs.events[ev.key]
    assert not first.jobs_posts and first.jobs_thread_id is None and not first.sheet_thread_id and not bot.dms


def test_posting_the_board_brings_the_assignments_into_its_thread(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.board_settle()
        assert not rs.events[ev.key].jobs_posts, "no board post yet: nothing posted"
        return await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
    scenario(bot, work)
    first = rs.events[ev.key]
    assert first.jobs_thread_id == first.board_posts[0] and len(jobs(bot, rs, ev)) == 1


def test_messages_left_in_the_signup_sheets_thread_move_to_the_roster_thread(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name))
    sheet_thread = run(bot.sheet_thread(reg, rs.events[ev.key]))  # what the 8 Dec version did: one message there
    old = run(sheet_thread.send("old assignments", allowed_mentions=None))
    first = rs.events[ev.key]
    first.jobs_posts, first.jobs_thread_id = [old.id], sheet_thread.id
    rs.save(first, "the 8 Dec layout (test)")
    scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara"))
    first = rs.events[ev.key]
    assert old.id not in sheet_thread.msgs, "taken down from the signup sheet's thread"
    assert first.jobs_thread_id == first.board_posts[0] and "Sunder Armor" in shown(jobs(bot, rs, ev)[0])


def test_removing_the_board_post_takes_the_assignments_down(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        return await bot.remove_board_post(reg, rs, rs.events[ev.key], by="Kara")
    scenario(bot, work)
    assert not rs.events[ev.key].jobs_posts


def test_raid_move_roster_posts_them_again_in_the_new_posts_thread(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    seen = {}

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        seen["thread"], seen["msg"] = rs.events[ev.key].jobs_thread_id, rs.events[ev.key].jobs_posts[0]
        return await bot.move_event(reg, rs, rs.events[ev.key], "roster", by="Kara")
    scenario(bot, work)
    first = rs.events[ev.key]
    assert first.jobs_thread_id == first.board_posts[0] != seen["thread"]
    assert seen["msg"] not in bot.rooms[seen["thread"]].msgs and len(jobs(bot, rs, ev)) == 1


def test_a_restart_catches_up_an_event_changed_before_it(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    scenario(bot, lambda: bot.post_board(reg, rs, ev, by="Kara"))
    from oibot_gm import assignments as asg

    first = rs.events[ev.key]
    asg.apply(reg, first, 0, "row:armor", ms[0].display_name)  # written while no listener ran (before the deploy)
    rs.save(first, "assignments (test)")
    assert not rs.events[ev.key].jobs_posts
    run(bot.boards_restore(reg))
    assert len(jobs(bot, rs, ev)) == 1


def test_an_ended_event_leaves_them_as_they_were(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        await bot.cancel_run(reg, rs, rs.events[ev.key], by="Jon", reason=None, notify=False)
    scenario(bot, work)
    (msg,) = jobs(bot, rs, ev)
    assert "Sunder Armor" in shown(msg) and not getattr(msg, "edits", [])
