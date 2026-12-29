"""Phase 4, Task 2: the Events page's read model (event_view.py, web/api_events.py) — the list (Open · Coming up ·
History), one event in sections, a coming-up event, and the page words on /api/meta. Every fact comes from the existing
readers; a run key travels only as an id, never in a word."""
from __future__ import annotations

import re
from datetime import timedelta

import pytest
from conftest import join, lock_with_board, open_test_run, weekly
from test_raid_night import H, web_bot  # noqa: F401 — the routes' fixture

from oibot_gm import consequences as cq
from oibot_gm import event_view, inbox
from oibot_gm import raidcycle as rc
from oibot_gm import registry
from oibot_gm.constants import CONFIRM_WORDS, PAGE_WORDS

HYJAL, RID = "hyjal_summit_forever", "barrow_deeps"
EVENING = [{"raid": RID, "rosters": 2}]
REAL = 472_000_000_000_000_000
CLASSES = [("Warrior", "Protection"), ("Priest", "Holy"), ("Priest", "Holy"), ("Mage", "Fire"), ("Mage", "Fire"), ("Rogue", "Combat")]


@pytest.fixture(autouse=True)
def _opened(reg):
    for rid in reg.profile.raids:  # the profile's raids first open 9 Dec: every event here is after it
        reg.set_raid_overrides(rid, {"first_open": "2026-01-01T00:00"}, "t")


@pytest.fixture
def officer_client(web_bot):
    class C:
        def get(self, path):
            return web_bot.c.get(path, headers=H())
    return C()


def people(reg, n: int = 24):
    out = []
    for i in range(n):
        cls, spec = CLASSES[i % len(CLASSES)]
        reg.add_character(REAL + i, f"Member{chr(97 + i)}", f"Char{chr(97 + i)}", cls, spec, None, True)
        out.append(reg.members[REAL + i])
    return out


def start_in(reg, days: float = 3):
    return (reg.now_local() + timedelta(days=days)).replace(hour=18, minute=30, second=0, microsecond=0)


def tuesday(reg) -> str:
    sid = weekly(reg, HYJAL, "Tue 18:30", sid="tue")
    reg.set_schedule(sid, {"name": "Tuesday raid night", "lineup": [{"raid": HYJAL, "rosters": 1}, *EVENING]}, "t")
    return sid


def words_of(obj) -> list[str]:
    """Every string a person could read in a JSON answer (ids and machine fields left out)."""
    skip = {"key", "schedule", "occurrence", "start_iso", "href", "fp", "uid", "raid", "id", "sheet", "sheet_url", "timing", "lineup", "open", "part", "revs",
            "helps"}  # a Role switches row's raid keys (issue 15)
    out = []
    if isinstance(obj, dict):
        choice = "options" in obj or set(obj) == {"value", "label"}  # a choice (the box's scope): its value is a key, its label words
        for k, v in obj.items():
            if k in skip or (choice and k == "value") or (k == "scope" and isinstance(v, str)):
                continue
            out += words_of(v)
    elif isinstance(obj, list):
        for v in obj:
            out += words_of(v)
    elif isinstance(obj, str):
        out.append(obj)
    return out


# ---------------------------------------------------------------- the list

def test_the_list_has_three_groups_and_no_test_runs(officer_client, reg, rs):
    one_off = rc.open_run(reg, rs, HYJAL, start_in(reg, 2), by="t", lineup=EVENING)
    locked = rc.open_run(reg, rs, RID, start_in(reg, 4), by="t")
    ms = people(reg, 10)
    join(reg, rs, locked, ms)
    lock_with_board(reg, rs, locked, [m.display_name for m in ms])
    sid = tuesday(reg)
    done = rc.open_run(reg, rs, RID, start_in(reg, 1), by="t")
    rc.end_run(reg, rs, done, "t")
    test = open_test_run(reg, rs)
    r = officer_client.get("/api/event-list")
    assert r.status_code == 200, r.text
    j = r.json()
    assert [x["key"] for x in j["open"]] == [one_off.key, locked.key], "live events, soonest first; later parts are never rows"
    assert j["open"][0] == {"key": one_off.key, "title": reg.local12(one_off.start), "subtitle": "Hyjal Summit, then Barrow Deeps",
                            "state": "open", "chip": rc.RUN_STATE_WORDS["open"], "at": one_off.start.isoformat()}
    assert j["open"][1]["chip"] == rc.RUN_STATE_WORDS["locked"]
    coming = j["coming"]
    assert len(coming) == 3 and {x["schedule"] for x in coming} == {sid}
    starts = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][:3]
    assert [x["occurrence"] for x in coming] == [rc.occurrence_stamp(reg, t) for t in starts]
    assert [x["title"] for x in coming] == [reg.local12(t) for t in starts] and {x["subtitle"] for x in coming} == {"Hyjal Summit, then Barrow Deeps · Tuesday raid night"}, "backlog 9: the raids, then the schedule (as the members' list)"
    assert [x["key"] for x in j["history"]] == [done.key] and j["history"][0]["subtitle"] == "Barrow Deeps · finished"
    assert j["history_more"] is False
    everything = [x["key"] for g in ("open", "history") for x in j[g]]
    assert test.key not in everything and all(p.key not in everything for p in rc.event_parts(rs, one_off)[1:])
    for w in words_of(j):
        assert all(e.key not in w for e in rs.events.values()), w


def test_a_schedules_opened_night_is_not_coming_up_and_names_its_schedule(officer_client, reg, rs):
    sid = tuesday(reg)
    first, second = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][:2]
    ev = rc.open_run(reg, rs, HYJAL, first, by="t", schedule=sid)
    j = officer_client.get("/api/event-list").json()
    assert j["open"][0]["key"] == ev.key and j["open"][0]["subtitle"] == "Tuesday raid night"
    assert rc.occurrence_stamp(reg, first) not in [x["occurrence"] for x in j["coming"]]
    assert j["coming"][0]["occurrence"] == rc.occurrence_stamp(reg, second) and len(j["coming"]) == 3


def test_a_night_a_live_run_stands_for_is_not_coming_up(reg, rs):
    sid = tuesday(reg)
    first, second = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][:2]
    ev = rc.open_run(reg, rs, HYJAL, first, by="t", schedule=sid)
    reg.config.team(ev.team)["stands_for"] = rc.occurrence_stamp(reg, second)  # what plan_stands_for writes on a schedule edit
    coming = event_view.event_list(reg, rs, reg.now_local())["coming"]
    assert not {rc.occurrence_stamp(reg, first), rc.occurrence_stamp(reg, second)} & {x["occurrence"] for x in coming}


def test_history_pages_by_twenty_newest_first(officer_client, reg, rs):
    evs = []
    for i in range(21):
        ev = rc.open_run(reg, rs, RID, start_in(reg, 1 + i), by="t")
        if i % 2:
            rc.end_run(reg, rs, ev, "t")
        else:  # cancelled as RaidMixin.cancel_run leaves a run file
            ev.state, ev.closed_at = "cancelled", rc.now()
            rs.save(ev, "t: cancelled")
        evs.append(ev)
    j = officer_client.get("/api/event-list").json()
    assert [x["key"] for x in j["history"]] == [e.key for e in reversed(evs)][:20] and j["history_more"] is True
    j = officer_client.get("/api/event-list?history_offset=20").json()
    assert [x["key"] for x in j["history"]] == [evs[0].key] and j["history_more"] is False


def test_the_list_never_solves_and_finds_nights_with_one_index(reg, rs, monkeypatch):
    tuesday(reg)
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 2), by="t", lineup=EVENING)
    join(reg, rs, ev, people(reg, 18))

    def boom(*a, **k):
        raise AssertionError("the list must not call this")

    for name in ("_solve_run", "propose", "role_plan", "event_of_occurrence"):
        monkeypatch.setattr(rc, name, boom)
    out = event_view.event_list(reg, rs, reg.now_local())
    assert len(out["open"]) == 1 and len(out["coming"]) == 3


def test_the_night_index_answers_every_tier(reg, rs):
    """rc.occurrence_index (what event_of_occurrence answers through): a night by its stamp, by the night a run stands
    for, a finished night, a run moved onto a night, and none."""
    sid = tuesday(reg)
    nights = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][:5]
    ev = rc.open_run(reg, rs, HYJAL, nights[0], by="t", schedule=sid)
    reg.config.team(ev.team)["stands_for"] = rc.occurrence_stamp(reg, nights[1])
    done = rc.open_run(reg, rs, HYJAL, nights[2], by="t", schedule=sid)
    rc.end_run(reg, rs, done, "t")
    moved = rc.open_run(reg, rs, HYJAL, nights[4] - timedelta(days=1), by="t", schedule=sid)
    moved.starts_at = nights[4].isoformat()  # rescheduled onto the next night (its stamp still says its own)
    find = rc.occurrence_index(reg, rs)
    got = [find(sid, rc.occurrence_stamp(reg, t)) for t in nights]
    assert got == [ev, ev, done, None, moved]
    assert [rc.event_of_occurrence(rs, sid, rc.occurrence_stamp(reg, t), reg=reg) for t in nights] == got


