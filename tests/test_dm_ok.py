"""Jon, 2026-12-14: the bot asks an officer before it DMs anyone about an event. Every DM it would send on its own (the
sheet's opening DMs, the signup reminder, an automatic fill ask, the lock's Confirm asks) waits as a batch on the event
(dm_ok) with a card in the officers' channel, and goes out only on an officer's Send, to the people they kept. Don't send
and a lapse send nothing. The DMs tab shows what waits and how each person answered."""
from __future__ import annotations

import asyncio

import pytest
from conftest import first_slot, join
from test_parity_verbs import Bot, Chan
from test_raid_night import NightBot, locked_ten, short_one

from oibot_gm import dm_ok, event_activity
from oibot_gm import raidcycle as rc
from oibot_gm.dm_ok_post import DmOkButton
from oibot_gm.registry import RegistryError

pytestmark = pytest.mark.dm_ok
RID = "barrow_deeps"


def run(coro):
    return asyncio.run(coro)


def plain_event(reg, rs, **switches):
    reg.set_raid_overrides(RID, {"first_open": "2026-01-01T00:00"}, "t")
    reg.set_schedule("plain", {"kind": "weekly", "slots": "Tue 19:30", "name": "Plain nights", **switches}, "t", raid=RID)
    return rc.open_run(reg, rs, RID, first_slot(reg, RID), by="t", schedule="plain")


def real(reg, n: int, name: str):
    uid = 500_000_000_000_000_000 + n
    reg.add_character(uid, name, name, "Warrior", "Fury", None, True)
    return reg.members[uid]


class Card:
    def __init__(self, mid, channel, content):
        self.id, self.channel, self.content = mid, channel, content

    async def edit(self, content=None, **kw):
        self.content = content


class Officers(Chan):
    """An officers' channel whose cards can be fetched and edited."""

    def __init__(self, cid, name):
        super().__init__(cid, name)
        self.cards: dict[int, Card] = {}

    async def send(self, content=None, **kw):
        await super().send(content, **kw)
        c = Card(9000 + len(self.sent), self, content)
        self.cards[c.id] = c
        return c

    async def fetch_message(self, mid):
        return self.cards[int(mid)]


class OfficerBot(Bot):
    """Bot with an officers' channel, so the hold's card is posted and edited."""

    def __init__(self, reg, rs):
        super().__init__(reg, rs)
        self.officers = Officers(4242, "officers")
        self.channels[self.officers.id] = self.officers

    def officer_channel(self, reg, ev=None):
        return self.officers


def three(reg):
    return [real(reg, i, n) for i, n in enumerate(("Ashdan", "Mordil", "Votam"), 1)]


