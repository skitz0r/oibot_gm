"""Move down on the board post (the owner, 2026-12-08): the post's first message carries one officers' button that posts
the whole board post again as the newest message in its channel and deletes the old messages. The signup sheet never
carries it, the button comes off with the post's last edit once the event is over, and nobody is told."""
from __future__ import annotations

import pytest
from test_board_post import BOARD, BoardBot, ids, live_msgs, one_raid, recorded, scenario, shown, _opened  # noqa: F401
from test_event_threads import SIGNUP
from test_raid_night import run

from oibot_gm import raidcycle as rc
from oibot_gm.board_post import BOARD_NONE, BOARD_OVER
from oibot_gm.raid_buttons import BoardDownButton, SignupButton
from oibot_gm.raid_views import sheet_message
from oibot_gm.registry import RegistryError


def views_sent(bot, cid=BOARD) -> list:
    return [kw.get("view") for kw in bot.rooms[cid].sent]


def labels(view) -> list[str]:
    return [c.item.label for c in view.children] if view is not None else []


def posted(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    scenario(bot, lambda: bot.post_board(reg, rs, ev, by="Kara"))
    return bot, rs.events[ev.key], ms


def test_only_the_posts_first_message_carries_move_down_and_the_sheet_never_does(reg, rs):
    bot, ev, ms = posted(reg, rs)
    (view,) = views_sent(bot)
    assert labels(view) == ["Move down"]
    assert view.children[0].custom_id == f"boarddown.{reg.key}:{ev.key}"
    _e, sheet = sheet_message(reg, ev, rc.run_team(reg, ev), bot.ico)
    assert "Move down" not in labels(sheet)


def test_the_buttons_id_carries_the_guild_and_resolves_back():
    b = BoardDownButton("demo", "bd-abcdef")
    m = BoardDownButton.__discord_ui_compiled_template__.fullmatch(b.custom_id)
    assert m and (m["g"], m["key"]) == ("demo", "bd-abcdef")
    assert not SignupButton.__discord_ui_compiled_template__.fullmatch(b.custom_id)


def test_move_down_posts_the_board_last_and_deletes_the_old_messages(reg, rs):
    bot, ev, ms = posted(reg, rs)
    (old,), = ids(rs, ev).values()
    run(bot.rooms[BOARD].send("chatter", allowed_mentions=__import__("discord").AllowedMentions.none()))  # someone talks below the post
    line = run(bot.move_board_down(reg, rs, ev))
    (new,), = ids(rs, rs.events[ev.key]).values()
    room = bot.rooms[BOARD]
    assert line == "The board post is now the newest message in #board."
    assert new != old and max(room.msgs) == new and old in room.deleted
    assert labels(views_sent(bot)[-1]) == ["Move down"], "the new first message keeps the button"
    assert "Group 1" in shown(room.msgs[new]) and not bot.dms


def test_a_later_change_still_edits_the_moved_post(reg, rs):
    bot, ev, ms = posted(reg, rs)
    run(bot.move_board_down(reg, rs, ev))
    (mid,), = ids(rs, rs.events[ev.key]).values()
    scenario(bot, lambda: bot.board_move(reg, rs, rs.events[ev.key], ms[9].display_name, (1, 3), by="Kara"))
    assert ids(rs, rs.events[ev.key]) == {ev.key: [mid]} and ev.signups[str(ms[9].discord_id)].character in shown(bot.rooms[BOARD].msgs[mid])


def test_move_down_is_refused_with_no_post(reg, rs):
    bot = BoardBot(reg, rs)
    ev, _ms = one_raid(reg, rs, bot)
    with pytest.raises(RegistryError, match=BOARD_NONE):
        run(bot.move_board_down(reg, rs, ev))


def test_move_down_is_refused_once_the_event_is_over_and_the_button_comes_off(reg, rs):
    bot, ev, _ms = posted(reg, rs)

    async def cancel():
        await bot.cancel_run(reg, rs, rs.events[ev.key], by="Jon", reason=None, notify=False)
    scenario(bot, cancel)
    (mid,), = ids(rs, rs.events[ev.key]).values()
    assert bot.rooms[BOARD].msgs[mid].edits[-1].get("view", "kept") is None, "the last edit takes the button off"
    with pytest.raises(RegistryError, match=BOARD_OVER.split(",")[0]):
        run(bot.move_board_down(reg, rs, rs.events[ev.key]))
