"""`/raid assign` (flows_assign.py; plan 2026-12-02-board-assignments Task 9, spec §5 "Discord, officers") driven end to
end with the wizard harness (every screen linted against Discord's limits): each pick writes through the real
RaidMixin.assign at once and the hub is drawn again; only what someone on the roster can do is offered; a label's text
is validated by the write; officers only; an event of several rosters asks for the roster first."""
from __future__ import annotations

import asyncio

import pytest
from test_assignments_ops import ONE_ROSTER, TWO_ROSTERS, assign_event
from test_parity_verbs import Bot
from wizard_harness import Harness

from oibot_gm import discord_registry, wizard_flows  # noqa: F401 — registers the flows
from oibot_gm.assignments import RosterAssignments
from oibot_gm.constants import PAGE_WORDS
from oibot_gm.wizard import FLOWS

W = PAGE_WORDS["assignments"]


@pytest.fixture
def officer(monkeypatch):
    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)


def harness(reg, rs):
    bot = Bot(reg, rs)
    return Harness(reg, rs, client=bot), bot


def stored(rs, ev):
    """Roster 1's stored assignments (an empty set when nothing is kept)."""
    return rs.events[ev.key].assignments.get("0") or RosterAssignments()


def test_wizard_writes_each_kind(reg, rs, officer):
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        assert h.buttons() == [W["debuffs"], W["blessings"], W["custom"], "Done"]
        assert h.text.startswith(f"**Barrow Deeps · {W['title']}**"), "nothing assigned: the title alone"
        # a row given
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")  # Armor
        assert h.selects() == ["Pick who keeps it up"]
        await h.pick("Pick who keeps it up", "p0")  # Brakk
        assert stored(rs, ev).rows == {"armor": "Brakk"}
        assert "Sunder Armor — **Brakk**" in h.text and h.buttons()[-1] == "Done", "back on the hub, drawn again"
        # the row cleared: Nobody
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        sel = h.screen["view"].children[0]
        assert [o.label for o in sel.options][-1] == "Nobody" and next(o for o in sel.options if o.label == "Brakk").default
        await h.pick("Pick who keeps it up", "x")
        assert stored(rs, ev).rows == {}
        # a kit's choice
        await h.press(W["debuffs"])
        sel = h.screen["view"].children[0]
        nyx = next(o.value for o in sel.options if o.label == "Curses · Nyx")
        await h.pick("Pick a debuff", nyx)
        sel = h.screen["view"].children[0]
        reck = next(o.value for o in sel.options if o.label == "Curse of Recklessness")
        await h.pick("Pick what Nyx brings", reck)
        assert stored(rs, ev).kits == {"curse": {"Nyx": "recklessness"}}
        # a blessing for every class, then one class
        await h.press(W["blessings"])
        sel = h.screen["view"].children[0]
        await h.pick("Pick a paladin", next(o.value for o in sel.options if o.label == "Tessa"))
        sel = next(s for s in h.screen["view"].children if getattr(s, "placeholder", "") == W["all"])
        await h.pick(W["all"], next(o.value for o in sel.options if o.label == "Blessing of Kings"))
        assert stored(rs, ev).blessings == {"Tessa": {"*": "kings"}}
        assert h.text.endswith("\n**Tessa**"), "back on the paladin's screen"
        sel = next(s for s in h.screen["view"].children if getattr(s, "placeholder", "") == "Pick a class")
        await h.pick("Pick a class", next(o.value for o in sel.options if o.label == "Warrior"))
        sel = h.screen["view"].children[0]
        await h.pick("Pick a blessing", next(o.value for o in sel.options if o.label == "Blessing of Might"))
        assert stored(rs, ev).blessings == {"Tessa": {"*": "kings", "Warrior": "might"}}
        await h.press("Back")  # the paladin's screen → the paladins
        await h.press("Back")  # → the hub
        # a new label, people on and off it, then removed
        await h.press(W["custom"])
        await h.pick("Pick a label", "+")
        await h.submit(text="  Interrupts ")
        assert [lb.text for lb in stored(rs, ev).labels] == ["Interrupts"]
        ph = W["add_person"].format(label="Interrupts")
        sel = h.screen["view"].children[0]
        assert sel.min_values == 0 and sel.max_values == len(sel.options)
        val = {o.label: o.value for o in sel.options}
        await h.pick(ph, val["Sile"], val["Fen"])
        assert stored(rs, ev).labels[0].who == ["Sile", "Fen"]
        await h.pick(ph, val["Fen"], val["Odda"])
        assert stored(rs, ev).labels[0].who == ["Fen", "Odda"]
        await h.press(W["remove_label"].format(label="Interrupts"))
        assert stored(rs, ev).labels == []
        await h.press("Back")
        assert "Curse of Recklessness — **Nyx**" in h.text and "**Tessa** — " in h.text
        await h.press("Done")
        assert h.screen["view"] is None and "Curse of Recklessness — **Nyx**" in h.text, "Done leaves the final state"
    asyncio.run(go())
    assert any("(by Tester)." in line for line in rs.events[ev.key].log), "RaidMixin.assign wrote it, naming the officer"


