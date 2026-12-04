"""Totems on the raid board (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §9, the owner 2026-12-03):
four kits of one group (assignments.yaml `group: totems`), a pick per element per shaman, drawn as ONE card and
posted per person. Storage, ops and life are the kits' own: these tests pin that the group rides on them unchanged.
People are invented names (test_assignments.PEOPLE plus the shamans below)."""
from __future__ import annotations

import asyncio

import pytest
from test_assignments import PEOPLE, open_event

from oibot_gm import assignments as asg
from oibot_gm import raidcycle as rc

PEOPLE.update({"Korr": ("Shaman", "Restoration", "in"), "Vela": ("Shaman", "Enhancement", "in")})
TOTEMS = ["totem_earth", "totem_fire", "totem_water", "totem_air"]


# ---------------------------------------------------------------- the profile

def test_profile_groups_the_four_totem_kits(profile):
    d = profile.assignments
    assert [g.id for g in d.groups] == ["totems"] and d.groups[0].name == "Totems"
    assert [k.id for k in d.grouped("totems")] == TOTEMS
    assert [k.short for k in d.grouped("totems")] == ["Earth", "Fire", "Water", "Air"]
    assert all(k.providers == ["Shaman:*"] for k in d.grouped("totems"))
    assert d.kit("curse").group == "" and d.kit("judgement").group == ""
    assert [c.id for c in d.kit("totem_earth").choices] == ["strength_of_earth", "stoneskin", "tremor"]
    assert [c.id for c in d.kit("totem_fire").choices] == ["flametongue", "searing", "magma", "frost_resistance"]
    assert [c.id for c in d.kit("totem_water").choices] == ["mana_spring", "healing_stream", "poison_cleansing",
                                                            "disease_cleansing", "fire_resistance"]
    assert [c.id for c in d.kit("totem_air").choices] == ["windfury", "grace_of_air", "grounding", "nature_resistance", "windwall"]
    every = [c for k in d.grouped("totems") for c in k.choices]
    assert all(c.short and "Totem" not in c.short and c.name.endswith("Totem") for c in every)
    assert not {"mana_tide", "fire_nova", "earthbind", "stoneclaw", "sentry"} & {c.id for c in every}


# ---------------------------------------------------------------- the page

def test_view_draws_one_totems_card_with_a_line_per_shaman(reg):
    ev = open_event(reg, [["Korr", "Thorn", "Brakk"], ["Vela"]])
    v = asg.view(reg, ev, 0)
    assert [k["id"] for k in v["kits"]] == ["curse"], "the grouped kits are not also listed as kits"
    (g,) = v["groups"]
    assert g["id"] == "totems" and g["name"] == "Totems"
    assert [(c["id"], c["name"], c["short"]) for c in g["columns"]] == [
        ("totem_earth", "Earth totem", "Earth"), ("totem_fire", "Fire totem", "Fire"),
        ("totem_water", "Water totem", "Water"), ("totem_air", "Air totem", "Air")]
    assert g["columns"][0]["choices"][1] == {"id": "stoneskin", "name": "Stoneskin Totem", "art": "spell_nature_stoneskintotem", "abbr": "StS"}
    assert g["who"] == [{"name": "Korr", "cls": "Shaman", "picks": {}}, {"name": "Vela", "cls": "Shaman", "picks": {}}]
    asg.apply(reg, ev, 0, "kit:totem_earth", member="Korr", value="stoneskin")
    asg.apply(reg, ev, 0, "kit:totem_water", member="Korr", value="mana_spring")
    assert asg.view(reg, ev, 0)["groups"][0]["who"][0]["picks"] == {"totem_earth": "stoneskin", "totem_water": "mana_spring"}


def test_no_shaman_no_totems_and_the_other_kits_read_as_before(reg):
    ev = open_event(reg, [["Thorn", "Nyx", "Morwen"]])
    asg.apply(reg, ev, 0, "kit:curse", member="Thorn", value="elements")
    v = asg.view(reg, ev, 0)
    assert v["groups"] == []
    assert v["kits"] == [
        {"id": "curse", "name": "Curses", "choices": v["kits"][0]["choices"],
         "who": [{"name": "Thorn", "cls": "Warlock", "choice": "elements"}, {"name": "Nyx", "cls": "Warlock", "choice": ""}]},
        {"id": "judgement", "name": "Judgements", "choices": v["kits"][1]["choices"],
         "who": [{"name": "Morwen", "cls": "Paladin", "choice": ""}]}]
    assert set(v["kits"][0]["choices"][0]) == {"id", "name", "art", "abbr"}


# ---------------------------------------------------------------- the write

