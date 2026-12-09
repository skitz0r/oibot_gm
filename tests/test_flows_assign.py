"""`/raid assign` (flows_assign.py; plan 2026-12-02-board-assignments Task 9, spec §5 "Discord, officers") driven end to
end with the wizard harness (every screen linted against Discord's limits): each pick writes through the real
RaidMixin.assign at once and the hub is drawn again; only what someone on the roster can do is offered; a label's text
is validated by the write; officers only; an event of several rosters asks for the roster first."""
from __future__ import annotations

import asyncio

import pytest
from conftest import open_test_run
from test_assignments_ops import ONE_ROSTER, TWO_ROSTERS, assign_event
from test_parity_verbs import Bot
from wizard_harness import Harness

from oibot_gm import discord_registry, wizard_flows  # noqa: F401 — registers the flows
from oibot_gm.assignments import RosterAssignments
from oibot_gm import raidcycle as rc
from oibot_gm.constants import PAGE_WORDS
from oibot_gm.flows_assign import ENDED
from oibot_gm.flows_roster import OFFICERS_ONLY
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
        assert stored(rs, ev).rows == {"armor": ["Brakk"]}
        assert "Sunder Armor — **Brakk**" in h.text and h.buttons()[-1] == "Done", "back on the hub, drawn again"
        # a second person beside the first (Jon, 2026-12-09: two on Armor): a multi-select
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        sel = h.screen["view"].children[0]
        assert sel.min_values == 0 and sel.max_values == len(sel.options) and "Nobody" not in [o.label for o in sel.options]
        assert next(o for o in sel.options if o.label == "Brakk").default
        await h.pick("Pick who keeps it up", opt(h, "Pick who keeps it up", "Brakk"), opt(h, "Pick who keeps it up", "Odda"))
        assert stored(rs, ev).rows == {"armor": ["Brakk", "Odda"]}
        assert "Sunder Armor — **Brakk**" in h.text and "Expose Armor — **Odda**" in h.text
        # the row cleared: nobody picked
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up")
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
    h, bot = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up", "p0")
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        odda = opt(h, "Pick who keeps it up", "Odda")
        await bot.board_move(reg, rs, rs.events[ev.key], "Odda", None, by="Other")  # off the board since the screen was drawn
        await h.pick("Pick who keeps it up", "p0", odda)
        assert h.text.endswith("❌ Odda is not in a group of this roster.") and h.buttons() == ["Back"], h.text
        await h.press("Back")
        assert "Done" in h.buttons()
    asyncio.run(go())
    assert stored(rs, ev).rows == {"armor": ["Brakk"]}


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
        view, itx = h.screen["view"], h._on_screen()
        assert await view.interaction_check(itx) is False, "the guard refused the press"
        assert h.text == OFFICERS_ONLY and h.screen["kw"]["ephemeral"], "in the officers-only words"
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
    assert rs.events[ev.key].assignments["1"].rows == {"armor": ["Aldric"]} and "0" not in rs.events[ev.key].assignments


def test_one_roster_goes_straight_to_the_hub(reg, rs, officer):
    assign_event(reg, rs, layout=ONE_ROSTER)
    h, _ = harness(reg, rs)
    asyncio.run(FLOWS["raid_assign"](h.command(), reg))
    assert h.selects() == [] and "Done" in h.buttons()


def opt(h, placeholder, label):
    """The value of the option labelled `label` in the select `placeholder` on the current screen."""
    sel = next(x for x in h.screen["view"].children if getattr(x, "placeholder", "") == placeholder)
    return next(o.value for o in sel.options if o.label == label)


