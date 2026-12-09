"""Assignments over HTTP (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §3e, §5): POST
/api/run/{key}/assign through RaidMixin.assign (the one write), the event JSON's per-roster `assignments`
(assignments.view), officers only, a refusal as one sentence (422), one save that publishes the run."""
from __future__ import annotations

import asyncio
import types

import pytest
from conftest import join, open_test_run
from fastapi.testclient import TestClient
from test_member_inbox_web import OFFICER, SECRET, TOKEN, WebNightBot, as_user

from oibot_gm import raidcycle as rc
from oibot_gm.web import app as web


@pytest.fixture
def w(reg, rs, monkeypatch):
    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.setenv("OIBOT_WEB_SECRET", SECRET)
    monkeypatch.setenv("OIBOT_WEB_URL", "http://127.0.0.1:8788")
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    monkeypatch.delenv("OIBOT_WEB_SESSION_EPOCH", raising=False)
    bot = WebNightBot(reg, rs)
    return types.SimpleNamespace(bot=bot, c=TestClient(web.create_app(bot)), reg=reg, rs=rs)


def who(reg, cls, spec):
    return next(m for m in reg.test_members() if m.main.cls == cls and m.main.spec == spec)


def board(w, picks):
    """An open event whose officers' board holds `picks` ((class, spec) of test-bench members) in groups of five."""
    ev = open_test_run(w.reg, w.rs)
    ms = [who(w.reg, c, s) for c, s in picks]
    join(w.reg, w.rs, ev, ms)
    names = [m.display_name for m in ms]
    ev.layout = [names[i:i + 5] for i in range(0, len(names), 5)]
    w.rs.save(ev, "board (t)")
    return ev, {f"{c}:{s}": m.display_name for (c, s), m in zip(picks, ms)}


NO_PALADIN_NO_HUNTER = [("Warrior", "Protection"), ("Druid", "Guardian"), ("Priest", "Holy"), ("Rogue", "Combat"),
                        ("Warrior", "Fury"), ("Mage", "Fire"), ("Warlock", "Destruction")]
WITH_PALADINS = NO_PALADIN_NO_HUNTER + [("Paladin", "Holy"), ("Paladin", "Retribution"), ("Hunter", "Marksmanship")]


def event_assignments(w, ev) -> list:
    d = w.c.get(f"/api/event/{ev.key}", headers=as_user(w.c, OFFICER)).json()
    return d["parts"][0]["assignments"]


