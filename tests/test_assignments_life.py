"""The life of an assignment (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §4, plan Task 3): a
person who leaves a roster's board loses their jobs there in the same save (assignments.prune, run by every
RaidStore.save in every state), a board swap or substitute hands the jobs to the incoming person when they can do them
(assignments.hand_over), and a changed display name re-keys them (assignments.rekey, the nick re-key in prune).
Every case goes through the real entry point and its save. People are the seeded test bench (invented names)."""
from __future__ import annotations

import asyncio

import pytest
from conftest import OWNER, join, open_test_run
from test_raid_night import NightBot

from oibot_gm import assignments as asg
from oibot_gm import raidcycle as rc

OFFICER = 990_000_000_000_000_001


def run(coro):
    return asyncio.run(coro)


def member(reg, cls, spec):
    """The test bench member whose main plays `cls` / `spec` (each pair once on the 16-member bench)."""
    return next(m for m in reg.test_members() if (m.main.cls, m.main.spec) == (cls, spec))


def name(reg, cls, spec):
    return member(reg, cls, spec).display_name


def open_board(reg, rs, groups, *, rosters=1, days=3):
    """An open run everyone on the bench joined, its board `groups` (names; 2 groups of 5 per roster)."""
    ev = open_test_run(reg, rs, days=days)
    if rosters > 1:
        reg.config.team(ev.team)["rosters"] = rosters
    join(reg, rs, ev, reg.test_members())
    ev.layout = [list(g) for g in groups]
    rs.save(ev, "board (test)")
    return ev


def lock_board(reg, rs, ev, groups):
    """The lock's result written as the lock writes it (no solver): rosters of two groups from `groups`, then the save."""
    ev.rosters = rc.board_rosters(reg, ev, [list(g) for g in groups], rc.run_size(reg, ev))
    ev.state, ev.locked_at = "locked", rc.now()
    ev.confirmations_sent_at = ev.locked_at
    rs.save(ev, "locked (test board)")
    return ev


def jobs_lines(ev, since):
    return [ln for ln in ev.log[since:] if "assignments" in ln]


def give(reg, rs, ev, r, field, **kw):
    asg.apply(reg, ev, r, field, **kw)
    rs.save(ev, "assignment (test)")


# ---------------------------------------------------------------- leaving and swapping

def test_move_off_empties_jobs_one_line(reg, rs):
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    give(reg, rs, ev, 0, "row:armor", member=w)
    give(reg, rs, ev, 0, "row:thunder_clap", member=w)
    give(reg, rs, ev, 0, "label", value="add", text="Kick rotation")
    give(reg, rs, ev, 0, "label", member=w, value="on", text="Kick rotation")
    give(reg, rs, ev, 0, "label", member=rog, value="on", text="Kick rotation")
    n = len(ev.log)
    run(NightBot(reg, rs).board_move(reg, rs, ev, w, None, by="Officer", by_id=OFFICER))
    ra = rs.events[ev.key].assignments["0"]
    assert ra.rows == {} and ra.labels[0].who == [rog] and set(ra.holders) == {rog}
    assert jobs_lines(ev, n) == [f"{w}'s assignments were removed."]


def test_swap_same_class_hands_everything_over(reg, rs):
    w1, w2 = name(reg, "Warrior", "Protection"), name(reg, "Warrior", "Fury")
    rog, mage = name(reg, "Rogue", "Combat"), name(reg, "Mage", "Fire")
    ev = open_board(reg, rs, [[w1, rog], [], [w2, mage], []], rosters=2)
    give(reg, rs, ev, 0, "row:armor", member=w1)
    give(reg, rs, ev, 0, "label", value="add", text="Pull")
    give(reg, rs, ev, 0, "label", member=w1, value="on", text="Pull")
    give(reg, rs, ev, 1, "row:thunder_clap", member=w2)
    n = len(ev.log)
    run(NightBot(reg, rs).board_move(reg, rs, ev, w1, (2, 0), by="Officer", by_id=OFFICER))  # onto w2 in roster 2
    assert ev.layout[0][0] == w2 and ev.layout[2][0] == w1
    r0, r1 = ev.assignments["0"], ev.assignments["1"]
    assert r0.rows == {"armor": [w2]} and r0.labels[0].who == [w2] and set(r0.holders) == {w2}
    assert r1.rows == {"thunder_clap": [w1]} and set(r1.holders) == {w1}
    assert r0.holders[w2].spec == "Fury" and r1.holders[w1].spec == "Protection"
    assert sorted(jobs_lines(ev, n)) == sorted([f"{w2} took over {w1}'s assignments on roster 1.",
                                                f"{w1} took over {w2}'s assignments on roster 2."])