# ---------------------------------------------------------------- one event

def test_an_open_event_reads_by_its_sections(officer_client, reg, rs):
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    join(reg, rs, ev, people(reg)[:18])
    j = officer_client.get(f"/api/event/{rc.event_parts(rs, ev)[1].key}").json()
    assert j["key"] == ev.key and [f["label"] for f in j["details"]] == ["Lineup", "Schedule", "Priority", "Ask everyone rostered to confirm", "Sheet opened", "Locks",
                                                                        "Lock by itself", "Fill empty seats from people who joined", "Add rosters when more people join than fit", "Who fills open seats", "Signup sheet"]
    facts = {f["label"]: f["value"] for f in j["details"]}
    assert facts["Schedule"] == "N/A" and facts["Lineup"] == "Hyjal Summit, then Barrow Deeps × 2"
    assert (facts["Priority"], facts["Ask everyone rostered to confirm"], facts["Who fills open seats"]) == ("First to join", "No", "An officer")
    assert {f["label"]: f["help"]["key"] for f in j["details"] if "help" in f} == {"Ask everyone rostered to confirm": "confirm", "Who fills open seats": "autofill",
                                                                                   "Lock by itself": "auto_lock", "Fill empty seats from people who joined": "auto_lock_fill",
                                                                                   "Add rosters when more people join than fit": "extra_rosters"}, \
        "the editor's (?) key on the rows the editor has one for, and on no other row"
    assert facts["Signup sheet"] == PAGE_WORDS["sheet_waits"], "no signup channel here: the fact says what it waits for"
    assert j["signups"]["joined"] == 18 and [p["label"] for p in j["parts"]][0].endswith("· Hyjal Summit")
    # nobody on the board: the unticked lock (as it stands) locks its roster empty, the officer's choice (F3), the choice there to tick
    assert j["boxes"]["lock"]["verb"] == "Lock" and j["boxes"]["lock"]["choice"]["value"] is False and not j["edit"]["lineup_fixed"]
    assert j["boxes"]["lock"] == cq.lock_box(reg, ev, rs) and j["boxes"]["cancel"] == cq.cancel_box(reg, ev, rs)
    assert (j["kind"], j["schedule"], j["state"], j["chip"], j["title"]) == ("one_off", None, "open", rc.RUN_STATE_WORDS["open"], reg.local12(ev.start))
    assert j["actions"] == {"edit": True, "lock": True, "cancel": True, "open_now": False, "clear": True,
                            "end_open": False, "delete": False, "delete_note": None}
    assert [p["key"] for p in j["parts"]] == [p.key for p in rc.event_parts(rs, ev)]
    hy, bd = j["parts"]
    assert hy["label"] == f"6:30 PM · Hyjal Summit" and bd["raid_name"] == "Barrow Deeps"
    assert hy["rosters_words"] == f"1 of {rc.run_size(reg, ev)}" and bd["rosters_words"].startswith("2 of ")
    assert hy["placed_words"] == "0 of 18 joined" and hy["board_state"] == "open" and hy["sheet"]["key"] == ev.key, \
        "18 joined: the officers' (empty) board drawn, everyone in Not placed — nothing solved"
    assert len(hy["sheet"]["board"]["bank"]) == 18 and hy["autofill"] == {"working": False, "words": None, "failed": False}
    assert hy["short"] == rc.needs(reg, ev)["roles"]
    assert j["lineup"] == rc.run_lineup(reg, rs, ev) and j["start_iso"] == ev.start.isoformat()
    assert set(j["timing"]) == set(rc.EVENT_TIMING) - {"split_policy", *rc.TEAM_EDIT} and rc.timing_changes(reg, ev, j["timing"]) == {}, "sent back as it is, it changes nothing"
    assert len(j["signups"]["rows"]["in"]) == 18 and {"uid", "display_name", "character", "cls", "spec"} <= set(j["signups"]["rows"]["in"][0])
    assert {p["uid"] for p in j["people"]} == {str(REAL + i) for i in range(18, 24)}, "Answer for someone: the members with no answer"
    assert j["activity"] and all(set(a) == {"when", "line"} for a in j["activity"])
    for w in words_of({k: v for k, v in j.items() if k not in ("parts", "boxes")}):
        assert all(e.key not in w for e in rs.events.values()), w


def test_a_scheduled_event_comes_from_its_schedule(officer_client, reg, rs):
    sid = tuesday(reg)
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    ev = rc.open_run(reg, rs, HYJAL, night, by="t", schedule=sid)
    j = officer_client.get(f"/api/event/{ev.key}").json()
    came = next(f for f in j["details"] if f["label"] == "Schedule")
    assert came == {"label": "Schedule", "value": "Tuesday raid night", "href": f"/schedules/{sid}"}
    assert j["kind"] == "scheduled" and j["schedule"] == {"id": sid, "name": "Tuesday raid night"}
    assert {f["label"]: f["value"] for f in j["details"]}["Ask everyone rostered to confirm"] == "Yes"


def test_a_locked_event_adds_its_confirmations_and_open_seats(officer_client, reg, rs):
    sid = tuesday(reg)
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    ev = rc.open_run(reg, rs, HYJAL, night, by="t", schedule=sid)
    ms = people(reg, 10)
    join(reg, rs, ev, ms)
    lock_with_board(reg, rs, ev, [m.display_name for m in ms])
    later = rc.event_parts(rs, ev)[1]
    lock_with_board(reg, rs, later, [])  # the evening's second raid locks too (lock_run locks every raid)
    j = officer_client.get(f"/api/event/{ev.key}").json()
    facts = {f["label"]: f["value"] for f in j["details"]}
    # the Tuesday night plays Hyjal Summit then Barrow Deeps: EVERY raid's open seats, each named (fix round 1)
    assert facts["Open seats · Hyjal Summit"] == rc.fill_state_text(reg, ev)
    assert facts["Open seats · Barrow Deeps"] == rc.fill_state_text(reg, later)
    assert j["state"] == "locked" and j["parts"][0]["board_state"] == "locked" and j["parts"][0]["placed_words"] is None and j["parts"][0]["rostered_words"] == "10 of 20 seats"
    assert j["actions"]["lock"] is False and j["edit"]["lineup_fixed"] and j["boxes"]["lock"] is None
    labels = [f["label"] for f in j["details"]]
    assert facts["Confirmed"] == "10 waiting" and labels[-3:] == ["Open seats · Hyjal Summit", "Open seats · Barrow Deeps", "Signup sheet"]
    assert "Confirm by" in facts
    assert "Reminder" not in facts, "after the lock the reminder is past; Reminded says when one was sent"


def test_an_events_raid_night_facts_come_from_its_runs(officer_client, reg, rs, monkeypatch):
    """Fix round 1 (the Rosters card's raid-night lines, kept): automatic asks paused and by whom, who is double-booked,
    who is away with the reason the sheet shows, the reminder and confirm-by times, the last reminder and who sent it,
    confirmations not yet sent, the Discord links beside the Signup sheet, the time zone once on the list, and a test
    run's marker — each in the server's words, read from the runs (ev_json), nothing composed on the page."""
    from oibot_gm.raid_views import run_times

    sid = tuesday(reg)
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    ev = rc.open_run(reg, rs, HYJAL, night, by="t", schedule=sid)
    ms = people(reg, 12)
    join(reg, rs, ev, ms[:10])
    day = ev.start.astimezone(reg.tz).date().isoformat()
    reg.add_absence(ms[11].discord_id, day, day, "work trip", "t")
    j = officer_client.get(f"/api/event/{ev.key}").json()
    facts = {f["label"]: f["value"] for f in j["details"]}
    soft, _hard, confirm = run_times(reg, ev, rc.run_team(reg, ev))
    assert facts["Reminder"] == reg.local12(soft) and facts["Confirm by"] == reg.local12(confirm)
    helps = {f["label"]: f["help"]["key"] for f in j["details"] if "help" in f}
    assert helps == {"Ask everyone rostered to confirm": "confirm", "Reminder": "nudge", "Who fills open seats": "autofill", "Lock by itself": "auto_lock",
                     "Fill empty seats from people who joined": "auto_lock_fill", "Add rosters when more people join than fit": "extra_rosters"}, \
        "the editor's (?) on Reminder too; Confirm by and the raid-night rows have no editor hint"
    assert facts["Away that day"] == f"{ms[11].display_name} (work trip)"
    other = rc.open_run(reg, rs, RID, night, by="t")  # another event that same night, one of ours joined there too
    join(reg, rs, other, [ms[0]])
    facts = {f["label"]: f["value"] for f in officer_client.get(f"/api/event/{ev.key}").json()["details"]}
    assert ms[0].display_name in facts["Also on another event"]
    assert j["test_chip"] is None
    ev.autofill_paused, ev.autofill_paused_by = True, "Jon"  # before the lock there is no Open seats sentence to say it
    rs.save(ev, "t")
    facts = {f["label"]: f["value"] for f in officer_client.get(f"/api/event/{ev.key}").json()["details"]}
    assert facts["Who fills open seats · Hyjal Summit"] == PAGE_WORDS["paused_by"].format(who="Jon")
    lock_with_board(reg, rs, ev, [m.display_name for m in ms[:10]])
    ev.autofill_paused, ev.autofill_paused_by = True, "Jon"
    ev.reminded_at, ev.reminded_by = reg.now_local().isoformat(), "Jon"
    ev.cards, ev.cards_channel_id, ev.updates_thread_id = {"lock:0": 42}, 77, 88
    ev.confirmations_sent_at = None  # the Confirm / Can't fan-out not finished yet
    rs.save(ev, "t")
    j = officer_client.get(f"/api/event/{ev.key}").json()
    facts = {f["label"]: f for f in j["details"]}
    # once locked, the Open seats sentence already says who paused the automatic asks: said once, not in a second fact
    assert facts["Open seats · Hyjal Summit"]["value"].startswith("The bot's fill requests are paused by Jon. ")
    assert "Who fills open seats · Hyjal Summit" not in facts
    assert sum("paused by Jon" in str(f["value"]) for f in j["details"]) == 1
    assert facts["Reminded"]["value"].endswith(", by Jon") and not re.search(r"\d{4}-\d\d", facts["Reminded"]["value"]), "words, never ISO"
    assert facts["Confirmations"]["value"] == PAGE_WORDS["confirm_pending"]
    links = facts["In Discord"]
    assert [x["name"] for x in links["links"]] == ["Officer card", "Updates thread"] and all(x["href"].startswith("https://discord.com/") for x in links["links"])
    assert [f["label"] for f in j["details"]].index("In Discord") == [f["label"] for f in j["details"]].index("Signup sheet") + 1
    lst = officer_client.get("/api/event-list").json()
    assert lst["tz_words"].startswith("Times in ") and lst["tz_words"].endswith(".")


