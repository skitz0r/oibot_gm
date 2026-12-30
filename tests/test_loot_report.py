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
    assert [loot_report.response_kind(x) for x in ("Major Upgrade", "BiS", "Minor Upgrade", "Offspec/PvP", "Pass", "Transmog", "Disenchant", "DE", "Ask me")] == [
        "major", "major", "minor", "offspec", "pass", "pass", "disenchant", "disenchant", "other"]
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


def test_raids_are_the_looted_events_they_signed_up_for(w, monkeypatch):
    """Raids (Jon, 2026-12-16): every event with imported loot that they signed up for (Join, Tentative or Bench on any of
    its raids, or a seat), each once, whether or not they got loot. No thanks, an away answer and an event nobody pasted
    loot for don't count; a two-raid event counts once. Raids since major reads the same raids."""
    import types

    from oibot_gm import rc_loot

    a, _b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    text = export([(a, at, "Thunderwake Handguards", 278510, "Major Upgrade", "")])
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer).status_code == 200
    winner, joined, tentative, benched, no_thanks, away, both = w.ms[0], w.ms[2], w.ms[3], w.ms[4], w.ms[5], w.ms[6], w.ms[7]
    for m in w.ms:
        monkeypatch.setattr(m, "test", False)  # the fixture's members are test-bench puppets, which the table leaves out

    def sg(m, status, source="member"):
        return types.SimpleNamespace(discord_id=m.discord_id, status=status, source=source)

    p0 = types.SimpleNamespace(key=w.ev.key, start=w.ev.start, seated=lambda: [types.SimpleNamespace(discord_id=winner.discord_id)],
                               signups={str(m.discord_id): s for m, s in ((joined, sg(joined, "in")), (tentative, sg(tentative, "maybe")),
                                                                          (no_thanks, sg(no_thanks, "out")), (away, sg(away, "in", "absence")),
                                                                          (both, sg(both, "in")))})
    p1 = types.SimpleNamespace(key="part-1", start=w.ev.start, seated=lambda: [],
                               signups={str(m.discord_id): s for m, s in ((benched, sg(benched, "sub")), (both, sg(both, "in")))})
    quiet = types.SimpleNamespace(key="quiet-run", start=w.ev.start, seated=lambda: [], signups={str(joined.discord_id): sg(joined, "in")})
    monkeypatch.setattr(rc_loot, "event_parts", lambda rs, key: [p0, p1] if key in (w.ev.key, "part-1") else [quiet] if key == "quiet-run" else [])
    rows = {r["member"]: r for r in w.c.get("/api/loot/raiders?window=8", headers=officer).json()["rows"]}
    day = w.ev.start.date().isoformat()
    for m in (joined, tentative, benched, both):
        r = rows[str(m.discord_id)]
        assert (r["raids"], r["since_major"], r["awards"]) == (1, 1, 0), m.display_name
        assert [(x["day"], x["items"]) for x in r["per_raid"]] == [(day, [])], "a flat dash: signed up, no loot"
    assert str(no_thanks.discord_id) not in rows and str(away.discord_id) not in rows, "No thanks and away don't count"
    mine = rows[str(winner.discord_id)]
    assert (mine["raids"], mine["major"], mine["since_major"]) == (1, 1, 0), "the seat and the award are one raid"
    assert [(x["day"], [i["kind"] for i in x["items"]]) for x in mine["per_raid"]] == [(day, ["major"])]