def test_swap_other_class_hands_only_labels(reg, rs):
    """Review Focus 1: a person replaced by someone of another class: only what the newcomer can do moves."""
    w, mage, rog = name(reg, "Warrior", "Protection"), name(reg, "Mage", "Fire"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    give(reg, rs, ev, 0, "row:armor", member=w)
    give(reg, rs, ev, 0, "row:thunder_clap", member=w)
    give(reg, rs, ev, 0, "label", value="add", text="Pull")
    give(reg, rs, ev, 0, "label", member=rog, value="on", text="Pull")
    give(reg, rs, ev, 0, "label", member=w, value="on", text="Pull")
    n = len(ev.log)
    run(NightBot(reg, rs).board_move(reg, rs, ev, mage, (0, 0), by="Officer", by_id=OFFICER))  # from Not placed onto w
    ra = ev.assignments["0"]
    assert ra.rows == {} and ra.labels[0].who == [rog, mage] and set(ra.holders) == {rog, mage}
    assert ra.holders[mage].cls == "Mage"
    assert jobs_lines(ev, n) == [f"{mage} took over the assignments of {w} that they can do, and the rest were removed."]
    # the same on a locked roster: the newcomer is put in the seat, the label goes with it
    w2, holy = name(reg, "Warrior", "Fury"), name(reg, "Paladin", "Holy")
    lk = open_board(reg, rs, [[w2, holy], []], days=5)
    give(reg, rs, lk, 0, "row:armor", member=w2)
    give(reg, rs, lk, 0, "label", value="add", text="Pull")
    give(reg, rs, lk, 0, "label", member=w2, value="on", text="Pull")
    lock_board(reg, rs, lk, [[w2, holy], []])
    run(NightBot(reg, rs).board_move(reg, rs, lk, mage, (0, 0), by="Officer", by_id=OFFICER))
    ra = rs.events[lk.key].assignments["0"]
    assert mage in {p.signup_name for p in lk.rosters[0].selected}
    assert ra.rows == {} and ra.labels[0].who == [mage] and set(ra.holders) == {mage}


def test_swap_inside_one_roster_changes_nothing(reg, rs):
    w, rog, mage = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat"), name(reg, "Mage", "Fire")
    ev = open_board(reg, rs, [[w, mage], [rog]])
    give(reg, rs, ev, 0, "row:armor", member=w)
    give(reg, rs, ev, 0, "label", value="add", text="Pull")
    give(reg, rs, ev, 0, "label", member=rog, value="on", text="Pull")
    before, n = ev.assignments["0"].model_dump(), len(ev.log)
    run(NightBot(reg, rs).board_move(reg, rs, ev, w, (1, 0), by="Officer", by_id=OFFICER))  # onto rog, the other group
    assert ev.layout[1][0] == w and rog in ev.layout[0]
    assert ev.assignments["0"].model_dump() == before and jobs_lines(ev, n) == []


def test_lock_solve_moving_a_person_to_another_roster_empties(reg, rs):
    """Review Focus 2: the lock's solve put a placed person on the other roster: their jobs on the first one go."""
    w1, w2, rog = name(reg, "Warrior", "Protection"), name(reg, "Warrior", "Fury"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w1, rog], [], [w2], []], rosters=2)
    give(reg, rs, ev, 0, "row:armor", member=w1)
    give(reg, rs, ev, 0, "label", value="add", text="Pull")
    give(reg, rs, ev, 0, "label", member=rog, value="on", text="Pull")
    give(reg, rs, ev, 1, "row:armor", member=w2)
    n = len(ev.log)
    lock_board(reg, rs, ev, [[rog], [], [w2, w1], []])
    r0, r1 = rs.events[ev.key].assignments["0"], ev.assignments["1"]
    assert r0.rows == {} and r0.labels[0].who == [rog] and set(r0.holders) == {rog}
    assert r1.rows == {"armor": [w2]}
    assert jobs_lines(ev, n) == [f"{w1}'s assignments on roster 1 were removed."]


