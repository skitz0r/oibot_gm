"""Message the roster (Jon, 2026-12-13): on an event with a board post up, an officer's words go in the roster thread
(the thread on the board post's first message) and ping everyone on the roster, and nobody else. Refused with no board
post, nobody on the roster, an empty message, or once the event is over. Site box + route, /raid message, MCP."""
from __future__ import annotations

import pytest
from test_board_post import (BOARD, BoardBot, _opened, one_raid, recorded, scenario, site,  # noqa: F401
                             thread_partials)
from test_event_channels import live
from test_event_threads import Thread
from test_raid_night import run

from oibot_gm import consequences as cq
from oibot_gm.board_post import (ROSTER_MESSAGE_EMPTY, ROSTER_MESSAGE_NO_POST, ROSTER_MESSAGE_NOBODY, ROSTER_MESSAGE_OVER,
                                 roster_message_texts)
from oibot_gm.registry import RegistryError


def _thread(bot, rs, ev) -> Thread:
    return bot.rooms[rs.events[ev.key].board_posts[0]]


def _posted(bot, reg, rs, ev):
    scenario(bot, lambda: bot.post_board(reg, rs, rs.events[ev.key], by="Kara"))
    return rs.events[ev.key]


def test_the_message_goes_in_the_roster_thread_and_pings_only_the_roster(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    _posted(bot, reg, rs, ev)
    ops_n = len(bot.ops.lines)
    said = scenario(bot, lambda: bot.message_roster(reg, rs, rs.events[ev.key], "  Summons at 7:45, bring flasks <@999> @everyone ",
                                                    by="Kara"))
    assert said == "Your message is posted in the roster thread and pings 8 people."
    th = _thread(bot, rs, ev)
    assert isinstance(th, th.__class__) and th.parent_id == BOARD
    sent = [x for x in th.sent if str(x.get("content") or "").startswith("**Kara:**")]
    assert len(sent) == 1
    head, mentions = sent[0]["content"].split("\n")
    assert head == "**Kara:** Summons at 7:45, bring flasks <@999> @everyone"
    assert mentions.split() == [f"<@{m.discord_id}>" for m in ms[:8]], "the placed eight, in board order"
    allowed = sent[0]["allowed_mentions"]
    assert allowed.everyone is False and allowed.roles is False
    assert sorted(o.id for o in allowed.users) == sorted(m.discord_id for m in ms[:8]), "a typed mention of anyone else is text"
    assert len(bot.rooms[BOARD].sent) == 1, "nothing in the board channel itself"
    assert len(bot.ops.lines) == ops_n + 1 and "messaged 8 on the roster" in bot.ops.lines[-1][-1]
    assert not bot.dms


def test_refusals_no_post_nobody_empty_and_over(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = one_raid(reg, rs, bot)
    with pytest.raises(RegistryError, match=ROSTER_MESSAGE_NO_POST):
        run(bot.message_roster(reg, rs, ev, "hi", by="Kara"))
    assert cq.roster_message_box(reg, rs, ev)["sentences"] == [ROSTER_MESSAGE_NO_POST]
    _posted(bot, reg, rs, ev)
    with pytest.raises(RegistryError, match=ROSTER_MESSAGE_EMPTY):
        run(bot.message_roster(reg, rs, rs.events[ev.key], "   ", by="Kara"))
    with pytest.raises(RegistryError, match="at most 1500"):
        run(bot.message_roster(reg, rs, rs.events[ev.key], "x" * 1501, by="Kara"))
    run(bot.cancel_run(reg, rs, rs.events[ev.key], by="Jon", reason=None, notify=False))
    with pytest.raises(RegistryError, match=ROSTER_MESSAGE_OVER):
        run(bot.message_roster(reg, rs, rs.events[ev.key], "hi", by="Kara"))


def test_nobody_placed_is_refused(reg, rs):
    bot = BoardBot(reg, rs)
    ev, ms = live(reg, rs, bot)
    _posted(bot, reg, rs, ev)
    box = cq.roster_message_box(reg, rs, rs.events[ev.key])
    assert box["verb"] is None and box["sentences"] == [ROSTER_MESSAGE_NOBODY]


def test_a_long_message_sends_the_words_then_the_mentions():
    uids = list(range(10**17, 10**17 + 40))
    one = roster_message_texts("Kara", "short", uids[:3])
    assert len(one) == 1 and one[0].startswith("**Kara:** short\n<@")
    many = roster_message_texts("Kara", "x" * 1500, uids)
    assert many[0] == "**Kara:** " + "x" * 1500 and all(len(t) <= 2000 for t in many)
    assert " ".join(many[1:]).split() == [f"<@{u}>" for u in uids]


def test_the_site_box_and_route(reg, rs, site):
    from test_raid_night import H

    ev, ms = one_raid(reg, rs, site.bot)
    url = f"/api/event/{ev.key}/board/message"
    assert site.c.get(f"/api/event/{ev.key}", headers=H()).json()["board_post"]["message"] is None
    r = site.c.post(url, json={"preview": True}, headers=H())
    assert r.status_code == 400 and r.json()["box"]["sentences"] == [ROSTER_MESSAGE_NO_POST]
    b = site.c.post(f"/api/event/{ev.key}/board", json={"preview": True}, headers=H()).json()["box"]
    assert site.c.post(f"/api/event/{ev.key}/board", json={"seen": b["fp"], "channel": str(BOARD)}, headers=H()).status_code == 200
    assert site.c.get(f"/api/event/{ev.key}", headers=H()).json()["board_post"]["message"] == "Message the roster"
    box = site.c.post(url, json={"preview": True}, headers=H()).json()["box"]
    assert box["title"] == "Message the roster" and box["verb"] == "Send"
    assert box["sentences"] == ["Your message goes in the roster thread under the board post in #board.",
                                "It pings the 8 people on the roster.", "Only Discord can delete it after it is posted."]
    assert box["text"] == {"label": "Message", "max": 1500, "empty": ROSTER_MESSAGE_EMPTY}
    stale = site.c.post(url, json={"seen": "0" * 12, "text": "hi"}, headers=H())
    assert stale.status_code == 409 and stale.json()["box"]["fp"] == box["fp"]
    empty = site.c.post(url, json={"seen": box["fp"], "text": ""}, headers=H())
    assert empty.status_code == 400 and empty.json()["box"]["sentences"] == [ROSTER_MESSAGE_EMPTY]
    ok = site.c.post(url, json={"seen": box["fp"], "text": "Summons at 7:45"}, headers=H())
    assert ok.status_code == 200 and ok.json()["message"] == "Your message is posted in the roster thread and pings 8 people."
    th = site.bot.rooms[rs.events[ev.key].board_posts[0]]
    assert any(str(x.get("content") or "").startswith("**") and "Summons at 7:45" in x["content"] for x in th.sent)


def test_a_member_who_is_not_an_officer_is_refused(reg, rs, monkeypatch):
    from conftest import open_test_run
    from fastapi.testclient import TestClient
    from test_member_inbox_web import SECRET, TOKEN, WebNightBot, as_user

    from oibot_gm.web import app as web

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.setenv("OIBOT_WEB_SECRET", SECRET)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    c = TestClient(web.create_app(WebNightBot(reg, rs)))
    ev = open_test_run(reg, rs)
    m = reg.test_members()[0]
    r = c.post(f"/api/event/{ev.key}/board/message", json={"preview": True}, headers=as_user(c, m.discord_id))
    assert r.status_code == 403


def test_the_discord_command_and_flow_exist():
    import discord
    from discord import app_commands

    from oibot_gm import wizard_flows  # noqa: F401 — registers every flow
    from oibot_gm.wizard import FLOWS

    assert "raid_message" in FLOWS
    from oibot_gm.raid_commands import register_raid_commands

    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))
    register_raid_commands(tree, None, None, None)
    raid = tree.get_command("raid")
    cmd = raid.get_command("message")
    assert cmd is not None and not cmd.parameters, "nothing typed for a parser: the words go in a form"


def test_the_mcp_tool_previews_then_sends():
    from oibot_gm import mcp_server as ms

    calls = []

    class A:
        def post(self, url, body=None):
            calls.append((url, body))
            return {"box": {"fp": "abc"}} if body and body.get("preview") else {"message": "sent"}
    ms.use(A())
    try:
        assert ms.message_roster("k1", "hello") == "sent"
    finally:
        ms.use(None)
    assert calls == [("/api/event/k1/board/message", {"preview": True}), ("/api/event/k1/board/message", {"seen": "abc", "text": "hello"})]
