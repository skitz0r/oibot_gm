"""A character below the profile's raid level is never offered for an event (Jon, 2026-12-13): Registry.can_raid and
everything that reads it — the planner's swaps and fill bodies, the answer-for lists, the solver's players, the
default character of an answer."""
from __future__ import annotations

import pytest
from conftest import first_slot, join, weekly

from oibot_gm import configops, discord_armory, standing
from oibot_gm import raidcycle as rc
from oibot_gm.armory import RosterRow
from oibot_gm.event_view import character_rows
from oibot_gm.registry import ArmoryLink, RegistryError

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


def test_no_answer_yet_leaves_out_who_has_no_character_at_the_raid_level(reg, rs):
    """Jon, 2026-12-23: a main below the raid level gives way to a character that may raid; a member with none is left out."""
    ev, _p = _series(reg, rs, DPS)
    low, both, unread = _add(reg, 90, "Lowbie", "Priest", "Holy"), _add(reg, 91, "Both", "Mage", "Fire", alt=("Bothalt", "Druid", "Restoration")), _add(reg, 92, "Unread", "Rogue", "Combat")
    for m in (low, both, unread):
        reg.regular_add(m.discord_id, KEY, "officer")
    _level(low.main, 53)
    _level(both.main, 48, aid=2)
    got = {m.display_name: c.label for m, c in rc.pool_unanswered(reg, ev)}
    assert got == {"Both": "Bothalt", "Unread": "Unread"}, "a level nobody has read stays listed"


def test_a_raider_is_a_linked_member_at_the_guilds_raider_rank_or_above(reg, monkeypatch):
    ms = [_add(reg, 100 + i, n, "Mage", "Fire") for i, n in enumerate(("Third", "Fourth", "Outside", "Unlinked"))]
    for i, m in enumerate(ms[:3]):
        _level(m.main, 60, aid=i + 1)
    assert standing.is_raider(reg, ms[0]) is None, "no roster read: nobody can tell"
    rows = [RosterRow(id=1, name="Third", surname=None, slug="third", level=60, cls="Mage", rank=2),
            RosterRow(id=2, name="Fourth", surname=None, slug="fourth", level=60, cls="Mage", rank=3)]
    snap = discord_armory._Snapshot(rows=rows, taken_at="2026-12-12T00:00:00", modified=None, guild_id=1)
    monkeypatch.setattr(discord_armory, "_load_snapshot", lambda r: snap)
    assert [standing.is_raider(reg, m) for m in ms] == [True, False, False, False]
    configops._apply_set(reg, configops.ConfigOp(op="set", path="raider_rank", value="4"), "t")
    assert reg.config.raider_rank == 4 and standing.is_raider(reg, ms[1]) is True
    ms[0].test = True
    assert standing.is_raider(reg, ms[0]) is None, "a puppet has no place in the guild"


def test_always_a_raider_stands_whatever_the_guilds_roster_says(reg, monkeypatch):
    """Jon, 2026-12-29: a raider who drops the guild for a while stays a raider; many are marked in one commit, all or nothing."""
    ms = [_add(reg, 110 + i, n, "Mage", "Fire") for i, n in enumerate(("Gone", "Low", "High", "Unlinked"))]
    for i, m in enumerate(ms[:3]):
        _level(m.main, 60, aid=i + 1)
    ids = [m.discord_id for m in ms]
    rows = [RosterRow(id=2, name="Low", surname=None, slug="low", level=60, cls="Mage", rank=6),
            RosterRow(id=3, name="High", surname=None, slug="high", level=60, cls="Mage", rank=1)]
    snap = discord_armory._Snapshot(rows=rows, taken_at="2026-12-12T00:00:00", modified=None, guild_id=1)
    monkeypatch.setattr(discord_armory, "_load_snapshot", lambda r: snap)
    assert [standing.seat_rank(reg, m) for m in ms] == ["guest", "g6", "g1", "guest"]
    line = reg.set_raiders(ids, True, "Officer")
    assert line == "Gone, Low, High, Unlinked: always a raider"
    reg.reload()
    ms = [reg.members[i] for i in ids]
    assert all(m.always_raider and standing.is_raider(reg, m) for m in ms)
    assert [standing.seat_rank(reg, m) for m in ms] == ["g2", "g2", "g1", "g2"], "the Raiders rank at least, a better rank stands"
    assert discord_armory.roster_standing(reg, ms[0]) == ("guest", None), "the page still knows they are out of the guild"
    with pytest.raises(RegistryError, match="already marked as always a raider"):
        reg.set_raiders(ids, True, "Officer")
    ms[1].main.rank = "pug"
    ms[2].always_raider = False
    with pytest.raises(RegistryError, match="Low is a pug"):
        reg.set_raiders([ids[2], ids[1]], True, "Officer")
    assert not ms[2].always_raider, "one refusal changes nobody"
    with pytest.raises(RegistryError, match="Another officer sets your rank"):
        reg.set_raiders([ids[2]], True, "High", by_id=ids[2])
    reg.set_raiders(ids[:1], False, "Officer")
    assert standing.is_raider(reg, ms[0]) is False


def test_the_raiders_setting_reads_in_the_ranks_words(reg):
    line = configops.describe_ops(reg, configops.ops_from_fields(reg, "settings", None, {"raider_rank": "4"})).lines[0]
    part = line.parts[0]
    assert (part.label, part.before, part.after) == ("Raiders", "Rank 3 and above", "Rank 4 and above")
    for bad in ("0", "11", "core"):
        with pytest.raises(RegistryError, match="from 1 .Guild Master. to 10"):
            configops._apply_set(reg, configops.ConfigOp(op="set", path="raider_rank", value=bad), "t")


def test_a_rank_the_owner_named_reads_by_its_name(reg):
    """Jon, 2026-12-23: the armory gives only a rank's number, so the owner types the names; place 3 is the armory's index 2."""
    def put(fields):
        for op in configops.ops_from_fields(reg, "settings", None, fields):
            configops._apply_set(reg, op, "t")

    put({"rank_names": {"3": " Big  Guy ", "4": "Pal"}})
    assert reg.config.rank_names == {3: "Big Guy", 4: "Pal"}
    assert discord_armory.rank_words(2, reg) == "Big Guy" and discord_armory.rank_words(0, reg) == "Guild Master" and discord_armory.rank_words(4, reg) == "Rank 5"
    assert standing.rank_label("g2", reg) == "Big Guy" and standing.raider_rank_words(3, reg) == "Big Guy and above"
    part = configops.describe_ops(reg, configops.ops_from_fields(reg, "settings", None, {"rank_names": {"3": "Big Guy", "4": "", "5": "New"}})).lines[0].parts[0]
    assert (part.label, part.before, part.after) == ("In-game rank names", "Rank 4: Pal, Rank 5: no name", "Rank 4: no name, Rank 5: New")
    put({"rank_names": {"4": ""}})
    assert reg.config.rank_names == {3: "Big Guy"}, "only the ranks named change"
    for bad in ({"11": "x"}, {"3": "a, b"}, {"3": "x" * 31}):
        with pytest.raises(RegistryError):
            put({"rank_names": bad})
    assert type(reg.config).model_validate_json(reg.config.model_dump_json()).rank_names == {3: "Big Guy"}