def test_paladin_leaving_drops_blessing_row_and_judgement(reg, rs):
    """Review Focus 3: their whole blessing row and their judgement go; the other paladin's row stays."""
    holy, ret = name(reg, "Paladin", "Holy"), name(reg, "Paladin", "Retribution")
    ev = open_board(reg, rs, [[holy, ret], []])
    give(reg, rs, ev, 0, "bless:*", member=holy, value="kings")
    give(reg, rs, ev, 0, "bless:Warrior", member=holy, value="might")
    give(reg, rs, ev, 0, "kit:judgement", member=holy, value="wisdom")
    give(reg, rs, ev, 0, "bless:*", member=ret, value="might")
    n = len(ev.log)
    run(NightBot(reg, rs).board_move(reg, rs, ev, holy, None, by="Officer", by_id=OFFICER))
    ra = ev.assignments["0"]
    assert ra.blessings == {ret: {"*": "might"}} and ra.kits == {} and set(ra.holders) == {ret}
    assert asg.people(reg, ev, 0, reg.profile.assignments.blessings.providers) == [{"name": ret, "cls": "Paladin"}]
    assert jobs_lines(ev, n) == [f"{holy}'s assignments were removed."]


def _two_jobs(reg, rs, ev, w, rog, r=0):
    give(reg, rs, ev, r, "row:armor", member=w)
    give(reg, rs, ev, r, "label", value="add", text="Pull")
    give(reg, rs, ev, r, "label", member=rog, value="on", text="Pull")


@pytest.mark.parametrize("how", ["clear", "autofill", "unlock", "lineup"])
def test_clear_board_autofill_unlock_lineup_trim_empty(reg, rs, how):
    from oibot_gm import event_board
    from oibot_gm.roster import solver

    bot = NightBot(reg, rs)
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    if how == "clear":
        ev = open_board(reg, rs, [[w, rog], []])
        _two_jobs(reg, rs, ev, w, rog)
        run(bot.save_board(reg, rs, ev, [], by="Officer"))
        gone, kept = [w, rog], None
    elif how == "autofill":
        ev = open_board(reg, rs, [[w, rog], []])
        ev.auto_placed = [w]
        _two_jobs(reg, rs, ev, w, rog)
        af = event_board.autofill_of(bot)
        said = run(af.write(reg, rs, ev.key, event_board.inputs(reg, rs, ev), [[rog], []], [], solver.Stop(), "Officer", None, "web"))
        assert said is None
        gone, kept = [w], rog
    elif how == "unlock":
        ev = open_board(reg, rs, [[w, rog], []])
        _two_jobs(reg, rs, ev, w, rog)
        lock_board(reg, rs, ev, [[w, rog], []])
        assert ev.assignments["0"].rows == {"armor": [w]}  # the lock kept them where they were: jobs stay
        ev.signups[str(member(reg, "Warrior", "Protection").discord_id)].status = "out"  # their answer moved on; the seat had not
        rc.unlock(reg, rs, ev, "Officer")
        gone, kept = [w], rog
    else:
        w2 = name(reg, "Warrior", "Fury")
        ev = open_board(reg, rs, [[w, rog], [], [w2], []], rosters=2)
        _two_jobs(reg, rs, ev, w, rog)
        give(reg, rs, ev, 1, "row:armor", member=w2)
        run(bot.edit_lineup(reg, rs, ev, [{"raid": ev.instance, "rosters": 1}], by="Officer", by_id=OWNER))
        assert "1" not in rs.events[ev.key].assignments
        gone, kept = [w2], rog
    ev = rs.events[ev.key]
    held = {n for ra in ev.assignments.values() for n in ra.holders}
    assert not held & set(gone)
    assert (kept in held) if kept else not held
    assert all(f"{n}'s assignments" in "\n".join(ev.log) for n in gone)


