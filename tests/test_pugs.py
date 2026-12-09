"""Pugs (Jon, 2026-12-08): someone from outside the guild answers a sheet they can see. Their first press asks class and
spec; their record is a normal Member whose planned main has rank 'pug' and reads as their Discord name. Pugs come
after every member when seats are given out, never collide with each other by label, and still apply like anyone new."""
from __future__ import annotations

import pytest

from conftest import join, open_test_run

from oibot_gm import consequences as cq
from oibot_gm import raidcycle as rc
from oibot_gm.registry import RegistryError

PUG_A = 480_000_000_000_000_001
PUG_B = 480_000_000_000_000_002


def test_a_pug_record_reads_as_their_discord_name(reg):
    m, c = reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    assert m.pug and m.rank == "pug"
    assert c.status == "planned" and c.is_main and c.name is None
    assert c.label == "Zed"
    assert reg.members[PUG_A].pug  # saved


def test_a_record_already_on_file_is_refused(reg):
    reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    with pytest.raises(RegistryError):
        reg.add_pug(PUG_A, "Zed", "Mage", "Fire")


def test_who_may_join_as_a_pug(reg):
    member = next(iter(reg.members))
    assert not reg.may_join_as_pug(member, officer=False)
    assert not reg.may_join_as_pug(PUG_A, officer=True)
    reg.config.member_role_ids = [42]
    assert not reg.may_join_as_pug(PUG_A, officer=False, role_ids=[42])
    assert reg.may_join_as_pug(PUG_A, officer=False, role_ids=[7])


def test_a_pug_still_applies_to_join_the_guild(reg):
    reg.config.recruitment.apply_first = True
    reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    assert reg.must_apply(PUG_A, officer=False)


def test_two_pugs_of_one_spec_stay_apart(reg, rs):
    ev = open_test_run(reg, rs)
    a, _ = reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    b, _ = reg.add_pug(PUG_B, "Yan", "Priest", "Holy")
    join(reg, rs, ev, [a, b])
    assert {s.character for s in ev.signups.values() if s.discord_id in (PUG_A, PUG_B)} == {"Zed", "Yan"}
    assert reg.character_of(PUG_B, "Yan")[0] is b
    players = {p.discord_id: p for p in rc.players_for(reg, ev)}
    assert players[PUG_A].rank == players[PUG_B].rank == "pug"


def test_pugs_queue_after_every_member(reg, rs):
    ev = open_test_run(reg, rs)
    pug, _ = reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    join(reg, rs, ev, [pug])  # the pug joined first
    members = [m for m in reg.members.values() if not m.pug and m.active()][:3]
    join(reg, rs, ev, members)
    order = [p.discord_id for p in sorted(rc.players_for(reg, ev), key=lambda p: p.pos)]
    assert len(order) == 4 and order[-1] == PUG_A


def test_a_pugs_seat_weight_is_below_every_member_rank(reg, rs):
    ev = open_test_run(reg, rs)
    pug, _ = reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    member = next(m for m in reg.members.values() if not m.pug and m.active())
    join(reg, rs, ev, [member, pug])
    players = rc.players_for(reg, ev)
    bonus = rc.seat_bonus(reg, rs, ev, players)
    by_uid = {p.discord_id: bonus[p.signup_name] for p in players}
    assert by_uid[PUG_A] < by_uid[member.discord_id]


def test_the_confirm_names_them_and_what_they_bring(reg, rs):
    ev = open_test_run(reg, rs)
    lines = cq.pug_join_consequence(reg, ev, "Zed", "Priest", "Holy", "in")
    assert lines[0].startswith("Zed joins ") and lines[0].endswith(" as Holy Priest.")
    assert len(lines) == 3