def test_a_test_runs_event_page_says_it_is_one(officer_client, reg, rs):
    ev = open_test_run(reg, rs, RID)
    j = officer_client.get(f"/api/event/{ev.key}").json()
    assert j["test_chip"] == PAGE_WORDS["test_run"]


def test_a_finished_event_reads_as_history(officer_client, reg, rs):
    ev = rc.open_run(reg, rs, RID, start_in(reg, 1), by="t")
    ms = people(reg, 10)
    join(reg, rs, ev, ms)
    lock_with_board(reg, rs, ev, [m.display_name for m in ms])
    rc.end_run(reg, rs, ev, "t")
    j = officer_client.get(f"/api/event/{ev.key}").json()
    assert [f["label"] for f in j["details"]] == ["Lineup", "Schedule", "Rostered", "Ended"]
    facts = {f["label"]: f["value"] for f in j["details"]}
    assert (facts["Lineup"], facts["Rostered"], facts["Ended"]) == ("Barrow Deeps", "10", reg.local12(ev.closed_at))
    assert j["chip"] == "finished" and j["boxes"] == {"lock": None, "cancel": None} and j["edit"] is None
    assert not any(v for k, v in j["actions"].items() if k != "delete"), "only Delete event is offered on a finished event"
    assert j["actions"]["delete"] is True


def mains_unanswered(reg, ev) -> set[str]:
    return {str(m.discord_id) for m in reg.members.values() if m.main and not m.test and str(m.discord_id) not in ev.signups}


def test_a_one_offs_no_answer_is_every_main_who_hasnt_answered(officer_client, reg, rs):
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    join(reg, rs, ev, people(reg)[:18])
    assert rc.not_answered(reg, ev) == [], "the nudge's gate expects nobody on a one-off"
    j = officer_client.get(f"/api/event/{ev.key}").json()
    assert {x["uid"] for x in j["signups"]["rows"]["none"]} == mains_unanswered(reg, ev) and j["signups"]["no_answer"] == 6
    assert [x["display_name"] for x in j["signups"]["rows"]["none"]] == sorted((x["display_name"] for x in j["signups"]["rows"]["none"]), key=str.lower)


def test_a_scheduled_runs_no_answer_is_what_it_was(officer_client, reg, rs):
    sid = tuesday(reg)
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    ev = rc.open_run(reg, rs, HYJAL, night, by="t", schedule=sid)
    join(reg, rs, ev, people(reg)[:10])
    assert rc.pool_unanswered(reg, ev) == rc.not_answered(reg, ev) != []
    j = officer_client.get(f"/api/event/{ev.key}").json()
    assert [x["uid"] for x in j["signups"]["rows"]["none"]] == [str(m.discord_id) for m, _c in rc.not_answered(reg, ev)]


def test_an_event_with_nobody_joined(officer_client, reg, rs):
    people(reg, 6)
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    j = officer_client.get(f"/api/event/{ev.key}").json()
    s = j["signups"]
    assert (s["joined"], s["bench"], s["no_thanks"]) == (0, 0, 0) and s["rows"]["in"] == s["rows"]["sub"] == s["rows"]["out"] == []
    assert s["no_answer"] == len(s["rows"]["none"]) == len(mains_unanswered(reg, ev)) == len(j["people"])
    for p in j["parts"]:
        assert p["placed_words"] == "0 of 0 joined" and p["board_state"] == "open" and p["sheet"]["board"]["rosters"]
        assert p["short"] == rc.needs(reg, rs.events[p["key"]])["roles"]
    assert [f["label"] for f in j["details"]][0] == "Lineup" and j["boxes"]["lock"]["verb"] == "Lock"
    assert isinstance(j["activity"], list) and j["actions"]["lock"] is True


def test_history_counts_a_person_once_and_carries_each_raids_start(officer_client, reg, rs):
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 1), by="t", lineup=[{"raid": RID, "rosters": 1}])
    ms = people(reg, 10)
    join(reg, rs, ev, ms)
    first, later = rc.event_parts(rs, ev)
    lock_with_board(reg, rs, first, [m.display_name for m in ms])
    lock_with_board(reg, rs, later, [m.display_name for m in ms])
    later.all_rosters[0].selected[0].signup_name = "Someone Else"  # the same person on another character there
    for p in (first, later):
        rc.end_run(reg, rs, p, "t")
    j = officer_client.get(f"/api/event/{ev.key}").json()
    assert {f["label"]: f["value"] for f in j["details"]}["Rostered"] == "10"
    assert j["lineup"] == [{"raid": HYJAL, "rosters": 1, "starts": 0}, {"raid": RID, "rosters": 1, "starts": later.starts}] and later.starts > 0


def test_an_old_finished_rehearsal_stays_out_of_history(officer_client, reg, rs):
    ev = open_test_run(reg, rs)
    rc.end_run(reg, rs, ev, "t")
    reg.config.rosters = [t for t in reg.config.rosters if t.get("key") != ev.team]  # its run dict is gone
    ev.test, ev.event, ev.part, ev.schedule = False, None, 0, "test"  # a file from before the flag and the stamps
    rs.save(ev, "t: an old rehearsal")
    assert not rc.is_test_run(reg, ev) and rc.rehearsal_run(reg, ev)
    assert ev.key not in [x["key"] for x in officer_client.get("/api/event-list").json()["history"]]


def test_an_unknown_event_is_a_sentence_without_the_key(officer_client):
    r = officer_client.get("/api/event/bd-zz9k2m")
    assert r.status_code == 404 and "bd-zz9k2m" not in r.text


# ---------------------------------------------------------------- a coming-up event