def test_class_change_after_lock_empties(reg, rs):
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    _two_jobs(reg, rs, ev, w, rog)
    give(reg, rs, ev, 0, "label", member=w, value="on", text="Pull")
    lock_board(reg, rs, ev, [[w, rog], []])
    m = member(reg, "Warrior", "Protection")
    reg.add_character(m.discord_id, m.display_name, "Altmage", "Mage", "Frost", None, True)
    rc.set_signup(reg, rs, ev, reg.members[m.discord_id], "Altmage", "in", source="test", by="Officer")
    n = len(ev.log)
    assert rc.reseat_parts(reg, rs, ev, reg.members[m.discord_id]) == [ev.key]  # the seat plays the mage now, saved
    ra = rs.events[ev.key].assignments["0"]
    assert ra.rows == {} and ra.labels[0].who == [rog] and set(ra.holders) == {rog}
    assert jobs_lines(ev, n) == [f"{w}'s assignments were removed."]


def test_nick_change_and_move_on_runs_rekey(reg, rs):
    """Review Focus 4: a new display name keeps the jobs, under the new name, in every place they are kept."""
    w, rog, holy = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat"), name(reg, "Paladin", "Holy")
    # a nick on a locked run: their next answer relabels the seat, the jobs follow the member
    ev = open_board(reg, rs, [[w, rog], []])
    _two_jobs(reg, rs, ev, w, rog)
    give(reg, rs, ev, 0, "label", member=w, value="on", text="Pull")
    lock_board(reg, rs, ev, [[w, rog], []])
    sg = ev.signups[str(member(reg, "Warrior", "Protection").discord_id)]
    sg.display_name = "Brakkson"
    rc._reseat(ev, sg)
    n = len(ev.log)
    rs.save(ev, "nick (test)")
    ra = rs.events[ev.key].assignments["0"]
    assert ra.rows == {"armor": ["Brakkson"]} and ra.labels[0].who == [rog, "Brakkson"]
    assert set(ra.holders) == {rog, "Brakkson"} and jobs_lines(ev, n) == []
    # a character moved to another member (move_on_runs): rows, kits, blessings, labels and holders take the new name
    ev2 = open_board(reg, rs, [[holy, rog], []], days=5)
    give(reg, rs, ev2, 0, "bless:*", member=holy, value="kings")
    give(reg, rs, ev2, 0, "kit:judgement", member=holy, value="light")
    give(reg, rs, ev2, 0, "label", value="add", text="Tranq")
    give(reg, rs, ev2, 0, "label", member=holy, value="on", text="Tranq")
    m = member(reg, "Paladin", "Holy")
    reg.add_character(777_000_000_000_000_001, "Odda", "Oddalyn", "Paladin", "Holy", None, True)
    to = reg.members[777_000_000_000_000_001]  # a member who never answered
    assert ev2.key in rc.move_on_runs(rs, m.discord_id, to, {m.main.label.lower()}, m.main.label)
    ra = rs.events[ev2.key].assignments["0"]
    new = to.display_name
    assert ra.blessings == {new: {"*": "kings"}} and ra.kits == {"judgement": {new: "light"}}
    assert ra.labels[0].who == [new] and set(ra.holders) == {new} and ra.holders[new].uid == str(to.discord_id)


