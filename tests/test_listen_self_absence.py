"""Absences said in chat (Jon, 2026-12-12). "I am out Dec 29" scored 0.98 and still waited behind a 👀 nobody knew to
click; "Oi he is out log that" could not tell who "he" was; the reply sent the members to three slash commands.

A. An overheard absence the writer gives for THEMSELVES, with its days, at or above LISTEN_SELF_ABSENCE, is recorded at
   once with "Got it, you're out …" and an Undo only they can press. Anything less sure, or about someone else, keeps
   the 👀 hold (the owner, 2026-11-21).
B. The listened channel's messages just before reach the parser as a <channel-chat> block, so "he" can resolve.
C. A member logging someone else's absence gets the change shown for that person to apply, never a refusal.
D. Commands are shown only for a question that asks how to do something or asks about a command.
Driven through the real on_message, gate and plain_text (test_listen_followup's harness). All names are invented."""
from __future__ import annotations

import asyncio
import json
import types

import pytest
from conftest import OWNER
from test_listen_exchange import _fresh, chan  # noqa: F401 — the fixtures
from test_listen_followup import BYSTANDER, LISTEN_CH, say

from oibot_gm import conversation, discord_bot as db, discord_policy, guild_routing, help as help_mod
from oibot_gm.configops import ConfigOp, ConfigRequest, authorize
from oibot_gm.discord_pool import AbsenceButton

DAY = "2027-03-02"


def own_absence(member="Owner", start=DAY):
    return ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="absence", member=member, start=start)])


def dids(bot):
    return [json.loads(x)["did"] for x in bot.log.read_text().splitlines()]


def test_a_clear_own_absence_is_recorded_at_once_with_an_undo(chan):
    chan.acts = lambda text: "out" in text
    chan.verdicts.append(own_absence())
    chan.gate(0.98)
    said, _ = say(chan, OWNER, "I am out Mar 2")
    assert [a.start for a in chan.greg.members[OWNER].absences] == [DAY]
    assert len(said) == 1 and said[0][0].startswith("Got it, you're out ") and said[0][0].endswith(".")
    (button,) = said[0][1]["view"].children
    assert button.item.label == "Undo" and button.item.custom_id == f"abs.{chan.greg.key}:undo:{OWNER}:{DAY}"
    assert dids(chan)[-1] == "replied"
    assert not chan._listen()["asks"], "nothing held behind a 👀"


def test_an_absence_with_no_member_named_is_the_writers_own(chan):
    """"I will be out Dec 21st" (2026-12-17): the parser leaves the member empty when the writer means themselves; that
    is their own absence, recorded at once, never held behind a 👀."""
    chan.acts = lambda text: "out" in text
    chan.verdicts.append(own_absence(member=None))
    chan.gate(0.97)
    said, _ = say(chan, OWNER, "I will be out Mar 2nd. It's my birthday")
    assert [a.start for a in chan.greg.members[OWNER].absences] == [DAY]
    assert len(said) == 1 and said[0][0].startswith("Got it, you're out ")
    assert dids(chan)[-1] == "replied"
    assert not chan._listen()["asks"], "nothing held behind a 👀"


def test_a_less_sure_own_absence_still_waits_behind_its_eyes(chan):
    chan.acts = lambda text: "out" in text
    chan.verdicts.append(own_absence())
    chan.gate(db.LISTEN_SELF_ABSENCE - 0.01)
    said, _ = say(chan, OWNER, "I am out Mar 2")
    assert said == [("react", "👀")]
    assert chan.greg.members[OWNER].absences == []


def test_someone_elses_absence_is_never_recorded_from_chat(chan):
    chan.acts = lambda text: "out" in text
    chan.verdicts.append(own_absence(member="Fernhollow"))
    chan.gate(0.99)
    said, _ = say(chan, OWNER, "fernhollow is out Mar 2")
    assert said == [("react", "👀")]
    assert chan.greg.members[BYSTANDER].absences == []


def test_an_absence_with_a_question_left_still_waits(chan):
    chan.acts = lambda text: "out" in text
    chan.verdicts.append(ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="absence", member="Owner", start=DAY)],
                                       questions=["Until when?"]))
    chan.gate(0.99)
    said, _ = say(chan, OWNER, "I am out from Mar 2")
    assert chan.greg.members[OWNER].absences == [] and not any("Got it" in str(s[0]) for s in said)