def test_none_clears_and_none_again_writes_nothing(reg, rs, officer):
    ev = assign_event(reg, rs)
    h, bot = harness(reg, rs)
    run = rs.events[ev.key]

    async def kit(choice):
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", opt(h, "Pick a debuff", "Curses · Nyx"))
        await h.pick("Pick what Nyx brings", opt(h, "Pick what Nyx brings", choice))

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        await kit("Curse of Recklessness")
        await kit("None")
        assert stored(rs, ev).kits == {}, "kit None clears"
        n = len(run.log)
        await kit("None")
        assert len(run.log) == n and "Done" in h.buttons(), "None on None: no write, no log line, back on the hub"
        # blessings: All, then None for All; a class, then None for that class
        await h.press(W["blessings"])
        await h.pick("Pick a paladin", opt(h, "Pick a paladin", "Tessa"))
        await h.pick(W["all"], opt(h, W["all"], "Blessing of Kings"))
        await h.pick(W["all"], opt(h, W["all"], "None"))
        assert stored(rs, ev).blessings == {}, "None for every class clears the row"
        n = len(run.log)
        await h.pick(W["all"], opt(h, W["all"], "None"))
        assert len(run.log) == n, "None on nothing: no write"
        await h.pick("Pick a class", opt(h, "Pick a class", "Warrior"))
        await h.pick("Pick a blessing", opt(h, "Pick a blessing", "Blessing of Might"))
        assert stored(rs, ev).blessings == {"Tessa": {"Warrior": "might"}}
        await h.pick("Pick a class", opt(h, "Pick a class", "Warrior"))
        await h.pick("Pick a blessing", opt(h, "Pick a blessing", "None"))
        assert stored(rs, ev).blessings == {}, "None for one class clears that cell"
        n = len(run.log)
        await h.pick("Pick a class", opt(h, "Pick a class", "Warrior"))
        await h.pick("Pick a blessing", opt(h, "Pick a blessing", "None"))
        assert len(run.log) == n, "None on an empty cell: no write"
        # nobody picked on a row someone else cleared meanwhile: no write, no refusal
        await h.press("Back")
        await h.press("Back")
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up", "p0")
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await bot.assign(reg, rs, run, 0, "row:armor", by="Other", via="web")
        n = len(run.log)
        await h.pick("Pick who keeps it up")
        assert len(run.log) == n and "Done" in h.buttons() and "❌" not in h.text
    asyncio.run(go())


def test_unpicking_takes_the_row_from_the_holder_the_screen_showed(reg, rs, officer):
    """The screen is drawn with Brakk on; another officer adds Odda before the submit: unpicking Brakk takes it from him
    alone (ruling R7, value "off" for Brakk) and Odda, not on the screen as drawn, keeps it."""
    ev = assign_event(reg, rs)
    h, bot = harness(reg, rs)
    run = rs.events[ev.key]

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up", opt(h, "Pick who keeps it up", "Brakk"))
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await bot.assign(reg, rs, run, 0, "row:armor", "Odda", by="Other", via="web")
        await h.pick("Pick who keeps it up")
        assert "❌" not in h.text and "Done" in h.buttons(), h.text
        assert stored(rs, ev).rows == {"armor": ["Odda"]}, "the other officer's pick stands"
        assert run.log[-1] == "Brakk no longer keeps up Armor (by Tester)."
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up")
        assert stored(rs, ev).rows == {} and run.log[-1] == "Odda no longer keeps up Armor (by Tester)."
    asyncio.run(go())


def test_a_class_given_alls_blessing_is_a_write(reg, rs, officer):
    """All is Kings; Kings picked for Warrior is a write (judged on the cell's own pick, not on what it gets from All):
    the officer's pick is stored and logged, never dropped as a no-op. Kings again on that cell is the no-op."""
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)
    run = rs.events[ev.key]

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        await h.press(W["blessings"])
        await h.pick("Pick a paladin", opt(h, "Pick a paladin", "Tessa"))
        await h.pick(W["all"], opt(h, W["all"], "Blessing of Kings"))
        await h.pick("Pick a class", opt(h, "Pick a class", "Warrior"))
        await h.pick("Pick a blessing", opt(h, "Pick a blessing", "Blessing of Kings"))
        assert stored(rs, ev).blessings == {"Tessa": {"*": "kings", "Warrior": "kings"}}
        n = len(run.log)
        await h.pick("Pick a class", opt(h, "Pick a class", "Warrior"))
        await h.pick("Pick a blessing", opt(h, "Pick a blessing", "Blessing of Kings"))
        assert len(run.log) == n, "Kings on a cell that stores Kings: no write"
        await h.pick("Pick a class", opt(h, "Pick a class", "Rogue"))
        await h.pick("Pick a blessing", opt(h, "Pick a blessing", "None"))
        assert stored(rs, ev).blessings == {"Tessa": {"*": "kings", "Warrior": "kings", "Rogue": ""}}, "None over All is stored too"
    asyncio.run(go())
    assert any(line == "Tessa gives Blessing of Kings to warriors (by Tester)." for line in run.log)