def test_set_and_clear_a_totem_and_refusals(reg):
    ev = open_event(reg, [["Korr", "Thorn"]])
    assert asg.apply(reg, ev, 0, "kit:totem_earth", member="Korr", value="stoneskin") == "Korr brings Stoneskin Totem."
    assert ev.assignments["0"].kits == {"totem_earth": {"Korr": "stoneskin"}}
    assert ev.assignments["0"].holders["Korr"].cls == "Shaman"
    with pytest.raises(asg.AssignError, match=r"^Thorn cannot bring Earth totem\.$"):
        asg.apply(reg, ev, 0, "kit:totem_earth", member="Thorn", value="stoneskin")
    with pytest.raises(asg.AssignError, match=r"^Earth totem has no choice called windfury\.$"):
        asg.apply(reg, ev, 0, "kit:totem_earth", member="Korr", value="windfury")
    assert asg.apply(reg, ev, 0, "kit:totem_earth", member="Korr", value="") == "Korr brings nothing for Earth totem."
    assert ev.assignments["0"].kits == {}


# ---------------------------------------------------------------- the board post

def test_post_prints_a_line_per_shaman_in_element_order(reg):
    ev = open_event(reg, [["Korr", "Vela", "Thorn"]])
    asg.apply(reg, ev, 0, "kit:totem_earth", member="Vela", value="strength_of_earth")  # Vela has no pick yet below
    asg.apply(reg, ev, 0, "kit:totem_earth", member="Vela", value="")
    assert asg.post_sections(reg, ev, 0) == [], "no pick: no heading"
    asg.apply(reg, ev, 0, "kit:totem_water", member="Korr", value="mana_spring")
    asg.apply(reg, ev, 0, "kit:totem_earth", member="Korr", value="stoneskin")
    asg.apply(reg, ev, 0, "kit:curse", member="Thorn", value="elements")
    assert asg.post_sections(reg, ev, 0) == [
        ("Debuffs", ["Curse of the Elements — **Thorn**"]),
        ("Totems", ["**Korr** — Stoneskin, Mana Spring"])]
    asg.apply(reg, ev, 0, "kit:totem_air", member="Vela", value="windfury")
    assert asg.post_sections(reg, ev, 0)[1] == ("Totems", ["**Korr** — Stoneskin, Mana Spring", "**Vela** — Windfury"])


# ---------------------------------------------------------------- a member's own

def test_mine_names_the_readers_own_totems(reg):
    ev = open_event(reg, [["Korr", "Vela", "Thorn"]])
    asg.apply(reg, ev, 0, "kit:totem_earth", member="Korr", value="stoneskin")
    asg.apply(reg, ev, 0, "kit:totem_water", member="Korr", value="mana_spring")
    asg.apply(reg, ev, 0, "kit:totem_air", member="Vela", value="windfury")
    assert asg.mine(reg, ev, "Korr") == ["Stoneskin Totem", "Mana Spring Totem"]
    assert asg.mine(reg, ev, "Vela") == ["Windfury Totem"]
    assert asg.mine(reg, ev, "Thorn") == []
    uid = next(s.discord_id for s in ev.signups.values() if s.display_name == "Korr")
    assert asg.jobs_of(reg, ev, uid) == ["Stoneskin Totem", "Mana Spring Totem"]


# ---------------------------------------------------------------- plain text's words

def test_a_bare_totem_name_finds_its_kit(reg):
    rw = asg.resolve_words
    assert rw(reg, "kit:totem_water", "mana spring") == ("kit:totem_water", "mana_spring")
    assert rw(reg, "kit:totems", "stoneskin") == ("kit:totem_earth", "stoneskin")
    assert rw(reg, "kit:totem", "mana spring totem") == ("kit:totem_water", "mana_spring")
    assert rw(reg, "kit:stoneskin", "") == ("kit:totem_earth", "stoneskin")
    assert rw(reg, "kit:stoneskin", "none") == ("kit:totem_earth", ""), "no stoneskin: the earth pick cleared"
    assert rw(reg, "kit:windfury totem") == ("kit:totem_air", "windfury")
    assert rw(reg, "kit:water totem", "none") == ("kit:totem_water", "")
    assert rw(reg, "kit:water", "no") == ("kit:totem_water", "")
    assert rw(reg, "kit:curse", "recklessness") == ("kit:curse", "recklessness"), "curses as before"
    # several kits hold a "resistance": the words stay on the group, and the write refuses in one sentence
    field, value = rw(reg, "kit:totems", "resistance")
    assert (field, value) == ("kit:totems", "resistance")
    ev = open_event(reg, [["Korr"]])
    with pytest.raises(asg.AssignError) as e:
        asg.apply(reg, ev, 0, field, member="Korr", value=value)
    assert str(e.value) == "Choose one of the Totems by its name."


# ---------------------------------------------------------------- life: swap, leave, change, re-key

def _signup_uid(ev, name):
    return next(s.discord_id for s in ev.signups.values() if s.display_name == name)


