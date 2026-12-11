"""/raid move (the owner, 2026-12-08 — Raid Helper's /move): an officer picks the signup sheet or the roster (the board
post) and it goes up again as the newest message in its channel, the old one deleted; with a channel it moves there.
A roster with no board post yet is posted. Nobody is told, and no button on any card carries it."""
from __future__ import annotations

import pytest
from test_board_post import BOARD, ALT_BOARD, BoardBot, ids, one_raid, recorded, scenario, shown, _opened  # noqa: F401
from test_event_channels import ALT_SHEET
from test_event_threads import SIGNUP
from test_raid_night import run

from oibot_gm import raidcycle as rc
from oibot_gm.raid_views import sheet_message
from oibot_gm.registry import RegistryError


def posted(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    scenario(bot, lambda: bot.post_board(reg, rs, ev, by="Kara"))
    return bot, rs.events[ev.key], ms


def test_no_card_carries_a_move_button(reg, rs):
    bot, ev, _ms = posted(reg, rs)
    assert all(kw.get("view") is None for kw in bot.rooms[BOARD].sent)
    _e, sheet = sheet_message(reg, ev, rc.run_team(reg, ev), bot.ico)
    assert [c.item.label for c in sheet.children] == ["Join", "Tentative", "Bench", "No thanks"]


def test_moving_the_sheet_posts_it_last_and_deletes_the_old_one(reg, rs):
    bot, ev, _ms = posted(reg, rs)
    old, answers, board = ev.message_id, dict(ev.signups), ids(rs, ev)
    (line,) = run(bot.move_event(reg, rs, ev, "sheet", by="Kara"))
    ev = rs.events[ev.key]
    assert line.endswith("is now the newest message in #signups.")
    assert ev.message_id != old and max(bot.rooms[SIGNUP].msgs) == ev.message_id and old in bot.rooms[SIGNUP].deleted
    assert ev.signups.keys() == answers.keys() and ids(rs, ev) == board, "the roster stays where it is"
    assert not bot.dms


def test_moving_the_sheet_on_a_locked_event_writes_the_lock_line_again(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    run(bot.lock_run(reg, rs, rs.events[ev.key], by="Jon", fill=False))
    ev = rs.events[ev.key]
    old_line, dms = list(ev.lock_line), {k: len(v) for k, v in bot.dms.items()}
    run(bot.move_event(reg, rs, ev, "sheet", by="Kara"))
    ev = rs.events[ev.key]
    assert old_line[1] in bot.rooms[old_line[0]].deleted and "is now locked" in bot.rooms[ev.lock_line[0]].lines()[-1]
    assert ev.sheet_thread_id == ev.message_id and {k: len(v) for k, v in bot.dms.items()} == dms


def test_moving_the_roster_posts_the_board_last_and_deletes_the_old_one(reg, rs):
    bot, ev, ms = posted(reg, rs)
    ((old,),) = ids(rs, ev).values()
    sheet = ev.message_id
    run(bot.rooms[BOARD].send("chatter", allowed_mentions=__import__("discord").AllowedMentions.none()))
    (line,) = run(bot.move_event(reg, rs, ev, "roster", by="Kara"))
    ((new,),) = ids(rs, rs.events[ev.key]).values()
    assert line == "The board post is now the newest message in #board."
    assert new != old and max(bot.rooms[BOARD].msgs) == new and old in bot.rooms[BOARD].deleted
    assert rs.events[ev.key].message_id == sheet, "the sheet stays where it is"
    scenario(bot, lambda: bot.board_move(reg, rs, rs.events[ev.key], ms[9].display_name, (1, 3), by="Kara"))
    assert ids(rs, rs.events[ev.key]) == {ev.key: [new]}, "later changes edit the moved post"


def test_moving_a_roster_with_no_post_posts_it(reg, rs):
    bot = BoardBot(reg, rs)
    ev, _ms = one_raid(reg, rs, bot)
    (line,) = scenario(bot, lambda: bot.move_event(reg, rs, ev, "roster", by="Kara"))
    assert "posted in #board" in line and rs.events[ev.key].board_channel_id == BOARD


def test_moving_the_roster_to_another_channel(reg, rs):
    bot, ev, _ms = posted(reg, rs)
    scenario(bot, lambda: bot.move_event(reg, rs, ev, "roster", bot.rooms[ALT_BOARD], by="Kara"))
    assert rs.events[ev.key].board_channel_id == ALT_BOARD


def test_moving_the_sheet_to_another_channel_makes_it_the_sheets_channel(reg, rs):
    bot = BoardBot(reg, rs)
    ev, _ms = one_raid(reg, rs, bot)
    old = ev.message_id

    async def work():
        out = await bot.move_event(reg, rs, ev, "sheet", bot.rooms[ALT_SHEET], by="Kara")
        if (task := bot.move_finishing(reg, rs.events[ev.key])) is not None:
            await task
        return out
    scenario(bot, work)
    ev = rs.events[ev.key]
    assert ev.channel_id == ALT_SHEET and rc.event_channel(reg, ev, "sheet_channel") == ALT_SHEET and old in bot.rooms[SIGNUP].deleted


def test_a_roster_move_is_refused_once_the_event_is_over(reg, rs):
    bot, ev, _ms = posted(reg, rs)
    scenario(bot, lambda: bot.cancel_run(reg, rs, rs.events[ev.key], by="Jon", reason=None, notify=False))
    with pytest.raises(RegistryError, match="over"):
        run(bot.move_event(reg, rs, rs.events[ev.key], "roster", by="Kara"))


def test_the_raid_move_flow_is_registered():
    from oibot_gm import flows_raid  # noqa: F401 — registers the flows
    from oibot_gm.wizard import FLOWS

    assert "raid_move" in FLOWS
