"""A guild's own raids (design §5.70): Add a raid, the raid as every reader sees it, Remove."""
import pytest

from oibot_gm import raidcycle as rc
from oibot_gm.registry import GAME_RAID_FIXED, Registry, RegistryError

from conftest import by_role, join, open_test_run, weekly


def test_an_added_raid_reads_as_a_raid_everywhere(reg: Registry, store, profile):
    line = reg.add_raid("Upper Blackrock Spire", 10, 2, "t")
    assert line == "Upper Blackrock Spire: added, 10 players, about 2 hours"
    rid = "upper_blackrock_spire"
    assert rid in reg.profile.raids and rid not in reg.base_profile.raids and reg.is_own_raid(rid)
    rd = reg.raid_def(rid)
    assert (rd["name"], rd["size"], rd["duration_hours"]) == ("Upper Blackrock Spire", 10, 2)
    assert reg.first_open(rid) is None
    assert reg.minimums(rid) == {} and reg.game_minimum(rid, "tank") is None  # the game gives it none
    assert reg.role_bounds(rid, 10)["tank"] == {"min": 0}
    again = Registry(store, reg.key, profile)  # read back from the file
    assert again.is_own_raid(rid) and again.raid_def(rid)["size"] == 10
    assert not reg.is_own_raid("barrow_deeps")


def test_a_minimum_and_a_schedule_on_an_own_raid(reg: Registry, rs):
    reg.add_raid("Battleground", 15, 1, "t")
    reg.set_minimums("battleground", {"healer": {"min": 2}}, "t")
    assert reg.minimums("battleground") == {"healer": 2}
    sid = weekly(reg, "battleground", "Sat 20:00")
    assert any(s["id"] == sid and s["raid"] == "battleground" for s in reg.all_schedules())
    ev = open_test_run(reg, rs, "battleground")
    assert ev.instance == "battleground" and rc.run_size(reg, ev) == 15


def test_the_solver_seats_an_own_raid_with_no_tank_or_healer(reg: Registry, rs):
    reg.add_raid("Battleground", 10, 1, "t")
    ev = open_test_run(reg, rs, "battleground")
    roles = by_role(reg)
    dps = (roles["melee"] + roles["ranged"])[:10]
    join(reg, rs, ev, dps)
    _players, result = rc.propose(reg, rs, ev)
    assert len(result.selected) == len(dps) > 0


def test_add_refuses_a_taken_name_a_bad_size_and_numbers_a_taken_id(reg: Registry):
    reg.add_raid("UBRS", 10, 2, "t")
    for name in ("ubrs", "Barrow Deeps", "barrow_deeps", " ", "x" * 33):
        with pytest.raises(RegistryError):
            reg.add_raid(name, 10, 2, "t")
    with pytest.raises(RegistryError, match="5, 10, 15, 20, 25, 40"):
        reg.add_raid("Arena", 3, 1, "t")
    with pytest.raises(RegistryError):
        reg.add_raid("Arena", 5, 0, "t")
    reg.add_raid("U.B.R.S", 5, 1, "t")
    assert "u_b_r_s" in reg.profile.raids


def test_name_and_size_change_on_an_own_raid_only(reg: Registry):
    reg.add_raid("UBRS", 10, 2, "t")
    reg.set_raid_overrides("ubrs", {"name": "Upper Blackrock", "size": "15"}, "t")
    assert (reg.raid_def("ubrs")["name"], reg.raid_def("ubrs")["size"]) == ("Upper Blackrock", 15)
    with pytest.raises(RegistryError, match=GAME_RAID_FIXED):
        reg.set_raid_overrides("barrow_deeps", {"size": "15"}, "t")
    reg.set_minimums("ubrs", {"tank": {"min": 8}}, "t")
    with pytest.raises(RegistryError, match="Tanks have a minimum above 5"):
        reg.set_raid_overrides("ubrs", {"size": "5"}, "t")
    assert reg.raid_def("ubrs")["size"] == 15


def test_remove_is_refused_while_a_schedule_or_a_live_event_plays_it(reg: Registry, rs):
    reg.add_raid("UBRS", 10, 2, "t")
    sid = weekly(reg, "ubrs", "Sat 20:00")
    with pytest.raises(RegistryError, match="Remove it from the schedule first"):
        reg.clear_raid_override("ubrs", "t")
    reg.remove_schedule(sid, "t")
    ev = open_test_run(reg, rs, "ubrs")
    with pytest.raises(RegistryError, match="UBRS has an open event"):
        reg.clear_raid_override("ubrs", "t")
    ev.state = "cancelled"
    rs.save(ev, "cancelled (test)")
    assert reg.clear_raid_override("ubrs", "t") == "UBRS: removed from the guild's raids"
    assert "ubrs" not in reg.profile.raids and "ubrs" not in reg.config.raids


