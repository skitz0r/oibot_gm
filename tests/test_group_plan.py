"""The group plan (comp_rules `group_plan`, the owner's adoption of an officer's priorities, 2026-12-12): Auto-fill fills
one shaman per group, a Healers group with the Shadow Priest, a Casters group, a Tanks and melee group and Everyone else
before party buffs and every seat weight; the weights only break ties. Made-up names only."""
from pathlib import Path

from oibot_gm.models import Player
from oibot_gm.profiles import GameProfile
from oibot_gm.roster import solver
from oibot_gm.roster.solver import SolveOptions, group_plan, plan_names, solve_rosters

FOREVER = GameProfile.load(Path(__file__).resolve().parents[1] / "profiles" / "forever")
RAID = "hyjal_summit_forever"

COMP = [("Tankard", "Warrior", "Protection", "tank"), ("Bulwark", "Paladin", "Protection", "tank"),
        ("Rainfall", "Shaman", "Restoration", "healer"), ("Halo", "Priest", "Holy", "healer"), ("Lumen", "Priest", "Holy", "healer"),
        ("Gleam", "Paladin", "Holy", "healer"), ("Thornbud", "Druid", "Restoration", "healer"),
        ("Stormy", "Shaman", "Elemental", "ranged"), ("Squall", "Shaman", "Elemental", "ranged"), ("Gusto", "Shaman", "Enhancement", "melee"),
        ("Umbra", "Priest", "Shadow", "ranged"), ("Frostine", "Mage", "Frost", "ranged"), ("Cinder", "Mage", "Fire", "ranged"),
        ("Hexley", "Warlock", "Destruction", "ranged"), ("Blight", "Warlock", "Affliction", "ranged"),
        ("Rager", "Warrior", "Fury", "melee"), ("Shiv", "Rogue", "Combat", "melee"), ("Dagger", "Rogue", "Combat", "melee"),
        ("Arrow", "Hunter", "Marksmanship", "ranged"), ("Volley", "Hunter", "BeastMastery", "ranged")]


def players(comp, status=None):
    return [Player(signup_name=n, pos=i, status=(status or {}).get(n, "signed"), cls=c, spec=s, role=r) for i, (n, c, s, r) in enumerate(comp)]


def solve(ps, **kw):
    return solve_rosters(FOREVER, ps, RAID, SolveOptions(raid_size=20, time_limit_s=10, **kw), rosters=1)[0]


def named(r, ps):
    return dict(zip(plan_names(FOREVER, ps, r.groups), [set(g) for g in r.groups]))


def test_four_shamans_fill_the_plan():
    ps = players(COMP)
    g = named(solve(ps), ps)
    assert g["Healers"] == {"Rainfall", "Halo", "Lumen", "Thornbud", "Umbra"} or ("Umbra" in g["Healers"] and "Rainfall" in g["Healers"])
    assert {"Frostine", "Cinder", "Hexley", "Blight"} <= g["Casters"]
    assert {"Tankard", "Bulwark", "Gusto"} <= g["Tanks and melee"]
    for grp in g.values():  # one shaman in every group
        assert sum(1 for n in grp if n in {"Rainfall", "Stormy", "Squall", "Gusto"}) == 1, g


def test_with_two_shamans_the_earlier_groups_get_them():
    comp = [c for c in COMP if c[0] not in ("Squall", "Gusto")] + [("Rime", "Mage", "Frost", "ranged"), ("Stab", "Rogue", "Combat", "melee")]
    ps = players(comp)
    g = named(solve(ps), ps)
    assert "Rainfall" in g["Healers"] and "Stormy" in g["Casters"], g
    assert {"Tankard", "Bulwark"} <= g["Tanks and melee"] and "Umbra" in g["Healers"]


def test_the_plan_seats_shamans_over_earlier_signups():
    """Signup order is a tiebreaker only: two shamans who joined last still beat hunters who joined first."""
    comp = [("Early1", "Hunter", "Survival", "ranged"), ("Early2", "Hunter", "Marksmanship", "ranged")] + COMP
    ps = players(comp)
    bonus = {p.signup_name: 10 * (len(ps) - p.pos) for p in ps}  # every earlier joiner well ahead of the next
    r = solve(ps, bonus=bonus)
    seated = {p.signup_name for p in r.selected}
    assert {"Rainfall", "Stormy", "Squall", "Gusto"} <= seated


def test_a_bench_shaman_never_takes_a_joiners_seat():
    ps = players(COMP + [("Late", "Hunter", "Survival", "ranged")], status={"Gusto": "bench"})
    seated = {p.signup_name for p in solve(ps).selected}
    assert "Gusto" not in seated and "Late" in seated


def test_hand_placements_keep_their_numbering():
    """An officer put the healers in Group 4: the plan fills around them, and Group 4 is the Healers group."""
    ps = players(COMP)
    pins = {n: 3 for n in ("Rainfall", "Halo", "Lumen", "Thornbud", "Umbra")} | {"Tankard": 0, "Bulwark": 0}
    r = solve(ps, pins=pins)
    names = plan_names(FOREVER, ps, r.groups)
    assert names[3] == "Healers" and names[0] == "Tanks and melee", (names, r.groups)
    assert {"Frostine", "Cinder", "Hexley", "Blight"} <= set(r.groups[names.index("Casters")])


def test_four_healers_in_one_group_are_allowed():
    assert solver.group_caps(FOREVER.comp_rules) == {}


def test_only_multiples_of_the_plan_use_it():
    assert group_plan(FOREVER.comp_rules, 4) and group_plan(FOREVER.comp_rules, 8)
    assert group_plan(FOREVER.comp_rules, 2) is None and group_plan(FOREVER.comp_rules, 5) is None
    ps = players(COMP)
    assert plan_names(FOREVER, ps, [["Tankard"], ["Halo"]]) is None
