"""The change-log lines a registration writes: one plain line, class and spec said once (Jon, 2026-12-13)."""
from oibot_gm.registry import diff_member


def _c(**kw):
    c = {"name": None, "surname": None, "cls": "Hunter", "spec": "Survival", "offspec": None, "is_main": True,
         "status": "planned", "rank": "raider", "rosters": [], "flex": [], "created_at": "t1"}
    c.update(kw)
    return c


def _m(chars, name="Buju"):
    return {"display_name": name, "characters": chars, "absences": [], "placement_asks": [], "dm_opt_out": False}


def test_new_member_with_a_planned_main_is_one_line():
    assert diff_member(None, _m([_c()])) == ["➕ **Buju** registered: main Hunter (Survival), no name yet"]


def test_new_member_with_a_named_main_says_class_and_spec_once():
    line, = diff_member(None, _m([_c(name="Kaelen", status="active", offspec="Marksmanship")]))
    assert line == "➕ **Buju** registered: main Kaelen, Hunter (Survival/Marksmanship)"


def test_new_member_with_two_characters_stays_one_line():
    chars = [_c(name="Kaelen", status="active"), _c(is_main=False, cls="Priest", spec="Holy", created_at="t2")]
    assert diff_member(None, _m(chars)) == [
        "➕ **Buju** registered: main Kaelen, Hunter (Survival) · alt Priest (Holy), no name yet"]


def test_new_member_without_characters():
    assert diff_member(None, _m([])) == ["➕ **Buju** registered"]


def test_added_character_does_not_repeat_class_and_spec():
    old = _m([_c(name="Kaelen", status="active")])
    new = _m(old["characters"] + [_c(is_main=False, cls="Priest", spec="Holy", created_at="t2")])
    assert diff_member(old, new) == ["➕ Buju: alt Priest (Holy), no name yet"]
