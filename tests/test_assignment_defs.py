"""The game's assignment lists (profiles/<version>/assignments.yaml) and their loader."""
import re
from pathlib import Path

from oibot_gm.profiles import GameProfile, option_for

ROOT = Path(__file__).resolve().parents[1]


def _providers(defs):
    for row in defs.rows:
        for o in row.options:
            yield from o.providers
    for kit in [*defs.kits, *([defs.blessings] if defs.blessings else [])]:
        yield from kit.providers


def _arts(defs):
    for row in defs.rows:
        yield from (o.art for o in row.options)
    for kit in [*defs.kits, *([defs.blessings] if defs.blessings else [])]:
        yield from (c.art for c in kit.choices)


def test_forever_defs_load(profile):
    defs = profile.assignments
    assert [r.id for r in defs.rows] == ["armor", "faerie_fire", "attack_power", "thunder_clap", "hunters_mark", "scorpid_sting"]
    assert [k.id for k in defs.kits] == ["curse", "judgement"]
    assert [c.id for c in defs.kit("curse").choices] == ["recklessness", "elements", "weakness", "tongues"]
    assert [c.id for c in defs.kit("judgement").choices] == ["wisdom", "light", "crusader", "justice"]
    assert defs.blessings is not None and defs.blessings.providers == ["Paladin:*"]
    assert [c.id for c in defs.blessings.choices] == ["kings", "might", "wisdom"]
    assert defs.row("nope") is None and defs.kit("nope") is None
    armor = defs.row("armor")
    assert {p.split(":")[0] for o in armor.options for p in o.providers} == {"Warrior", "Rogue"}
    arts = list(_arts(defs))
    assert arts and all(re.fullmatch(r"[a-z0-9_]+", a) for a in arts)
    for p in _providers(defs):
        cls, spec = p.split(":")
        assert cls in profile.classes, p
        assert spec == "*" or spec in profile.classes[cls], p


def test_option_follows_the_class(profile):
    armor = profile.assignments.row("armor")
    assert option_for(armor, profile.spec("Warrior", "Protection")).spell == "Sunder Armor"
    assert option_for(armor, profile.spec("Rogue", "Combat")).spell == "Expose Armor"
    assert option_for(armor, profile.spec("Mage", "Frost")) is None
    ap = profile.assignments.row("attack_power")
    assert option_for(ap, profile.spec("Druid", "Guardian")).spell == "Demoralizing Roar"
    assert option_for(ap, profile.spec("Druid", "Restoration")) is None


def test_tbc_has_none(profile):
    tbc = GameProfile.load(ROOT / "profiles" / "tbc")
    assert tbc.assignments.rows == [] and tbc.assignments.kits == [] and tbc.assignments.blessings is None
    assert profile.with_overrides({}, {}).assignments is profile.assignments