def test_undo_my_moves_restores_people_not_jobs(reg, rs):
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    _two_jobs(reg, rs, ev, w, rog)
    lock_board(reg, rs, ev, [[w, rog], []])
    bot = NightBot(reg, rs)
    run(bot.board_move(reg, rs, ev, w, None, by="Officer", by_id=OFFICER))
    assert ev.assignments["0"].rows == {}
    asg.apply(reg, ev, 0, "label", member=rog, value="off", text="Pull")  # an assignment edit leaves the Undo open
    rs.save(ev, "assignment (test)")
    run(bot.undo_moves(reg, rs, ev, OFFICER, "Officer", rev=rc.undo_rev(reg, ev, OFFICER)))
    assert w in {p.signup_name for p in ev.rosters[0].selected}
    assert ev.assignments["0"].rows == {} and w not in ev.assignments["0"].holders


def test_board_rev_ignores_assignments(reg, rs):
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    rev, undo, erev = rc.board_rev(reg, ev), rc.undo_rev(reg, ev, OFFICER), rc.event_rev(reg, rs, ev)
    _two_jobs(reg, rs, ev, w, rog)
    assert rc.board_rev(reg, ev) == rev and rc.undo_rev(reg, ev, OFFICER) == undo
    assert rc.event_rev(reg, rs, ev) == erev


def test_handover_is_never_saved(reg, rs):
    w, mage = name(reg, "Warrior", "Protection"), name(reg, "Mage", "Fire")
    ev = open_board(reg, rs, [[w], []])
    give(reg, rs, ev, 0, "row:armor", member=w)
    asg.hand_over(reg, ev, [(mage, w)])
    assert ev._handover and "_handover" not in ev.model_dump_json()
    rs.save(ev, "no move (test)")  # the prune consumes it: the leaving person is still on the board, nothing moves
    assert ev._handover == [] and ev.assignments["0"].rows == {"armor": [w]}


# ---------------------------------------------------------------- fix round 1

def _alt(reg, m, character, cls, spec):
    reg.add_character(m.discord_id, m.display_name, character, cls, spec, None, False)
    return reg.members[m.discord_id]


def _switch(reg, rs, ev, m, character, spec):
    """A per-raid switch as set_raid_switch stores it (RaidEvent.switched; that verb refuses a one-raid event, where a
    switch is for the whole event, so the record is written here as it would be on a raid of a lineup), then the save."""
    sg = ev.signups[str(m.discord_id)]
    ev.switched[sg.display_name] = rc.RaidSwitch(character=character, spec=spec, base=sg.character, by="Officer",
                                                 uid=m.discord_id)
    rs.save(ev, "switch (test)")


def test_switch_to_an_alt_of_another_class_with_the_same_spec_name_empties(reg, rs):
    """R3: a Holy paladin switched for this raid to their Holy priest alt: the spec name is the same, the class is not."""
    holy, ret = name(reg, "Paladin", "Holy"), name(reg, "Paladin", "Retribution")
    ev = open_board(reg, rs, [[holy, ret], []])
    give(reg, rs, ev, 0, "bless:*", member=holy, value="kings")
    give(reg, rs, ev, 0, "kit:judgement", member=holy, value="wisdom")
    give(reg, rs, ev, 0, "bless:*", member=ret, value="might")
    m = _alt(reg, member(reg, "Paladin", "Holy"), "Altpriest", "Priest", "Holy")
    n = len(ev.log)
    _switch(reg, rs, ev, m, "Altpriest", "Holy")
    assert rc.plays_in(reg, ev, ev.signups[str(m.discord_id)]).cls == "Priest"
    assert holy in ev.layout[0]  # the board keeps them: their answer did not change
    ra = ev.assignments["0"]
    assert ra.blessings == {ret: {"*": "might"}} and ra.kits == {} and set(ra.holders) == {ret}
    assert jobs_lines(ev, n) == [f"{holy}'s assignments were removed."]


