"""The assignments in the signup sheet's thread (the owner, 2026-12-08: "automatically, kept current"): the first
assignment posts them in the sheet's thread, a change edits the same message, clearing them deletes it, a moved sheet
gets them in its new thread, and nobody is DMed. No board post is needed for any of it."""
from __future__ import annotations

import pytest
from test_board_post import BoardBot, Partial, edits, one_raid, recorded, scenario, shown  # noqa: F401 — fixtures
from test_board_post import _opened  # noqa: F401 — every raid open for signup in the test year
from test_event_channels import ALT_SHEET, threads_archive  # noqa: F401
from test_event_threads import SIGNUP, Thread

from oibot_gm import raidcycle as rc


@pytest.fixture(autouse=True)
def partial_threads(monkeypatch):
    """A fake thread edits and deletes by id, as a Discord thread's partial message does."""
    monkeypatch.setattr(Thread, "edit_error", None, raising=False)
    monkeypatch.setattr(Thread, "gate", None, raising=False)
    monkeypatch.setattr(Thread, "get_partial_message", lambda self, mid: Partial(self, mid), raising=False)
    plain = Thread.send

    async def send(self, content=None, **kw):
        msg = await plain(self, content, **kw)
        msg.embed = kw.get("embed")
        return msg

    monkeypatch.setattr(Thread, "send", send)


def _assign(bot, reg, rs, ev, field, member="", value="", text=""):
    return bot.assign(reg, rs, rs.events[ev.key], 0, field, member, value, text, by="Kara", via="test")


def thread_of(bot, rs, ev):
    first = rs.events[ev.key]
    return bot.rooms[first.jobs_thread_id] if first.jobs_thread_id else None


def setup(reg, rs):
    bot = BoardBot(reg, rs)
    reg.config.board_channel_id = None  # no board post anywhere: the thread alone
    return bot, *one_raid(reg, rs, bot)


def test_the_first_assignment_posts_them_in_the_sheets_thread(reg, rs):
    bot, ev, ms = setup(reg, rs)
    tank = ms[0].display_name
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", tank))
    ev = rs.events[ev.key]
    th = thread_of(bot, rs, ev)
    assert th is not None and th.parent_id == SIGNUP and th.id == ev.message_id == ev.sheet_thread_id
    assert len(ev.jobs_posts) == 1
    assert shown(th.msgs[ev.jobs_posts[0]]).splitlines() == ["Barrow Deeps · Assignments", "", f"Debuffs: Sunder Armor — **{tank}**"]
    assert not ev.board_posts and not bot.dms


def test_nothing_assigned_posts_nothing(reg, rs):
    bot, ev, ms = setup(reg, rs)
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "label", "", "add", "Interrupts"))  # a label with nobody on it
    ev = rs.events[ev.key]
    assert not ev.jobs_posts and ev.jobs_thread_id is None


def test_a_change_edits_the_same_message_and_clearing_deletes_it(reg, rs):
    bot, ev, ms = setup(reg, rs)
    a, b = ms[0].display_name, ms[1].display_name
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", a))
    first = list(rs.events[ev.key].jobs_posts)
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", b))
    th = thread_of(bot, rs, ev)
    assert rs.events[ev.key].jobs_posts == first, "never a new message"
    assert f"Sunder Armor — **{b}**" in shown(th.msgs[first[0]]) and a not in shown(th.msgs[first[0]])
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", b, "off"))
    assert first[0] in th.deleted and not rs.events[ev.key].jobs_posts


def test_a_message_deleted_by_hand_is_posted_again(reg, rs):
    bot, ev, ms = setup(reg, rs)
    a, b = ms[0].display_name, ms[1].display_name
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", a))
    th = thread_of(bot, rs, ev)
    gone = rs.events[ev.key].jobs_posts[0]
    th.msgs.pop(gone)
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", b))
    (now,) = rs.events[ev.key].jobs_posts
    assert now != gone and f"**{b}**" in shown(th.msgs[now])


def test_a_moved_sheet_gets_them_again_in_its_new_thread(reg, rs):
    bot, ev, ms = setup(reg, rs)
    seen = {}

    async def work():  # one loop: the move's board locks are this loop's
        await _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name)
        await bot.board_settle()
        seen["old"] = rs.events[ev.key].jobs_thread_id
        await bot.reschedule_event(reg, rs, rs.events[ev.key], timing={"sheet_channel": str(ALT_SHEET)}, by="Kara")
        if (task := bot.move_finishing(reg, rs.events[ev.key])) is not None:
            await task
    scenario(bot, work)
    ev = rs.events[ev.key]
    th = thread_of(bot, rs, ev)
    assert ev.channel_id == ALT_SHEET and seen["old"] and th.id != seen["old"]
    assert th.parent_id == ALT_SHEET and th.id == ev.message_id and len(ev.jobs_posts) == 1
    assert "Sunder Armor" in shown(th.msgs[ev.jobs_posts[0]])


def test_an_ended_event_leaves_them_as_they_were(reg, rs):
    bot, ev, ms = setup(reg, rs)
    scenario(bot, lambda: _assign(bot, reg, rs, ev, "row:armor", ms[0].display_name))
    th = thread_of(bot, rs, ev)
    n = sum(len(getattr(m, "edits", [])) for m in th.msgs.values())
    ev = rs.events[ev.key]
    ev.state = "cancelled"
    scenario(bot, lambda: _save(rs, ev))
    assert sum(len(getattr(m, "edits", [])) for m in th.msgs.values()) == n and th.msgs


async def _save(rs, ev):
    rs.save(ev, "cancelled (test)")
