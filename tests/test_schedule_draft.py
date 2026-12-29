"""The schedule form's draft (schedule_draft.draft_view, POST /api/schedules/draft): the next event's dates for each step
of the timeline, the summary beside the form, and nothing written."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from test_events_api import HYJAL, officer_client, people, tuesday, words_of  # noqa: F401 — the fixtures
from test_raid_night import web_bot  # noqa: F401 — the routes' fixture
from test_schedules_api import post

from oibot_gm.constants import PAGE_WORDS

W, F = PAGE_WORDS["form"], PAGE_WORDS["schedule_fields"]
DAY = (datetime.now() + timedelta(days=3)).strftime("%a")  # far enough off that the whole timing fits before it
NEW = {"kind": "weekly", "name": "Tuesday raid night", "slots": [f"{DAY} 18:30"], "lineup": [{"raid": HYJAL, "rosters": 1}],
       "signup_lead_hours": 24, "lock_hours_before": 6, "auto_lock": True, "nudge": False, "confirm": False, "autofill": False, "open_dm": False}


@pytest.fixture(autouse=True)
def _opened(reg):
    reg.set_raid_overrides(HYJAL, {"first_open": "2026-01-01T00:00"}, "t")


def draft(web_bot, sid="new-one", edit=False, **fields):
    r = post(web_bot, "/api/schedules/draft", {"id": sid, "fields": fields, "edit": edit})
    assert r.status_code == 200, r.text
    return r.json()


def facts(j):
    return {f["label"]: f["value"] for f in j["facts"]}


def test_a_new_schedules_draft_dates_every_step_and_writes_nothing(web_bot, reg):
    j = draft(web_bot, **NEW)
    assert j["refusal"] is None
    s, f = j["steps"], facts(j)
    assert s["starts"].startswith(DAY) and s["starts"].endswith("6:30 PM") and f[F["time"]] == s["starts"]
    assert s["locks"].startswith(DAY) and s["locks"].endswith("12:30 PM") and f[F["lock_hours_before"]] == s["locks"]
    assert s["reminder"] is None and s["confirm"] is None, "a step that is off has no date"
    assert f[W["dms"]] == W["dm_none"]
    assert not reg.all_schedules(), "nothing written"
    on = draft(web_bot, **{**NEW, "nudge": True, "nudge_hours_before": 12, "confirm": True, "confirm_hours_before": 2, "autofill": True})
    assert on["steps"]["reminder"].endswith("6:30 AM") and on["steps"]["confirm"].endswith("4:30 PM")
    assert facts(on)[W["dms"]].split("\n") == [W["dm_nudge"].format(who=W["dm_everyone"]), W["dm_confirm"], W["dm_autofill"]]


def test_an_officers_lock_and_a_pickup_have_no_clock(web_bot):
    f = facts(draft(web_bot, **{**NEW, "auto_lock": False}))
    assert f[F["lock_hours_before"]] == PAGE_WORDS["officer_locks"].rstrip(".")
    j = draft(web_bot, kind="pickup", name="Pickup", lineup=NEW["lineup"], lock_hours_before=6)
    assert set(j["steps"].values()) == {None}
    assert facts(j)[F["sheet_channel"]] == W["officer_opens"] and facts(j)[F["lock_hours_before"]] == "6 hours before"


def test_a_raid_teams_draft_has_a_roster_and_no_sheet(web_bot):
    j = draft(web_bot, kind="weekly", name="Team", slots=[f"{DAY} 18:30"], lineup=NEW["lineup"], raid_team=True, confirm_buttons=True, confirm_remind_hours=6)
    assert j["refusal"] is None
    f = facts(j)
    assert F["sheet_channel"] not in f and PAGE_WORDS["expected"] in f and PAGE_WORDS["roster_post"] in f and f[W["dms"]] == W["dm_none"]
    assert j["steps"]["reminder"].endswith("12:30 PM") and j["steps"]["locks"] is None
    assert "egular" not in j["priority"], "a Raid team weighs no regulars"


def test_a_draft_the_registry_refuses_says_why(web_bot, reg):
    j = draft(web_bot, **{**NEW, "slots": []})
    assert j["refusal"] == "Add at least one event time." and j["steps"] is None and j["facts"] == []
    assert post(web_bot, "/api/schedules/draft", {"id": "gone", "fields": {}, "edit": True}).status_code == 404
    assert post(web_bot, "/api/schedules/draft", {"id": "", "fields": {}}).status_code == 400


def test_an_edits_draft_reads_the_schedule_as_the_fields_change_it(web_bot, reg):
    tuesday(reg)
    before = draft(web_bot, "tue", True)
    after = draft(web_bot, "tue", True, slots=[f"{DAY} 20:00"], lock_hours_before=12)
    assert before["steps"]["starts"].endswith("6:30 PM") and after["steps"]["starts"].startswith(DAY)
    assert after["steps"]["locks"].endswith("8:00 AM")
    assert reg.schedule_entry("tue")["slots"] == ["Tue 18:30"], "the live schedule is untouched"


def test_a_late_open_says_what_it_waits_for_and_why_the_lock_moved(web_bot, reg):
    """The review of PR 179: with no signup channel the sheet never "opens within a minute", and a lock squeezed into the
    hours left says so beside the hours picked."""
    late = {**NEW, "signup_lead_hours": 168, "lock_hours_before": 120}
    j = draft(web_bot, **late)
    sheet = next(f for f in j["facts"] if f["label"] == F["sheet_channel"])
    assert j["steps"]["opens"] == W["waits_step"] and (sheet["value"], sheet["note"]) == (W["waits"], None)
    assert j["steps"]["lock_note"] == W["lock_late"]
    reg.config.signup_channel_id = 555
    j = draft(web_bot, **late)
    assert j["steps"]["opens"] == W["at_once"] and next(f for f in j["facts"] if f["label"] == F["sheet_channel"])["value"] == W["at_once"]
    assert draft(web_bot, **NEW)["steps"]["lock_note"] is None