def test_the_label_select_posts_only_the_officers_own_changes(reg, rs, officer):
    ev = assign_event(reg, rs)
    h, bot = harness(reg, rs)
    run = rs.events[ev.key]
    ph = W["add_person"].format(label="Kicks")

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        await h.press(W["custom"])
        await h.pick("Pick a label", "+")
        await h.submit(text="Kicks")
        await h.pick(ph, opt(h, ph, "Sile"))
        assert stored(rs, ev).labels[0].who == ["Sile"]
        drawn = {o.label: o.value for o in h.screen["view"].children[0].options}
        # another officer puts Fen on and takes Sile off after this screen was drawn
        await bot.assign(reg, rs, run, 0, "label", "Fen", "on", "Kicks", by="Other", via="web")
        await bot.assign(reg, rs, run, 0, "label", "Sile", "off", "Kicks", by="Other", via="web")
        n = len(run.log)
        await h.pick(ph, drawn["Sile"])  # submitted unchanged: Sile as drawn, Fen not touched
        assert len(run.log) == n and stored(rs, ev).labels[0].who == ["Fen"], "nothing posted: the other officer's change stands"
        drawn = {o.label: o.value for o in h.screen["view"].children[0].options}
        await bot.assign(reg, rs, run, 0, "label", "Sile", "on", "Kicks", by="Other", via="web")
        n = len(run.log)
        await h.pick(ph, drawn["Fen"], drawn["Odda"])  # one real change: Odda on
        assert len(run.log) == n + 1 and stored(rs, ev).labels[0].who == ["Fen", "Sile", "Odda"], "only Odda posted"
    asyncio.run(go())


BIG = [f"Brakk{n}" for n in range(28)] + ["Odda", "Sile", "Thorn", "Tessa"]  # 32 on one roster, 29 who can keep up Armor


def big_event(reg, rs):
    ev = open_test_run(reg, rs)
    cls_spec = {"Odda": ("Rogue", "Combat"), "Sile": ("Druid", "Guardian"), "Thorn": ("Warlock", "Affliction"),
                "Tessa": ("Paladin", "Retribution")}
    ev.signups = {}
    for i, n in enumerate(BIG):
        cls, spec = cls_spec.get(n, ("Warrior", "Fury"))
        ev.signups[str(7300 + i)] = rc.Signup(discord_id=7300 + i, display_name=n, character=n, cls=cls, spec=spec,
                                               role=reg.profile.spec(cls, spec).role, status="in")
    ev.layout = [BIG[:16], BIG[16:]]
    rs.save(ev, "board (t)")
    return ev


