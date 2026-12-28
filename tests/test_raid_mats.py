"""What raid consumables are made from (the owner, 2026-12-15): the version's raid_mats.yaml and the materials it walks to through
the recipe list."""
from __future__ import annotations

from pathlib import Path

from test_prices import TBC

from oibot_gm import raid_mats
from oibot_gm.profiles import GameProfile

ROOT = Path(__file__).resolve().parents[1]
FOREVER = GameProfile.load(ROOT / "profiles" / "forever")
DREAMFOIL, GROMSBLOOD, BLACK_LOTUS, DARK_RUNE, ELEMENTAL_FIRE, HEART_OF_FIRE = 13463, 8846, 13468, 20520, 7068, 7077


def test_the_file_lists_exactly_what_its_consumables_are_made_from():
    rm = FOREVER.raid_mats
    made = {int(r.makes["id"]) for r in FOREVER.recipes.values() if r.makes}
    assert len(rm.consumables) >= 90 and set(rm.consumables) <= made, "every consumable is one the recipe list makes"
    vendor = {int(i) for i in FOREVER.auctions["prep"]["vendor_sold"]}
    walked = {i for i in raid_mats.uses(FOREVER) if i not in vendor}
    listed = [i for g in rm.groups if not g.bought for i, _n in g.items]
    assert len(listed) == len(set(listed)) and set(listed) == walked, "each material once, none missing, none extra"
    named = {int(x["id"]): x["name"] for r in FOREVER.recipes.values() for x in r.reagents}
    assert all(named[i] == n for g in rm.groups if not g.bought for i, n in g.items), "names as the recipe list spells them"
    assert [g.name for g in rm.groups] == ["Herbs", "Ore and stone", "Elemental", "Enchanting", "Cloth", "Meat and fish",
                                           "Other drops", "Runes and drinks"]
    assert [i for i, _n in next(g for g in rm.groups if g.bought).items] == [DARK_RUNE, 21151, 12820]
    assert TBC.raid_mats.groups == () and TBC.raid_mats.consumables == {}


def test_a_material_goes_into_what_reaches_it_through_crafted_steps_never_a_transmute():
    u = raid_mats.uses(FOREVER)
    assert "Flask of Supreme Power" in u[DREAMFOIL] and "Flask of the Titans" in u[BLACK_LOTUS]
    assert "Flask of the Titans" in u[13422], "Stonescale Eel, through Stonescale Oil"
    assert "Goblin Sapper Charge" in u[7912], "Solid Stone, through Solid Blasting Powder"
    assert ELEMENTAL_FIRE in u and HEART_OF_FIRE not in u, "only a transmute makes Elemental Fire: it is a material"
    assert u[DREAMFOIL] == sorted(u[DREAMFOIL], key=str.casefold)