def test_raids_attended_counts_only_who_was_on_the_roster_or_took_loot(w, monkeypatch):
    """Jon, 2026-12-30: basis=attended keeps the looted events but drops who only signed up. An event that never had a
    roster counts its Join answers; loot ties its winner to the event either way."""
    import types

    from oibot_gm import rc_loot

    a, _b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    text = export([(a, at, "Thunderwake Handguards", 278510, "Major Upgrade", "")])
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer).status_code == 200
    winner, seated, joined, tentative = w.ms[0], w.ms[2], w.ms[3], w.ms[4]
    for m in w.ms:
        monkeypatch.setattr(m, "test", False)

    def sg(m, status):
        return types.SimpleNamespace(discord_id=m.discord_id, status=status, source="member", character=m.display_name, display_name=m.display_name)

    seats = [types.SimpleNamespace(discord_id=seated.discord_id, character=seated.display_name, signup_name=seated.display_name)]
    signups = {str(m.discord_id): sg(m, st) for m, st in ((seated, "in"), (joined, "in"), (tentative, "maybe"))}
    p0 = types.SimpleNamespace(key=w.ev.key, start=w.ev.start, seated=lambda: [], signups=signups, layout=None)
    p1 = types.SimpleNamespace(key="part-1", start=w.ev.start, seated=lambda: seats, signups={}, layout=None)
    monkeypatch.setattr(rc_loot, "event_parts", lambda rs, key: [p0, p1] if key in (w.ev.key, "part-1") else [])

    def raids(basis):
        rep = w.c.get(f"/api/loot/raiders?window=8{basis}", headers=officer).json()
        return rep["basis"], {r["member"]: (r["raids"], r["since_major"], len(r["per_raid"])) for r in rep["rows"]}

    won, sat, came, maybe = (str(m.discord_id) for m in (winner, seated, joined, tentative))
    everyone = {won: (1, 0, 1), sat: (1, 1, 1), came: (1, 1, 1), maybe: (1, 1, 1)}
    assert raids("") == ("signups", everyone) and raids("&basis=nonsense") == ("signups", everyone)
    assert raids("&basis=attended") == ("attended", {won: (1, 0, 1), sat: (1, 1, 1)}), "a seat on either raid, or loot there"
    seats.clear()
    assert raids("&basis=attended") == ("attended", {won: (1, 0, 1), sat: (1, 1, 1), came: (1, 1, 1)}), "no roster: the Join answers"
    p0.layout = [[seated.display_name], [tentative.display_name, "Gone Since"]]
    assert raids("&basis=attended") == ("attended", {won: (1, 0, 1), sat: (1, 1, 1), maybe: (1, 1, 1)}), \
        "never locked: the groups on the board, not a Join left out of them (Jon, 2026-12-30)"


def test_disenchanted_loot_has_its_own_groups_and_counts_for_no_raider(w):
    """Jon, 2026-12-30: loot recorded to nobody, or awarded to a raider to disenchant, is in no raider's row or stack; the
    raider keeps the raid; someone who only took disenchants has no row."""
    from oibot_gm.loot.session import DISENCHANT

    a, _b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    text = export([(a, at, "Thunderwake Handguards", 278510, "Major Upgrade", ""), (a, at, "Frost Giant Belt", 279517, "Disenchant", ""),
                   (a, at, "Moonwake Bands", 278210, "Disenchant", ""), ("Strangerdanger", at, "Sporebloom Bracers", 279000, "Disenchant", "")])
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer).status_code == 200
    log = w.c.get("/api/loot/log?scores=true", headers=officer).json()["rows"]
    ref = next(x["ref"] for x in log if x["item"] == "Moonwake Bands")
    edit = {"ref": ref, "disenchant": True, "response": "Minor Upgrade"}
    assert w.c.post("/api/loot/award/edit", json=edit, headers=officer).status_code == 200
    log = {x["item"]: x["response_kind"] for x in w.c.get("/api/loot/log?scores=true", headers=officer).json()["rows"]}
    assert log["Moonwake Bands"] == "disenchant", "recorded to nobody, whatever its response"
    rep = w.c.get("/api/loot/raiders?window=all", headers=officer).json()
    rows = {r["name"].split(" ")[0]: r for r in rep["rows"]}
    ra = rows[a.split(" ")[0]]
    assert (ra["awards"], ra["major"], ra["minor"], ra["pass"], ra["raids"]) == (1, 1, 0, 0, 1)
    assert [i["kind"] for x in ra["per_raid"] for i in x["items"]] == ["major"]
    assert "Strangerdanger" not in rows and DISENCHANT not in rows
    groups = [g for g in rep["disenchanted"] if g["items"]]
    assert len(groups) == 1 and groups[0]["day"] == w.ev.start.date().isoformat() and groups[0]["label"]
    assert {x["item"]: x["character"] for x in groups[0]["items"]} == {"Frost Giant Belt": a, "Moonwake Bands": None, "Sporebloom Bracers": "Strangerdanger"}
