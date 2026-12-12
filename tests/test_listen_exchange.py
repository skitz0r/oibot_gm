"""The exchange (design 2026-11-30 §5): after the bot POSTED a reply in a listened channel, the next decisions there see
it as `exchange` — what the bot said, to whom, how long ago, how many other people spoke since, whether it asked, and
how many replies it made to that person — so the asker's "yes" or "no, the other one" reaches the bot without a tag,
and a bystander's "yes" stays theirs. Driven through the real on_message, gate and plain_text; the decision service
and the help answer are fakes (test_listen_followup's harness). No Discord, no model. All names are invented."""
from __future__ import annotations

import json

import pytest
from conftest import OWNER
from test_listen_followup import BYSTANDER, LISTEN_CH, OTHER_CH, Decide, listen, make, say

from oibot_gm import answer_switch, conversation, discord_bot as db, discord_help
from oibot_gm.llm import decisions

ANSWER = "Enchant Weapon - Crusader: Nyx."


@pytest.fixture(autouse=True)
def _fresh():
    conversation.forget()
    yield
    conversation.forget()


class Seen(Decide):
    """The gate's service: a fixed probability, and every state it was sent."""

    def __init__(self, p):
        super().__init__(p)
        self.states = []

    async def ask(self, state, questions, workload="listen"):
        self.states.append(state)
        return await super().ask(state, questions, workload)


@pytest.fixture
def chan(reg, rs, monkeypatch, tmp_path):
    """A reply channel and an unlistened one; the help answer answers plainly (nothing asks to act)."""
    monkeypatch.delenv(answer_switch.SWITCH_ENV, raising=False)
    reg.add_character(OWNER, "Owner", "Oakhollow", "Mage", "Frost", None, True)
    reg.add_character(BYSTANDER, "Fernhollow", "Fernhollow", "Mage", "Frost", None, True)
    listen(reg, **{str(LISTEN_CH): "reply"})
    bot = make(reg, rs, monkeypatch, tmp_path, [])
    bot.acts = lambda text: False
    bot.answers.update({"anyone have crusader": ANSWER, "no, the grand one": "Enchant Weapon - Grand Crusader: nobody yet.",
                        "and the boots?": "Enchant Boots - Greater Agility: Nyx.", "thanks": "You're welcome."})
    holds = []
    real = bot.plain_text

    async def plain_text(message, reg_, text, channel, **kw):  # what the gate handed on: a hold or not
        holds.append("hold" in kw)
        return await real(message, reg_, text, channel, **kw)

    bot.plain_text, bot.holds = plain_text, holds

    def gate(p):
        dec = Seen(p)
        monkeypatch.setattr(decisions, "DECISIONS", dec)
        return dec

    bot.gate = gate
    bot.log = tmp_path / "listen.jsonl"
    return bot


def asked_crusader(bot, uid=OWNER):
    bot.gate(0.99)
    said, _ = say(bot, uid, "anyone have crusader")
    assert said[-1][0] == ANSWER
    return said


def exchange(bot, cid=LISTEN_CH):
    return bot._listen()["exchange"].get(cid)


# ---------------------------------------------------------------- the field itself

def test_the_field_while_live_and_its_keys():
    ex = {"at": 0.0, "to": 5, "bot_said": ANSWER, "asked": False, "turns": 2, "untagged": 1, "others": 3}
    assert db.exchange_field(ex, 5, 12.7) == {"bot_said": ANSWER, "seconds_ago": 12, "others_since": 3,
                                              "asked": False, "turns": 2}
    assert db.exchange_field(ex, 6, 12.7) is None, "anyone else is judged as before: no field"


@pytest.mark.parametrize("age, others, untagged", [(db.LISTEN_FOLLOWUP_S + 1, 0, 0), (10, db.LISTEN_EXCHANGE_OTHERS + 1, 0),
                                                   (10, 0, db.LISTEN_EXCHANGE_TURNS)])
def test_the_field_is_gone_past_its_life_or_its_depth(age, others, untagged):
    ex = {"at": 0.0, "to": 5, "bot_said": ANSWER, "asked": False, "turns": 1, "untagged": untagged, "others": others}
    assert db.exchange_field(ex, 5, age) is None
    assert db.exchange_field(None, 5, 0) is None


def test_the_life_is_five_minutes_three_others_and_three_follow_ups():
    assert (db.LISTEN_FOLLOWUP_S, db.LISTEN_EXCHANGE_OTHERS, db.LISTEN_EXCHANGE_TURNS) == (300, 3, 3)
    assert db.LISTEN_EXCHANGE_SAID == 160