def test_assign_route_writes_and_event_json_shows_it(w):
    ev, n = board(w, WITH_PALADINS)
    h = as_user(w.c, OFFICER)
    r = w.c.post(f"/api/run/{ev.key}/assign", json={"roster": 0, "field": "row:armor", "member": n["Warrior:Protection"]}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["message"] == f"{n['Warrior:Protection']} has Sunder Armor."
    armor = next(x for x in r.json()["assignments"]["rows"] if x["id"] == "armor")
    assert [p["name"] for p in armor["who"] if p["on"]] == [n["Warrior:Protection"]]
    assert w.rs.events[ev.key].assignments["0"].rows == {"armor": [n["Warrior:Protection"]]}
    assert ev.log[-1].startswith(f"{n['Warrior:Protection']} has Sunder Armor (by ")
    pal = n["Paladin:Holy"]
    assert w.c.post(f"/api/run/{ev.key}/assign", json={"field": "bless:*", "member": pal, "value": "kings"}, headers=h).status_code == 200
    assert w.c.post(f"/api/run/{ev.key}/assign", json={"field": "bless:Warrior", "member": pal, "value": "might"}, headers=h).status_code == 200
    assert w.c.post(f"/api/run/{ev.key}/assign", json={"field": "kit:curse", "member": n["Warlock:Destruction"], "value": "elements"},
                    headers=h).status_code == 200
    got = event_assignments(w, ev)
    assert len(got) == 1
    a = got[0]
    assert [p["name"] for p in next(x for x in a["rows"] if x["id"] == "armor")["who"] if p["on"]] == [n["Warrior:Protection"]]
    curse = next(k for k in a["kits"] if k["id"] == "curse")
    assert curse["who"] == [{"name": n["Warlock:Destruction"], "cls": "Warlock", "choice": "elements"}]
    bl = a["blessings"]
    assert bl["classes"] == [c for c in w.reg.profile.classes if c in {c for c, _ in WITH_PALADINS}]
    row = next(x for x in bl["rows"] if x["name"] == pal)
    assert row["all"] == "kings" and row["cells"]["Warrior"] == "might" and row["cells"]["Mage"] == "kings"
    other = next(x for x in bl["rows"] if x["name"] == n["Paladin:Retribution"])
    assert other["all"] == "" and set(other["cells"].values()) == {""}
    assert {p["name"] for p in a["people"]} == set(n.values()) and a["labels"] == []


def test_route_refuses_a_member(w):
    ev, n = board(w, NO_PALADIN_NO_HUNTER)
    m = who(w.reg, "Warrior", "Protection")
    r = w.c.post(f"/api/run/{ev.key}/assign", json={"field": "row:armor", "member": m.display_name}, headers=as_user(w.c, m.discord_id))
    assert r.status_code == 403
    assert ev.assignments == {}
    # the members' event JSON carries nothing of the officers' assignments section
    asyncio.run(w.bot.assign(w.reg, w.rs, ev, 0, "row:armor", n["Warrior:Protection"], by="t", via="test"))
    w.reg.config.team(ev.team)["test_by"] = m.discord_id  # a rehearsal shows on its own tester's page only
    got = w.c.get(f"/api/me/event/{ev.key}", headers=as_user(w.c, m.discord_id))
    assert got.status_code == 200, got.text
    assert '"assignments"' not in got.text


def test_row_with_no_candidate_is_absent(w):
    ev, n = board(w, NO_PALADIN_NO_HUNTER)
    a = event_assignments(w, ev)[0]
    ids = [x["id"] for x in a["rows"]]
    assert "hunters_mark" not in ids and "scorpid_sting" not in ids and "armor" in ids
    assert all(x["who"] for x in a["rows"])
    assert [k["id"] for k in a["kits"]] == ["curse"]  # no paladin: no Judgements kit


def test_no_paladin_means_blessings_null(w):
    ev, n = board(w, NO_PALADIN_NO_HUNTER)
    assert event_assignments(w, ev)[0]["blessings"] is None
    ev2, n2 = board(w, WITH_PALADINS)
    assert event_assignments(w, ev2)[0]["blessings"]["rows"]


def test_refusal_is_one_sentence_422(w):
    ev, n = board(w, NO_PALADIN_NO_HUNTER)
    h = as_user(w.c, OFFICER)
    priest = n["Priest:Holy"]
    for body, said in (({"field": "row:armor", "member": priest}, f"{priest} cannot keep up Armor."),
                       ({"roster": 3, "field": "row:armor", "member": n["Warrior:Fury"]}, "This event has no roster 4."),
                       ({"roster": "two", "field": "row:armor"}, "Choose the roster by its number."),
                       ({"roster": -1, "field": "row:armor", "member": n["Warrior:Fury"]}, "Choose the roster by its number."),
                       ({"roster": 1.7, "field": "row:armor", "member": n["Warrior:Fury"]}, "Choose the roster by its number."),
                       ({"roster": 0.0, "field": "row:armor", "member": n["Warrior:Fury"]}, "Choose the roster by its number."),
                       ({"roster": True, "field": "row:armor", "member": n["Warrior:Fury"]}, "Choose the roster by its number."),
                       ({"roster": "0", "field": "row:armor", "member": n["Warrior:Fury"]}, "Choose the roster by its number.")):
        r = w.c.post(f"/api/run/{ev.key}/assign", json=body, headers=h)
        assert r.status_code == 422 and r.json()["error"] == said, r.text
    assert ev.assignments == {}


def test_saves_publish_the_run(w, monkeypatch):
    ev, n = board(w, NO_PALADIN_NO_HUNTER)
    heard = []
    monkeypatch.setattr(rc, "RUN_LISTENERS", rc.RUN_LISTENERS + [lambda g, k: heard.append((g, k))])
    r = w.c.post(f"/api/run/{ev.key}/assign", json={"field": "row:faerie_fire", "member": n["Druid:Guardian"]},
                 headers=as_user(w.c, OFFICER))
    assert r.status_code == 200, r.text
    assert heard == [(w.reg.key, ev.key)]


def test_a_finished_event_is_refused(w):

    from oibot_gm import assignments as asg

    ev, n = board(w, NO_PALADIN_NO_HUNTER)
    ev.state = "done"
    with pytest.raises(asg.AssignError, match="^This event has finished or was cancelled, so its assignments stay as they are.$"):
        asyncio.run(w.bot.assign(w.reg, w.rs, ev, 0, "row:armor", n["Warrior:Fury"], by="t", via="test"))
