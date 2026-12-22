"""The assignments in a thread on the roster post (the owner, 2026-12-08): while a board post is up, the event's
assignments go in a thread started from its first card and are kept current; with no board post nothing is posted; the
messages an earlier version put in the signup sheet's thread are taken down and posted again in the roster post's
thread; a moved post gets them in its new thread; a restart catches up an event changed before it. Everyone with an assignment is pinged there once. Nobody is DMed."""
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


# ---------------------------------------------------------------- the ping (Jon, 2026-12-21)

class PingBot(BoardBot):
    JOBS_PING_S = 0.0

    async def board_settle(self, rounds: int = 20) -> None:
        import asyncio

        for _ in range(5):
            await super().board_settle(rounds)
            await asyncio.sleep(0.01)
            await asyncio.gather(*self.__dict__.get("_finishing", set()))


def pings(bot, rs, ev) -> list[tuple[str, list[int]]]:
    """(the words, who Discord may notify) of each message with words in the roster post's thread."""
    th = bot.rooms[rs.events[ev.key].jobs_thread_id]
    return [(c["content"], [u.id for u in c["allowed_mentions"].users]) for c in th.sent if c.get("content")]


def test_posting_the_board_pings_everyone_with_an_assignment_once(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await _assign(bot, reg, rs, ev, "label", "", "add", "Kite")
        for m in ms[:2]:
            await _assign(bot, reg, rs, ev, "label", m.display_name, "on", "Kite")
        await bot.board_settle()
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        await _assign(bot, reg, rs, ev, "label", ms[0].display_name, "off", "Kite")  # a changed assignment
    scenario(bot, work)
    ((text, who),) = pings(bot, rs, ev)
    assert who == [ms[0].discord_id, ms[1].discord_id] and all(f"<@{u}>" in text for u in who)
    assert text.startswith("You have assignments in Barrow Deeps: <@") and not bot.dms


def test_someone_assigned_later_gets_their_own_ping(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        await _assign(bot, reg, rs, ev, "label", "", "add", "Kite")
        await _assign(bot, reg, rs, ev, "label", ms[1].display_name, "on", "Kite")
    scenario(bot, work)
    assert [who for _, who in pings(bot, rs, ev)] == [[ms[0].discord_id], [ms[1].discord_id]]


def test_a_burst_of_assignments_waits_for_the_quiet_time_and_a_slip_pings_nobody(reg, rs):
    bot = BoardBot(reg, rs)  # the real quiet time: nothing goes out within the test
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await _assign(bot, reg, rs, ev, "label", "", "add", "Kite")
        await _assign(bot, reg, rs, ev, "label", ms[1].display_name, "on", "Kite")
        await bot.board_settle()
        assert bot._jobs_ping_timers and not pings(bot, rs, ev)
        await _assign(bot, reg, rs, ev, "label", ms[1].display_name, "off", "Kite")
        await bot.board_settle()
        assert not bot._jobs_ping_timers
    scenario(bot, work)


def test_assignments_posted_before_the_ping_existed_ping_only_newcomers(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    bot.JOBS_PING_S = 60.0

    async def before():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
    scenario(bot, before)
    first = rs.events[ev.key]
    first.jobs_pinged = None
    rs.save(first, "as an older version left it (test)")
    bot.JOBS_PING_S = 0.0

    async def after():
        await bot.boards_restore(reg)
        await bot.board_settle()
        assert not pings(bot, rs, ev)
        await _assign(bot, reg, rs, ev, "label", "", "add", "Kite")
        await _assign(bot, reg, rs, ev, "label", ms[1].display_name, "on", "Kite")
    scenario(bot, after)
    assert [who for _, who in pings(bot, rs, ev)] == [[ms[1].discord_id]]


def test_a_moved_post_pings_nobody_again_and_a_new_post_does(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        await bot.move_event(reg, rs, rs.events[ev.key], "roster", by="Kara")
        await bot.board_settle()
        assert not pings(bot, rs, ev)
        await bot.remove_board_post(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
    scenario(bot, work)
    assert [who for _, who in pings(bot, rs, ev)] == [[ms[0].discord_id]]


def test_a_test_run_pings_nobody(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    first = rs.events[ev.key]
    first.test = True
    rs.save(first, "a test run (test)")

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.post_board(reg, rs, rs.events[ev.key], by="Kara")
    scenario(bot, work)
    assert len(jobs(bot, rs, ev)) == 1 and not pings(bot, rs, ev)
