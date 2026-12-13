"""A character below the profile's raid level is never offered for an event (Jon, 2026-12-13): Registry.can_raid and
everything that reads it — the planner's swaps and fill bodies, the answer-for lists, the solver's players, the
default character of an answer."""
from __future__ import annotations

from conftest import first_slot, join, weekly

from oibot_gm import discord_armory
from oibot_gm import raidcycle as rc
from oibot_gm.armory import RosterRow
from oibot_gm.event_view import character_rows
from oibot_gm.registry import ArmoryLink

RID = "barrow_deeps"
KEY = "barrow-deeps"
BASE = 610_000_000_000_000_000


def _level(c, level: int | None, aid: int = 1) -> None:
    c.armory = ArmoryLink(id=aid, slug=(c.name or "x").lower(), linked_by="t", linked_at="2026-12-01T00:00:00", level=level)


def _add(reg, i: int, name: str, cls: str, spec: str, alt=None):
    uid = BASE + i
    reg.add_character(uid, name, name, cls, spec, None, True)
    if alt:
        reg.add_character(uid, name, alt[0], alt[1], alt[2], None, False)
    return reg.members[uid]


def _char(m, label: str):
    return next(c for c in m.characters if c.label == label)


def test_the_floor_is_profile_data(reg):
    assert reg.profile.raid_level == 60


def test_unknown_level_counts_as_eligible_and_a_low_one_does_not(reg):
    m = _add(reg, 0, "Nyx", "Priest", "Holy", alt=("Pip", "Druid", "Restoration"))
    nyx, pip = _char(m, "Nyx"), _char(m, "Pip")
    assert reg.level_of(pip) is None and reg.can_raid(pip), "never read: eligible"
    _level(pip, 42)
    _level(nyx, 60, aid=2)
    assert not reg.can_raid(pip) and reg.can_raid(nyx)
    assert [c.label for c in reg.raid_characters(m)] == ["Nyx"]


def test_an_unlinked_character_reads_its_level_from_the_guild_roster(reg, monkeypatch):
    m = _add(reg, 1, "Vel", "Hunter", "Marksmanship", alt=("Fern", "Druid", "Restoration"))
    rows = [RosterRow(id=7, name="Fern", surname=None, slug="fern", level=31, cls="Druid")]
    monkeypatch.setattr(discord_armory, "roster_snapshot", lambda r: (rows, "2026-12-12T00:00:00"))
    assert reg.level_of(_char(m, "Fern")) == 31 and not reg.can_raid(_char(m, "Fern"))
    assert reg.level_of(_char(m, "Vel")) is None, "a name the roster doesn't hold: not known"
    twice = rows + [RosterRow(id=8, name="Fern", surname=None, slug="fern-2", level=60, cls="Druid")]
    monkeypatch.setattr(discord_armory, "roster_snapshot", lambda r: (twice, "2026-12-12T00:00:00"))
    assert reg.level_of(_char(m, "Fern")) is None, "a name the roster holds twice: not known"


def _series(reg, rs, specs):
    weekly(reg, RID, ["Tue 19:30"])
    ms = []
    for i, row in enumerate(specs):
        m = _add(reg, 10 + i, *row)
        reg.regular_add(m.discord_id, KEY, "officer")
        ms.append(m)
    ev = rc.open_run(reg, rs, RID, first_slot(reg, RID), by="t")
    join(reg, rs, ev, ms)
    return ev, {m.display_name: m for m in ms}


DPS = [("Dax", "Rogue", "Combat"), ("Eko", "Mage", "Fire"), ("Fyn", "Hunter", "Survival"), ("Gil", "Rogue", "Subtlety")]


