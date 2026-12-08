"""Move down on the signup sheet (the owner's backlog, 2026-12-08): an officer's press posts the live sheet again in its
own channel, so it is the newest message there, and deletes the old one. Every answer stays, a locked event's lock line
follows into the new sheet's thread, nobody is DMed, and the DMs that carry the answers never get the button."""
from __future__ import annotations

import pytest
from test_event_channels import ChanBot, live, threads_archive  # noqa: F401 — the fake thread's archive
from test_event_threads import SIGNUP
from test_raid_night import run

from oibot_gm import raidcycle as rc
from oibot_gm.raid_buttons import SheetDownButton, SignupButton, sheet_view
from oibot_gm.raid_views import sheet_message
from oibot_gm.registry import RegistryError


def labels(view) -> list[str]:
    return [c.item.label for c in view.children]


def test_the_channels_sheet_has_move_down_and_a_dm_never_does(reg, rs):
    bot = ChanBot(reg, rs)
    ev, _ms = live(reg, rs, bot)
    _e, view = sheet_message(reg, ev, rc.run_team(reg, ev), bot.ico)
    assert labels(view)[-1] == "Move down" and len(view.children) <= 5, "one row"
    assert "Move down" not in labels(sheet_view(reg, ev.key)), "the opening and reminder DMs keep the four answers"


def test_the_buttons_id_carries_the_guild_and_resolves_back():
    b = SheetDownButton("demo", "bd-abcdef")
    m = SheetDownButton.__discord_ui_compiled_template__.fullmatch(b.custom_id)
    assert m and (m["g"], m["key"]) == ("demo", "bd-abcdef")
    assert not SignupButton.__discord_ui_compiled_template__.fullmatch(b.custom_id), "never read as an answer"


def test_move_down_posts_the_sheet_last_and_deletes_the_old_one(reg, rs):
    bot = ChanBot(reg, rs)
    ev, _ms = live(reg, rs, bot)
    old_mid, answers = ev.message_id, dict(ev.signups)
    run(bot.post_run_update(reg, ev, "chatter"))  # something posted after the sheet
    line = run(bot.move_sheet_down(reg, rs, ev))
    ev = rs.events[ev.key]
    room = bot.rooms[SIGNUP]
    assert ev.channel_id == SIGNUP and ev.message_id != old_mid and ev.message_id in room.msgs
    assert max(room.msgs) == ev.message_id, "the newest message in the channel"
    assert old_mid in room.deleted and old_mid not in room.msgs
    assert ev.signups.keys() == answers.keys()
    assert line.startswith("The sheet for ") and line.endswith("is now the newest message in #signups.")
    assert not bot.dms


def test_move_down_on_a_locked_event_writes_the_lock_line_again(reg, rs):
    bot = ChanBot(reg, rs)
    ev, ms = live(reg, rs, bot)
    ev.layout = [[m.display_name for m in ms[:5]], [m.display_name for m in ms[5:10]]]
    rs.save(ev, "board (test)")
    run(bot.lock_run(reg, rs, rs.events[ev.key], by="Jon", fill=False))
    ev = rs.events[ev.key]
    old_line, dms_before = list(ev.lock_line), {k: len(v) for k, v in bot.dms.items()}
    run(bot.move_sheet_down(reg, rs, ev))
    ev = rs.events[ev.key]
    assert old_line[1] in bot.rooms[old_line[0]].deleted
    assert ev.sheet_thread_id == ev.message_id and "is locked" in bot.rooms[ev.lock_line[0]].lines()[-1]
    _e, view = sheet_message(reg, ev, rc.run_team(reg, ev), bot.ico)
    assert labels(view) == ["Can't make it", "Move down"]
    assert {k: len(v) for k, v in bot.dms.items()} == dms_before


def test_move_down_waits_for_a_lock_still_posting(reg, rs):
    bot = ChanBot(reg, rs)
    ev, _ms = live(reg, rs, bot)
    mid = ev.message_id
    bot._lock_posting().add((reg.key, ev.key))
    with pytest.raises(RegistryError, match="can't move for a few seconds"):
        run(bot.move_sheet_down(reg, rs, ev))
    assert rs.events[ev.key].message_id == mid