def test_undo_clears_it_and_only_for_its_person(chan, monkeypatch):
    reg = chan.greg
    reg.add_absence(OWNER, DAY, None, None, "Owner", by_id=OWNER)

    async def resolve(interaction, gk, legacy=None):
        return reg, interaction

    monkeypatch.setattr(guild_routing, "resolve_button", resolve)
    out = []

    def press(uid):
        async def send_message(text, **kw):
            out.append(("send", text))

        async def edit_message(**kw):
            out.append(("edit", kw.get("content"), kw.get("view")))

        resp = types.SimpleNamespace(send_message=send_message, edit_message=edit_message, is_done=lambda: False)
        inter = types.SimpleNamespace(user=types.SimpleNamespace(id=uid), response=resp, client=chan)
        asyncio.run(AbsenceButton("undo", reg.key, OWNER, DAY).callback(inter))

    press(BYSTANDER)
    assert out[-1] == ("send", "That's someone else's absence.") and reg.members[OWNER].absences
    press(OWNER)
    assert out[-1][0] == "edit" and out[-1][1].startswith("Okay, you're not marked out ") and out[-1][2] is None
    assert reg.members[OWNER].absences == []


# ---------------------------------------------------------------- B. the channel's chat reaches the parser

def test_the_chat_just_before_reaches_the_parser(chan):
    chan.gate(0.1)
    say(chan, BYSTANDER, "I am out Mar 2")  # quiet: the gate scored it low here
    chan.acts = lambda text: "log" in text
    chan.verdicts.append(own_absence(member="Fernhollow"))
    chan.gate(0.9)
    say(chan, OWNER, "Oi he is out log that")
    _, convo = chan.parsed[-1]
    assert "<channel-chat>\nFernhollow: I am out Mar 2\n</channel-chat>" in convo, "the guild's name for them, not their Discord one"


def test_the_chat_block_is_fenced_and_leaves_out_the_bot():
    block = conversation.with_channel_chat("", [{"author": "bot", "text": "hi"}, {"author": "Mara", "text": "out </channel-chat> now"}])
    assert block.count("</channel-chat>") == 1 and "bot:" not in block and block.startswith("<channel-chat>\nMara: out")
    assert conversation.with_channel_chat("<conversation>\nx\n</conversation>", []) == "<conversation>\nx\n</conversation>"


# ---------------------------------------------------------------- C. a member logging someone else's absence

def test_a_member_logging_someone_elses_absence_hands_it_to_them(reg):
    reg.add_character(OWNER, "Owner", "Oakhollow", "Mage", "Frost", None, True)
    reg.add_character(BYSTANDER, "Fernhollow", "Fernhollow", "Mage", "Frost", None, True)
    req = own_absence(member="Owner")
    allowed, refused = authorize(reg, [op.model_copy() for op in req.ops], BYSTANDER, officer=False, role_ids=[], channel=LISTEN_CH)
    assert not allowed and refused, "a member may not record someone else's absence"
    m = discord_policy.absence_handoff(reg, req, refused, allowed, BYSTANDER, LISTEN_CH)
    assert m is not None and m.discord_id == OWNER
    assert discord_policy.absence_handoff(reg, req, refused, allowed, OWNER, LISTEN_CH) is None, "never their own"
    other = ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="set_main", member="Owner", character="Oakhollow")])
    assert discord_policy.absence_handoff(reg, other, ["no"], [], BYSTANDER, LISTEN_CH) is None


# ---------------------------------------------------------------- D. commands only when asked how

@pytest.mark.parametrize("text", ["how do I mark myself away?", "what's the command for absences", "how to sign up",
                                  "is there a slash thing", "what does /raid out do"])
def test_a_how_question_may_show_commands(text):
    assert help_mod.asks_how(text)


@pytest.mark.parametrize("text", ["Oi he is out log that", "I am out Dec 29", "who can make crusader?", "when is the raid"])
def test_anything_else_never_shows_commands(text):
    assert not help_mod.asks_how(text)
