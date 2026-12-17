"""The Bot page (design §5.51b, bot_chat.py, web/api_chat.py): an officer's kept conversation. A question is answered
and kept; a request to act is kept as a preview with Apply; Apply writes exactly the previewed ops; the thread is in the
data repo and comes back after a reload; the model reads earlier exchanges from the thread, fenced; a preview whose
token is gone reads as expired; a message the parser sets aside never comes back empty (the 17 Dec absence)."""
from __future__ import annotations

import types
from datetime import date, timedelta

import pytest
from conftest import OWNER
from test_conversation import CapturingProvider

from oibot_gm import bot_chat
from oibot_gm.configops import ConfigOp, ConfigRequest
from oibot_gm.discord_help import ACT


@pytest.fixture
def chat(reg, rs, monkeypatch):
    from fastapi.testclient import TestClient
    from test_mcp import TOKEN, bearer
    from test_parity_verbs import Bot

    from oibot_gm.web import app as web

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    bot_chat.TOKENS.clear()
    bot = Bot(reg, rs)
    prov = CapturingProvider(ConfigRequest(kind="question", reply="ok"))
    bot.ctx = types.SimpleNamespace(provider=prov)
    asked: list = []

    async def help_answer(reg_, uid, officer, text, may_act=False, public=False, **kw):
        asked.append(kw.get("conversation"))
        return ACT if text.startswith("!") else "Ashdan tanks."

    bot.help_answer = help_answer
    c = TestClient(web.create_app(bot), raise_server_exceptions=False)
    return types.SimpleNamespace(c=c, h=bearer(), prov=prov, asked=asked, reg=reg)


def someone(reg):
    return next(m for m in reg.members.values() if m.discord_id != OWNER and m.characters)


def test_a_question_is_answered_and_kept(chat):
    r = chat.c.post("/api/chat", json={"text": "who tanks bd?"}, headers=chat.h)
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert [(x["who"], x["kind"], x["text"]) for x in rows] == [("me", "message", "who tanks bd?"), ("bot", "answer", "Ashdan tanks.")]
    assert chat.c.get("/api/chat", headers=chat.h).json()["rows"] == rows  # kept: a reload shows the same thread
    assert (chat.reg.store.root / bot_chat.rel(chat.reg.key, OWNER)).exists()
    chat.c.post("/api/chat", json={"text": "and heals?"}, headers=chat.h)
    assert chat.asked[0] is None and "who tanks bd?" in chat.asked[1] and "Ashdan tanks." in chat.asked[1]


def test_a_change_is_previewed_then_applied(chat):
    m = someone(chat.reg)
    day = (date.today() + timedelta(days=4)).isoformat()
    chat.prov.replies = [ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="absence", member=m.display_name, start=day, end=day)])]
    rows = chat.c.post("/api/chat", json={"text": f"!{m.display_name} is out {day}"}, headers=chat.h).json()["rows"]
    p = rows[-1]
    assert p["kind"] == "preview" and p["state"] == "pending" and p["token_ok"] and p["count"] == 1 and p["describe"]
    assert "token" not in p
    r = chat.c.post("/api/chat/apply", json={"id": p["id"]}, headers=chat.h)
    assert r.status_code == 200, r.text
    assert r.json()["result"]["applied"] and r.json()["rows"][-1]["state"] == "applied"
    assert any(str(a.start)[:10] == day for a in chat.reg.members[m.discord_id].absences)
    again = chat.c.post("/api/chat/apply", json={"id": p["id"]}, headers=chat.h)  # one apply per preview
    assert again.status_code == 409


def test_a_restart_turns_a_pending_preview_stale_and_again_reads_it_fresh(chat):
    m = someone(chat.reg)
    day = (date.today() + timedelta(days=5)).isoformat()
    chat.prov.replies = [ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="absence", member=m.display_name, start=day, end=day)])]
    p = chat.c.post("/api/chat", json={"text": f"!{m.display_name} is out {day}"}, headers=chat.h).json()["rows"][-1]
    bot_chat.TOKENS.clear()  # what a restart leaves
    assert chat.c.get("/api/chat", headers=chat.h).json()["rows"][-1]["state"] == "expired"
    rows = chat.c.post("/api/chat/again", json={"id": p["id"]}, headers=chat.h).json()["rows"]
    assert rows[-2]["state"] == "expired" and rows[-1]["state"] == "pending" and rows[-1]["token_ok"]
    rows = chat.c.post("/api/chat/cancel", json={"id": rows[-1]["id"]}, headers=chat.h).json()["rows"]
    assert rows[-1]["state"] == "cancelled"


def test_a_message_set_aside_never_comes_back_empty(chat):
    chat.prov.replies = [ConfigRequest(kind="ignore", reply="")]
    p = chat.c.post("/api/chat", json={"text": "!Bovice is out Mon 21 Dec"}, headers=chat.h).json()["rows"][-1]
    assert p["kind"] == "preview" and p["state"] == "none" and p["reply"]
    r = chat.c.post("/api/ops/change", json={"text": "Bovice is out Mon 21 Dec"}, headers=chat.h).json()  # the box too
    assert r["reply"] and not r.get("token")


def test_members_cannot_open_the_thread(chat, monkeypatch):
    assert chat.c.get("/api/chat").status_code in (401, 403)


def test_every_write_runs_off_the_event_loop():
    """Gatekeeper review of PR 146: a row is a git commit; the routes share the Discord client's loop, so every add and
    update goes through asyncio.to_thread (as memory.py's writes do)."""
    import inspect
    import re

    from oibot_gm.web import api_chat

    src = inspect.getsource(api_chat)
    calls = re.findall(r"(\S+\s*)bot_chat\.(?:add|update)\b", src)
    assert calls and all("to_thread(" in c for c in calls), calls
