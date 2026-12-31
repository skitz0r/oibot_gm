"""Edit and delete one award (design §5.75, Jon 2026-12-17: trades and disenchants): POST /api/loot/award/edit and
/api/loot/award/delete — a void row for the award as it was, the edit appended beside it; the ledger keeps every row."""
from __future__ import annotations

from test_loot_import import OFFICER, as_user, ledger, names, w  # noqa: F401 — w is a fixture
from test_loot_manual import entry

from oibot_gm.lootctx import fold_ledger


def add(w, **kw) -> str:
    officer = as_user(w.c, OFFICER)
    e = entry(w, **kw)
    pv = w.c.post("/api/loot/manual", json=e, headers=officer).json()["preview"]
    assert w.c.post("/api/loot/manual", json={**e, "preview": False, "rev": pv["rev"]}, headers=officer).status_code == 200
    return row_of(w)["ref"]


def row_of(w, item: str = "Robe of Hand Entries") -> dict:
    rows = w.c.get("/api/loot/log?scores=true&limit=1000", headers=as_user(w.c, OFFICER)).json()["rows"]
    hit = [r for r in rows if r["item"] == item]
    assert len(hit) == 1, hit
    return hit[0]


def live(w):
    return [a for a in fold_ledger(ledger(w.reg))[0] if not a.void]


def test_a_trade_moves_the_award_to_the_other_character_and_keeps_the_rest(w):
    ref = add(w)
    a, b = names(w)
    officer = as_user(w.c, OFFICER)
    before = len(live(w))
    r = w.c.post("/api/loot/award/edit", json={"ref": ref, "character": b}, headers=officer)
    assert r.status_code == 200, r.text
    row = row_of(w)
    assert row["character"] == b and row["note"] == "rolled" and row["response"] == "Minor Upgrade" and row["event"] == w.ev.key
    assert len(live(w)) == before, "one award still, now the other character's"
    raw = ledger(w.reg)
    assert raw[-2]["kind"] == "void" and raw[-2]["reason"] == "edited" and raw[-1]["edit_of"] == ref and raw[-1]["import_id"] == f"{ref}-e1"
    assert raw[-1]["discord_id"] == w.ms[1].discord_id


def test_every_field_can_change_and_a_second_edit_replaces_the_first(w):
    ref = add(w)
    officer = as_user(w.c, OFFICER)
    day = w.ev.start.astimezone(w.reg.tz).date()
    r = w.c.post("/api/loot/award/edit", json={"ref": ref, "item": "Crown of Second Thoughts", "day": day.replace(day=1).isoformat(),
                                               "event": "", "response": "Offspec", "replaces": "Old Hat", "note": "traded", "slot": "head"},
                 headers=officer)
    assert r.status_code == 200, r.text
    row = row_of(w, "Crown of Second Thoughts")
    assert (row["received"], row["event"], row["response"], row["replaces"], row["note"], row["slot"], row["offspec"]) == (
        day.replace(day=1).isoformat(), None, "Offspec", "Old Hat", "traded", "head", True)
    r2 = w.c.post("/api/loot/award/edit", json={"ref": row["ref"], "note": ""}, headers=officer)
    assert r2.status_code == 200, r2.text
    row2 = row_of(w, "Crown of Second Thoughts")
    assert row2["note"] is None and row2["ref"] == f"{ref}-e2"
    assert w.c.post("/api/loot/award/edit", json={"ref": row["ref"], "note": "x"}, headers=officer).status_code == 400, "a stale row is refused"


def test_disenchant_and_nothing_changed(w):
    ref = add(w)
    officer = as_user(w.c, OFFICER)
    same = w.c.post("/api/loot/award/edit", json={"ref": ref, "note": "rolled"}, headers=officer).json()
    assert same["ref"] == ref and "already" in same["message"]
    r = w.c.post("/api/loot/award/edit", json={"ref": ref, "disenchant": True}, headers=officer)
    assert r.status_code == 200, r.text
    assert row_of(w)["disenchant"] is True


def test_delete_shows_its_box_then_voids_the_award_and_undoing_the_entry_still_works(w):
    ref = add(w)
    officer = as_user(w.c, OFFICER)
    n = len(live(w))
    box = w.c.post("/api/loot/award/delete", json={"ref": ref, "preview": True}, headers=officer).json()["box"]
    assert box["verb"] == "Delete" and box["danger"] and "Robe of Hand Entries" in box["sentences"][0]
    assert len(live(w)) == n, "the box writes nothing"
    r = w.c.post("/api/loot/award/delete", json={"ref": ref, "preview": False}, headers=officer)
    assert r.status_code == 200, r.text
    assert len(live(w)) == n - 1
    assert w.c.post("/api/loot/award/delete", json={"ref": ref, "preview": False}, headers=officer).status_code == 400