def test_resetting_a_game_raid_is_unchanged(reg: Registry):
    reg.set_raid_overrides("barrow_deeps", {"notes": "x"}, "t")
    assert reg.clear_raid_override("barrow_deeps", "t") == "barrow_deeps: back to profile defaults"
    assert "barrow_deeps" in reg.profile.raids


# ---------------------------------------------------------------- the ops path (plain text, the site, MCP)
def _ops(reg, kind, target=None, fields=None):
    from oibot_gm import configops as co

    return co.ops_from_fields(reg, kind, target, fields)


def test_raid_add_is_described_and_applied_through_the_ops_path(reg: Registry):
    from oibot_gm import configops as co

    ops = _ops(reg, "raid_add", None, {"name": "UBRS", "size": 10, "hours": 2})
    d = co.describe_ops(reg, ops)
    assert d.lines[0].label == "New raid" and d.lines[0].error is None
    assert (d.lines[0].parts[0].label, d.lines[0].parts[0].after) == ("UBRS", "10 players, about 2 hours")
    assert "ubrs" not in reg.profile.raids, "a preview adds nothing"
    assert co.apply(reg, ops[0], "t", False) == "UBRS: added, 10 players, about 2 hours"
    assert reg.is_own_raid("ubrs")
    again = co.describe_ops(reg, _ops(reg, "raid_add", None, {"name": "ubrs", "size": 10}))
    assert again.lines[0].error == "The guild already has a raid named UBRS."
    bad = co.describe_ops(reg, _ops(reg, "raid_add", None, {"name": "Arena", "size": 3}))
    assert "5, 10, 15, 20, 25, 40" in bad.lines[0].error


def test_an_officer_may_add_and_remove_a_raid(reg: Registry):
    from oibot_gm import configops as co

    ops = _ops(reg, "raid_add", None, {"name": "UBRS", "size": 10})
    ok, refused = co.authorize_ops(reg, ops, 1, role="officer")
    assert len(ok) == 1 and not refused
    ok, refused = co.authorize_ops(reg, ops, 1, role="member")
    assert not ok and refused


def test_reset_on_an_own_raid_is_remove_with_its_own_box_and_words(reg: Registry, rs):
    from oibot_gm import configops as co
    from oibot_gm import consequences as cq

    reg.add_raid("UBRS", 10, 2, "t")
    box = cq.raid_reset_box(reg, "ubrs")
    assert box["title"] == "Remove UBRS?" and box["verb"] == "Remove" and box["danger"]
    assert box["sentences"] == ["UBRS leaves the guild's raids.", "Its minimums and settings go with it."]
    ops = _ops(reg, "raid_reset", "ubrs")
    d = co.describe_ops(reg, ops)
    assert d.lines[0].label == "UBRS" and d.lines[0].parts[0].after == "Removed from the guild's raids"
    sid = weekly(reg, "ubrs", "Sat 20:00")
    blocked = cq.raid_reset_box(reg, "ubrs")
    assert blocked["verb"] is None and blocked["sentences"] == ["UBRS is played in Raid nights. Remove it from the schedule first."]
    assert co.describe_ops(reg, ops).lines[0].error == blocked["sentences"][0]
    reg.remove_schedule(sid, "t")
    assert co.apply(reg, ops[0], "t", False) == "UBRS: removed from the guild's raids"
    assert "ubrs" not in reg.profile.raids


def test_the_raid_form_renames_and_resizes_an_own_raid_only(reg: Registry):
    from oibot_gm import configops as co

    reg.add_raid("UBRS", 10, 2, "t")
    ops = _ops(reg, "raid", "ubrs", {"name": "Upper Blackrock", "size": "15", "duration_hours": "2"})
    assert sorted(o.field for o in ops) == ["name", "size"]
    d = co.describe_ops(reg, ops)
    assert [(p.label, p.before, p.after) for ln in d.lines for p in ln.parts] == [("Name", "UBRS", "Upper Blackrock"), ("Size", "10", "15")]
    game = co.describe_ops(reg, _ops(reg, "raid", "barrow_deeps", {"size": "15"}))
    assert game.lines[0].error == GAME_RAID_FIXED


def test_the_parser_sees_an_own_raid_in_its_context(reg: Registry):
    from oibot_gm import configops as co

    reg.add_raid("UBRS", 10, 2, "t")
    text = co.current_config_text(reg, officer=True)
    assert "- ubrs:" in text


