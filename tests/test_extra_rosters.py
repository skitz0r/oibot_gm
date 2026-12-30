"""Add rosters when more people join than fit (the owner, 2026-12-14): an event never grows past the rosters it expects by itself; its own Extra
Rosters setting (off by default, Edit event) lets the lock add FULL rosters from extra signups, counting only characters
not already rostered on another run of the raid in the same lockout."""
from datetime import datetime

from conftest import by_role, join, lock_with_board, open_test_run

from oibot_gm import consequences as cq
from oibot_gm import raidcycle as rc


def _two_rosters_worth(reg, rs, days: float = 3):
    reg.seed_test_members(24, "t")
    ev = open_test_run(reg, rs, days=days)
    join(reg, rs, ev, reg.test_members())  # 24 joiners, enough tanks and healers for two
    return ev


def test_off_by_default_the_event_keeps_its_rosters(reg, rs):
    ev = _two_rosters_worth(reg, rs)
    assert rc.extra_rosters(reg, ev) is False and rc.run_timing(reg, ev)["extra_rosters"] is False
    players = rc.players_for(reg, ev)
    assert rc.extra_roster_count(reg, rs, ev, players) == 0
    assert rc._roster_count(reg, ev, players, 0, rs) == 1


def test_on_the_lock_adds_a_full_roster(reg, rs):
    ev = _two_rosters_worth(reg, rs)
    changes = rc.timing_changes(reg, ev, {"extra_rosters": "on"})
    assert changes == {"extra_rosters": True}
    rc.run_team(reg, ev).update(changes)
    players = rc.players_for(reg, ev)
    assert rc.extra_roster_count(reg, rs, ev, players) == 2
    assert rc._roster_count(reg, ev, players, 0, rs) == 2
    assert rc.lock_seat_count(reg, ev, players, rs=rs) == 20


def test_a_character_saved_this_lockout_is_not_counted(reg, rs, monkeypatch):
    # The 10-man resets every third day at 3 PM. An hour after a reset, runs 3 and 3.5 days out share the next lockout;
    # on the real clock a reset falls between them for 12 hours out of every 72.
    clock = datetime(2026, 12, 18, 16, 0, tzinfo=reg.tz)
    monkeypatch.setattr(reg, "now_local", lambda: clock)
    ev = _two_rosters_worth(reg, rs)
    rc.run_team(reg, ev)["extra_rosters"] = True
    other = open_test_run(reg, rs, days=3.5)
    assert reg.lockout_window(ev.instance, ev.start) == reg.lockout_window(other.instance, other.start)
    br = by_role(reg)
    dps = (br["melee"] + br["ranged"])[:10]  # ten dps saved elsewhere: the tanks and healers stay free
    names = [m.display_name for m in dps]
    join(reg, rs, other, dps)
    lock_with_board(reg, rs, other, names)
    saved = rc.saved_this_lockout(reg, rs, ev)
    assert len(saved) == 10
    players = rc.players_for(reg, ev)
    assert rc.extra_roster_count(reg, rs, ev, players) == 1, "14 free characters make one full roster"
    assert rc._roster_count(reg, ev, players, 0, rs) == 1


def test_the_edit_box_names_it(reg, rs):
    ev = _two_rosters_worth(reg, rs)
    said = " ".join(cq.reschedule_consequence(reg, rs, ev, ev.start, {"extra_rosters": True}))
    assert "the lock may add rosters from extra signups" in said


def test_a_schedule_with_it_on_opens_events_with_it_on(reg, rs):
    from conftest import first_slot, weekly

    sid = weekly(reg)
    assert reg.schedule_def("barrow_deeps", sid).get("extra_rosters") is False, "off on a schedule unless turned on"
    reg.set_schedule(sid, {"extra_rosters": True}, "t")
    assert reg.schedule_def("barrow_deeps", sid)["extra_rosters"] is True
    ev = rc.open_run(reg, rs, "barrow_deeps", first_slot(reg, "barrow_deeps"), by="t", schedule=sid)
    assert rc.extra_rosters(reg, ev) is True


def test_a_one_off_takes_it_from_the_new_event_form(reg, rs):
    from datetime import timedelta

    start = (reg.now_local() + timedelta(days=4)).replace(second=0, microsecond=0)
    off = rc.open_run(reg, rs, "barrow_deeps", start, by="t")
    assert rc.extra_rosters(reg, off) is False
    on = rc.open_run(reg, rs, "barrow_deeps", start + timedelta(days=1), by="t", extra_rosters=True)
    assert rc.extra_rosters(reg, on) is True