def test_an_edited_award_counts_once_on_imports_and_undo_takes_the_edit(w):
    ref = add(w)
    officer = as_user(w.c, OFFICER)
    w.c.post("/api/loot/award/edit", json={"ref": ref, "note": "traded"}, headers=officer)
    b = w.c.get("/api/loot/imports", headers=officer).json()["batches"][0]
    assert (b["rows"], b["live"]) == (1, 1)
    assert w.c.post("/api/loot/import/undo", json={"batch": b["batch"]}, headers=officer).json()["voided"] == 1
    assert not [r for r in w.c.get("/api/loot/log?scores=true", headers=officer).json()["rows"] if r["item"] == "Robe of Hand Entries"]


def test_members_cannot_edit_or_delete_and_members_never_see_the_ref(w):
    ref = add(w)
    member = as_user(w.c, w.ms[0].discord_id)
    assert w.c.post("/api/loot/award/edit", json={"ref": ref, "note": "mine"}, headers=member).status_code == 403
    assert w.c.post("/api/loot/award/delete", json={"ref": ref, "preview": False}, headers=member).status_code == 403
    assert all("ref" not in r for r in w.c.get("/api/loot/log", headers=member).json()["rows"])


def test_an_id_less_award_is_voided_by_its_ref():
    rows = [{"raider": "A", "item_id": 1, "tier": "a", "total_weight": 1, "offspec": False, "received": "2026-12-01", "instance": "", "boss": ""},
            {"kind": "void", "import_id": "A|1|2026-12-01"}]
    assert fold_ledger(rows)[0][0].void is True


def test_a_note_edit_keeps_the_reweighted_weight(w):
    """A Loot › Items re-weight is a separate row naming the old ref: an edit of the note carries the weight as it counts."""
    ref = add(w)
    officer = as_user(w.c, OFFICER)
    w.reg.store.append_jsonl(f"{w.reg.key}/ledger.jsonl", {"kind": "reweight", "ref": ref, "tier": "S", "total_weight": 2.5})
    before = next(a for a in live(w) if a.import_id == ref)
    assert (before.tier, before.total_weight) == ("S", 2.5)
    assert w.c.post("/api/loot/award/edit", json={"ref": ref, "note": "traded"}, headers=officer).status_code == 200
    after = next(a for a in live(w) if a.edit_of == ref)
    assert (after.tier, after.total_weight, after.tiered, after.note) == ("S", 2.5, True, "traded")


def test_a_later_export_never_brings_back_an_award_edited_since(w):
    """Jon's guild, 2026-12-31: RC exports overlap; the 23 Dec one re-added awards that had been traded or disenchanted."""
    from datetime import timedelta

    from test_rc_loot import export

    a, b = names(w)
    at = w.ev.start + timedelta(minutes=40)
    rows = [(a, at, "Thunderwake Handguards", 278510, "Major Upgrade", ""), (a, at, "Moonwake Bands", 278210, "Minor Upgrade", "")]
    officer = as_user(w.c, OFFICER)

    def paste(rows):
        pv = w.c.post("/api/loot/import", json={"csv": export(rows)}, headers=officer).json()["preview"]
        if pv["new"]:
            assert w.c.post("/api/loot/import", json={"csv": export(rows), "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer).status_code == 200
        return pv["new"]

    assert paste(rows) == 2
    for item, change in (("Thunderwake Handguards", {"character": b}), ("Moonwake Bands", {"disenchant": True})):
        assert w.c.post("/api/loot/award/edit", json={"ref": row_of(w, item)["ref"], **change}, headers=officer).status_code == 200
    w.c.post("/api/loot/award/edit", json={"ref": row_of(w, "Moonwake Bands")["ref"], "note": "to the bank"}, headers=officer)
    n = len(live(w))
    assert paste(rows) == 0 and len(live(w)) == n, "both rows are the edited awards"
    assert paste([*rows, rows[0]]) == 1, "a real second copy still imports"
    assert row_of(w, "Moonwake Bands")["disenchant"] is True


def test_a_deleted_award_still_imports_again(w):
    from datetime import timedelta

    from test_rc_loot import export

    a, _b = names(w)
    text = export([(a, w.ev.start + timedelta(minutes=40), "Thunderwake Handguards", 278510, "Major Upgrade", "")])
    officer = as_user(w.c, OFFICER)
    pv = w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]
    w.c.post("/api/loot/import", json={"csv": text, "preview": False, "rev": pv["rev"], "event": w.ev.key}, headers=officer)
    ref = row_of(w, "Thunderwake Handguards")["ref"]
    w.c.post("/api/loot/award/edit", json={"ref": ref, "note": "x"}, headers=officer)
    w.c.post("/api/loot/award/delete", json={"ref": row_of(w, "Thunderwake Handguards")["ref"], "preview": False}, headers=officer)
    assert w.c.post("/api/loot/import", json={"csv": text}, headers=officer).json()["preview"]["new"] == 1