def test_an_accepted_pug_becomes_a_trial_member_and_keeps_their_record(reg, rs):
    reg.config.recruitment.open = True
    ev = open_test_run(reg, rs)
    pug, _ = reg.add_pug(PUG_A, "Zed", "Priest", "Holy")
    join(reg, rs, ev, [pug])
    reg.apply(PUG_A, "Zed", "Zedd", "Priest", "Holy", None, None, None, None, surname="Mourn")
    reg.decide(PUG_A, True, "Officer")
    m = reg.members[PUG_A]
    assert not m.pug and m.rank == "trial"
    assert m.main.label == "Zedd Mourn"
    assert str(PUG_A) in ev.signups  # the answer stays


# ---- the site: the Events page's first answer (POST /api/me/run/{key}/pug)
OUTSIDE = 480_000_000_000_000_009


def _client(reg, rs, monkeypatch):
    from fastapi.testclient import TestClient
    from test_member_events import MemberBot, member_client  # noqa: F401 — member_client sets the web env
    from test_member_inbox_web import person

    from oibot_gm.web import app as web

    class PugBot(MemberBot):
        def admit(self) -> None:  # the members, the officer and the owner, plus someone with no record at all
            from conftest import OFFICER_ROLE, OWNER, MemberDirectory
            from test_member_inbox_web import OFFICER

            people = {(1, OFFICER): person(OFFICER, OFFICER_ROLE), (1, OWNER): person(OWNER), (1, OUTSIDE): person(OUTSIDE)}
            for m in reg.members.values():
                people[(1, m.discord_id)] = person(m.discord_id)
            MemberDirectory(people).install(self, servers=(1,))

    member_client(reg, rs, monkeypatch)  # the env
    return TestClient(web.create_app(PugBot(reg, rs)))


def test_the_site_answers_as_a_pug_after_a_preview(reg, rs, monkeypatch):
    from test_member_events import start_in
    from test_member_inbox_web import as_user

    for rid in reg.profile.raids:
        reg.set_raid_overrides(rid, {"first_open": "2026-01-01T00:00"}, "t")
    ev = rc.open_run(reg, rs, "barrow_deeps", start_in(reg, 3), by="t")
    c = _client(reg, rs, monkeypatch)
    h = as_user(c, OUTSIDE)
    j = c.get(f"/api/me/event/{ev.key}", headers=h)
    assert j.status_code == 200, j.text
    assert j.json()["pug_ok"] is True
    p = c.post(f"/api/me/run/{ev.key}/pug", json={"status": "in", "cls": "Priest", "spec": "Holy", "preview": True}, headers=h)
    assert p.status_code == 200, p.text
    assert len(p.json()["sentences"]) == 3 and OUTSIDE not in reg.members
    w = c.post(f"/api/me/run/{ev.key}/pug", json={"status": "in", "cls": "Priest", "spec": "Holy"}, headers=h)
    assert w.status_code == 200, w.text
    assert reg.members[OUTSIDE].pug
    assert rs.events[ev.key].signups[str(OUTSIDE)].status == "in"
    again = c.post(f"/api/me/run/{ev.key}/pug", json={"status": "in", "cls": "Mage", "spec": "Fire"}, headers=h)
    assert again.status_code == 400
    assert c.get(f"/api/me/event/{ev.key}", headers=h).json()["pug_ok"] is False


def test_a_member_never_gets_the_pug_answer(reg, rs, monkeypatch):
    from test_member_events import start_in
    from test_member_inbox_web import as_user

    for rid in reg.profile.raids:
        reg.set_raid_overrides(rid, {"first_open": "2026-01-01T00:00"}, "t")
    ev = rc.open_run(reg, rs, "barrow_deeps", start_in(reg, 3), by="t")
    member = next(iter(reg.members))
    c = _client(reg, rs, monkeypatch)
    h = as_user(c, member)
    assert c.get(f"/api/me/event/{ev.key}", headers=h).json()["pug_ok"] is False
    r = c.post(f"/api/me/run/{ev.key}/pug", json={"status": "in", "cls": "Priest", "spec": "Holy"}, headers=h)
    assert r.status_code == 400
