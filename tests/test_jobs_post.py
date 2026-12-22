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
    """(the words above the card, who Discord notifies) of each message in the roster post's thread that notifies anyone."""
    th = bot.rooms[rs.events[ev.key].jobs_thread_id]
    return [(c["content"], [u.id for u in c["allowed_mentions"].users]) for c in th.sent if c["allowed_mentions"].users]


async def _post(bot, reg, rs, ev, tick=True) -> str:
    said = await bot.post_board(reg, rs, rs.events[ev.key], by="Kara", ping_jobs=tick)
    await bot.board_settle()
    return said


async def _kite(bot, reg, rs, ev, *who) -> None:
    await _assign(bot, reg, rs, ev, "label", "", "add", "Kite")
    for m in who:
        await _assign(bot, reg, rs, ev, "label", m.display_name, "on", "Kite")


def test_the_ticked_post_pings_everyone_with_an_assignment_in_the_card_itself(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await _kite(bot, reg, rs, ev, ms[0], ms[1])
        await bot.board_settle()
        said = await _post(bot, reg, rs, ev)
        await _assign(bot, reg, rs, ev, "label", ms[0].display_name, "off", "Kite")  # a changed assignment
        return said
    assert "2 people with an assignment are pinged in the roster thread." in scenario(bot, work)
    ((text, who),) = pings(bot, rs, ev)
    assert who == [ms[0].discord_id, ms[1].discord_id] and text == " ".join(f"<@{u}>" for u in who) and not bot.dms
    (msg,) = jobs(bot, rs, ev)
    assert "Sunder Armor" in shown(msg), "the ping is above the card, in the same message"
    assert list(bot.rooms[rs.events[ev.key].jobs_thread_id].msgs) == [msg.id]


def test_not_ticked_pings_nobody_then_or_later(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await _post(bot, reg, rs, ev, False)
        await _kite(bot, reg, rs, ev, ms[1])
    scenario(bot, work)
    assert len(jobs(bot, rs, ev)) == 1 and not pings(bot, rs, ev)


def test_ticking_it_on_a_post_that_is_up_pings_everyone_again(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        for tick in (False, True, False, True):
            await _post(bot, reg, rs, ev, tick)
    scenario(bot, work)
    assert [who for _, who in pings(bot, rs, ev)] == [[ms[0].discord_id]] * 2
    assert rs.events[ev.key].jobs_ping and len(jobs(bot, rs, ev)) == 1


def test_someone_assigned_later_is_the_only_one_pinged(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await _post(bot, reg, rs, ev)
        await _kite(bot, reg, rs, ev, ms[1])
    scenario(bot, work)
    said = pings(bot, rs, ev)
    assert [who for _, who in said] == [[ms[0].discord_id], [ms[1].discord_id]]
    assert said[1][0] == f"<@{ms[0].discord_id}> <@{ms[1].discord_id}>", "everyone is named, only the new one notified"
    assert len(bot.rooms[rs.events[ev.key].jobs_thread_id].msgs) == 1


def test_a_burst_of_assignments_waits_for_the_quiet_time_and_a_slip_pings_nobody(reg, rs):
    bot = BoardBot(reg, rs)  # the real quiet time: nothing goes out within the test
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        assert "Nobody has an assignment yet" in await _post(bot, reg, rs, ev)
        await _kite(bot, reg, rs, ev, ms[1])
        await bot.board_settle()
        assert bot._jobs_ping_timers and not pings(bot, rs, ev)
        await _assign(bot, reg, rs, ev, "label", ms[1].display_name, "off", "Kite")
        await bot.board_settle()
        assert not bot._jobs_ping_timers
    scenario(bot, work)


def test_a_ping_discord_refuses_leaves_the_card_up(reg, rs, monkeypatch):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await _post(bot, reg, rs, ev, False)
        before = list(rs.events[ev.key].jobs_posts)

        async def refuse(self, content=None, **kw):
            raise RuntimeError("refused")
        with monkeypatch.context() as m:
            m.setattr(type(bot.rooms[rs.events[ev.key].jobs_thread_id]), "send", refuse)
            assert "couldn't ping the people with an assignment" in await _post(bot, reg, rs, ev)
        assert rs.events[ev.key].jobs_posts == before and len(jobs(bot, rs, ev)) == 1 and not rs.events[ev.key].jobs_pinged
        assert await bot.ping_jobs(reg, rs, ev.key) == 1
    scenario(bot, work)


def test_a_moved_post_pings_nobody_again_and_a_new_post_does(reg, rs):
    bot = PingBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)

    async def work():
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await _post(bot, reg, rs, ev)
        await bot.move_event(reg, rs, rs.events[ev.key], "roster", by="Kara")
        await bot.board_settle()
        assert not pings(bot, rs, ev)
        await bot.remove_board_post(reg, rs, rs.events[ev.key], by="Kara")
        await bot.board_settle()
        await _post(bot, reg, rs, ev)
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
        return await _post(bot, reg, rs, ev)
    assert "This is a test event" in scenario(bot, work)
    assert len(jobs(bot, rs, ev)) == 1 and not pings(bot, rs, ev)
