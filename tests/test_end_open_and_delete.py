"""The owner, 2026-12-13. (1) An event still open for signup once it has started (Lock by itself off and nobody locked it)
can be ended from the site's More menu, quietly: it is marked finished, its sheet is edited to its final state, any ask
still out closes with its card edited, and nothing new is posted, pinged or DMed. The scheduler ends such an event
itself once its raids' close has passed. (2) A cancelled event can be deleted for good from the site: its run file
leaves the data repo and History; refused for an event not cancelled, one a loot council names, and a scheduled night
its schedule would open again."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from conftest import open_test_run, weekly
from test_raid_night import H, NightBot, web_bot  # noqa: F401 — the routes' fixture
from test_reschedule import open_one_off

from oibot_gm import consequences as cq
from oibot_gm import event_view
from oibot_gm import raidcycle as rc
from oibot_gm.registry import RegistryError


def run(c):
    return asyncio.run(c)


@pytest.fixture(autouse=True)
def _opened(reg):
    for rid in reg.profile.raids:  # the profile's raids first open 9 Dec: every event here is after it
        reg.set_raid_overrides(rid, {"first_open": "2026-01-01T00:00"}, "t")


def started_open(reg, rs, hours_ago: float = 1):
    """An event with Lock by itself off whose start was `hours_ago` hours ago, still open for signup."""
    ev = open_test_run(reg, rs, days=2)
    rc.reschedule(reg, rs, ev, timing={"auto_lock": False}, by="o")
    ev.starts_at = (reg.now_local() - timedelta(hours=hours_ago)).replace(second=0, microsecond=0).isoformat()
    rs.save(ev, "harness: started")
    assert ev.state == "open"
    return ev


def post(web_bot, path, body):
    return web_bot.c.post(path, json=body, headers=H())


# ---------------------------------------------------------------- End the event on an open event

def test_an_open_event_ends_only_once_it_has_started(reg, rs):
    ahead = open_test_run(reg, rs, days=2)
    assert rc.close_open_refusal(rs, ahead) == rc.END_NOT_STARTED
    assert cq.close_open_box(reg, rs, ahead)["verb"] is None
    ev = started_open(reg, rs)
    assert rc.close_open_refusal(rs, ev) is None
    b = cq.close_open_box(reg, rs, ev)
    assert b["verb"] == "End the event" and b["sentences"][:2] == [cq.CLOSE_OPEN_FIRST, "Nobody is told."]
    assert b["sentences"][2] == cq.reopen_sentence(), "before the raid's close, Reopen still works"
    late = started_open(reg, rs, hours_ago=30)
    assert cq.close_open_box(reg, rs, late)["sentences"][2] == cq.NO_UNDO


def test_the_site_ends_it_quietly(reg, rs, web_bot):
    ev = started_open(reg, rs)
    j = web_bot.c.get(f"/api/event/{ev.key}", headers=H()).json()
    assert j["actions"]["end_open"] is True and j["actions"]["delete"] is False
    r = post(web_bot, f"/api/event/{ev.key}/end", {"preview": True})
    assert r.status_code == 200, r.text
    box = r.json()["box"]
    assert post(web_bot, f"/api/event/{ev.key}/end", {"seen": "stale"}).status_code == 409
    r = post(web_bot, f"/api/event/{ev.key}/end", {"seen": box["fp"]})
    assert r.status_code == 200, r.text
    assert rs.events[ev.key].state == "done" and rs.events[ev.key].prev_state == "open"
    bot = web_bot.bot
    assert not bot.updates and not bot.dms and not bot.ops.lines, "nothing posted, DMed or written to the ops channel"
    assert rc.reopen_refusal(reg, rs.events[ev.key]) is None, "an end by mistake reopens to open within the hour"
    again = post(web_bot, f"/api/event/{ev.key}/end", {"preview": True})
    assert again.status_code == 400 and "already finished" in again.json()["error"]


def test_a_locked_event_is_refused_here(reg, rs):
    ev = started_open(reg, rs)
    ev.state = "locked"
    assert "locked" in rc.close_open_refusal(rs, ev)
    with pytest.raises(RegistryError):
        run(NightBot(reg, rs).close_open_run(reg, rs, ev, by="Jon"))


def test_an_ask_still_out_closes_and_its_card_is_edited(reg, rs):
    bot = NightBot(reg, rs)
    ev = started_open(reg, rs)
    ask = rc.FillAsk(discord_id=1, display_name="Bramble", kind="sub", role="tank", character="Ashgrove", spec="Protection",
                     reason="short 1 tank", phase="prelock", dm_channel_id=5, dm_message_id=6,
                     expires_at=(reg.now_local() + timedelta(hours=1)).isoformat())
    ev.fill_asks.append(ask)
    rs.save(ev, "harness: an ask out")
    edited = []

    async def close_card(reg_, ev_, a, because):
        edited.append((a.display_name, because))
        return True
    bot.close_ask_card = close_card
    run(bot.close_open_run(reg, rs, ev, by="Jon"))
    assert ask.answer == "released" and ask.closed_why == "ended"
    assert edited == [("Bramble", "the event ended before you answered")]
    assert not bot.dms and not bot.updates


def test_the_scheduler_ends_an_open_event_once_its_close_has_passed(reg, rs):
    bot = NightBot(reg, rs)
    over = started_open(reg, rs, hours_ago=30)
    run(bot.scheduler_tick_guild(reg))
    assert rs.events[over.key].state == "done"
    assert not bot.dms and not bot.updates and not bot.ops.lines, "ended before any reminder, and quietly"
    soon = started_open(reg, rs, hours_ago=1)
    run(bot.scheduler_tick_guild(reg))
    assert rs.events[soon.key].state == "open", "its raid could still be playing"


def test_an_event_the_clock_ended_can_be_reopened_for_a_day_and_stays_open(reg, rs):
    """Jon, 2026-12-14: ending events after their time is fine, but it must be reversible. The clock's close can be
    reopened for a day (rc.REOPEN_AUTO_HOURS); a reopened event is never ended by the clock again, an officer ends it."""
    bot = NightBot(reg, rs)
    over = started_open(reg, rs, hours_ago=30)
    run(bot.scheduler_tick_guild(reg))
    ev = rs.events[over.key]
    assert ev.state == "done" and rc.ended_by_clock(ev) and ev.closed_by == rc.CLOCK
    assert rc.reopen_refusal(reg, ev) is None, "past its close, but the clock ended it: Reopen works"
    assert rc.reopen_window(ev) == "a day"
    assert reg.config.team(ev.team), "its settings outlive the grace hour while Reopen works"
    assert rc.reopen_run(reg, rs, ev, "Jon") == "open"
    ev = rs.events[over.key]
    assert ev.keep_after_close and ev.closed_by is None
    run(bot.scheduler_tick_guild(reg))
    assert rs.events[over.key].state == "open", "the clock never ends a reopened event again"
    rc.close_open_event(reg, rs, rs.events[over.key], "Jon")
    assert rs.events[over.key].state == "done" and not rc.ended_by_clock(rs.events[over.key])


def test_reopen_after_the_clocks_close_lapses_after_a_day(reg, rs):
    from datetime import datetime

    bot = NightBot(reg, rs)
    over = started_open(reg, rs, hours_ago=30)
    run(bot.scheduler_tick_guild(reg))
    ev = rs.events[over.key]
    later = datetime.fromisoformat(ev.closed_at) + timedelta(hours=rc.REOPEN_AUTO_HOURS, minutes=1)
    assert rc.reopen_refusal(reg, ev, at=later) == "It ended more than a day ago. Reopen is only for an event ended by mistake."


def test_an_officers_end_keeps_the_hour_and_the_close(reg, rs):
    ev = started_open(reg, rs, hours_ago=30)
    rc.close_open_event(reg, rs, ev, "Jon")
    ev = rs.events[ev.key]
    assert ev.closed_by == "Jon" and not rc.ended_by_clock(ev) and rc.reopen_window(ev) == "an hour"
    assert rc.reopen_refusal(reg, ev) == "Its scheduled close has passed, so the event is over."


# ---------------------------------------------------------------- Delete a cancelled event

def test_a_cancelled_event_is_deleted_for_good(reg, rs, web_bot):
    ev = open_one_off(reg, rs, days=4)
    run(web_bot.bot.cancel_run(reg, rs, ev, "Jon", None))
    j = web_bot.c.get(f"/api/event/{ev.key}", headers=H()).json()
    assert j["actions"]["delete"] is True and j["actions"]["delete_note"] is None
    box = post(web_bot, f"/api/event/{ev.key}/delete", {"preview": True}).json()["box"]
    assert box["danger"] and box["verb"] == "Delete event" and box["sentences"] == [cq.DELETE_FIRST, cq.DELETE_CARD, cq.NO_UNDO]
    sent_before = len(web_bot.bot.dms), len(web_bot.bot.updates)
    r = post(web_bot, f"/api/event/{ev.key}/delete", {"seen": box["fp"]})
    assert r.status_code == 200, r.text
    assert ev.key not in rs.events and not (rs.store.root / ev.rel_path(rs.key)).exists()
    assert not any(n.get("run") == ev.key for m in reg.members.values() for n in m.notices)
    assert (len(web_bot.bot.dms), len(web_bot.bot.updates)) == sent_before
    assert web_bot.c.get(f"/api/event/{ev.key}", headers=H()).status_code == 404
    hist = event_view.event_list(reg, rs, reg.now_local())["history"]
    assert ev.key not in [x["key"] for x in hist]
    assert ev.key not in rc.RaidStore(rs.store, rs.key).events, "a fresh read of the data repo has it gone too"


def test_only_a_cancelled_event_can_be_deleted(reg, rs, web_bot):
    ev = open_one_off(reg, rs, days=4)
    assert rc.delete_refusal(reg, rs, ev) == rc.DELETE_NOT_CANCELLED
    r = post(web_bot, f"/api/event/{ev.key}/delete", {"preview": True})
    assert r.status_code == 400 and ev.key in rs.events


def test_a_future_night_its_schedule_would_open_again_stays(reg, rs):
    sid = weekly(reg, "barrow_deeps", "Tue 19:30")
    start = (reg.now_local() + timedelta(days=3)).replace(second=0, microsecond=0)
    ev = rc.open_run(reg, rs, "barrow_deeps", start, by="t", schedule=sid)
    run(NightBot(reg, rs).cancel_run(reg, rs, ev, "Jon", None))
    assert rc.delete_refusal(reg, rs, ev) == rc.DELETE_SCHEDULE_AGAIN
    assert rc.delete_refusal(reg, rs, ev, at=start + timedelta(hours=1)) is None, "once its start has passed it may go"


def test_only_real_loot_or_an_open_council_keeps_it(reg, rs):
    """Jon, 2026-12-13: an archived council with no award (the old Tonight page's) never keeps an event; a council still
    open does, and so does a live award the council's Confirm wrote with the raid's key; a voided one does not."""
    ev = open_one_off(reg, rs, days=4)
    run(NightBot(reg, rs).cancel_run(reg, rs, ev, "Jon", None))
    d = rs.store.root / rs.key / "events"
    (d / "archive").mkdir(parents=True, exist_ok=True)
    (d / "archive" / "x-2026-12-10.json").write_text(f'{{"run_key": "{ev.key}", "awards": []}}')
    assert rc.delete_refusal(reg, rs, ev) is None, "an ended council with no award"
    (d / f"{ev.key}.json").write_text("{}")
    assert rc.delete_refusal(reg, rs, ev) == rc.DELETE_COUNCIL_OPEN
    (d / f"{ev.key}.json").unlink()
    row = {"raider": "Someone", "item_id": 0, "tier": "", "total_weight": 0, "offspec": False, "received": "2026-12-10",
           "instance": "barrow_deeps", "boss": "", "event": ev.key, "import_id": f"{ev.key}-d1"}
    reg.store.append_jsonl(f"{reg.key}/ledger.jsonl", row)
    assert rc.delete_refusal(reg, rs, ev) == rc.DELETE_LOOT
    reg.store.append_jsonl(f"{reg.key}/ledger.jsonl", {"kind": "void", "import_id": f"{ev.key}-d1"})
    assert rc.delete_refusal(reg, rs, ev) is None, "a voided award no longer keeps it"


def test_an_event_ended_open_gives_nobody_sat_out_credit(reg, rs):
    """Review of PR 60: an event that never locked seated nobody, so ending it never counts its joiners as sat out
    (rc.last_window looks back on locked runs only)."""
    from conftest import join

    ev = started_open(reg, rs, hours_ago=30)
    join(reg, rs, ev, reg.test_members()[:6])
    run(NightBot(reg, rs).close_open_run(reg, rs, ev, by="Jon"))
    assert rs.events[ev.key].state == "done"
    nxt = open_test_run(reg, rs, days=1)
    assert rc.last_window(reg, rs, nxt) == [] and rc.sat_out_last_window(reg, rs, nxt) == set()


def test_ever_locked_is_what_ran(reg, rs):
    """rc.ever_locked: locked, or finished holding a roster. An event ended from open never ran (last_window, and
    rc_loot's tie-break between two events at one hour)."""
    ev = started_open(reg, rs)
    assert not rc.ever_locked(ev)
    run(NightBot(reg, rs).close_open_run(reg, rs, ev, by="Jon"))
    assert rs.events[ev.key].state == "done" and not rc.ever_locked(rs.events[ev.key])


def test_history_shows_the_board_as_it_stood_for_an_event_never_locked(reg, rs, web_bot):
    """Jon, 2026-12-13: an event ended (or cancelled) while still open shows the officers' board as it stood — Placed,
    not an empty roster of open seats — and Details says how many were placed, not "Rostered 0"."""
    from conftest import join

    ev = started_open(reg, rs, hours_ago=30)
    join(reg, rs, ev, reg.test_members()[:6])
    names = [s.display_name for s in ev.by_status("in")]
    ev.layout = [names[:4]]
    rs.save(ev, "harness: placed")
    run(NightBot(reg, rs).close_open_run(reg, rs, ev, by="Jon"))
    j = web_bot.c.get(f"/api/event/{ev.key}", headers=H()).json()
    part = j["parts"][0]
    assert part["board_state"] == "open" and part["rostered_words"] is None and "4" in part["placed_words"]
    facts = {f["label"]: f["value"] for f in j["details"]}
    assert facts.get("Placed") == "4" and "Rostered" not in facts
    assert part["sheet"]["board"], "the board as it stood"


def test_a_finished_event_can_be_deleted_too(reg, rs, web_bot):
    """Jon, 2026-12-13: a finished duplicate that never really ran goes too, from History and from attendance; its box
    says so. An award an RC paste tied to it keeps it."""
    ev = open_one_off(reg, rs, days=4)
    rc.end_run(reg, rs, ev, "t")
    assert rc.delete_refusal(reg, rs, ev) is None
    box = post(web_bot, f"/api/event/{ev.key}/delete", {"preview": True}).json()["box"]
    assert box["danger"] and box["sentences"] == [cq.DELETE_FIRST_DONE, cq.DELETE_CARD, cq.NO_UNDO]
    j = web_bot.c.get(f"/api/event/{ev.key}", headers=H()).json()
    assert j["actions"]["delete"] is True and j["actions"]["delete_note"] is None
    reg.store.append_jsonl(f"{reg.key}/ledger.jsonl", {"raider": "Someone", "item_id": 0, "tier": "", "total_weight": 0,
                                                        "offspec": False, "received": "2026-12-10", "instance": "barrow_deeps",
                                                        "boss": "", "event": rc.event_id(ev)})
    assert rc.delete_refusal(reg, rs, ev) == rc.DELETE_LOOT