def test_a_low_alt_is_never_a_swap(reg, rs):
    ev, p = _series(reg, rs, [("Tank", "Warrior", "Protection"), ("Tanky", "Paladin", "Protection"), ("Heal", "Priest", "Holy"),
                              ("Alty", "Warlock", "Demonology", ("Alta", "Druid", "Restoration"))] + DPS)
    healer = next(st for st in rc.role_plan(reg, rs, ev).seats if st.role == "healer")
    assert ("Alty", "alt") in [(o[0].display_name, o[0].kind) for o in healer.options]
    _level(_char(p["Alty"], "Alta"), 38)
    healer = next((st for st in rc.role_plan(reg, rs, ev).seats if st.role == "healer"), None)
    assert healer is None or "Alta" not in {a.character for opt in healer.options for a in opt}


def test_a_low_main_is_never_asked_to_fill(reg, rs):
    ev, _p = _series(reg, rs, [("Tank", "Warrior", "Protection"), ("Tanky", "Paladin", "Protection"), ("Heal", "Priest", "Holy")] + DPS)
    out = _add(reg, 90, "Leveler", "Priest", "Holy")
    plan = rc.role_plan(reg, rs, ev)
    assert "Leveler" in {a.display_name for st in plan.seats for opt in st.options for a in opt}
    _level(out.main, 52)
    plan = rc.role_plan(reg, rs, ev)
    assert "Leveler" not in {a.display_name for st in plan.seats for opt in st.options for a in opt}


def test_the_answer_for_lists_and_the_default_character_leave_a_low_one_out(reg, rs):
    ev, _p = _series(reg, rs, [("Tank", "Warrior", "Protection")])
    m = _add(reg, 91, "Mira", "Priest", "Holy", alt=("Sol", "Paladin", "Holy"))
    _level(m.main, 40)
    assert [r["label"] for r in character_rows(reg, m)] == ["Sol"]
    join_ = next(a for a in rc.member_actions(reg, ev, m) if a["key"] == "join")
    assert join_["characters"] == ["Sol"]
    assert rc.answer_character(reg, m, None).label == "Sol", "a low main: the answer defaults to one that can raid"
    assert rc.answer_character(reg, m, "Mira").label == "Mira", "named: recorded as named (an officer's hand)"
    assert rc.raid_level_words(reg, m.main, rc.RAID_LEVEL_REFUSAL) == "Mira is below level 60, so it can't join an event yet."
    assert rc.raid_level_words(reg, _char(m, "Sol"), rc.RAID_LEVEL_REFUSAL) is None


def test_auto_fill_never_places_a_low_character_but_an_officer_may(reg, rs):
    ev, p = _series(reg, rs, [("Tank", "Warrior", "Protection"), ("Heal", "Priest", "Holy")] + DPS)
    _level(p["Dax"].main, 44)
    assert "Dax" not in {pl.signup_name for pl in rc.players_for(reg, ev)}, "the solve never sees them"
    assert "Dax" in {pl.signup_name for pl in rc.players_for(reg, ev, tentative=True)}, "the board still lists them for an officer"
    ev.layout = [["Dax"]]
    assert "Dax" in {pl.signup_name for pl in rc.players_for(reg, ev)}, "placed by an officer's hand: kept"


def test_a_members_own_join_on_a_low_character_is_refused_an_officers_stands_with_the_warning(reg, rs):
    import asyncio

    import pytest
    from test_dual_p0 import SeatBot

    ev, _p = _series(reg, rs, [("Tank", "Warrior", "Protection")])
    m = _add(reg, 92, "Rua", "Mage", "Frost")
    _level(m.main, 33)
    bot = SeatBot(reg, rs)
    with pytest.raises(ValueError, match="Rua is below level 60, so it can't join an event yet."):
        asyncio.run(bot.set_answer(reg, rs, ev, m, "in", None, by="Rua", by_id=m.discord_id))
    assert str(m.discord_id) not in ev.signups
    line = asyncio.run(bot.set_answer(reg, rs, ev, m, "out", None, by="Rua", by_id=m.discord_id))
    assert line.startswith("✅"), "No thanks is always theirs to give"
    line = asyncio.run(bot.set_answer(reg, rs, ev, m, "in", None, by="Officer"))
    assert line.startswith("✅") and line.endswith("Rua is below level 60, so auto-fill never places them.")
    assert ev.signups[str(m.discord_id)].status == "in"