def test_a_roster_past_25_pages(reg, rs, officer):
    ev = big_event(reg, rs)
    h, _ = harness(reg, rs)
    run = rs.events[ev.key]

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        assert h.selects() == [], "one roster"
        # a row with more than 25 candidates: More reaches the rest, page 2's submit leaves page 1 as it was
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        await h.pick("Pick who keeps it up (1/2)", opt(h, "Pick who keeps it up (1/2)", "Brakk0"))
        await h.press(W["debuffs"])
        await h.pick("Pick a debuff", "r0")
        first = [o.label for o in h.screen["view"].children[0].options]
        assert first[0] == "Brakk0" and len(first) == 25
        await h.press("More →")
        assert h.selects() == ["Pick who keeps it up (2/2)"]
        await h.pick("Pick who keeps it up (2/2)", opt(h, "Pick who keeps it up (2/2)", "Odda"))
        assert stored(rs, ev).rows == {"armor": ["Brakk0", "Odda"]}
        # a label over 32 people: page 2's submit posts page 2's differences only
        await h.press(W["custom"])
        await h.pick("Pick a label", "+")
        await h.submit(text="Kicks")
        ph = W["add_person"].format(label="Kicks")
        p1 = f"{ph} (1/2)"
        sel = h.screen["view"].children[0]
        assert len(sel.options) == 25 and sel.min_values == 0 and sel.max_values == 25
        await h.pick(p1, opt(h, p1, "Brakk0"), opt(h, p1, "Brakk1"))
        assert stored(rs, ev).labels[0].who == ["Brakk0", "Brakk1"]
        await h.press("More →")
        p2 = f"{ph} (2/2)"
        sel = h.screen["view"].children[0]
        assert [o.label for o in sel.options] == BIG[25:] and sel.max_values == len(BIG) - 25
        n = len(run.log)
        await h.pick(p2, opt(h, p2, "Tessa"))
        assert len(run.log) == n + 1 and stored(rs, ev).labels[0].who == ["Brakk0", "Brakk1", "Tessa"], "page 1 as it was"
        assert h.selects() == [p2], "still on page 2"
    asyncio.run(go())


def test_an_event_gone_from_the_store_ends_with_the_sentence(reg, rs, officer):
    ev = assign_event(reg, rs)
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        rs.events.pop(ev.key)
        await h.press(W["custom"])
        assert h.text.endswith(ENDED) and h.screen["view"] is None
    asyncio.run(go())


def test_totems_a_shaman_then_an_element_then_a_totem(reg, rs, officer):
    """Spec §9: the Totems part is offered only with a shaman on the roster; a shaman → one of the four kits (each with
    what is picked now) → a totem or None; each pick writes at once and comes back to the shaman's kits."""
    import test_assignments_ops as ops_t

    ops_t.PEOPLE.update({"Korr": ("Shaman", "Restoration")})
    ev = assign_event(reg, rs, layout=[["Korr", "Thorn"], []], bench=())
    h, _ = harness(reg, rs)

    async def go():
        await FLOWS["raid_assign"](h.command(), reg)
        assert h.buttons() == [W["debuffs"], "Totems", W["custom"], "Done"]
        await h.press(W["debuffs"])
        assert not any("totem" in o.label.lower() for o in h.screen["view"].children[0].options), "grouped kits are their own part"
        await h.press("Back")
        await h.press("Totems")
        await h.pick("Pick a shaman", opt(h, "Pick a shaman", "Korr"))
        assert [o.label for o in h.screen["view"].children[0].options] == ["Earth totem", "Fire totem", "Water totem", "Air totem"]
        await h.pick("Pick what Korr brings", opt(h, "Pick what Korr brings", "Earth totem"))
        assert [o.label for o in h.screen["view"].children[0].options] == ["None", "Strength of Earth Totem", "Stoneskin Totem", "Tremor Totem"]
        await h.pick("Pick what Korr brings", opt(h, "Pick what Korr brings", "Stoneskin Totem"))
        assert stored(rs, ev).kits == {"totem_earth": {"Korr": "stoneskin"}}
        earth = next(o for o in h.screen["view"].children[0].options if o.label == "Earth totem")
        assert earth.description == "Stoneskin Totem", "back on Korr's kits, the pick beside its kit"
        await h.pick("Pick what Korr brings", opt(h, "Pick what Korr brings", "Earth totem"))
        await h.pick("Pick what Korr brings", opt(h, "Pick what Korr brings", "None"))
        assert stored(rs, ev).kits == {}
        await h.pick("Pick what Korr brings", opt(h, "Pick what Korr brings", "Water totem"))
        await h.pick("Pick what Korr brings", opt(h, "Pick what Korr brings", "Mana Spring Totem"))
        await h.press("Back")  # Korr's kits → the shamans
        await h.press("Back")  # → the hub
        assert "**Totems**\n**Korr** — Mana Spring" in h.text
    asyncio.run(go())
