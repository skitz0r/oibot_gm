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
from oibot_gm.discord_pool import AbsenceButton, AbsencesMixin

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


# ---------------------------------------------------------------- one absence, one post (Jon, 2026-12-29)

class Away:
    """The absences channel: what the bot posted there on its own."""

    def __init__(self, cid):
        self.id, self.name, self.lines = cid, "absences", []
        self.views, self.shut = [], False

    async def send(self, content=None, **kw):
        if self.shut:
            raise RuntimeError("no Send Messages here")
        self.lines.append(content)
        self.views.append(kw.get("view"))
        return types.SimpleNamespace(id=1)


@pytest.fixture
def away(chan, monkeypatch):
    """The real announce_absence on the chat harness; the event ripple and the card redraw are other tests' business."""
    async def none(*a, **kw):
        return []

    def at(cid):
        ch = Away(cid)
        chan.greg.config.absences_channel_id = cid
        chan.get_channel = lambda c: ch if c == cid else None
        for name in ("absence_line", "announce_absence"):
            setattr(chan, name, types.MethodType(getattr(AbsencesMixin, name), chan))
        chan.after_absence = chan.refresh_absences_card = none
        return ch

    chan.acts = lambda text: "out" in text
    chan.verdicts.append(own_absence())
    chan.gate(0.98)
    return at


def test_said_in_the_absences_channel_the_away_line_is_the_only_post_and_has_the_undo(chan, away):
    ch = away(LISTEN_CH)
    said, _ = say(chan, OWNER, "I am out Mar 2")
    assert said == [] and ch.lines == [f"🛫 **Owner** is away {chan.greg.day_label(DAY)}"], "one absence, one post"
    (button,) = ch.views[0].children
    assert button.item.custom_id == f"abs.{chan.greg.key}:undo:{OWNER}:{DAY}"


def test_two_days_there_are_one_line_with_two_undos(chan, away):
    ch = away(LISTEN_CH)
    chan.verdicts[:] = [two_days()]
    said, _ = say(chan, OWNER, "I am out Mar 2 and 4")
    assert said == [] and ch.lines == [f"🛫 **Owner** is away {chan.greg.day_label(DAY)} and {chan.greg.day_label(DAY2)}"]
    assert len(ch.views[0].children) == 2


def test_said_elsewhere_the_absences_channel_still_gets_its_line(chan, away):
    ch = away(LISTEN_CH + 1)
    said, _ = say(chan, OWNER, "I am out Mar 2")
    assert len(said) == 1 and len(ch.lines) == 1 and "is away" in ch.lines[0] and ch.views == [None]


def test_a_line_that_cant_be_posted_leaves_the_reply(chan, away):
    away(LISTEN_CH).shut = True
    said, _ = say(chan, OWNER, "I am out Mar 2")
    assert len(said) == 1 and said[0][0].startswith("Got it, you're out ") and said[0][1]["view"].children


@pytest.mark.parametrize("ephemeral, posts", [(False, 0), (True, 1)])
def test_apply_in_the_absences_channel_posts_no_second_line(chan, away, ephemeral, posts):
    """The @mention's diff turns into "✅ … absent …" there; one only its asker can see (/gm change) leaves the line."""
    ch, edits = away(LISTEN_CH), []

    async def edit(content=None, **kw):
        edits.append(content)

    inter = types.SimpleNamespace(
        user=types.SimpleNamespace(id=OWNER, display_name="Owner"), client=chan, edit_original_response=edit,
        response=types.SimpleNamespace(edit_message=edit), followup=None, channel_id=LISTEN_CH,
        message=types.SimpleNamespace(channel=types.SimpleNamespace(id=LISTEN_CH), flags=types.SimpleNamespace(ephemeral=ephemeral)))

    async def go():
        view = discord_policy.ConfigConfirmView(chan.greg, own_absence(), None, chan.ops, OWNER, "Owner", LISTEN_CH)
        await view.press_apply(inter)

    asyncio.run(go())
    assert edits[-1].startswith("✅ Owner absent ") and len(ch.lines) == posts


# ---------------------------------------------------------------- several days at once, days on file, an officer's 👀

DAY2 = "2027-03-04"


def two_days():
    return ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="absence", start=DAY), ConfigOp(op="absence", start=DAY2)])


def hear(chan, req, uid=OWNER, p=0.98, text="Reminder I am out Mar 2 and 4"):
    chan.acts = lambda text: "out" in text
    chan.verdicts.append(req)
    chan.gate(p)
    return say(chan, uid, text)[0]


def test_two_days_in_one_message_are_both_recorded(chan):
    """"Reminder I am out Feb 16 and 18" (2026-12-29) sat behind a 👀 because it was two absences, not one."""
    said = hear(chan, two_days())
    span = [chan.greg.day_label(d) for d in (DAY, DAY2)]
    assert [a.start for a in chan.greg.members[OWNER].absences] == [DAY, DAY2]
    assert len(said) == 1 and said[0][0] == f"Got it, you're out {span[0]} and {span[1]}."
    assert [b.item.label for b in said[0][1]["view"].children] == [f"Undo {s}" for s in span]


