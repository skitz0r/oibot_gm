"""Add loot by hand (design §5.74): POST/GET /api/loot/manual — one award through the history import (kind `manual`):
preview → rev → add, the event menu by day, the duplicate warning and Add anyway, Undo on Loot › Imports."""
from __future__ import annotations

from test_loot_import import OFFICER, as_user, ledger, names, w  # noqa: F401 — w is a fixture


def entry(w, **kw):
    a, _b = names(w)
    day = w.ev.start.astimezone(w.reg.tz).date().isoformat()
    return {"character": a, "item": "Robe of Hand Entries", "day": day, "event": w.ev.key, "response": "Minor Upgrade", "note": "rolled", **kw}


def test_the_form_lists_characters_and_suggests_the_event_for_the_day(w):
    officer = as_user(w.c, OFFICER)
    day = w.ev.start.astimezone(w.reg.tz).date().isoformat()
    got = w.c.get(f"/api/loot/manual?day={day}", headers=officer).json()
    assert names(w)[0] in {c["name"] for c in got["characters"]}
    assert got["suggested"] == w.ev.key and got["responses"] == ["Major Upgrade", "Minor Upgrade", "Offspec"]
    member = as_user(w.c, w.ms[0].discord_id)
    assert w.c.get("/api/loot/manual", headers=member).status_code == 403, "officers only"


def test_preview_then_add_records_one_award_tied_to_the_event_and_undo_takes_it_back(w):
    officer = as_user(w.c, OFFICER)
    before = len(ledger(w.reg))
    pv = w.c.post("/api/loot/manual", json=entry(w), headers=officer).json()["preview"]
    assert pv["new"] == 1 and pv["duplicate"] is None and len(ledger(w.reg)) == before, "a preview writes nothing"
    r = w.c.post("/api/loot/manual", json={**entry(w), "preview": False, "rev": pv["rev"]}, headers=officer)
    assert r.status_code == 200, r.text
    row = [x for x in ledger(w.reg) if x.get("imported") == "manual"]
    assert [(x["raider"], x["item_name"], x["event"], x["response"], x["note"]) for x in row] == [
        (names(w)[0], "Robe of Hand Entries", w.ev.key, "Minor Upgrade", "rolled")]
    batches = w.c.get("/api/loot/imports", headers=officer).json()["batches"]
    b = batches[0]
    assert b["kind"] == "manual" and b["live"] == 1 and "This award stops counting" in b["consequence"]
    log = w.c.get(f"/api/loot/event/{w.ev.key}", headers=officer).json()["rows"]
    assert [x["item"] for x in log] == ["Robe of Hand Entries"]
    u = w.c.post("/api/loot/import/undo", json={"batch": b["batch"], "reason": "test"}, headers=officer)
    assert u.status_code == 200 and u.json()["voided"] == 1


def test_the_same_entry_again_warns_and_adds_only_with_again(w):
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/manual", json=entry(w), headers=officer).json()["preview"]
    assert w.c.post("/api/loot/manual", json={**entry(w), "preview": False, "rev": pv["rev"]}, headers=officer).status_code == 200
    pv2 = w.c.post("/api/loot/manual", json=entry(w), headers=officer).json()["preview"]
    assert pv2["new"] == 0 and pv2["duplicate"].endswith("already has Robe of Hand Entries on " + pv2["groups"]["duplicates"][0]["received_label"] + ".")
    pv3 = w.c.post("/api/loot/manual", json={**entry(w), "again": True}, headers=officer).json()["preview"]
    assert pv3["new"] == 1
    r = w.c.post("/api/loot/manual", json={**entry(w), "again": True, "preview": False, "rev": pv3["rev"]}, headers=officer)
    assert r.status_code == 200, r.text
    assert len([x for x in ledger(w.reg) if x.get("imported") == "manual"]) == 2, "two real copies: Add anyway"


def test_the_form_refuses_what_is_missing(w):
    officer = as_user(w.c, OFFICER)
    for bad, word in (({"character": ""}, "who"), ({"item": ""}, "item"), ({"day": ""}, "day"), ({"response": "Need"}, "response"), ({"event": "nope"}, "event")):
        r = w.c.post("/api/loot/manual", json=entry(w, **bad), headers=officer)
        assert r.status_code == 400 and word in r.json()["error"], (bad, r.text)
    r = w.c.post("/api/loot/manual", json={**entry(w), "preview": False}, headers=officer)
    assert r.status_code == 400, "an add needs the preview's rev"


def test_offspec_sets_the_flag_and_no_event_is_the_log_only(w):
    officer = as_user(w.c, OFFICER)
    e = entry(w, response="Offspec", event="")
    pv = w.c.post("/api/loot/manual", json=e, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/manual", json={**e, "preview": False, "rev": pv["rev"]}, headers=officer).status_code == 200
    row = [x for x in ledger(w.reg) if x.get("imported") == "manual"][0]
    assert row["offspec"] is True and "event" not in row