# ---------------------------------------------------------------- Discord: /gm config raid
def test_the_raid_wizard_adds_a_raid_and_removes_it(reg: Registry, store, monkeypatch):
    import asyncio

    from oibot_gm import discord_registry
    from oibot_gm import flows_config as fc  # noqa: F401 — registers the flows
    from oibot_gm.wizard import FLOWS
    from wizard_harness import Harness

    monkeypatch.setattr(discord_registry, "is_owner", lambda i, r: True)
    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)
    h = Harness(reg)

    async def go():
        await FLOWS["raid_config"](h.command(), reg)
        assert h.buttons() == ["Add a raid", "Cancel"]
        await h.press("Add a raid")
        await h.submit(name="Barrow Deeps", size="10", hours="2")
        assert "already has a raid named Barrow Deeps" in h.text and h.buttons() == ["Fix this", "Cancel"]
        await h.press("Fix this")
        await h.submit(name="UBRS", size="10", hours="2")
        assert h.text.endswith("Add **UBRS**: 10 players, about 2 hours?") and h.buttons() == ["Add", "Back", "Cancel"]
        assert "ubrs" not in reg.profile.raids, "nothing is written before Add"
        await h.press("Add")
        assert reg.is_own_raid("ubrs") and "**UBRS** · 10-player" in h.text
        sel = next(s for s in h._items() if getattr(s, "placeholder", "") == "Pick a section")
        labels = {o.value: o.label for o in sel.options}
        assert "first_open" not in labels and labels["reset"] == "Remove this raid"
        await h.pick("Pick a section", "reset")
        assert "**Remove UBRS?**" in h.text and h.buttons() == ["Remove", "Back"]
        await h.press("Remove")
        assert h.text.endswith("✅ **UBRS** is removed from the guild's raids.")
    asyncio.run(go())
    assert "ubrs" not in reg.profile.raids


# ---------------------------------------------------------------- the site: /api/raids and /api/ops/change
def test_the_site_adds_edits_and_removes_a_raid(reg: Registry, rs, monkeypatch):
    from fastapi.testclient import TestClient

    from oibot_gm.web import app as web
    from test_mcp import TOKEN, FakeBot, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    c = TestClient(web.create_app(FakeBot(reg, rs)))
    d = c.get("/api/raids", headers=bearer()).json()
    assert d["own_sizes"] == [5, 10, 15, 20, 25, 40] and d["own_hours"] and d["own_name_max"] == 32
    assert not any(r["own"] for r in d["raids"])
    add = [{"kind": "raid_add", "fields": {"name": "UBRS", "size": 10, "hours": 2}}]
    r = c.post("/api/ops/change", json={"changes": add, "apply": True, "confirmed": True}, headers=bearer())
    assert r.status_code == 200 and r.json()["applied"], r.text
    row = next(x for x in c.get("/api/raids", headers=bearer()).json()["raids"] if x["id"] == "ubrs")
    assert row["own"] and row["page"]["own"] and (row["name"], row["size"], row["duration_hours"]) == ("UBRS", 10, 2)
    assert [f["label"] for f in row["page"]["details"]] == ["Size", "Groups", "Length", "Played in"]
    assert row["page"]["make_up"] == [] and row["page"]["boxes"]["reset"]["verb"] == "Remove"
    again = c.post("/api/ops/change", json={"changes": add, "apply": True, "confirmed": True}, headers=bearer())
    assert "already has a raid named UBRS" in again.text and len([x for x in reg.profile.raids if reg.is_own_raid(x)]) == 1
    r = c.post("/api/ops/change", json={"changes": [{"kind": "raid", "target": "ubrs", "fields": {"name": "Upper Blackrock", "size": 15}}], "apply": True, "confirmed": True}, headers=bearer())
    assert r.status_code == 200 and r.json()["applied"], r.text
    assert reg.raid_def("ubrs")["size"] == 15
    r = c.post("/api/ops/change", json={"changes": [{"kind": "raid_reset", "target": "ubrs"}], "apply": True, "confirmed": True,
                                         "revs": {"config:raid_all:ubrs": reg.config_rev("raid_all:ubrs")}}, headers=bearer())
    assert r.status_code == 200 and r.json()["applied"], r.text
    assert "ubrs" not in [x["id"] for x in c.get("/api/raids", headers=bearer()).json()["raids"]]
    assert c.get("/img/raid/barrow_deeps.png").status_code in (200, 404)


def test_no_own_raid_takes_the_auras_pages_id():
    """/app/raids/auras is the Auras page (2026-12-16): a raid named Auras gets another id."""
    from oibot_gm.registry import own_raid_id

    assert own_raid_id("Auras", set()) == "auras_2" and own_raid_id("Aura", set()) == "aura"