def test_a_coming_up_event_opens_by_hand_however_far_ahead(officer_client, reg, rs):
    sid = tuesday(reg)
    near = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    j = officer_client.get(f"/api/event/coming/{sid}/{rc.occurrence_stamp(reg, near)}").json()
    assert j["can_open"] is True and j["why"] is None and j["box"]["verb"] == "Open the sheet"
    # Hyjal first opens ten weeks out: past any fixed horizon, its first nights are still coming up — and open by hand
    reg.set_raid_overrides(HYJAL, {"first_open": (reg.now_local() + timedelta(days=70)).strftime("%Y-%m-%dT%H:%M")}, "t")
    coming = officer_client.get("/api/event-list").json()["coming"]
    assert len(coming) == 3 and {x["schedule"] for x in coming} == {sid}
    nights = rc.next_runs_of(reg, HYJAL, reg.schedule_entry(sid), 3, reg.now_local())
    assert [x["occurrence"] for x in coming] == [rc.occurrence_stamp(reg, t) for t in nights]
    far = nights[0]
    assert far > reg.now_local() + timedelta(days=56), "more than eight weeks out"
    r = officer_client.get(f"/api/event/coming/{sid}/{rc.occurrence_stamp(reg, far)}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert [f["label"] for f in j["details"]] == ["Lineup", "Schedule", "Priority", "Ask everyone rostered to confirm", "Sheet opens", "Locks",
                                                  "Lock by itself", "Fill empty seats from people who joined"]
    assert {f["label"]: f.get("help") for f in j["details"]}["Ask everyone rostered to confirm"] == {
        "key": "confirm", "text": PAGE_WORDS["schedule_field_help"]["confirm"], "about": "About Ask everyone rostered to confirm"}
    facts = {f["label"]: f["value"] for f in j["details"]}
    assert facts["Lineup"] == "Hyjal Summit, then Barrow Deeps × 2" and facts["Priority"] == "Regulars first, then rank"
    sd = reg.schedule_def(HYJAL, sid)
    assert facts["Sheet opens"] == reg.local12(far - timedelta(hours=float(sd["signup_lead_hours"])))
    assert facts["Locks"] == reg.local12(far - timedelta(hours=float(sd["lock_hours_before"])))
    assert j["can_open"] is True and j["why"] is None, "no horizon (the owner's tweak A)"
    assert j["box"]["verb"] == "Open the sheet" and (j["title"], j["chip"]) == (reg.local12(far), PAGE_WORDS["no_sheet_yet"])
    said = " ".join(j["box"]["sentences"])
    assert "early" in said and "won't open that night again" in said, "the box says what opening early means"
    assert j["open"] == {"start_iso": far.isoformat(), "schedule": sid, "occurrence": rc.occurrence_stamp(reg, far), "raid": HYJAL}
    assert j["schedule"] == {"id": sid, "name": "Tuesday raid night"}
    for x in coming:  # every listed night opens its coming-up view
        assert officer_client.get(f"/api/event/coming/{sid}/{x['occurrence']}").status_code == 200


def test_a_coming_up_night_no_longer_on_the_schedule_is_404(officer_client, reg, rs):
    sid = tuesday(reg)
    near = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    occ = rc.occurrence_stamp(reg, near)
    reg.set_schedule(sid, {"slots": "Wed 18:30"}, "t")
    r = officer_client.get(f"/api/event/coming/{sid}/{occ}")
    assert r.status_code == 404 and sid not in r.json()["error"]
    reg.set_schedule(sid, {"slots": "Tue 18:30"}, "t")
    ev = rc.open_run(reg, rs, HYJAL, near, by="t", schedule=sid)
    r = officer_client.get(f"/api/event/coming/{sid}/{occ}")
    assert r.status_code == 404 and r.json()["key"] == ev.key, "opened since: the page goes to the event"


# ---------------------------------------------------------------- the Events page's actions (Task 8)