def test_days_already_on_file_are_said_and_not_written_again(chan):
    chan.greg.add_absence(OWNER, DAY, None, None, "Owner", by_id=OWNER)
    said = hear(chan, two_days())
    assert [a.start for a in chan.greg.members[OWNER].absences] == [DAY, DAY2]
    assert said[0][0].startswith("Got it, you're out ") and len(said[0][1]["view"].children) == 1, "Undo only for the new one"
    said = hear(chan, two_days())
    assert said[0][0].startswith("You're already marked out ") and "view" not in said[0][1]
    assert len(chan.greg.members[OWNER].absences) == 2


def test_a_second_day_that_is_refused_writes_neither(chan):
    chan.greg.add_absence(OWNER, DAY2, None, None, "Owner", by_id=OWNER)
    req = two_days()
    req.ops[1].end = "2027-03-06"  # overlaps the day on file without being covered by it
    assert hear(chan, req) == [("react", "👀")] and [a.start for a in chan.greg.members[OWNER].absences] == [DAY2]


def test_undo_of_one_day_keeps_the_other_and_its_button(chan, monkeypatch):
    reg, out = chan.greg, []
    for d in (DAY, DAY2):
        reg.add_absence(OWNER, d, None, None, "Owner", by_id=OWNER)

    async def resolve(interaction, gk, legacy=None):
        return reg, interaction

    async def edit_message(**kw):
        out.append(kw)

    monkeypatch.setattr(guild_routing, "resolve_button", resolve)
    row = types.SimpleNamespace(children=[types.SimpleNamespace(custom_id=f"abs.{reg.key}:undo:{OWNER}:{d}") for d in (DAY, DAY2)])
    inter = types.SimpleNamespace(user=types.SimpleNamespace(id=OWNER), client=chan, message=types.SimpleNamespace(components=[row]),
                                  response=types.SimpleNamespace(edit_message=edit_message, is_done=lambda: False))
    asyncio.run(AbsenceButton("undo", reg.key, OWNER, DAY).callback(inter))
    assert [a.start for a in reg.members[OWNER].absences] == [DAY2]
    assert out[0]["content"] == f"Okay, you're not marked out {reg.day_label(DAY)}. You're still out {reg.day_label(DAY2)}."
    assert [b.item.custom_id for b in out[0]["view"].children] == [f"abs.{reg.key}:undo:{OWNER}:{DAY2}"]


def test_undo_on_the_away_line_reads_for_everyone(chan, monkeypatch):
    reg, out = chan.greg, []
    for d in (DAY, DAY2):
        reg.add_absence(OWNER, d, None, None, "Owner", by_id=OWNER)

    async def resolve(interaction, gk, legacy=None):
        return reg, interaction

    async def edit_message(**kw):
        out.append(kw)

    monkeypatch.setattr(guild_routing, "resolve_button", resolve)

    def press(day, *days):
        row = types.SimpleNamespace(children=[types.SimpleNamespace(custom_id=f"abs.{reg.key}:undo:{OWNER}:{d}") for d in days])
        inter = types.SimpleNamespace(user=types.SimpleNamespace(id=OWNER), client=chan, message=types.SimpleNamespace(components=[row], content="🛫 **Owner** is away …"),
                                      response=types.SimpleNamespace(edit_message=edit_message, is_done=lambda: False))
        asyncio.run(AbsenceButton("undo", reg.key, OWNER, day).callback(inter))
        return out[-1]

    kw = press(DAY, DAY, DAY2)
    assert kw["content"] == f"🛫 **Owner** is away {reg.day_label(DAY2)}" and len(kw["view"].children) == 1
    kw = press(DAY2, DAY2)
    assert kw["content"] == f"**Owner** is no longer away {reg.day_label(DAY2)}." and kw["view"] is None


def test_anyones_click_on_the_eyes_shows_the_writers_change(chan):
    """A member's held absence: anyone's 👀 click shows its change under the member's message, for the member or an
    officer to apply (Jon, 2026-12-29). A bot's reaction is not a click."""
    said = hear(chan, two_days(), uid=BYSTANDER, p=0.9)
    assert said == [("react", "👀")]
    (mid,) = chan._listen()["asks"]
    shown = []

    async def reply(content=None, **kw):
        shown.append(kw)
        return types.SimpleNamespace(id=1)

    chan._listen()["asks"][mid]["message"].reply = reply

    def click(uid, bot=False):
        who = types.SimpleNamespace(id=uid, bot=bot)
        asyncio.run(chan.on_raw_reaction_add(types.SimpleNamespace(emoji="👀", message_id=mid, user_id=uid, member=who, channel_id=LISTEN_CH, guild_id=1)))

    click(4243, bot=True)
    assert not shown and mid in chan._listen()["asks"]
    click(4242)
    assert len(shown) == 1 and shown[0]["view"].requester_id == BYSTANDER and mid not in chan._listen()["asks"]
    assert chan.greg.members[BYSTANDER].absences == [], "nothing written before Apply"