def test_a_person_assigned_while_switched_keeps_their_jobs(reg, rs):
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    m = _alt(reg, member(reg, "Warrior", "Protection"), "Altpally", "Paladin", "Protection")
    _switch(reg, rs, ev, m, "Altpally", "Protection")
    give(reg, rs, ev, 0, "bless:*", member=w, value="kings")  # a paladin tonight
    assert ev.assignments["0"].holders[w].character == "Altpally"
    rs.save(ev, "again (test)")
    assert ev.assignments["0"].blessings == {w: {"*": "kings"}}


def test_old_holder_record_without_a_character_still_compares_class_and_spec(reg, rs):
    w, rog = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w, rog], []])
    _two_jobs(reg, rs, ev, w, rog)
    ev.assignments["0"].holders[w].character = ""  # a record stored before the character was kept
    rs.save(ev, "old file (test)")
    assert ev.assignments["0"].rows == {"armor": [w]}
    ev.assignments["0"].holders[w].spec = "Fury"
    rs.save(ev, "spec differs (test)")
    assert ev.assignments["0"].rows == {}


def test_a_substitute_with_a_stale_offspec_record_keeps_what_was_handed_over(reg, rs):
    """After the lock a seat plays its own spec (the solve writes the offspec onto the seat); a stale entry in the
    roster's offspec record for the newcomer must not empty what they were just handed."""
    w, rog, mage = name(reg, "Warrior", "Protection"), name(reg, "Rogue", "Combat"), name(reg, "Mage", "Fire")
    ev = open_board(reg, rs, [[w, rog], []])
    _two_jobs(reg, rs, ev, w, rog)
    give(reg, rs, ev, 0, "label", member=w, value="on", text="Pull")
    lock_board(reg, rs, ev, [[w, rog], []])
    ev.rosters[0].spec_switches[mage] = "Frost"  # left from an earlier seat of theirs in this roster
    rs.save(ev, "stale record (test)")
    run(NightBot(reg, rs).board_move(reg, rs, ev, mage, (0, 0), by="Officer", by_id=OFFICER))
    ra = ev.assignments["0"]
    assert ra.labels[0].who == [rog, mage] and ra.holders[mage].spec == "Fire"


def test_the_lock_as_it_stands_keeps_jobs_and_stamps_groups(reg, rs):
    w1, w2, rog = name(reg, "Warrior", "Protection"), name(reg, "Warrior", "Fury"), name(reg, "Rogue", "Combat")
    ev = open_board(reg, rs, [[w1, rog], [], [w2], []], rosters=2)
    give(reg, rs, ev, 0, "row:armor", member=w1)
    give(reg, rs, ev, 1, "row:armor", member=w2)
    run(NightBot(reg, rs).lock_run(reg, rs, ev, by="Officer", fill=False, by_person=True))
    ev = rs.events[ev.key]
    assert ev.state == "locked" and ev.assign_groups == 2
    assert ev.assignments["0"].rows == {"armor": [w1]} and ev.assignments["1"].rows == {"armor": [w2]}


def test_a_fill_seats_the_newcomer_with_no_jobs(reg, rs):
    """R2: a seat freed after the lock and filled by the fill: the leaver's jobs are gone, the newcomer gets none."""
    from test_raid_night import locked_ten

    bot = NightBot(reg, rs)
    ev, seated = locked_ten(reg, rs, asks=True)
    rc.run_team(reg, ev)["autofill"] = True
    out = seated[-1]
    give(reg, rs, ev, 0, "label", value="add", text="Pull")
    give(reg, rs, ev, 0, "label", member=out.display_name, value="on", text="Pull")
    run(bot.call_out(reg, rs, ev, out, None, by="Officer", by_id=OFFICER))
    ra = ev.assignments["0"]
    assert ra.labels[0].who == [] and ra.holders == {}
    ask = next(a for a in ev.fill_asks if a.pending)
    newcomer = reg.members[ask.discord_id]
    run(bot.answer_fill_for(reg, rs, ev, newcomer, True, "Officer", by_id=OFFICER))
    assert ev.seat_of(newcomer.discord_id) is not None
    ra = rs.events[ev.key].assignments["0"]
    assert ra.labels[0].who == [] and ra.holders == {}