def test_a_coming_up_nights_box_opens_on_the_first_press(web_bot, reg, rs):
    """Open the sheet now posts to its first raid (`open.raid`) with the box's fp as `seen`: the box the coming-up view
    printed is the one the open route builds, so the first press opens (no "changed" box) and answers the new key."""
    c, h = web_bot.c, H()
    sid = tuesday(reg)
    near = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    j = c.get(f"/api/event/coming/{sid}/{rc.occurrence_stamp(reg, near)}", headers=h).json()
    o = j["open"]
    r = c.post(f"/api/raid/{o['raid']}/open", json={"start": o["start_iso"], "schedule": o["schedule"], "occurrence": o["occurrence"],
                                                     "seen": j["box"]["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ev = rs.events[r.json()["key"]]
    assert ev.occurrence == o["occurrence"] and rc.schedule_stamp(rc.run_schedule_id(reg, ev)) == sid


def test_a_coming_up_box_with_a_later_raids_own_start_is_the_open_routes(web_bot, reg, rs):
    """A later raid set to its own start (not when the raid before it ends): the Coming up box and the open route's
    box read the same start, so the same first-open sentence and the same fp."""
    c, h = web_bot.c, H()
    sid = weekly(reg, HYJAL, "Tue 18:30", sid="tue")
    reg.set_schedule(sid, {"lineup": [{"raid": HYJAL, "rosters": 1}, {"raid": RID, "rosters": 1, "starts": 300}]}, "t")
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    # Barrow Deeps first opens between its default start (when Hyjal ends, 180 minutes in) and its own (300)
    reg.set_raid_overrides(RID, {"first_open": (night + timedelta(minutes=240)).astimezone(reg.tz).replace(tzinfo=None).isoformat()}, "t")
    j = c.get(f"/api/event/coming/{sid}/{rc.occurrence_stamp(reg, night)}", headers=h).json()
    p = c.post(f"/api/raid/{HYJAL}/open/preview", json={"start": night.isoformat(), "schedule": sid}, headers=h).json()
    assert j["box"] is not None and j["box"] == p["box"]
    assert not any("first opens" in s for s in p["box"]["sentences"])


def test_edit_event_carries_what_its_form_needs(officer_client, reg, rs):
    """Edit event's form reads the event alone: the Day picker's lower bound is the GUILD's date, the raids it may add,
    how many fit; after the lock its raids are fixed and the server says so in one sentence."""
    ev = rc.open_run(reg, rs, RID, start_in(reg, 1), by="t")
    j = officer_client.get(f"/api/event/{ev.key}").json()
    e, opts = j["edit"], event_view.new_event_options(reg)
    assert j["today"] == reg.now_local().date().isoformat() and (j["start_day"], j["start_time"]) == (ev.start.strftime("%Y-%m-%d"), ev.start.strftime("%H:%M"))
    assert e["can_move"] and not e["lineup_fixed"] and e["fixed_note"] is None
    assert e["raids"] == opts["raids"] and (e["lineup_max"], e["lineup_full"]) == (registry.LINEUP_MAX, registry.LINEUP_MAX_WORDS)
    assert "locks" not in j and "reschedule" not in j["boxes"]
    lock_with_board(reg, rs, ev, [])
    e = officer_client.get(f"/api/event/{ev.key}").json()["edit"]
    assert e["can_move"] and e["lineup_fixed"] and e["fixed_note"] == PAGE_WORDS["form"]["edit_locked"]


def test_answer_for_someone_previews_the_servers_box(web_bot, reg, rs):
    """Answer for someone prints consequences.answer_box: `preview` answers the box and writes nothing; a press whose box
    changed meanwhile (`seen` stale) is refused with the fresh box (409); the box's own fp records the answer."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    m = people(reg, 2)[1]
    ch = m.main
    body = {"run": ev.key, "member": str(m.discord_id), "action": "join", "character": ch.label, "spec": ch.spec}
    r = c.post("/api/admin/action", json={**body, "preview": True}, headers=h)
    assert r.status_code == 200, r.text
    box = r.json()["box"]
    assert (box["title"], box["verb"]) == ("Answer for someone", "Record answer")
    assert box["sentences"][0].startswith(f"{m.display_name} is marked as joined") and str(m.discord_id) not in ev.signups
    r = c.post("/api/admin/action", json={**body, "seen": "stale"}, headers=h)
    assert r.status_code == 409 and r.json()["box"] == box and str(m.discord_id) not in ev.signups
    r = c.post("/api/admin/action", json={**body, "seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    assert ev.signups[str(m.discord_id)].status == "in"


def test_reschedule_starts_from_the_guilds_current_clock(officer_client, reg, rs):
    """Fix round 1 (2a): the picker starts at the event's day and clock in the guild's CURRENT zone — a timezone changed
    with `keep` leaves the stored ISO in the old offset, so its digits are not the guild's clock any more."""
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    old = reg.config.timezone
    reg.config.timezone = "Asia/Tokyo" if old != "Asia/Tokyo" else "America/New_York"
    j = officer_client.get(f"/api/event/{ev.key}").json()
    local = ev.start.astimezone(reg.tz)
    assert (j["start_day"], j["start_time"]) == (local.strftime("%Y-%m-%d"), local.strftime("%H:%M"))
    assert j["start_iso"][11:16] != j["start_time"], "the stored offset's clock is not the guild's now"


def test_the_row_menus_answer_box_offers_the_class_specs_the_server_takes(web_bot, reg, rs):
    """Fix round 1 (1, 2c): each answered member's characters carry `plays` (rc.spec_role's specs: any spec of the class
    since 2026-11-28, its own first), so the row ⋮'s box never offers a spec the write refuses; a spec outside the class is
    a refusal box (400), never a 500; the action that no longer applies says so once."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    ms = people(reg, 3)
    join(reg, rs, ev, ms[:1])
    j = c.get(f"/api/event/{ev.key}", headers=h).json()
    rows = j["characters"][str(ms[0].discord_id)]
    main = ms[0].main
    assert rows[0]["label"] == main.label and rows[0]["plays"][0] == main.spec
    assert sorted(rows[0]["plays"]) == sorted(reg.profile.classes[main.cls]), "the whole class"
    for sp in rows[0]["plays"]:
        rc.spec_role(reg, main, sp)
    body = {"run": ev.key, "member": str(ms[1].discord_id), "action": "join", "character": ms[1].main.label, "spec": "Nonsense", "preview": True}
    r = c.post("/api/admin/action", json=body, headers=h)
    assert r.status_code == 400 and r.json()["box"]["verb"] is None and "doesn't play Nonsense" in r.json()["box"]["sentences"][0]
    foreign = next(sp for cls, specs in reg.profile.classes.items() if cls != main.cls for sp in specs if sp not in reg.profile.classes[main.cls])
    joined = {**body, "member": str(ms[0].discord_id), "character": main.label}
    r = c.post("/api/admin/action", json={**joined, "spec": foreign}, headers=h)
    assert r.status_code == 400 and r.json()["box"]["verb"] is None and f"doesn't play {foreign}" in r.json()["box"]["sentences"][0], \
        "a joined member's Play another spec: a spec of another class is refused"
    other = next(sp for sp in reg.profile.classes[main.cls] if sp != main.spec)
    r = c.post("/api/admin/action", json={**joined, "spec": other}, headers=h)
    assert r.status_code == 200 and r.json()["box"]["verb"], r.text
    r = c.post("/api/admin/action", json={**body, "action": "pin_in", "member": str(ms[2].discord_id), "spec": None}, headers=h)
    assert r.status_code == 400 and r.json()["error"] == f"That no longer applies to {ms[2].display_name} on {rc.run_words(reg, ev)}.", \
        "a pin for someone with no answer isn't offered: said once, no 'any more'"


def test_a_lock_box_left_open_on_an_ended_event_gets_its_refusal(web_bot, reg, rs):
    """Fix round 1 (2d): the event is cancelled while its Lock box is open — the box's refresh (`preview`) and the press
    answer the refusal box (400, only Back), never a bare 404 that leaves Lock pressable."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    box = c.post(f"/api/run/{ev.key}/lock", json={"preview": True}, headers=h).json()["box"]
    ev.state = "cancelled"  # another officer cancelled it meanwhile
    rs.save(ev, "cancelled (test)")
    for body in ({"preview": True}, {"seen": box["fp"]}):
        r = c.post(f"/api/run/{ev.key}/lock", json=body, headers=h)
        assert r.status_code == 400 and r.json()["box"]["verb"] is None, r.text


# ---------------------------------------------------------------- the page words

def test_meta_carries_the_page_words(officer_client):
    m = officer_client.get("/api/meta").json()
    assert m["page_words"]["one_off"] == "N/A" and m["confirm_words"]["discard"] == "Discard edits"
    assert m["page_words"] == PAGE_WORDS and m["leave"] == cq.LEAVE_TEMPLATE
    # + the title of a refusal the server sent no box for (the Save box's fallback never prints the question title)
    assert m["confirm_words"] == {**CONFIRM_WORDS, "refused": cq.REFUSAL_TITLES["other"]}
    assert rc.confirmation_words(False) == PAGE_WORDS["not_asked_at_lock"] and rc.confirmation_words(True) == PAGE_WORDS["asked_at_lock"]


def test_meta_carries_the_signup_tab_words(officer_client):
    """The Signups tabs' labels and empty sentences are the server's (PAGE_WORDS["signup_tabs"]): the officers' Events page
    and the members' event page read the same words, none typed in a page."""
    m = officer_client.get("/api/meta").json()
    assert m["page_words"]["signup_tabs"] == PAGE_WORDS["signup_tabs"]
    assert list(PAGE_WORDS["signup_tabs"]) == ["in", "maybe", "sub", "out", "none", "away"]
    assert all(set(t) == {"label", "empty"} for t in PAGE_WORDS["signup_tabs"].values())


# ---------------------------------------------------------------- New event (Task 7): the lineup builder's open

def wall(reg, t) -> str:
    return t.astimezone(reg.tz).strftime("%Y-%m-%d %H:%M")


def test_open_with_a_lineup_and_a_lock_choice(web_bot, reg, rs):
    """The New event page's preview answers "What this makes" as facts in the server's words, every step's start as a
    12-hour time, and no refusal; Open with the lock choice makes a one-off that locks 24 hours before."""
    c, h = web_bot.c, H()
    start = start_in(reg, 4)
    body = {"when": wall(reg, start), "schedule": "", "lineup": EVENING, "timing": {"lock_hours_before": 24}}
    r = c.post(f"/api/raid/{HYJAL}/open/preview", json=body, headers=h)
    assert r.status_code == 200, r.text
    p = r.json()
    assert [f["label"] for f in p["facts"]] == ["One signup sheet", "Seats", "Priority", "Ask everyone rostered to confirm"]
    facts = {f["label"]: f["value"] for f in p["facts"]}
    assert facts["Seats"] == "20, then 10 + 10" and facts["One signup sheet"] == "Hyjal Summit, then Barrow Deeps × 2"
    assert facts["Priority"] == PAGE_WORDS["first_to_join"] and facts["Ask everyone rostered to confirm"] == "No"
    assert [(s["name"], s["rosters"], s["time_words"], s["seats"]) for s in p["lineup"]] == [("Hyjal Summit", 1, "6:30 PM", 20), ("Barrow Deeps", 2, "9:30 PM", 10)]
    assert p["refusal_box"] is None and p["kind"] == "adhoc"
    r = c.post(f"/api/raid/{HYJAL}/open", json={**body, "start": p["start"], "occurrence": p["occurrence"]}, headers=h)
    assert r.status_code == 200, r.text
    key = r.json()["key"]
    assert reg.config.team(key)["cutoff_hard_hours"] == 24
    assert [(e["raid"], e["rosters"]) for e in rc.run_lineup(reg, rs, rs.events[key])] == [(HYJAL, 1), (RID, 2)]
    # the same minute again: a warning, not a refusal (warn-not-block, PR 22) — the other event a link, never its key
    again = c.post(f"/api/raid/{HYJAL}/open/preview", json=body, headers=h).json()
    warn = rc.OPEN_BESIDE.format(other="Another Hyjal Summit event")
    assert again["refusal_box"] is None and again["warnings"] == [warn] and again["beside"] == warn, again
    assert key not in str(again["warnings"]) and again["links"][0]["to"] == f"/events/{key}"


def test_a_new_events_first_step_takes_its_rosters_and_a_custom_start(web_bot, reg, rs):
    c, h = web_bot.c, H()
    start = start_in(reg, 5)
    later = [{"raid": RID, "rosters": 1, "starts": 240}]
    body = {"when": wall(reg, start), "schedule": "", "rosters": 2, "lineup": later}
    p = c.post(f"/api/raid/{HYJAL}/open/preview", json=body, headers=h).json()
    facts = {f["label"]: f["value"] for f in p["facts"]}
    assert facts["Seats"] == "20 + 20, then 10" and facts["One signup sheet"] == "Hyjal Summit × 2, then Barrow Deeps"
    assert [s["time_words"] for s in p["lineup"]] == ["6:30 PM", "10:30 PM"]
    r = c.post(f"/api/raid/{HYJAL}/open", json={**body, "start": p["start"], "occurrence": p["occurrence"]}, headers=h)
    assert r.status_code == 200, r.text
    assert [(e["raid"], e["rosters"]) for e in rc.run_lineup(reg, rs, rs.events[r.json()["key"]])] == [(HYJAL, 2), (RID, 1)]


@pytest.mark.parametrize("bad", [
    [{"raid": "molten_core", "rosters": 1}],
    [{"raid": RID, "rosters": 1}, {"raid": RID, "rosters": 1}],
    [{"raid": RID, "rosters": 1, "starts": 240}, {"raid": "onyxias_lair", "rosters": 1, "starts": 120}],
    [{"raid": RID, "rosters": 1}],  # with a lock choice the New event page never offers
])
def test_a_refused_lineup_is_a_refusal_box(web_bot, reg, rs, bad):
    c, h = web_bot.c, H()
    body = {"when": wall(reg, start_in(reg, 4)), "schedule": "", "lineup": bad}
    if len(bad) == 1 and bad[0]["raid"] == RID:
        body["timing"] = {"lock_hours_before": 5}
    for path in ("open/preview", "open"):
        r = c.post(f"/api/raid/{HYJAL}/{path}", json=body, headers=h)
        assert r.status_code == 400, r.text
        box = r.json()["box"]
        assert box["verb"] is None and box["sentences"] == [r.json()["error"]]
    assert not rs.events


def test_a_scheduled_night_opens_as_its_schedule_whatever_the_builder_held(web_bot, reg, rs):
    """A picked time that is a schedule's night of the same first raid: the preview shows that schedule's lineup and
    Schedule, and Open opens the schedule's event — the builder's lineup, rosters and lock choice are not used."""
    c, h = web_bot.c, H()
    sid = tuesday(reg)
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][0]
    body = {"when": wall(reg, night), "schedule": "", "rosters": 3, "lineup": [{"raid": "onyxias_lair", "rosters": 1}], "timing": {"lock_hours_before": 2}}
    p = c.post(f"/api/raid/{HYJAL}/open/preview", json=body, headers=h).json()
    assert p["kind"] == "scheduled" and p["schedule"] == sid and p["box"]["verb"] == "Open the sheet"
    facts = {f["label"]: f for f in p["facts"]}
    assert list(facts) == ["One signup sheet", "Schedule", "Seats", "Priority", "Ask everyone rostered to confirm"]
    assert facts["One signup sheet"]["value"] == "Hyjal Summit, then Barrow Deeps × 2" and facts["Schedule"]["href"] == f"/schedules/{sid}"
    assert facts["Seats"]["value"] == "20, then 10 + 10" and any("Tuesday raid night" in n for n in p["notes"])
    # the page keeps what was picked and asks: whose time it is, what opening it early uses, the two buttons
    assert p["night"] == event_view.schedule_night("Tuesday raid night") and p["night"]["title"] == "Tuesday raid night already has its event at this time"
    # what the page sends for a schedule's night: no lineup (the schedule's own); the rosters and the lock choice are never applied to it
    sent = {"start": p["start"], "schedule": p["schedule"], "occurrence": p["occurrence"], "seen": p["box"]["fp"], "rosters": 3, "timing": {"lock_hours_before": 2}}
    r = c.post(f"/api/raid/{HYJAL}/open", json=sent, headers=h)
    assert r.status_code == 200, r.text
    ev = rs.events[r.json()["key"]]
    assert ev.occurrence == p["occurrence"] and [(e["raid"], e["rosters"]) for e in rc.run_lineup(reg, rs, ev)] == [(HYJAL, 1), (RID, 2)]
    assert reg.config.team(ev.team)["cutoff_hard_hours"] != 2


def test_the_new_event_page_reads_its_choices_from_the_server(officer_client, reg):
    sid = tuesday(reg)
    j = officer_client.get("/api/event-new").json()
    assert j["today"] == reg.now_local().date().isoformat()
    assert [(x["id"], x["name"], x["size"], x["hours"]) for x in j["raids"]] == [
        (rid, reg.raid_def(rid)["name"], int(reg.raid_def(rid)["size"]), float(reg.raid_def(rid)["duration_hours"])) for rid in reg.profile.raids]
    assert j["lineups"] == [{"id": sid, "name": "Tuesday raid night", "lineup": [{"raid": HYJAL, "rosters": 1, "starts": 0}, {"raid": RID, "rosters": 2, "starts": 180}]}]
    assert [x["words"] for x in j["locks"]] == ["2 hours before", "24 hours before"] and [x["hours"] for x in j["locks"]] == [2, 24]
    assert j["lineup_max"] == 4


def test_copy_a_lineup_leaves_pickup_templates_out(officer_client, reg):
    """A pickup template's lineup copied without its timing would open something else than the template (the New event
    review, P3): "Copy a lineup" offers schedules only."""
    sid = tuesday(reg)
    reg.set_schedule("pug", {"kind": "pickup", "name": "Pickup"}, "t", raid=HYJAL)
    j = officer_client.get("/api/event-new").json()
    assert [x["id"] for x in j["lineups"]] == [sid]
    assert j["lineup_max"] == 4 and j["lineup_full"] == registry.LINEUP_MAX_WORDS


def test_a_preview_without_a_lineup_never_builds_the_new_event_view(web_bot, reg, monkeypatch):
    """Only the New event page sends `lineup`: every other preview caller (the old Open wizard on Rosters) answers without
    event_view.new_event_view, so a refusal raised there never turns a working preview into a 500 (P3)."""
    def boom(*a, **k):
        raise registry.RegistryError("not for this caller")
    monkeypatch.setattr(event_view, "new_event_view", boom)
    c, h = web_bot.c, H()
    day = (reg.now_local() + timedelta(days=3)).strftime("%Y-%m-%d")
    r = c.post(f"/api/raid/{HYJAL}/open/preview", json={"when": f"{day} 19:00", "schedule": ""}, headers=h)
    assert r.status_code == 200, r.text
    assert "facts" not in r.json()


def test_new_event_answers_its_dates_and_summary(web_bot, reg):
    """The form's timeline and summary (schedule_draft.event_view): a one-off's own dates and what opens, the lock squeezed
    into the hours left, a Raid team's reminder and roster post; nothing for a schedule's night or a refusal."""
    c, h = web_bot.c, H()
    start = (reg.now_local() + timedelta(days=5)).replace(hour=19, minute=0, second=0, microsecond=0)

    def ask(when=start, **extra):
        return c.post(f"/api/raid/{HYJAL}/open/preview", json={"when": wall(reg, when), "schedule": "", "rosters": 1, "lineup": [{"raid": RID, "rosters": 2}], **extra}, headers=h).json()

    p = ask(timing={"lock_hours_before": 24, "auto_lock": True})
    said = {f["label"]: f for f in p["summary"]}
    assert p["steps"] == {"opens": "No channel set", "reminder": None, "locks": reg.local12(start - timedelta(hours=24)), "confirm": None,
                          "starts": reg.local12(start), "lock_note": None}
    assert said["Signup sheet"] == {"label": "Signup sheet", "value": "Once a signup channel is set", "note": None}, "no channel: it waits, and never says Now"
    assert said["Starts"]["value"] == reg.local12(start) and said["Raids"]["value"] == "Hyjal Summit, then Barrow Deeps × 2"
    assert said["Locks"]["value"] == p["steps"]["locks"] and said["DMs"]["value"] == "Nobody gets a DM"
    by_hand = {f["label"]: f["value"] for f in ask(timing={"lock_hours_before": 24, "auto_lock": False})["summary"]}
    assert by_hand["Locks"] == "An officer locks it"
    soon = reg.now_local() + timedelta(hours=1)
    late = ask(when=soon, timing={"lock_hours_before": 24, "auto_lock": True})
    assert late["steps"]["locks"] not in (reg.local12(soon - timedelta(hours=24)), None), "a late event never locks in the past"
    assert late["steps"]["lock_note"] == "This event opens close to its start, so the lock comes later than picked."
    reg.config.signup_channel_id = 555
    assert ask(timing={"lock_hours_before": 2})["steps"]["opens"] == "Now"
    team = ask(team={"confirm_buttons": True, "confirm_remind_hours": 24, "roster_ping": False})
    assert team["steps"]["locks"] is None and team["steps"]["reminder"] == reg.local12(start - timedelta(hours=24))
    assert "Signup sheet" not in {f["label"] for f in team["summary"]} and {"Expected", "Roster post"} <= {f["label"] for f in team["summary"]}
    sid = tuesday(reg)
    night = [t for s, t in rc.occurrences(reg, reg.now_local(), 24 * 7 * 8) if s["id"] == sid][-1]
    taken = ask(when=night, timing={"lock_hours_before": 2})
    assert taken["night"] and taken["steps"] is None and taken["summary"] == []
    past = ask(when=reg.now_local() - timedelta(days=1), timing={"lock_hours_before": 2})
    assert past["refusal_box"] and past["steps"] is None and past["summary"] == []


def test_a_four_step_lineup_opens_on_a_four_raid_profile(store, profile, monkeypatch):
    """profiles/forever has three raids: the four-step lineup runs on a profile COPY with one more (tests/test_lineups.py's
    way) — the preview reads all four steps and Open makes four parts from one signup; a fifth is a refusal box."""
    import copy

    from conftest import GUILD, TEST_MEMBERS
    from fastapi.testclient import TestClient
    from test_mcp import TOKEN
    from test_raid_night import NightBot

    from oibot_gm.registry import Registry
    from oibot_gm.web import app as web

    p = copy.deepcopy(profile)
    for rid, name in (("extra_a", "Extra A"), ("extra_b", "Extra B")):
        p.raids[rid] = {**copy.deepcopy(p.raids[RID]), "id": rid, "name": name, "duration_hours": 2}
    reg = Registry(store, GUILD, p)
    reg.seed_test_members(TEST_MEMBERS, "t")
    for rid in reg.profile.raids:
        reg.set_raid_overrides(rid, {"first_open": "2026-01-01T00:00"}, "t")
    rs = rc.RaidStore(store, GUILD)
    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    c = TestClient(web.create_app(NightBot(reg, rs)))
    later = [{"raid": RID, "rosters": 2}, {"raid": "onyxias_lair", "rosters": 1}, {"raid": "extra_a", "rosters": 1}]
    body = {"when": wall(reg, start_in(reg, 4)), "schedule": "", "lineup": later}
    p = c.post(f"/api/raid/{HYJAL}/open/preview", json=body, headers=H()).json()
    assert [s["time_words"] for s in p["lineup"]] == ["6:30 PM", "9:30 PM", "12:00 AM", "1:30 AM"]
    assert {f["label"]: f["value"] for f in p["facts"]}["Seats"] == "20, then 10 + 10, then 40, then 10"
    r = c.post(f"/api/raid/{HYJAL}/open", json={**body, "start": p["start"], "occurrence": p["occurrence"]}, headers=H())
    assert r.status_code == 200, r.text
    assert [pt.instance for pt in rc.event_parts(rs, rs.events[r.json()["key"]])] == [HYJAL, RID, "onyxias_lair", "extra_a"]
    five = body | {"when": wall(reg, start_in(reg, 6)), "lineup": later + [{"raid": "extra_b", "rosters": 1}]}
    r = c.post(f"/api/raid/{HYJAL}/open/preview", json=five, headers=H())
    assert r.status_code == 400 and r.json()["box"]["verb"] is None


# ---------------------------------------------------------------- Edit lineup (phase 4, Task 10)

DRAFT = [{"raid": HYJAL, "rosters": 1, "starts": 0}, {"raid": RID, "rosters": 1, "starts": 180}]


def test_an_edit_drafts_dates_changes_and_who_is_told(web_bot, reg, rs):
    """POST /api/event/{key}/edit `draft`: each change old and new, the dates and raid starts as the draft makes them, who
    is told (any raid's key answers as its event); nothing written. The event's own values sent back change nothing."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    join(reg, rs, ev, people(reg, 3))
    later, url = rc.event_parts(rs, ev)[1], f"/api/event/{ev.key}/edit"
    before, start = rc.run_lineup(reg, rs, ev), ev.start
    to = ev.start + timedelta(minutes=30)
    x = c.post(f"/api/event/{later.key}/edit", json={"draft": True, "lineup": DRAFT, "start": to.strftime("%Y-%m-%dT%H:%M"), "timing": {"confirm": True}}, headers=h)
    assert x.status_code == 200, x.text
    x = x.json()
    F = PAGE_WORDS["schedule_fields"]
    rows = {r["label"]: (r["old"], r["new"]) for r in x["changes"]}
    lock = timedelta(hours=rc.run_timing(reg, ev)["lock_hours_before"])
    assert rows[F["time"]] == (reg.local12(start), reg.local12(to)) and rows["Barrow Deeps"] == ("2 rosters", "1 roster")
    assert rows[F["lock_hours_before"]] == (reg.local12(start - lock), reg.local12(to - lock)), "a moved start moves the lock, by its date"
    assert F["confirm"] in rows and x["refusal"] is None
    labels = [r["label"] for r in x["changes"]]
    assert labels.index(F["lock_hours_before"]) == labels.index("Barrow Deeps starts") + 1, "the lock follows every start"
    assert x["times"] == ["7:00 PM", "10:00 PM"] and x["steps"]["starts"] == reg.local12(to) and x["steps"]["locks"] == reg.local12(to - lock)
    assert x["told"] and "3 answers" in x["told"]
    assert rc.run_lineup(reg, rs, ev) == before and ev.start == start, "a draft writes nothing"
    same = c.post(url, json={"draft": True, "lineup": before, "start": start.strftime("%Y-%m-%dT%H:%M")}, headers=h).json()
    assert same["refusal"] is None and same["changes"] == []
    past = c.post(url, json={"draft": True, "start": (reg.now_local() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")}, headers=h).json()
    assert "in the past" in past["refusal"] and past["changes"] == []
    assert c.post(url, json={"draft": True, "lineup": "x"}, headers=h).status_code == 400
    assert c.post("/api/event/nope/edit", json={"draft": True}, headers=h).status_code == 404


def test_one_edit_save_moves_the_start_the_raids_and_the_settings(web_bot, reg, rs):
    """One box and one press for all three; each person hears of the move once, never of the raids too. No `seen`, or
    the fp of an event changed since: 409 with the fresh box, nothing written; the fresh fp goes through."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    ms = people(reg, 4)
    join(reg, rs, ev, ms[:3])
    url, start, to = f"/api/event/{ev.key}/edit", ev.start, ev.start + timedelta(minutes=30)
    send = {"lineup": DRAFT, "start": to.strftime("%Y-%m-%dT%H:%M"), "timing": {"confirm": True}}
    old = c.post(url, json={**send, "preview": True}, headers=h).json()["box"]
    assert old["verb"] == "Save" and len(old["sentences"]) <= 3 and old["title"] == f"Change {reg.local12(start)}?"
    join(reg, rs, ev, ms[3:])  # someone joins while the box is open
    for seen in ({}, {"seen": old["fp"]}):
        stale = c.post(url, json={**send, **seen}, headers=h)
        assert stale.status_code == 409 and stale.json()["box"]["fp"] != old["fp"], seen
    assert ev.start == start and [e["rosters"] for e in rc.run_lineup(reg, rs, ev)] == [1, 2], "nothing written"
    ids = [m.discord_id for m in ms]
    had = [len(inbox.notices_of(reg, u)) for u in ids]
    done = c.post(url, json={**send, "seen": stale.json()["box"]["fp"]}, headers=h)
    assert done.status_code == 200, done.text
    assert ev.start == to and [e["rosters"] for e in rc.run_lineup(reg, rs, ev)] == [1, 1] and rc.run_timing(reg, ev)["confirm"] is True
    assert reg.local12(to) in done.json()["message"]
    assert [len(inbox.notices_of(reg, u)) - n for u, n in zip(ids, had)] == [1, 1, 1, 1], "one notice each"


def test_an_edit_refused_in_one_part_writes_no_part(web_bot, reg, rs):
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t", lineup=EVENING)
    past = (reg.now_local() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    for extra in ({"preview": True}, {"seen": "x"}):
        r = c.post(f"/api/event/{ev.key}/edit", json={"lineup": DRAFT, "start": past, **extra}, headers=h)
        assert r.status_code == 400 and r.json()["box"]["verb"] is None and "in the past" in r.json()["error"]
    assert [e["rosters"] for e in rc.run_lineup(reg, rs, ev)] == [1, 2], "the raids are not half saved"


def test_a_locked_events_raids_are_refused_and_its_start_still_moves(web_bot, reg, rs):
    """Fix round 1: the page's lineup_fixed and lineup_refusal read ONE rule (rc.lineup_fixed)."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, RID, start_in(reg, 1), by="t")
    ms = people(reg, 10)
    join(reg, rs, ev, ms)
    assert rc.lineup_fixed(rs, ev) is None
    lock_with_board(reg, rs, ev, [m.display_name for m in ms])
    assert rc.lineup_fixed(rs, ev) == rc.LINEUP_LOCKED == rc.lineup_refusal(reg, rs, ev, rc.run_lineup(reg, rs, ev))
    x = c.post(f"/api/event/{ev.key}/edit", json={"draft": True, "lineup": [{"raid": RID, "rosters": 2, "starts": 0}]}, headers=h).json()
    assert x["refusal"] == rc.LINEUP_LOCKED and x["changes"] == []
    x = c.post(f"/api/event/{ev.key}/edit", json={"draft": True, "start": (ev.start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")}, headers=h).json()
    assert x["refusal"] is None and [r["label"] for r in x["changes"]] == [PAGE_WORDS["schedule_fields"]["time"]], "locked already: no new lock time"


# ---------------------------------------------------------------- More › Split strategy… (fix round 1)

def test_split_strategy_asks_with_the_servers_box_and_the_picture_and_lock_follow_it(web_bot, reg, rs, monkeypatch):
    """One raid's split strategy through the existing route: the pick box (Back only), the strategy it already has
    (Back only), another one (its box, `seen`), stale → 409; the write moves what the lock reads (rc.solve_inputs: the
    next Auto-fill groups and the lock split by it) and the lock's own solve (_solve_run, no strategy passed) uses it;
    refused once locked."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, RID, start_in(reg, 3), by="t")
    join(reg, rs, ev, people(reg, 12))
    now = rc.run_strategy(reg, ev)
    other = next(s for s in ("rotation", "first", "balanced") if s != now)
    url = f"/api/run/{ev.key}/strategy"
    pick = c.post(url, json={"preview": True}, headers=h).json()["box"]
    assert pick["verb"] is None and pick["sentences"] == [cq.STRATEGY_PICK.format(raid="Barrow Deeps")]
    same = c.post(url, json={"preview": True, "strategy": now}, headers=h).json()["box"]
    assert same["verb"] is None and same["sentences"] == [cq.STRATEGY_SAME.format(raid="Barrow Deeps")]
    b = c.post(url, json={"preview": True, "strategy": other}, headers=h).json()["box"]
    assert b["verb"] == "Use this split" and b == cq.strategy_box(reg, ev, other) and len(b["sentences"]) == 3
    assert [x["id"] for x in c.get(f"/api/event/{ev.key}", headers=h).json()["strategies"]] == list(registry.SPLIT_POLICIES)
    before = rc.solve_inputs(ev)
    assert c.post(url, json={"strategy": other, "seen": "stale"}, headers=h).status_code == 409 and rs.events[ev.key].split_strategy != other
    r = c.post(url, json={"strategy": other, "seen": b["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ev = rs.events[ev.key]
    assert rc.run_strategy(reg, ev) == other and c.get(f"/api/event/{ev.key}", headers=h).json()["parts"][0]["strategy"] == other
    assert rc.solve_inputs(ev) != before, "Auto-fill groups and the lock read the new strategy"
    seen: list = []
    real = rc.solver.solve_rosters

    def spy(*a, **k):
        seen.append(k.get("strategy"))
        return real(*a, **k)
    monkeypatch.setattr(rc.solver, "solve_rosters", spy)
    rc._solve_run(reg, rs, ev, time_limit=1, whatif=False)
    assert seen == [other], "the lock solves by the run's own strategy"
    lock_with_board(reg, rs, ev, [])
    r = c.post(url, json={"strategy": now}, headers=h)
    assert r.status_code == 400 and r.json()["box"]["sentences"] == [cq.STRATEGY_LOCKED]


def test_the_strategy_route_has_one_body_model():
    """Task 12: the strategy route reads its body itself; the unused StrategyBody model is gone."""
    from oibot_gm.web import api

    assert not hasattr(api, "StrategyBody")


def test_the_strategy_box_is_stale_when_another_officer_changed_the_split(web_bot, reg, rs):
    """The final review: the strategy box's fp held the board only, so another officer's split change while it was open
    was silently overwritten. Its fp now carries the split the raid has; the press answers 409 with the fresh box."""
    c, h = web_bot.c, H()
    ev = rc.open_run(reg, rs, RID, start_in(reg, 3), by="t")
    join(reg, rs, ev, people(reg, 12))
    now = rc.run_strategy(reg, ev)
    mine, theirs = [s for s in ("rotation", "first", "balanced") if s != now][:2]
    url = f"/api/run/{ev.key}/strategy"
    b = c.post(url, json={"preview": True, "strategy": mine}, headers=h).json()["box"]
    ev.split_strategy = theirs  # another officer's change while the box is open
    rs.save(ev, "another officer")
    r = c.post(url, json={"strategy": mine, "seen": b["fp"]}, headers=h)
    assert r.status_code == 409 and r.json()["box"] == cq.strategy_box(reg, rs.events[ev.key], mine)
    assert rs.events[ev.key].split_strategy == theirs, "nothing overwritten"


def test_no_answer_lists_who_the_run_is_for_with_the_character_it_gives_them(reg, rs):
    """rc.pool_unanswered as its docstring says (the final review: it claimed more): run_pool, never `expected` — a
    one-off lists every main without an answer, the main as the character; a member run_pool gives no character (no
    active main) is never listed, even with an alt that plays."""
    ms = people(reg, 6)
    m = ms[0]
    reg.add_character(m.discord_id, m.display_name, "Altchar", "Priest", "Holy", None, False)
    m = reg.members[m.discord_id]
    m.main.status = "retired"
    reg.save(m, "t: main retired")
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t")
    join(reg, rs, ev, ms[1:3])
    got = rc.pool_unanswered(reg, ev)
    assert [x.discord_id for x, _c in got] == sorted((x.discord_id for x in ms[3:]), key=lambda u: reg.members[u].display_name.lower())
    assert all(c is x.main for x, c in got) and rc.not_answered(reg, ev) == [], "a one-off expects nobody; who it is for is listed"
    assert m.discord_id not in {x.discord_id for x, _c in got}, "no active main: not listed, though an alt plays"


def test_the_sentences_the_pages_wrote_are_the_servers_now(officer_client):
    """The final review: empty states and hints the pages composed come from PAGE_WORDS (carried by /api/meta) under the
    Copy rule — whole sentences that name what is missing and how to fill it; the schedule editor's reminder switch and
    its select no longer both read "Reminder"."""
    words = officer_client.get("/api/meta").json()["page_words"]
    for k in ("events_empty", "schedules_empty", "raids_empty", "raid_missing", "new_event_no_lineup", "new_event_no_time",
              "schedule_no_lineup", "activity_empty", "repost_sheet", "nothing_applies"):
        s = words[k]
        assert s == PAGE_WORDS[k] and s[0].isupper() and s.endswith(".") and ":" not in s and "—" not in s, (k, s)
        assert all(len(x.split()) <= 20 for x in s.split(". ")), (k, s)
    assert "event" in words["nothing_applies"] and "run" not in words["nothing_applies"]
    assert words["weight_same"].format(n=3) == "Same as the raid (3)"
    f = words["schedule_fields"]
    assert f["nudge"] != f["nudge_hours_before"], "the switch and the select are told apart"


# ---------------------------------------------------------------- the bench on the board (Task 7 of the Bench plan)

def bench_event(reg, rs):
    """An open Barrow Deeps one-off: 8 joined, then 2 answered Bench (in that order)."""
    ms = people(reg, 10)
    ev = rc.open_run(reg, rs, RID, start_in(reg, 3), by="t")
    join(reg, rs, ev, ms[:8])
    join(reg, rs, ev, ms[8:], "sub")
    return rs.events[ev.key], ms


def test_the_board_lists_bench_answers_apart_from_not_placed(officer_client, reg, rs):
    ev, ms = bench_event(reg, rs)
    part = officer_client.get(f"/api/event/{ev.key}").json()["parts"][0]
    board = part["sheet"]["board"]
    assert [s["display_name"] for s in board["bench"]] == [m.display_name for m in ms[8:]], "the Bench answers, in answer order"
    assert {s["display_name"] for s in board["bank"]} == {m.display_name for m in ms[:8]}, "Not placed holds the joiners only"
    assert {"display_name", "character", "cls", "spec", "role", "uid"} <= set(board["bench"][0])


def test_placed_words_count_the_bench_apart(officer_client, web_bot, reg, rs):
    ev, ms = bench_event(reg, rs)
    benched = ms[8].display_name
    r = web_bot.c.post(f"/api/run/{ev.key}/move", json={"member": benched, "to": {"r": 0, "g": 0, "i": 0}, "state": "open"}, headers=H())
    assert r.status_code == 200, r.text
    assert [s["display_name"] for s in r.json()["board"]["bench"]] == [ms[9].display_name], "the move's own answer: off the Bench section at once"
    assert r.json()["board"]["rosters"][0]["groups"][0][0]["display_name"] == benched
    part = officer_client.get(f"/api/event/{ev.key}").json()["parts"][0]
    assert part["placed_words"] == "0 of 8 joined and 1 from the bench"
    back = web_bot.c.post(f"/api/run/{ev.key}/move", json={"member": benched, "to": None, "state": "open"}, headers=H())
    assert back.status_code == 200, back.text
    assert [s["display_name"] for s in back.json()["board"]["bench"]] == [m.display_name for m in ms[8:]], "back to the Bench section, not Not placed"
    assert benched not in {s["display_name"] for s in back.json()["board"]["bank"]}
    assert officer_client.get(f"/api/event/{ev.key}").json()["parts"][0]["placed_words"] == "0 of 8 joined", "no bench clause at 0"


def test_a_locked_board_lists_its_bench_and_takes_an_unrostered_bench_answer(officer_client, web_bot, reg, rs):
    """2026-11-27: after the lock the board still lists the Bench answers no group holds, and an officer may put one on
    the roster — quietly (the quiet path: no DM)."""
    ev, ms = bench_event(reg, rs)
    lock_with_board(reg, rs, ev, [m.display_name for m in ms[:8]])
    part = officer_client.get(f"/api/event/{ev.key}").json()["parts"][0]
    assert ms[8].display_name in {s["display_name"] for s in part["sheet"]["board"]["bench"]}
    assert ms[8].display_name not in {s["display_name"] for s in part["sheet"]["board"]["bank"]}
    r = web_bot.c.post(f"/api/run/{ev.key}/move", json={"member": ms[8].display_name, "to": {"r": 0, "g": 1, "i": 3}, "state": "locked"}, headers=H())
    assert r.status_code == 200, r.text
    assert ev.seat_of(ms[8]) and ev.signups[str(ms[8].discord_id)].status == "sub" and not any(web_bot.bot.dms.values())
    assert ms[8].display_name not in {s["display_name"] for s in r.json()["board"]["bench"]}


def test_meta_carries_the_bench_bank_word(officer_client):
    assert officer_client.get("/api/meta").json()["run_words"]["bank"]["bench"] == "Bench"


def test_the_raids_card_names_the_schedule_an_officer_opened_an_event_from(officer_client, reg, rs):
    """Backlog 9: an event opened from a schedule opened by an officer (ad hoc by kind) names that schedule on the Raids
    card's live list; only an event from no schedule reads "one-off"."""
    reg.set_schedule("pug", {"kind": "pickup", "name": "Thursday pickups"}, "t", raid=HYJAL)
    ev = rc.open_run(reg, rs, HYJAL, start_in(reg, 2), by="t", schedule="pug")
    one = rc.open_run(reg, rs, HYJAL, start_in(reg, 3), by="t")
    raid = next(r for r in officer_client.get("/api/raids").json()["raids"] if r["id"] == HYJAL)
    by_key = {x["key"]: x["schedule"] for x in raid["live_runs"]}
    assert by_key[ev.key] == "Thursday pickups" and by_key[one.key] == "one-off", by_key
