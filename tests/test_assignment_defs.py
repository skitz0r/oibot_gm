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
    assert [k.id for k in defs.kits] == ["curse", "judgement", "totem_earth", "totem_fire", "totem_water", "totem_air"]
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


def test_no_class_name_in_the_assignments_python():
    """Game version is data: no class name of any profile (nor its plural) is a string literal in flows_assign.py, in
    assignments.py or in configops' assignment functions. Docstrings are prose and are skipped; identifiers are not
    strings. Read with ast, so an f-string's literal parts count too."""
    import ast

    words = set()
    for d in (ROOT / "profiles").iterdir():
        if (d / "classes.yaml").exists():
            p = GameProfile.load(d)
            words |= {c.lower() for c in p.classes} | {w.lower() for w in p.plurals.values()}
    assert "paladin" in words and "paladins" in words
    pattern = re.compile(r"\b(" + "|".join(sorted(map(re.escape, words), key=len, reverse=True)) + r")\b", re.I)

    def literals(tree) -> list[str]:
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]

    src = ROOT / "src" / "oibot_gm"
    found = {}
    for name in ("flows_assign.py", "assignments.py"):
        found[name] = [s for s in literals(ast.parse((src / name).read_text())) if pattern.search(s)]
    cfg = ast.parse((src / "configops.py").read_text())
    fns = {"live_runs_text", "assignment_ids_text", "assignments_text", "_board_name", "_assign_calls", "_assign_sentence",
           "_assign_raid", "_assign_preview"}
    found["configops.py"] = [s for n in cfg.body if isinstance(n, ast.FunctionDef) and n.name in fns
                             for s in literals(n) if pattern.search(s)]
    assert not any(found.values()), found