def test_the_reminder_waits_for_an_officer_and_goes_only_to_those_kept(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    a, b, c = three(reg)
    bot = OfficerBot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    assert bot.dms == {} and ev.nudged == [], "nothing is sent on its own"
    [h] = dm_ok.waiting(ev)
    assert h.kind == "reminder" and {a.discord_id, b.discord_id, c.discord_id} <= set(h.uids)
    assert h.card, "the officers' card is posted"
    line = run(bot.send_hold(reg, rs, ev, h.id, by="Jon", ids=[a.discord_id, b.discord_id]))
    assert set(bot.dms) == {a.discord_id, b.discord_id}
    assert h.state == "sent" and set(h.sent) == {a.discord_id, b.discord_id} and line == "Jon sent it to 2 people."
    assert ev.dms[-1]["kind"] == "reminder"
    with pytest.raises(RegistryError):
        run(bot.send_hold(reg, rs, ev, h.id, by="Jon"))


def test_someone_who_answered_meanwhile_gets_no_reminder(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    a, b, _c = three(reg)
    bot = Bot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    [h] = dm_ok.waiting(ev)
    join(reg, rs, ev, [a])
    run(bot.send_hold(reg, rs, ev, h.id, by="Jon"))
    assert a.discord_id not in bot.dms and b.discord_id in bot.dms


def test_dont_send_sends_nothing(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    three(reg)
    bot = OfficerBot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    [h] = dm_ok.waiting(ev)
    assert run(bot.drop_hold(reg, rs, ev, h.id, by="Jon")) == "Jon chose not to send it."
    assert bot.officers.cards[h.card[1]].content.endswith("Jon chose not to send it.")
    assert bot.dms == {} and h.state == "dropped" and not dm_ok.waiting(ev)


def test_the_opening_dms_wait_too(reg, rs):
    ev = plain_event(reg, rs, open_dm=True)
    a, b, c = three(reg)
    bot = Bot(reg, rs)
    team = rc.run_team(reg, ev)
    assert run(bot.dm_on_open(reg, rs, ev, team)) == 0 and bot.dms == {}
    [h] = dm_ok.waiting(ev)
    assert h.kind == "open"
    run(bot.send_hold(reg, rs, ev, h.id, by="Jon", ids=[c.discord_id]))
    assert set(bot.dms) == {c.discord_id}


def test_a_held_batch_lapses_once_it_can_no_longer_go(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    three(reg)
    bot = OfficerBot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    [h] = dm_ok.waiting(ev)
    ev.state = "locked"
    assert run(bot.lapse_holds(reg, rs, ev)) == 1
    assert h.state == "lapsed" and dm_ok.done_line(h) == "The event locked before anyone sent it."
    assert bot.dms == {}
    card = bot.officers.cards[h.card[1]]
    assert len(bot.officers.sent) == 1 and card.content.endswith("The event locked before anyone sent it.")


def test_one_batch_per_kind_grows_instead_of_a_second(reg, rs):
    ev = plain_event(reg, rs)
    a, b, c = three(reg)
    h1, new1 = dm_ok.hold(ev, "reminder", [a.discord_id])
    h2, new2 = dm_ok.hold(ev, "reminder", [a.discord_id, b.discord_id])
    assert new1 and not new2 and h1 is h2 and h1.uids == [a.discord_id, b.discord_id]
    assert dm_ok.hold(ev, "reminder", []) == (None, False)


def test_an_automatic_fill_ask_waits_and_an_officers_own_send_does_not(reg, rs):
    bot = NightBot(reg, rs)
    ev, _seated = short_one(reg, rs)
    team = rc.run_team(reg, ev)
    sent, _ = run(bot.run_fill(reg, rs, ev, team))
    assert sent == [] and not [a for a in ev.fill_asks if a.pending]
    [h] = dm_ok.waiting(ev)
    assert h.kind == "fill" and h.uids and h.lapse_at
    assert run(bot.run_fill(reg, rs, ev, team))[0] == [] and len(ev.dm_holds) == 1, "no second batch while one waits"
    run(bot.send_hold(reg, rs, ev, h.id, by="Jon"))
    asked = [a for a in ev.fill_asks if a.pending]
    assert asked and {a.discord_id for a in asked} <= set(h.uids) and h.state == "sent"


def test_an_officers_fill_send_goes_at_once(reg, rs):
    bot = NightBot(reg, rs)
    ev, _seated = short_one(reg, rs)
    sent, _ = run(bot.run_fill(reg, rs, ev, rc.run_team(reg, ev), by="Jon", approved_by="Jon"))
    assert sent and not ev.dm_holds


def test_the_locks_confirm_asks_wait(reg, rs):
    bot = NightBot(reg, rs)
    ev, seated = locked_ten(reg, rs, confirm_hours=1)
    team = rc.run_team(reg, ev)
    assert run(bot.send_confirmations(reg, rs, ev, team, "scheduler")) == 0
    assert ev.confirmations_sent_at, "the recovery step does not send it behind the officers' back"
    assert not any(a for m in seated for a in reg.members[m.discord_id].placement_asks if a["roster"] == ev.team)
    [h] = dm_ok.waiting(ev)
    assert h.kind == "confirm" and set(h.uids) == {m.discord_id for m in seated}
    keep = [m.discord_id for m in seated[:3]]
    run(bot.send_hold(reg, rs, ev, h.id, by="Jon", ids=keep))
    asked = {m.discord_id for m in seated if [a for a in reg.members[m.discord_id].placement_asks if a["roster"] == ev.team]}
    assert asked == set(keep)
    assert rc.expire_confirmations(reg, rs, ev) == [], "nobody who was never asked loses a seat"


def test_the_dms_tab_shows_what_waits_and_each_person(reg, rs):
    ev = plain_event(reg, rs, nudge=True)
    a, b, c = three(reg)
    bot = Bot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    d = event_activity.activity_json(reg, rs, ev)
    assert d["holds_bar"] == "1 DM waits for your OK"
    [row] = d["holds"]
    assert row["kind_label"] == "Signup reminder" and row["count"] >= 3
    assert row["confirm"]["many"][0] == "{n} people get the Signup reminder DM."
    waiting = [e for e in d["each"] if e["waiting"]]
    assert {e["person"]["uid"] for e in waiting} >= {str(a.discord_id), str(b.discord_id)}
    assert waiting[0]["lines"][0]["answer"] == "Waits for your OK"
    run(bot.send_hold(reg, rs, ev, row["id"], by="Jon", ids=[a.discord_id]))
    rc.set_signup(reg, rs, ev, a, None, "sub", source="member")
    d = event_activity.activity_json(reg, rs, ev)
    assert d["holds"] == [] and d["holds_bar"] is None
    mine = next(e for e in d["each"] if e["person"]["uid"] == str(a.discord_id))
    assert [ln["kind_label"] for ln in mine["lines"]] == ["Signup reminder"] and mine["lines"][0]["answer"].startswith("Bench")


def test_the_card_buttons_carry_the_guild_and_the_batch():
    b = DmOkButton("demo", "bd-abc123", "0a1b2c3d", "send", n=15)
    assert b.item.custom_id == "dmok.demo:bd-abc123:0a1b2c3d:send" and b.item.label == "Send to 15"
    assert DmOkButton.__discord_ui_compiled_template__.fullmatch(b.item.custom_id)
    assert DmOkButton("demo", "k", "0a1b2c3d", "pick").item.label == "Choose who"


def test_dont_send_on_a_fill_batch_is_not_asked_again_until_the_need_changes(reg, rs):
    bot = NightBot(reg, rs)
    ev, seated = short_one(reg, rs)
    team = rc.run_team(reg, ev)
    run(bot.run_fill(reg, rs, ev, team))
    [h] = dm_ok.waiting(ev)
    run(bot.drop_hold(reg, rs, ev, h.id, by="Jon"))
    for _ in range(3):  # the scheduler's next minutes, an answer, a freed seat's refill: the same need
        assert run(bot.run_fill(reg, rs, ev, team))[0] == []
    assert len(ev.dm_holds) == 1 and not dm_ok.waiting(ev), "no new batch, no new card"
    rc.free_seat(reg, rs, ev, seated[-2].discord_id, "no-confirm")  # another seat frees: a new need
    run(bot.run_fill(reg, rs, ev, team))
    assert len(dm_ok.waiting(ev)) == 1 and len(ev.dm_holds) == 2


def test_an_officers_send_goes_out_while_automatic_asks_are_paused(reg, rs):
    bot = NightBot(reg, rs)
    ev, _seated = short_one(reg, rs)
    team = rc.run_team(reg, ev)
    run(bot.run_fill(reg, rs, ev, team))
    [h] = dm_ok.waiting(ev)
    run(bot.set_autofill_paused(reg, rs, ev, True, by="Jon"))
    run(bot.send_hold(reg, rs, ev, h.id, by="Jon"))
    assert h.state == "sent" and h.sent and [a for a in ev.fill_asks if a.pending]
