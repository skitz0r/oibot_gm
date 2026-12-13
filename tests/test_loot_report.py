"""The loot council's report (design §5.73): an RC paste keeps the slot, loot_report's slot and response words, the
Raiders table (raids, major / minor / offspec, the raids since a major) and the log's raider filter."""
from __future__ import annotations

from datetime import timedelta

from test_loot_import import OFFICER, as_user, ledger, names, w  # noqa: F401 — w is a fixture
from test_rc_loot import export

from oibot_gm import loot_report
from oibot_gm.importers import ledger_csv


def test_the_slot_and_response_words():
    assert [loot_report.slot_of(x) for x in ("Hands", "INVTYPE_HAND", "One-Hand", "Two-Hand", "Held In Off-hand", "shoulders",
                                             "ranged_weapon_stat", "Finger", "", "Mount")] == [
        "hands", "hands", "weapon", "weapon", "off_hand", "shoulders", "ranged", "finger", None, None]
    assert [loot_report.response_kind(x) for x in ("Major Upgrade", "BiS", "Minor Upgrade", "Offspec/PvP", "Pass", "Transmog", "Ask me")] == [
        "major", "major", "minor", "offspec", "pass", "pass", "other"]
    assert loot_report.response_kind(None, True) == "offspec" and loot_report.response_kind(None) == "other"


def test_a_paste_keeps_the_slot_and_the_raiders_table_counts_it(w):
    a, b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    text = export([(a, at, "Thunderwake Handguards", 278510, "Major Upgrade", ""),
                   (a, at, "Frost Giant Belt", 279517, "Offspec/PvP", "for later"),
                   (b, at, "Moonwake Bands", 278210, "Minor Upgrade", ""),
                   ("Strangerdanger", at, "Sporebloom Bracers", 279000, "Pass", "")])
    assert {r.slot for r in ledger_csv.parse(text).rows} == {"hands"}, "the export's equipLoc cell"
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer).status_code == 200
    assert {x.get("slot") for x in ledger(w.reg) if x.get("imported") == "rclc"} == {"hands"}
    log = w.c.get("/api/loot/log?scores=true", headers=officer).json()["rows"]
    assert {x["slot"] for x in log} == {"hands"} and {x["response_kind"] for x in log} == {"major", "offspec", "minor", "pass"}
    rep = w.c.get("/api/loot/raiders?window=all", headers=officer).json()
    rows = {r["name"].split(" ")[0]: r for r in rep["rows"]}
    ra, rb, rs = rows[a.split(" ")[0]], rows[b.split(" ")[0]], rows["Strangerdanger"]
    assert (ra["awards"], ra["major"], ra["offspec"], ra["raids"], ra["since_major"]) == (2, 1, 1, 1, 0)
    assert ra["last_major"] == at.date().isoformat() and ra["last_major_label"]
    assert (rb["minor"], rb["since_major"], rb["last_major"]) == (1, 1, None), "no major: every raid counts"
    assert (rs["pass"], rs["member"]) == (1, None), "someone nobody registered: by name"
    assert rep["rows"][0]["since_major"] >= rep["rows"][-1]["since_major"], "the most overdue first"
    mine = w.c.get("/api/loot/log?scores=true&raider=strangerdanger", headers=officer).json()["rows"]
    assert [x["item"] for x in mine] == ["Sporebloom Bracers"]
    imp = w.c.get("/api/loot/imports", headers=officer).json()["batches"][0]
    assert imp["event_label"] and imp["box"]["verb"] == "Undo"
    assert w.c.get("/api/loot/raiders", headers=as_user(w.c, w.ms[3].discord_id)).status_code == 403, "officers only"


def test_loot_on_an_event_whose_other_raid_they_attended_is_one_raid(w, monkeypatch):
    """A two-raid event: they attended only part 1 (its own run key) and won loot tied to the event (part 0's key) —
    one raid, not two (the gatekeeper's review of PR 69)."""
    import types

    from oibot_gm import rc_loot

    a, _b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    text = export([(a, at, "Thunderwake Handguards", 278510, "Minor Upgrade", "")])
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer).status_code == 200
    holder = w.reg.named_holder(a)
    uid = holder[0].discord_id
    monkeypatch.setattr(holder[0], "test", False)  # the fixture's members are test-bench puppets, which the table leaves out
    real = w.reg.attendance_runs
    monkeypatch.setattr(w.reg, "attendance_runs", lambda m, days=None, at=None: (
        [{"key": "part-1", "start": at_iso, "attended_view": True}, {"key": "quiet-run", "start": "2026-01-01T20:00:00", "attended_view": True}] if m.discord_id == uid else real(m, days, at)))
    at_iso = w.ev.starts_at
    monkeypatch.setattr(rc_loot, "event_parts", lambda rs, key: [types.SimpleNamespace(key=w.ev.key), types.SimpleNamespace(key="part-1")]
                        if key == w.ev.key else [])
    rows = w.c.get("/api/loot/raiders?window=all", headers=officer).json()["rows"]
    mine = next(r for r in rows if r["member"] == str(uid))
    assert mine["raids"] == 1 and mine["minor"] == 1, "a raid with no loot pasted (quiet-run) doesn't count"
    assert [(r["day"], [x["kind"] for x in r["items"]]) for r in mine["per_raid"]] == [(at_iso[:10], ["minor"])]