# ---------------------------------------------------------------- through the gate

def test_the_bots_posted_reply_becomes_the_exchange_and_joins_recent(chan):
    asked_crusader(chan)
    ex = exchange(chan)
    assert ex["to"] == OWNER and ex["bot_said"] == ANSWER and ex["turns"] == 1 and ex["untagged"] == 0 and not ex["asked"]
    assert list(chan._listen()["recent"][LISTEN_CH])[-1] == {"author": "bot", "text": ANSWER}
    dec = chan.gate(0.1)
    say(chan, OWNER, "lol")
    state = dec.states[0]
    assert state["exchange"] == {"bot_said": ANSWER, "seconds_ago": state["exchange"]["seconds_ago"],
                                 "others_since": 0, "asked": False, "turns": 1}
    assert {"author": "bot", "text": ANSWER} in state["recent"]


def test_the_askers_follow_up_reaches_the_answer_with_the_exchange(chan):
    """The follow-up is answered, with the recent exchange in the answer's conversation, and makes turn two; like every
    overheard message it still carries the 👀 hold for a change (the owner, 2026-11-21)."""
    asked_crusader(chan)
    chan.gate(0.95)
    said, _ = say(chan, OWNER, "no, the grand one")
    assert said[-1][0].startswith("Enchant Weapon - Grand Crusader")
    assert chan.holds == [True, True], "a follow-up never skips the hold"
    convo = conversation.context_block(conversation.recall(chan.greg, LISTEN_CH, OWNER))
    assert "anyone have crusader" in convo and ANSWER in convo
    ex = exchange(chan)
    assert ex["turns"] == 2 and ex["untagged"] == 1


def test_a_bystander_is_judged_as_before_and_counts_toward_the_end(chan):
    """Fix round 2: someone the bot did not answer gets no `exchange` and no bot lines in `recent`."""
    asked_crusader(chan)
    dec = chan.gate(0.1)
    said, _ = say(chan, BYSTANDER, "yes")
    assert said == [] and "exchange" not in dec.states[0]
    assert all(r["author"] != "bot" for r in dec.states[0]["recent"])
    assert chan.holds == [True], "nothing handed on"
    assert exchange(chan)["others"] == 1
    dec = chan.gate(0.1)
    say(chan, OWNER, "thanks")
    assert dec.states[0]["exchange"]["others_since"] == 1


def test_the_exchange_ends_after_three_others_or_five_minutes(chan):
    asked_crusader(chan)
    for _ in range(db.LISTEN_EXCHANGE_OTHERS):
        chan.gate(0.0)
        say(chan, BYSTANDER, "brb")
    dec = chan.gate(0.0)
    say(chan, OWNER, "yes")
    assert dec.states[0]["exchange"]["others_since"] == 3, "three others: still live"
    chan.gate(0.0)
    say(chan, BYSTANDER, "brb")
    dec = chan.gate(0.0)
    say(chan, OWNER, "yes")
    assert "exchange" not in dec.states[0], "a fourth: gone, judged as today"
    asked_crusader(chan)
    exchange(chan)["at"] -= db.LISTEN_FOLLOWUP_S + 1
    dec = chan.gate(0.0)
    say(chan, OWNER, "yes")
    assert "exchange" not in dec.states[0], "six minutes later: gone"
    assert all(r["author"] != "bot" for r in dec.states[0]["recent"]), "an over exchange's reply leaves `recent` too"


def test_three_untagged_follow_ups_in_a_row_then_the_person_tags_the_bot(chan):
    asked_crusader(chan)
    for i in range(db.LISTEN_EXCHANGE_TURNS):
        dec = chan.gate(0.95)
        say(chan, OWNER, "and the boots?")
        assert dec.states[0]["exchange"]["turns"] == i + 1
    assert exchange(chan)["untagged"] == 3
    dec = chan.gate(0.0)
    say(chan, OWNER, "and the boots?")
    assert "exchange" not in dec.states[0]
    say(chan, OWNER, "and the boots?", mentions=[chan.user])  # tagged: answered, and the count starts again
    assert exchange(chan)["untagged"] == 0 and exchange(chan)["turns"] == 5
    dec = chan.gate(0.0)
    say(chan, OWNER, "thanks")
    assert dec.states[0]["exchange"]["turns"] == 5


