"""A Tentative answer (design 2026-11-28-tentative-answer): stored `maybe`, labelled "Tentative". The bot never rosters,
asks, reminds or counts a tentative person; an officer may place them by hand, and that place stays through Auto-fill
groups and both locks. Join → Tentative (and Bench → Tentative) takes a placed person off every raid's board. An old
file's `tentative` still reads as Join, and so does the old sheet button id. rc level and the bot's verbs on the
recording fakes; real solves."""
from __future__ import annotations

import pytest
from conftest import join
from test_bench_last import DPS, HEAL, TANK, base_eight, names, people, schedule_event
from test_follow_on import open_pair
from test_member_inbox_web import OFFICER, as_user, w  # noqa: F401 — the web fixture (the real RaidMixin verbs behind the app)
from test_raid_night import NightBot, run

from oibot_gm import raidcycle as rc


def on_board(ev) -> set[str]:
    return {n for g in ev.layout or [] for n in g}


def seated_names(ev) -> set[str]:
    return {p.signup_name for p in ev.seated()}


def eight_and_a_tentative(reg, rs):
    """A schedule's 10-seat event: eight joined (two seats empty), one Bench-less tentative damage dealer."""
    ev = schedule_event(reg, rs)
    joiners = base_eight(reg)
    join(reg, rs, ev, joiners)
    maybe = people(reg, 1, DPS, "core")[0]
    join(reg, rs, ev, [maybe], "maybe")
    return rs.events[ev.key], joiners, maybe


# ---------------------------------------------------------------- the answer itself

def test_tentative_is_the_fourth_answer_in_the_sheets_order():
    assert rc.STATUSES == ("in", "maybe", "sub", "out")
    assert rc.LABELS["maybe"] == "Tentative"


def test_an_old_files_tentative_still_reads_as_join():
    ev = rc.RaidEvent.model_validate({"key": "k", "team": "k", "instance": "barrow_deeps", "starts_at": "2026-12-01T19:30:00-08:00", "signups": {
        "1": {"discord_id": 1, "display_name": "A", "character": "A", "cls": "Mage", "spec": "Fire", "role": "ranged", "status": "tentative"}}})
    assert ev.signups["1"].status == "in"


def test_the_old_tentative_button_id_still_means_join_and_maybe_is_tentative():
    from oibot_gm.raid_buttons import SignupButton

    tpl = SignupButton.__discord_ui_compiled_template__
    old = tpl.fullmatch("raid.demo:k1:tentative")
    assert old and SignupButton(old["g"], old["key"], old["status"]).status == "in"
    new = tpl.fullmatch("raid.demo:k1:maybe")
    assert new and SignupButton(new["g"], new["key"], new["status"]).status == "maybe"
    assert SignupButton("demo", "k1", "maybe").item.label == "Tentative"


def test_the_open_sheet_offers_four_answers_in_one_row(reg):
    from oibot_gm.raid_buttons import sheet_view

    v = sheet_view(reg, "k1")
    assert [c.item.label for c in v.children] == ["Join", "Tentative", "Bench", "No thanks"]
    assert len(v.children) <= 5


def test_tentative_holds_no_queue_place_and_a_join_after_it_goes_to_the_back(reg, rs):
    ev = schedule_event(reg, rs)
    a, b = people(reg, 2, DPS)
    join(reg, rs, ev, [a], "maybe")
    assert ev.signups[str(a.discord_id)].joined_at is None and ev.signups[str(a.discord_id)].benched_at is None
    join(reg, rs, ev, [b])
    join(reg, rs, ev, [a])
    sa, sb = ev.signups[str(a.discord_id)], ev.signups[str(b.discord_id)]
    assert sa.joined_at == sa.updated_at and sa.joined_at >= sb.joined_at, "a fresh Join: the time of the Join"


# ---------------------------------------------------------------- the bot does nothing with them