def test_swap_hands_the_picks_to_an_incoming_shaman(reg, rs):
    from test_assignments_life import OFFICER, name, open_board, run
    from test_raid_night import NightBot

    resto, enh = name(reg, "Shaman", "Restoration"), name(reg, "Shaman", "Enhancement")
    mage = name(reg, "Mage", "Fire")
    ev = open_board(reg, rs, [[resto], [], [enh], []], rosters=2)
    for kit, pick in (("totem_earth", "stoneskin"), ("totem_fire", "searing"), ("totem_water", "mana_spring"), ("totem_air", "windfury")):
        asg.apply(reg, ev, 0, f"kit:{kit}", member=resto, value=pick)
    rs.save(ev, "assignment (test)")
    run(NightBot(reg, rs).board_move(reg, rs, ev, enh, (0, 0), by="Officer", by_id=OFFICER))  # onto resto: they swap rosters
    ra = rs.events[ev.key].assignments["0"]
    assert ra.kits == {"totem_earth": {enh: "stoneskin"}, "totem_fire": {enh: "searing"},
                       "totem_water": {enh: "mana_spring"}, "totem_air": {enh: "windfury"}}
    # a mage swapped in for the shaman takes none of them
    run(NightBot(reg, rs).board_move(reg, rs, ev, mage, (0, 0), by="Officer", by_id=OFFICER))
    assert "0" not in rs.events[ev.key].assignments


def test_leaving_the_board_and_a_class_change_empty_the_picks(reg, rs):
    from test_assignments_life import OFFICER, lock_board, member, name, open_board, run
    from test_raid_night import NightBot

    resto, enh = name(reg, "Shaman", "Restoration"), name(reg, "Shaman", "Enhancement")
    ev = open_board(reg, rs, [[resto, enh], []])
    asg.apply(reg, ev, 0, "kit:totem_earth", member=resto, value="stoneskin")
    asg.apply(reg, ev, 0, "kit:totem_air", member=enh, value="windfury")
    rs.save(ev, "assignment (test)")
    run(NightBot(reg, rs).board_move(reg, rs, ev, resto, None, by="Officer", by_id=OFFICER))
    assert rs.events[ev.key].assignments["0"].kits == {"totem_air": {enh: "windfury"}}
    assert f"{resto}'s assignments were removed." in rs.events[ev.key].log
    # a class change after the lock drops them
    lock_board(reg, rs, ev, [[enh], []])
    m = member(reg, "Shaman", "Enhancement")
    reg.add_character(m.discord_id, m.display_name, "Altmage", "Mage", "Frost", None, True)
    rc.set_signup(reg, rs, ev, reg.members[m.discord_id], "Altmage", "in", source="test", by="Officer")
    rc.reseat_parts(reg, rs, ev, reg.members[m.discord_id])
    assert "0" not in rs.events[ev.key].assignments


def test_a_rekey_carries_the_picks(reg):
    ev = open_event(reg, [["Korr"]])
    asg.apply(reg, ev, 0, "kit:totem_water", member="Korr", value="mana_spring")
    asg.rekey(ev, "Korr", "Korrik")
    assert ev.assignments["0"].kits == {"totem_water": {"Korrik": "mana_spring"}} and "Korrik" in ev.assignments["0"].holders


def test_an_old_event_file_loads():
    old = {"key": "bd-old01", "team": "bd-old01", "instance": "barrow_deeps", "starts_at": "2026-12-20T19:30:00-08:00",
           "assignments": {"0": {"kits": {"curse": {"Thorn": "elements"}}, "holders": {"Thorn": {"cls": "Warlock"}}}}}
    ev = rc.RaidEvent.model_validate(old)
    assert ev.assignments["0"].kits == {"curse": {"Thorn": "elements"}}


def test_plain_text_names_a_totem_without_its_element(reg, rs):
    import test_assignments_ops as ops_t
    from test_confirm_readability import lint
    from test_parity_verbs import Bot

    from oibot_gm import configops
    from oibot_gm.configops import ConfigRequest

    ops_t.PEOPLE.update({"Korr": ("Shaman", "Restoration")})
    bot = Bot(reg, rs)
    ev = ops_t.assign_event(reg, rs, layout=[["Korr", "Thorn"], []], bench=())
    stub = ops_t.Stub()
    cases = [
        ("Korr mana spring totem", ops_t.op(ev, "kit:totems", "Korr", "mana spring totem"), "Korr brings Mana Spring Totem on Barrow Deeps."),
        ("Korr drops stoneskin", ops_t.op(ev, "kit:stoneskin", "Korr"), "Korr brings Stoneskin Totem on Barrow Deeps."),
        ("Korr no water totem", ops_t.op(ev, "kit:water totem", "Korr", "none"), "Korr brings nothing for Water totem on Barrow Deeps."),
    ]
    for text, o, said in cases:
        stub.req = ConfigRequest(kind="change", ops=[o], reply="")
        got = configops.parse(stub, reg, text, "Officer", officer=True)
        assert [configops.describe(reg, x, strict=True) for x in got.ops] == [said], text
        assert not lint([said], {"Korr", "Thorn"})
        for x in got.ops:
            ops_t.apply(reg, bot, x)
    assert "kit totem_earth (totems): strength_of_earth, stoneskin, tremor" in stub.users[0]
    assert rs.events[ev.key].assignments["0"].kits == {"totem_earth": {"Korr": "stoneskin"}}


def test_a_kit_naming_an_unknown_group_is_refused_at_load():
    from oibot_gm.profiles import AssignDefs

    doc = {"kits": [{"id": "x", "name": "X", "providers": ["Shaman:*"], "group": "nope", "choices": []}]}
    with pytest.raises(ValueError):
        AssignDefs.parse(doc)
