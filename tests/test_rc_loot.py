"""The officers' RCLootCouncil paste (design §5.72): ledger_csv's `rclc` kind, rc_loot's event menu / suggestion / not
rostered, POST /api/loot/import with an event, GET /api/loot/event/{key}, and the log row's event."""
from __future__ import annotations

from datetime import timedelta

from test_loot_import import ACTOR, DATA, OFFICER, as_user, ledger, names, w  # noqa: F401 — w is a fixture

from oibot_gm import rc_loot
from oibot_gm.importers import ledger_csv

HEAD = ("player,date,time,id,item,itemID,itemString,response,votes,class,instance,boss,difficultyID,mapID,groupSize,"
        "gear1,gear2,responseID,isAwardReason,subType,equipLoc,note,owner")


def export(rows) -> str:
    """An RC export: rows = (player, moment, item, item id, response, note)."""
    out = [HEAD]
    for n, (who, at, item, iid, resp, note) in enumerate(rows, 1):
        out.append(f'{who},2026/12/11,00:05:00,{int(at.timestamp())}-{n},[{item}],{iid},item:{iid}::::::::60:1484,{resp},0,SHAMAN,'
                   f'Hyjal Summit-20 Player,Kathris the Haunted,242,2981,20,|cnIQ4:|Hitem:20133::::::::60:1484::11:::::::|h[Old Gloves]|h|r,,'
                   f'2,false,Mail,Hands,{note},Someone')
    return "\n".join(out) + "\n"


def test_the_rclc_kind_reads_the_export():
    text = (DATA / "rclc_export.csv").read_text().replace("{A}", "Aa").replace("{B}", "Bb")
    p = ledger_csv.parse(text)
    assert p.kind == "rclc" and ledger_csv.detect(text) == "rclc"
    assert [(r.raider, r.item_id, r.item_name, r.offspec, r.response, r.replaces) for r in p.rows] == [
        ("Aa", 278510, "Thunderwake Handguards", False, "Minor Upgrade", "Skyfury Gauntlets"),
        ("Bb", 279485, "Gloves of Unbound Thought", True, "Offspec/PvP", "Fallbrush Handgrips"),
        ("Strangerdanger", 279517, "Frost Giant Belt", False, "Pass", "Brigam Girdle"),
        ("Aa", 278210, "Moonwake Bands", False, "Major Upgrade", None)]
    assert p.rows[0].received_at.isoformat() == "2026-12-11T06:06:05+00:00", "the id's unix time, not the client's clock"
    assert p.rows[3].received_at is None and p.rows[3].received.isoformat() == "2026-12-11", "no id: the day/month/year cell"
    assert p.rows[1].note == "double, at night" and p.errors == ["line 6: no character"]
    assert {r.boss for r in p.rows} == {""}, "the boss cell is not read: RC writes the last boss it saw (Jon, 2026-12-12)"


def test_the_menu_suggests_the_event_by_time_and_names_who_was_not_rostered(w):
    a, b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    rows = ledger_csv.parse(export([(a, at, "Thunderwake Handguards", 278510, "Minor Upgrade", ""),
                                    ("Strangerdanger", at, "Frost Giant Belt", 279517, "Pass", "")])).rows
    got = rc_loot.event_choices(w.reg, w.rs, rows)
    assert got["suggested"] == w.ev.key and [e["key"] for e in got["events"]] == [w.ev.key]
    assert got["events"][0]["label"].startswith("Barrow Deeps · ")
    assert rc_loot.not_rostered(w.reg, w.rs, w.ev.key, [a, "Strangerdanger"]) == ["Strangerdanger"]
    late = ledger_csv.parse(export([(a, at + timedelta(days=2), "Thunderwake Handguards", 278510, "Minor Upgrade", "")])).rows
    far = rc_loot.event_choices(w.reg, w.rs, late)
    assert far["suggested"] is None and [e["key"] for e in far["events"]] == [w.ev.key], "listed, not suggested: no award in its time"


def test_the_route_previews_the_event_then_ties_the_awards_to_it(w):
    a, b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    text = export([(a, at, "Thunderwake Handguards", 278510, "Minor Upgrade", "double"),
                   ("Strangerdanger", at, "Frost Giant Belt", 279517, "Pass", "")])
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert pv["kind"] == "rclc" and pv["event"] == w.ev.key and pv["suggested"] == w.ev.key
    assert pv["not_rostered"] == ["Strangerdanger"], "a warning: the add still goes"
    row = pv["groups"]["new"][0]
    assert (row["response"], row["replaces"], row["note"], row["item_id"]) == ("Minor Upgrade", "Old Gloves", "double", 278510)
    none = w.c.post("/api/loot/import", json={"csv": text, "event": ""}, headers=officer).json()["preview"]
    assert none["event"] is None and none["not_rostered"] == []
    bad = w.c.post("/api/loot/import", json={"csv": text, "event": "nope"}, headers=officer)
    assert bad.status_code == 400
    r = w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer)
    assert r.status_code == 200, r.text
    rows = [x for x in ledger(w.reg) if x.get("imported") == "rclc"]
    assert [(x["raider"], x["event"], x.get("response")) for x in rows] == [(a, w.ev.key, "Minor Upgrade"), ("Strangerdanger", w.ev.key, "Pass")]
    got = w.c.get(f"/api/loot/event/{w.ev.key}", headers=officer).json()
    assert [x["item"] for x in got["rows"]] == ["Thunderwake Handguards", "Frost Giant Belt"]
    assert got["rows"][0]["response"] == "Minor Upgrade" and got["imports"][0]["live"] == 2 and got["imports"][0]["event"] == w.ev.key
    log = w.c.get("/api/loot/log", headers=officer).json()["rows"]
    assert {x["event_label"] for x in log} == {rc_loot.event_label(w.reg, rc_loot.event_parts(w.rs, w.ev.key))}
    again = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert again["new"] == 0 and again["duplicates"] == 2, "pasting the same export twice adds nothing"
    assert w.c.get("/api/loot/event/nope", headers=officer).status_code == 404


def test_the_event_with_more_of_the_exports_names_wins_then_the_one_that_ran(w):
    """Jon's night (2026-12-12): a locked event and a never-locked sheet started at the same hour. The real run was the
    sheet, which rostered the export's names; the locked one was a leftover test. Who was there decides first; "it ran"
    only breaks what is still tied. Both stay in the menu."""
    from oibot_gm import raidcycle as rc

    from test_loot_verbs import join

    other = rc.open_run(w.reg, w.rs, "hyjal_summit", w.ev.start, by="t")
    extra = w.reg.test_members()[10:12]
    join(w.reg, w.rs, other, extra)
    at = w.ev.start + timedelta(minutes=40)
    rows = ledger_csv.parse(export([(m.main.label, at, "Thunderwake Handguards", 278510, "Minor Upgrade", "") for m in extra])).rows
    got = rc_loot.event_choices(w.reg, w.rs, rows)
    assert got["suggested"] == other.key and w.ev.key in [e["key"] for e in got["events"]]
    nobody = ledger_csv.parse(export([("Strangerdanger", at, "Thunderwake Handguards", 278510, "Minor Upgrade", "")])).rows
    assert rc_loot.event_choices(w.reg, w.rs, nobody)["suggested"] == w.ev.key, "a tie on names: the event that ran"