def test_the_lock_with_the_fill_never_rosters_a_tentative(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    rc.propose(reg, rs, ev, save=False)
    assert seated_names(ev) == names(joiners), "two seats stay empty rather than seat a tentative"
    assert maybe.display_name not in {p.signup_name for p in rc.leftovers(reg, ev, ev.all_rosters)}


def test_auto_fill_groups_never_place_a_tentative(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    layout, auto = rc.autofill(reg, rs, ev)
    assert maybe.display_name not in {n for g in layout for n in g} and maybe.display_name not in auto


def test_a_tentative_is_not_counted_joined_nor_toward_a_minimum(reg, rs):
    reg.set_minimums("barrow_deeps", {"healer": {"min": 2}}, "t")
    ev = schedule_event(reg, rs)
    join(reg, rs, ev, people(reg, 6, DPS))
    healer = people(reg, 1, HEAL)[0]
    join(reg, rs, ev, [healer], "maybe")
    ev = rs.events[ev.key]
    assert len(ev.by_status("in")) == 6
    assert rc.needs(reg, ev)["roles"].get("healer") == 2, "the tentative healer covers nothing"
    assert healer.display_name not in {p.signup_name for p in rc.players_for(reg, ev)}


def test_a_tentative_is_never_asked_before_or_after_the_lock(reg, rs):
    reg.set_minimums("barrow_deeps", {"healer": {"min": 2}}, "t")
    ev = schedule_event(reg, rs)
    join(reg, rs, ev, people(reg, 2, TANK) + people(reg, 6, DPS))
    healer = people(reg, 1, HEAL)[0]
    join(reg, rs, ev, [healer], "maybe")
    ev = rs.events[ev.key]
    assert healer.discord_id not in {a.discord_id for a in rc.fill_candidates(reg, rs, ev)}, "pre-lock suggestions skip them"
    bot = NightBot(reg, rs)
    run(bot.lock_run(reg, rs, ev, by="Jon"))
    ev = rs.events[ev.key]
    assert ev.state == "locked"
    assert healer.discord_id not in {a.discord_id for a in rc.fill_candidates(reg, rs, ev)}, "Automated Fill Requests skip them"
    assert healer.discord_id not in {a.discord_id for a in ev.fill_asks}


def test_remind_the_unanswered_skips_a_tentative(reg, rs):
    ev = schedule_event(reg, rs)
    m = reg.test_members()[0]
    rc.set_signup(reg, rs, ev, m, None, "maybe", source="test")
    assert m.discord_id not in {x.discord_id for x, _c in rc.not_answered(reg, ev)}
    assert m.discord_id not in {x.discord_id for x, _c in rc.pool_unanswered(reg, ev)}


def test_at_the_lock_an_unplaced_tentative_gets_no_notice_and_no_dm(reg, rs):
    bot = NightBot(reg, rs)
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    run(bot.lock_run(reg, rs, ev, by="Jon"))
    assert rs.events[ev.key].state == "locked"
    assert maybe.discord_id not in bot.dms
    assert not reg.members[maybe.discord_id].notices
    assert rs.events[ev.key].signups[str(maybe.discord_id)].status == "maybe", "they stay listed as Tentative"


# ---------------------------------------------------------------- an officer's hand

def placed_tentative(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    ev.layout = rc.apply_move(reg, ev, maybe.display_name, (1, 0))
    ev.placed_by[maybe.display_name] = 1
    rs.save(ev, "hand place (test)")
    return rs.events[ev.key], joiners, maybe


def test_a_tentative_can_be_placed_by_hand_and_survives_a_save(reg, rs):
    ev, _j, maybe = placed_tentative(reg, rs)
    assert maybe.display_name in ev.layout[1]
    assert "off the board" not in "\n".join(ev.log)


def test_a_hand_placed_tentative_survives_auto_fill(reg, rs):
    ev, joiners, maybe = placed_tentative(reg, rs)
    layout, auto = rc.autofill(reg, rs, ev)
    assert maybe.display_name in layout[1] and maybe.display_name not in auto


@pytest.mark.parametrize("fill", [True, False])
def test_a_hand_placed_tentative_is_rostered_by_either_lock_and_asked_to_confirm(reg, rs, fill):
    bot = NightBot(reg, rs)
    ev, joiners, maybe = placed_tentative(reg, rs)
    run(bot.lock_run(reg, rs, ev, by="Jon", fill=fill))
    ev = rs.events[ev.key]
    assert ev.state == "locked" and maybe.display_name in seated_names(ev)
    assert maybe.discord_id in bot.dms, "the normal Confirm ask: that is where they give their real answer"


def test_a_tentative_pinned_to_the_roster_is_rostered(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    rc.set_pin(ev, maybe.discord_id, "in")
    rc.propose(reg, rs, ev, save=False)
    assert maybe.display_name in seated_names(ev)


def test_an_officer_may_put_a_tentative_on_a_locked_roster(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    rc.propose(reg, rs, ev, save=False)
    ev.state = "locked"
    rs.save(ev, "locked (test)")
    ev = rs.events[ev.key]
    layout = rc.apply_move(reg, ev, maybe.display_name, (1, 0))
    added, _removed = rc.apply_layout_locked(reg, rs, ev, layout, by="t")
    assert maybe.discord_id in {s.discord_id for s in added}
    assert maybe.display_name in seated_names(rs.events[ev.key])


@pytest.mark.parametrize("was", ["in", "sub"])
def test_a_placed_answer_turning_tentative_leaves_the_board_with_one_log_line(reg, rs, was):
    ev = schedule_event(reg, rs)
    joiners = base_eight(reg)
    join(reg, rs, ev, joiners)
    who = people(reg, 1, DPS)[0]
    join(reg, rs, ev, [who], was)
    ev = rs.events[ev.key]
    ev.layout = rc.apply_move(reg, ev, who.display_name, (1, 0))
    ev.placed_by[who.display_name] = 1
    rs.save(ev, "hand place (test)")
    rc.set_signup(reg, rs, ev, who, None, "maybe", source="member")
    ev = rs.events[ev.key]
    assert who.display_name not in on_board(ev) and who.display_name not in ev.placed_by
    assert sum(1 for x in ev.log if x.startswith(f"off the board: {who.display_name}")) == 1
    rc.propose(reg, rs, ev, save=False)
    assert who.display_name not in seated_names(ev)


def test_join_to_tentative_leaves_every_raid_of_a_lineup(reg, rs):
    lead, fev = open_pair(reg, rs)
    who = people(reg, 1, DPS)[0]
    join(reg, rs, lead, [who])
    for p in (rs.events[lead.key], rs.events[fev.key]):
        p.layout = rc.apply_move(reg, p, who.display_name, (0, 0))
        p.placed_by[who.display_name] = 1
        rs.save(p, "hand place (test)")
    assert all(who.display_name in on_board(rs.events[k]) for k in (lead.key, fev.key))
    rc.set_signup(reg, rs, rs.events[lead.key], who, None, "maybe", source="member")
    for k in (lead.key, fev.key):
        p = rs.events[k]
        assert who.display_name not in on_board(p), k
        assert sum(1 for x in p.log if x.startswith(f"off the board: {who.display_name}")) == 1, k


def test_a_later_hand_placement_after_turning_tentative_stays(reg, rs):
    ev = schedule_event(reg, rs)
    join(reg, rs, ev, base_eight(reg))
    who = people(reg, 1, DPS)[0]
    join(reg, rs, ev, [who])
    ev = rs.events[ev.key]
    ev.layout = rc.apply_move(reg, ev, who.display_name, (1, 0))
    rs.save(ev, "hand place (test)")
    rc.set_signup(reg, rs, ev, who, None, "maybe", source="member")
    ev = rs.events[ev.key]
    ev.layout = rc.apply_move(reg, ev, who.display_name, (1, 0))
    ev.placed_by[who.display_name] = 1
    rs.save(ev, "placed again (test)")
    rc.set_signup(reg, rs, rs.events[ev.key], who, None, "maybe", source="member")  # pressing Tentative again changes nothing
    assert who.display_name in on_board(rs.events[ev.key])


# ---------------------------------------------------------------- after the lock

def locked_with(reg, rs):
    bot = NightBot(reg, rs)
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    run(bot.lock_run(reg, rs, ev, by="Jon"))
    bot.dms.clear()
    return bot, rs.events[ev.key], joiners, maybe


def test_after_the_lock_a_members_own_tentative_is_refused(reg, rs):
    bot, ev, joiners, maybe = locked_with(reg, rs)
    m = joiners[-1]
    with pytest.raises(ValueError) as e:
        run(bot.set_answer(reg, rs, ev, m, "maybe", None, by=m.display_name, by_id=m.discord_id))
    assert str(e.value) == rc.LOCKED_JOIN
    assert rs.events[ev.key].signups[str(m.discord_id)].status == "in"


def test_after_the_lock_an_officers_tentative_frees_a_rostered_seat_quietly(reg, rs):
    bot, ev, joiners, maybe = locked_with(reg, rs)
    m = joiners[-1]
    notices = len(reg.members[m.discord_id].notices)
    line = run(bot.set_answer(reg, rs, ev, m, "maybe", None, by="Jon", as_officer=True))
    ev = rs.events[ev.key]
    assert ev.seat_of(m) is None and ev.signups[str(m.discord_id)].status == "maybe"
    assert "seat is open" in line
    assert m.discord_id not in bot.dms and len(reg.members[m.discord_id].notices) == notices
    assert not [a for a in ev.fill_asks if a.pending], "nobody is asked"


def test_after_the_lock_an_officers_tentative_for_someone_not_rostered_is_the_answer_only(reg, rs):
    bot, ev, joiners, maybe = locked_with(reg, rs)
    extra = people(reg, 1, DPS)[0]
    run(bot.set_answer(reg, rs, ev, extra, "maybe", None, by="Jon", as_officer=True))
    ev = rs.events[ev.key]
    assert ev.signups[str(extra.discord_id)].status == "maybe" and ev.seat_of(extra) is None
    assert extra.discord_id not in bot.dms


# ---------------------------------------------------------------- every surface offers it and writes it

def test_the_open_sheet_draws_a_tentative_block_like_the_bench(reg, rs):
    from oibot_gm.raid_views import sheet_message

    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    e, _view = sheet_message(reg, ev, rc.run_team(reg, ev), lambda *a, **k: "")
    field = next(f for f in e.fields if f.name.startswith("Tentative"))
    assert field.name == "Tentative (1)" and maybe.display_name in field.value


def test_the_receipt_says_the_bot_wont_roster_or_ask_them(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    text = rc.answer_receipt(reg, ev, maybe)
    assert text.startswith("You're **Tentative** as ") and "the bot won't roster or ask you; an officer may. Press Join when you know." in text


def test_an_officer_is_offered_tentative_and_the_set_wizard_records_it(reg, rs):
    from oibot_gm import inbox

    bot = NightBot(reg, rs)
    ev = schedule_event(reg, rs)
    m = people(reg, 1, DPS)[0]
    assert "tentative" in {a["key"] for a in rc.member_actions(reg, ev, m)}
    run(inbox.do_member_action(bot, reg, rs, ev, m, "tentative", by="Jon", by_id=1))
    assert rs.events[ev.key].signups[str(m.discord_id)].status == "maybe"
    assert "tentative" not in {a["key"] for a in rc.member_actions(reg, rs.events[ev.key], m)}
    said = [n["text"] for n in reg.members[m.discord_id].notices]
    assert any("set you to Tentative" in t for t in said), "a notice, never a DM"
    assert m.discord_id not in bot.dms


@pytest.mark.parametrize("word", ["tentative", "maybe", "not sure"])
def test_plain_text_records_tentative(reg, rs, word):
    from oibot_gm import configops
    from oibot_gm.configops import ConfigOp

    bot = NightBot(reg, rs)
    ev = schedule_event(reg, rs)
    m = people(reg, 1, DPS)[0]
    run(configops.apply_async(reg, ConfigOp(op="run_answer", target=ev.key, member=m.display_name, value=word), "Jon", True, bot=bot))
    assert rs.events[ev.key].signups[str(m.discord_id)].status == "maybe"


def test_a_members_own_plain_text_tentative_after_the_lock_is_refused(reg, rs):
    from oibot_gm import configops
    from oibot_gm.configops import ConfigOp

    bot, ev, joiners, maybe = locked_with(reg, rs)
    me = joiners[-1]
    allowed, refused = configops.authorize(reg, [ConfigOp(op="run_answer", target=ev.key, member=me.display_name, value="tentative")],
                                           me.discord_id, officer=False, channel=None, raids=rs)
    assert not allowed and refused


def test_mcp_and_the_site_take_maybe(w):  # noqa: F811
    from oibot_gm import mcp_server

    assert "maybe" in mcp_server.STATUSES
    ev = schedule_event(w.reg, w.rs)
    m = people(w.reg, 1, DPS)[0]
    r = w.c.post(f"/api/run/{ev.key}/set", json={"member": str(m.discord_id), "status": "maybe"}, headers=as_user(w.c, OFFICER))
    assert r.status_code == 200, r.text
    assert w.rs.events[ev.key].signups[str(m.discord_id)].status == "maybe"
    puppet = w.reg.test_members()[0]  # in the fake server's directory: the Me page's own answer
    ev2 = schedule_event(w.reg, w.rs)
    r = w.c.post(f"/api/me/run/{ev2.key}/answer", json={"status": "maybe"}, headers=as_user(w.c, puppet.discord_id))
    assert r.status_code == 200, r.text
    assert w.rs.events[ev2.key].signups[str(puppet.discord_id)].status == "maybe"


def test_the_members_and_officers_event_pages_list_tentative(reg, rs):
    from oibot_gm import member_event_view

    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    rows = member_event_view._signups(reg, ev)
    assert [p["display_name"] for p in rows["rows"]["maybe"]] == [maybe.display_name] and rows["counts"]["maybe"] == 1


# ---------------------------------------------------------------- fix round 1

def hand_rostered(reg, rs, off: str | None = None, cls_spec=DPS, fill: bool = True):
    """Eight joined and a tentative (of `cls_spec`, offspec `off`) placed by hand, locked through the bot."""
    bot = NightBot(reg, rs)
    ev = schedule_event(reg, rs)
    joiners = base_eight(reg)
    join(reg, rs, ev, joiners)
    maybe = people(reg, 1, cls_spec, off=off)[0]
    join(reg, rs, ev, [maybe], "maybe")
    ev = rs.events[ev.key]
    ev.layout = rc.apply_move(reg, ev, maybe.display_name, (1, 0))
    if not fill:  # a lock as the board stands: everyone placed, the tentative by hand
        ns = [j.display_name for j in joiners]
        ev.layout = [ns[:5], ns[5:] + [maybe.display_name]]
    ev.placed_by[maybe.display_name] = 1
    rs.save(ev, "hand place (test)")
    run(bot.lock_run(reg, rs, rs.events[ev.key], by="Jon", fill=fill))
    bot.dms.clear()
    return bot, rs.events[ev.key], joiners, maybe


def test_a_role_switch_for_a_rostered_tentative_keeps_the_seat(reg, rs):
    bot, ev, joiners, maybe = hand_rostered(reg, rs)
    other = next(sp for sp in reg.profile.classes[maybe.main.cls] if sp != maybe.main.spec)
    run(bot.set_answer(reg, rs, ev, maybe, "maybe", maybe.main.label, by="Jon", spec=other, as_officer=True, switch=True))
    ev = rs.events[ev.key]
    assert ev.seat_of(maybe) is not None and ev.seat_of(maybe)[1].spec == other
    assert ev.signups[str(maybe.discord_id)].status == "maybe"


def _ask(ev, m, phase="prelock", role="healer"):
    return rc.FillAsk(discord_id=m.discord_id, display_name=m.display_name, kind="sub", role=role, character=m.main.label,
                      spec=m.main.spec, reason="short 1", phase=phase, expires_at=ev.start.isoformat())


def test_answering_tentative_closes_an_open_pre_lock_ask(reg, rs):
    reg.set_minimums("barrow_deeps", {"healer": {"min": 2}}, "t")
    bot = NightBot(reg, rs)
    ev = schedule_event(reg, rs)
    join(reg, rs, ev, people(reg, 2, TANK) + people(reg, 6, DPS))
    healer = people(reg, 1, HEAL)[0]
    ev = rs.events[ev.key]
    ev.fill_asks.append(_ask(ev, healer))
    rs.save(ev, "ask (test)")
    assert healer.display_name in rc.role_plan(reg, rs, rs.events[ev.key]).waiting
    run(bot.set_answer(reg, rs, rs.events[ev.key], healer, "maybe", None, by=healer.display_name, by_id=healer.discord_id))
    ev = rs.events[ev.key]
    a = next(a for a in ev.fill_asks if a.discord_id == healer.discord_id)
    assert not a.pending and a.closed_why == "tentative"
    assert healer.display_name not in rc.role_plan(reg, rs, ev).waiting, "it covers the healer seat no more"


def test_an_officers_tentative_after_the_lock_closes_a_fill_ask(reg, rs):
    bot, ev, joiners, maybe = locked_with(reg, rs)
    extra = people(reg, 1, DPS)[0]
    join(reg, rs, ev, [extra])
    ev = rs.events[ev.key]
    ev.fill_asks.append(_ask(ev, extra, phase="fill", role="ranged"))
    rs.save(ev, "ask (test)")
    run(bot.set_answer(reg, rs, rs.events[ev.key], extra, "maybe", None, by="Jon", as_officer=True))
    a = next(a for a in rs.events[ev.key].fill_asks if a.discord_id == extra.discord_id)
    assert not a.pending and a.closed_why == "tentative"
    assert not rc.ask_live(reg, rs.events[ev.key], a)


def test_pin_auto_fill_unpin_leaves_a_tentative_off_the_lock(reg, rs):
    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    rc.set_pin(ev, maybe.discord_id, "in")
    rs.save(ev, "pin (test)")
    layout, auto = rc.autofill(reg, rs, rs.events[ev.key])
    assert maybe.display_name in auto
    ev = rs.events[ev.key]
    ev.layout, ev.auto_placed = layout, sorted(auto)
    rs.save(ev, "auto-fill (test)")
    rc.set_pin(ev, maybe.discord_id, None)
    rs.save(ev, "unpin (test)")
    ev = rs.events[ev.key]
    assert maybe.display_name not in on_board(ev)
    rc.propose(reg, rs, ev, save=False)
    assert maybe.display_name not in seated_names(ev)


def test_the_automatic_fill_never_asks_a_hand_rostered_tentative_to_switch(reg, rs):
    reg.set_minimums("barrow_deeps", {"healer": {"min": 3}}, "t")
    # locked as the board stands, so the solve never put them on their offspec itself
    bot, ev, joiners, maybe = hand_rostered(reg, rs, off="Holy", cls_spec=("Priest", "Shadow"), fill=False)
    assert ev.seat_of(maybe)[1].spec == "Shadow"
    plan = rc.role_plan(reg, rs, ev, swaps=True)
    assert maybe.discord_id in {a.discord_id for a in plan.asks}, "the officers' list may show the row"
    assert maybe.discord_id not in {a.discord_id for a in rc.fill_batch(reg, rs, ev, swaps=True)}


def test_a_per_raid_switch_is_refused_for_a_tentative_in_a_true_sentence(reg, rs):
    lead, fev = open_pair(reg, rs)
    who = people(reg, 1, HEAL)[0]
    join(reg, rs, lead, [who], "maybe")
    why = rc.raid_switch_refusal(reg, rs, rs.events[fev.key], who, who.main.label, who.main.spec)
    assert why == rc.RAID_SWITCH_TENTATIVE.format(name=who.display_name, raid=rc._raid_name(reg, fev.instance))
    assert len(why.split()) <= 20 and "hasn't joined" not in why


def test_join_to_tentative_with_a_per_raid_switch_writes_one_line(reg, rs):
    lead, fev = open_pair(reg, rs)
    who = people(reg, 1, ("Priest", "Shadow"), off="Holy")[0]
    join(reg, rs, lead, [who])
    rc.set_raid_switch(reg, rs, rs.events[fev.key], who, who.main.label, "Holy", "Jon")
    p = rs.events[fev.key]
    p.layout = rc.apply_move(reg, p, who.display_name, (0, 0))
    rs.save(p, "hand place (test)")
    assert who.display_name in rs.events[fev.key].switched and who.display_name in on_board(rs.events[fev.key])
    before = len(rs.events[fev.key].log)
    rc.set_signup(reg, rs, rs.events[lead.key], who, None, "maybe", source="member")
    p = rs.events[fev.key]
    mine = [x for x in p.log[before:] if who.display_name in x and ("switch dropped" in x or "off the board" in x)]
    assert len(mine) == 1 and who.display_name not in p.switched


def test_the_box_for_someone_only_pinned_says_their_pin_comes_off(reg, rs):
    from oibot_gm import inbox

    ev, joiners, maybe = eight_and_a_tentative(reg, rs)
    m = joiners[-1]
    rc.set_pin(ev, m.discord_id, "in")
    lines = inbox.action_lines(reg, ev, m, "tentative", by_id=1)
    assert "pin" in lines[0] and "board" not in lines[0]


def test_a_locked_sheet_lists_a_rostered_tentative_once(reg, rs):
    from oibot_gm.raid_views import sheet_message

    bot, ev, joiners, maybe = hand_rostered(reg, rs)
    e, _view = sheet_message(reg, ev, rc.run_team(reg, ev), lambda *a, **k: "")
    assert not any(f.name.startswith("Tentative") for f in e.fields)


def test_the_test_bench_can_rehearse_tentative():
    from oibot_gm.flows_misc import STATUS_BUTTONS

    assert [s for s, _l, _st in STATUS_BUTTONS] == ["in", "maybe", "sub", "out"]


def test_the_plan_names_a_tentative_who_could_cover_but_never_asks_them(reg, rs):
    reg.set_minimums("barrow_deeps", {"healer": {"min": 2}}, "t")
    bot = NightBot(reg, rs)
    ev = schedule_event(reg, rs)
    join(reg, rs, ev, people(reg, 2, TANK) + people(reg, 6, DPS))
    healer = people(reg, 1, HEAL)[0]
    join(reg, rs, ev, [healer], "maybe")
    ev = rs.events[ev.key]
    plan = rc.role_plan(reg, rs, ev)
    assert [t["uid"] for t in plan.tentative] == [str(healer.discord_id)]
    assert rc.tentative_cover_lines(plan) == [f"Tentative and could cover healer: {healer.main.label} ({healer.main.spec})."]
    assert healer.discord_id not in {a.discord_id for st in plan.seats for opt in st.options for a in opt}
    run(bot.lock_run(reg, rs, ev, by="Jon"))
    ev = rs.events[ev.key]
    run(bot.run_fill(reg, rs, ev, rc.run_team(reg, ev), by="test"))
    assert healer.discord_id not in bot.dms and not any(a.discord_id == healer.discord_id for a in rs.events[ev.key].fill_asks)
    assert rc.tentative_cover_lines(rc.role_plan(reg, rs, rs.events[ev.key])), "still named after the lock"


def test_the_bench_still_fills_an_empty_seat_beside_a_placed_tentative(reg, rs):
    ev, joiners, maybe = placed_tentative(reg, rs)
    bench, other = people(reg, 2, DPS)
    join(reg, rs, ev, [bench], "sub")
    join(reg, rs, ev, [other], "maybe")
    ev = rs.events[ev.key]
    rc.propose(reg, rs, ev, save=False)
    assert seated_names(ev) == names(joiners) | {maybe.display_name, bench.display_name}


def test_unlock_puts_a_rostered_tentative_back_as_a_hand_place(reg, rs):
    bot, ev, joiners, maybe = hand_rostered(reg, rs)
    rc.unlock(reg, rs, ev, "Jon")
    ev = rs.events[ev.key]
    assert ev.state == "open" and maybe.display_name in on_board(ev) and maybe.display_name not in ev.auto_placed
    assert ev.signups[str(maybe.discord_id)].status == "maybe" and rc.tentative_kept(ev, ev.signups[str(maybe.discord_id)])


def test_an_officers_tentative_after_the_lock_frees_the_follow_on_seat_too(reg, rs, monkeypatch):
    from test_follow_on import seat_by_name

    from test_follow_on import FOLLOW, LEAD

    reg.seed_test_members(24, "t")
    bot = NightBot(reg, rs)
    lead, fev = open_pair(reg, rs)
    ms = reg.test_members()
    join(reg, rs, lead, ms)
    ns = [m.display_name for m in ms]
    monkeypatch.setattr(rc, "propose", seat_by_name({LEAD: ns[:20], FOLLOW: ns[:20]}))
    run(bot.lock_run(reg, rs, lead, by="Jon"))
    bot.dms.clear()
    m = ms[0]
    assert rs.events[fev.key].seat_of(m) is not None
    run(bot.set_answer(reg, rs, rs.events[lead.key], m, "maybe", None, by="Jon", as_officer=True))
    assert rs.events[lead.key].seat_of(m) is None and rs.events[fev.key].seat_of(m) is None
    assert m.discord_id not in bot.dms


@pytest.mark.parametrize("surface", ["row_menu", "raid_set", "plain_text", "mcp"])
def test_every_officer_surface_records_tentative(w, surface):  # noqa: F811
    from oibot_gm import configops, inbox
    from oibot_gm.configops import ConfigOp

    ev = schedule_event(w.reg, w.rs)
    m = people(w.reg, 1, DPS)[0]
    h = as_user(w.c, OFFICER)
    if surface == "row_menu":  # the site's ⋮ / Answer for someone: the server's box, then its fp
        body = {"run": ev.key, "member": str(m.discord_id), "action": "tentative"}
        box = w.c.post("/api/admin/action", json={**body, "preview": True}, headers=h).json()["box"]
        assert box["sentences"][0] == f"{m.display_name} is marked Tentative for {rc.run_on(w.reg, ev)}."
        assert w.c.post("/api/admin/action", json={**body, "seen": box["fp"]}, headers=h).status_code == 200
    elif surface == "raid_set":  # /raid set's SetWizard records through the same verb
        run(inbox.do_member_action(w.bot, w.reg, w.rs, ev, m, "tentative", by="Jon", by_id=OFFICER))
    elif surface == "plain_text":
        run(configops.apply_async(w.reg, ConfigOp(op="run_answer", target=ev.key, member=m.display_name, value="tentative"), "Jon", True, bot=w.bot))
    else:  # MCP set_answer posts /api/run/{key}/set
        assert w.c.post(f"/api/run/{ev.key}/set", json={"member": str(m.discord_id), "status": "maybe"}, headers=h).status_code == 200
    assert w.rs.events[ev.key].signups[str(m.discord_id)].status == "maybe"



# ---------------------------------------------------------------- fix round 2

def test_the_sites_answer_box_tentative_for_someone_rostered_frees_the_seat_as_it_says(w):  # noqa: F811
    """The answer box always sends the row's own character and spec: that is an answer, not a Role switches press."""
    ev = schedule_event(w.reg, w.rs)
    joiners = base_eight(w.reg)
    join(w.reg, w.rs, ev, joiners)
    run(w.bot.lock_run(w.reg, w.rs, w.rs.events[ev.key], by="Jon"))
    w.bot.dms.clear()
    ev = w.rs.events[ev.key]
    m = next(j for j in joiners if ev.seat_of(j))
    notices = len(w.reg.members[m.discord_id].notices)
    h = as_user(w.c, OFFICER)
    body = {"run": ev.key, "member": str(m.discord_id), "action": "tentative", "character": m.main.label, "spec": m.main.spec}
    box = w.c.post("/api/admin/action", json={**body, "preview": True}, headers=h).json()["box"]
    assert box["sentences"][0] == f"{m.display_name} is marked Tentative and leaves the roster."
    r = w.c.post("/api/admin/action", json={**body, "seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ev = w.rs.events[ev.key]
    assert ev.seat_of(m) is None and ev.signups[str(m.discord_id)].status == "maybe", "what the box said happened"
    assert m.discord_id not in w.bot.dms and len(w.reg.members[m.discord_id].notices) == notices


def test_the_engine_asks_the_next_option_when_the_cheapest_swap_is_a_tentatives(reg, rs):
    reg.set_minimums("barrow_deeps", {"healer": {"min": 3}}, "t")
    bot = NightBot(reg, rs)
    ev = schedule_event(reg, rs)
    joiners = base_eight(reg)
    alt_owner = people(reg, 1, DPS)[0]
    reg.add_character(alt_owner.discord_id, alt_owner.display_name, "Altheal", "Priest", "Holy", None, False)
    joiners.append(reg.members[alt_owner.discord_id])
    join(reg, rs, ev, joiners)
    maybe = people(reg, 1, ("Priest", "Shadow"), off="Holy")[0]
    join(reg, rs, ev, [maybe], "maybe")
    ev = rs.events[ev.key]
    ns = [j.display_name for j in joiners]
    ev.layout = [ns[:5], ns[5:] + [maybe.display_name]]
    ev.placed_by[maybe.display_name] = 1
    rs.save(ev, "the whole board by hand (test)")
    run(bot.lock_run(reg, rs, rs.events[ev.key], by="Jon", fill=False))
    ev = rs.events[ev.key]
    assert len(ev.seated()) == 10 and ev.seat_of(maybe)[1].spec == "Shadow"
    plan = rc.role_plan(reg, rs, ev, swaps=True)
    healer = next(st for st in plan.seats if st.role == "healer")
    assert healer.options[0][0].discord_id == maybe.discord_id, "the tentative's offspec is the cheapest move"
    assert any(a.discord_id == alt_owner.discord_id for opt in healer.options for a in opt)
    batch = rc.fill_batch(reg, rs, ev, swaps=True)
    assert maybe.discord_id not in {a.discord_id for a in batch}
    assert alt_owner.discord_id in {a.discord_id for a in batch}, "the seat is still asked for, of its next option"