def test_a_formal_question_still_takes_the_next_message_first(chan):
    """The bot's reply asked with choices: the asker's next message is the answer (listen_followup), never a decision."""
    chan.answers["what does mara play?"] = discord_help.Asked("Which Mara?\n• Mara Ashvale\n• Mara Thistle", ["Mara Ashvale", "Mara Thistle"])
    chan.answers["Ashvale"] = "Mara Ashvale plays a Restoration Druid."
    chan.gate(0.99)
    say(chan, OWNER, "what does mara play?")
    assert exchange(chan)["asked"] is True
    dec = chan.gate(0.0)
    said, _ = say(chan, OWNER, "Ashvale")
    assert dec.calls == 0 and said[-1][0].startswith("Mara Ashvale plays")
    assert exchange(chan)["turns"] == 2 and exchange(chan)["untagged"] == 1


def test_a_reply_only_officers_read_never_becomes_an_exchange(chan):
    chan.reply_private = lambda reg_, ch: True
    asked_crusader(chan)
    assert exchange(chan) is None
    assert all(r["author"] != "bot" for r in chan._listen()["recent"][LISTEN_CH])


def test_a_channel_the_bot_does_not_listen_in_keeps_no_exchange(chan):
    said, _ = say(chan, OWNER, "anyone have crusader", cid=OTHER_CH, mentions=[chan.user])
    assert said[-1][0] == ANSWER
    assert exchange(chan, OTHER_CH) is None and OTHER_CH not in chan._listen()["recent"]


def test_the_listen_log_holds_no_text(chan):
    asked_crusader(chan)
    chan.gate(0.95)
    say(chan, OWNER, "no, the grand one")
    raw = chan.log.read_text()
    rows = [json.loads(x) for x in raw.splitlines()]
    assert [r["did"] for r in rows] == ["replied", "replied"]
    assert all(set(r) == {"at", "guild", "channel", "author_id", "p", "mode", "did", "remembered"} for r in rows)
    for words in ("crusader", "Crusader", "Nyx", "grand"):
        assert words not in raw


def test_after_an_answer_an_overheard_change_still_waits_behind_its_eyes(chan):
    """The bot answered a member; the member then tells the channel they will miss a night: held with 👀 as before,
    no change card (the owner, 2026-11-21: an overheard change is never answered with a card). Under
    LISTEN_SELF_ABSENCE: an own absence above it is recorded at once (test_listen_self_absence)."""
    from oibot_gm.configops import ConfigOp, ConfigRequest

    asked_crusader(chan)
    chan.acts = lambda text: "can't make" in text
    chan.verdicts.append(ConfigRequest(kind="change", reply="", ops=[ConfigOp(op="absence", member="Owner", start="2026-12-03")]))
    chan.gate(0.9)
    said, _ = say(chan, OWNER, "i can't make thursday")
    assert said == [("react", "👀")], "the 👀 only: nothing posted"
    assert chan.holds[-1] is True
    assert [r["did"] for r in [json.loads(x) for x in chan.log.read_text().splitlines()]][-1] == "asked"


def test_every_message_in_the_channel_counts_toward_the_end(chan):
    """Tagged ones and those the gate never scored (a wordless message) count too."""
    asked_crusader(chan)
    say(chan, BYSTANDER, "", mentions=[])  # wordless
    assert exchange(chan)["others"] == 1
    say(chan, BYSTANDER, "@bot hi", mentions=[chan.user])  # tagged: answered, and now the exchange is theirs
    assert exchange(chan)["to"] == BYSTANDER and exchange(chan)["others"] == 0


def test_a_mixed_answer_marks_the_exchange_as_asked(chan):
    chan.answers["what does mara play?"] = "I found two characters called Mara. Which one do you mean?"
    chan.gate(0.99)
    say(chan, OWNER, "what does mara play?")
    assert exchange(chan)["asked"] is True


def test_a_click_on_the_eyes_is_a_deliberate_ask_not_an_untagged_follow_up(chan):
    import asyncio
    import types

    asked_crusader(chan)
    chan.gate(0.6)  # unsure: 👀
    said, _ = say(chan, OWNER, "and the boots?")
    assert said == [("react", "👀")]
    mid = next(iter(chan._listen()["asks"]))
    payload = types.SimpleNamespace(emoji="👀", message_id=mid, user_id=OWNER, channel_id=LISTEN_CH, guild_id=1)
    asyncio.run(chan.on_raw_reaction_add(payload))
    assert exchange(chan)["turns"] == 2 and exchange(chan)["untagged"] == 0
    assert chan._listen()["clicked"] == set()