def test_a_refusal_is_one_sentence_then_back_to_the_hub(reg, rs, officer):
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up", "p0")
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up", "p0")  # Brakk again: R7 refuses, never toggles
        assert h.text.endswith("❌ Brakk already has Sunder Armor.") and h.buttons() == ["Back"]
        await h.press("Back")
        assert "Done" in h.buttons()
    asyncio.run(go())
    assert stored(rs, ev).rows == {"armor": "Brakk"}


def test_wizard_offers_only_what_the_roster_can_do(reg, rs, officer):
    assign_event(reg, rs, layout=[["Brakk", "Odda", "Ilse"], ["Aldric"]], bench=())
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        assert h.buttons() == [W["debuffs"], W["custom"], "Done"], "no paladin: no Blessings"
        await h.press(W["debuffs"])
        labels = [o.label for o in h.screen["view"].children[0].options]
        assert "Faerie Fire" not in labels and not any(x.startswith("Curses") for x in labels), "nobody can: not offered"
        await h.pick("Pick a debuff", "r0")
        opts = h.screen["view"].children[0].options
        assert "Nobody" not in [o.label for o in opts], "nobody holds it: no Nobody"
        assert {o.label for o in opts} <= {"Brakk", "Odda", "Aldric"} and all(o.description for o in opts), "the spell they'd use"
    asyncio.run(go())


def test_new_label_form_validates(reg, rs, officer):
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        for bad, why in (("x" * 41, "A label is at most 40 characters long."), ("Kicks\nStuns", "A label is one line of text.")):
            await h.press(W["custom"])
            await h.pick("Pick a label", "+")
            assert h.modal is not None and h.modal._items["text"].max_length == 40
            await h.submit(text=bad)
            assert h.text.endswith(f"❌ {why}") and h.buttons() == ["Back"]
            await h.press("Back")
    asyncio.run(go())
    assert stored(rs, ev) == RosterAssignments(), "nothing stored"


def test_non_officer_is_refused(reg, rs, monkeypatch):
    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: False)
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)
    asyncio.run(FLOWS["raid_assign"](h.command(), reg))
    assert h.text == "Officers only." and h.screen["view"] is None
    assert not rs.events[ev.key].assignments


def test_an_officer_who_loses_the_role_is_refused_at_the_next_press(reg, rs, monkeypatch):
    who = {"officer": True}
    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: who["officer"])
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        who["officer"] = False
        with pytest.raises(AssertionError):
            await h.press(W["debuffs"])
    asyncio.run(go())
    assert not rs.events[ev.key].assignments


def test_two_rosters_ask_for_the_roster_first(reg, rs, officer):
    ev = assign_event(reg, rs, layout=TWO_ROSTERS)
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        assert h.selects() == ["Pick the roster"]
        assert [o.label for o in h.screen["view"].children[0].options] == ["Roster 1", "Roster 2"]
        await h.pick("Pick the roster", "1")
        assert h.text.startswith(f"**Barrow Deeps · Roster 2 · {W['title']}**")
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        assert [o.label for o in h.screen["view"].children[0].options] == ["Aldric"], "roster 2's people only"
        await h.pick("Pick who keeps it up", "p0")
    asyncio.run(go())
    assert rs.events[ev.key].assignments["1"].rows == {"armor": "Aldric"} and "0" not in rs.events[ev.key].assignments


def test_one_roster_goes_straight_to_the_hub(reg, rs, officer):
    assign_event(reg, rs, layout=ONE_ROSTER)
    h, _ = harness(reg, rs)
    asyncio.run(FLOWS["raid_assign"](h.command(), reg))
    assert h.selects() == [] and "Done" in h.buttons()
