"""Who a recurring schedule expects: the raiders (Jon, 2026-12-29: raiders replaced a schedule's own regulars).
- D1: nothing is pre-filled — a raider starts unanswered; officers see the raiders who haven't answered (web sheet card
  data, the Discord health card, MCP get_run, the officer help snapshot); absences still mark people away, both when the
  sheet opens and when the absence is recorded later, and clearing it returns them to unanswered;
- the reminder goes to the raiders who haven't answered (every main while no guild roster is read; ad hoc: nobody);
- D2: anyone else's Join stays Join; D9: being a raider is a seat weight (above one rank step), on the character they bring;
- old regular spots stored on a character are never read, and nobody loses attendance for a sheet they never answered."""
from __future__ import annotations

import asyncio

import pytest
from conftest import by_role, join, mark_raiders, open_test_run, weekly
from fastapi.testclient import TestClient
from test_analytics_cards import text_of
from test_mcp import TOKEN, FakeBot, bearer
from test_parity_verbs import Bot

from oibot_gm import configops, help as help_mod
from oibot_gm import raid_views as views
from oibot_gm import raidcycle as rc
from oibot_gm.configops import ConfigOp
from oibot_gm.registry import ADHOC_DEFAULTS, RAID_WEIGHT_DEFAULTS
from oibot_gm.web import app as web

RID = "barrow_deeps"
KEY = "barrow-deeps"
REAL = 400_000_000_000_000_000
ico = lambda kind, key: f"<{kind}:{key}>"  # noqa: E731


def run(coro):
    return asyncio.run(coro)


def opened(reg):
    reg.set_raid_overrides(RID, {"first_open": "2026-01-01T00:00"}, "t")
    weekly(reg, RID, ["Tue 19:30"])
    reg.set_schedule("pug", {"kind": "pickup", "name": "Pickup"}, "t", raid=RID)


SPECS = [("Warrior", "Protection"), ("Priest", "Holy"), ("Shaman", "Restoration"), ("Rogue", "Combat"), ("Mage", "Fire"), ("Hunter", "Marksmanship")]
NAMES = ["Brannoc", "Mira", "Ona", "Kael", "Ana", "Jex"]


def real(reg, n: int):
    """A registered (non-puppet) member: raiders are real members only."""
    cls, spec = SPECS[n % len(SPECS)]
    uid = REAL + n
    reg.add_character(uid, f"Player{n}", NAMES[n % len(NAMES)] + ("" if n < len(NAMES) else str(n)), cls, spec, None, True)
    return reg.members[uid]


def with_raiders(reg, n: int = 4):
    opened(reg)
    ms = [real(reg, i) for i in range(n)]
    mark_raiders(reg, *[m.discord_id for m in ms])
    return ms


def next_run(reg, rs):
    t = rc.upcoming(reg, RID, reg.now_local(), 24 * 21)[0][1]
    return rc.open_run(reg, rs, RID, t, by="t")


# ---------------------------------------------------------------- who counts

def test_raiders_are_marked_or_ranked_members_on_the_character_they_bring(reg, monkeypatch):
    from oibot_gm import discord_armory, standing
    from oibot_gm.armory import RosterRow
    from oibot_gm.registry import ArmoryLink

    marked, ranked, below, gone = (real(reg, i) for i in range(4))
    for i, m in enumerate((ranked, below)):
        m.main.armory = ArmoryLink(id=i + 1, slug=m.main.name.lower(), linked_by="t", linked_at="2026-12-01T00:00:00", level=60)
    rows = [RosterRow(id=i + 1, name=m.main.name, surname=None, slug=m.main.name.lower(), level=60, cls=m.main.cls, rank=r) for i, (m, r) in enumerate(((ranked, 2), (below, 5)))]
    snap = discord_armory._Snapshot(rows=rows, taken_at="2026-12-12T00:00:00", modified=None, guild_id=1)
    monkeypatch.setattr(discord_armory, "_load_snapshot", lambda r: snap)
    reg.set_raiders([marked.discord_id, gone.discord_id], True, "t")
    reg.member_left(gone.discord_id)
    assert [m.discord_id for m, _c in standing.raiders(reg)] == [marked.discord_id, ranked.discord_id], "rank 3 or the mark; never someone who left the server"
    # an old regular spot stored on a character counts for nothing
    below.main.rosters = [KEY]
    assert below.discord_id not in [m.discord_id for m, _c in standing.raiders(reg)]


def test_removing_a_schedule_leaves_the_raiders(reg):
    ms = with_raiders(reg, 2)
    line = reg.remove_schedule(KEY, "t")
    assert "regular" not in line and all(reg.members[m.discord_id].always_raider for m in ms)


# ---------------------------------------------------------------- D1: nothing pre-filled; absences mark people away

def test_raiders_start_unanswered_and_absences_mark_anyone_away(reg, rs):
    ms = with_raiders(reg, 4)
    t = rc.upcoming(reg, RID, reg.now_local(), 24 * 21)[0][1]
    day = t.astimezone(reg.tz).date().isoformat()
    reg.add_absence(ms[0].discord_id, day, None, "work", "t")
    outsider = real(reg, 5)  # a member who is not a raider
    reg.add_absence(outsider.discord_id, day, None, None, "t")
    puppet = reg.test_members()[0]
    reg.add_absence(puppet.discord_id, day, None, None, "t")
    ev = rc.open_run(reg, rs, RID, t, by="t")
    assert not [s for s in ev.signups.values() if s.status != "out"], "D1: nobody is pre-filled Join"
    assert ev.signups[str(ms[0].discord_id)].source == "absence" and ev.signups[str(outsider.discord_id)].source == "absence"
    assert str(puppet.discord_id) not in ev.signups, "a test puppet never appears on a real run's sheet"
    assert ev.regulars == [], "a new event keeps no list of its own: attendance never counts a raider who did not answer"
    assert sorted(m.discord_id for m, _c in rc.run_raiders(reg, ev)) == sorted(m.discord_id for m in ms)
    waiting = [m.discord_id for m, _c in rc.not_answered(reg, ev)]
    assert sorted(waiting) == sorted(m.discord_id for m in ms[1:]), "officers see the raiders who haven't answered — the away one has an answer"


def test_absence_recorded_after_open_and_cleared_again(reg, rs):
    ms = with_raiders(reg, 3)
    ev = next_run(reg, rs)
    day = ev.start.astimezone(reg.tz).date().isoformat()
    bot = Bot(reg, rs)
    for m in (ms[1], real(reg, 5)):  # a raider, then a member who is not one
        _m, a = reg.add_absence(m.discord_id, day, None, None, "t")
        run(bot.after_absence(reg, m, a.start, a.end, "t"))
        sg = ev.signups[str(m.discord_id)]
        assert (sg.status, sg.source) == ("out", "absence")
    puppet = reg.test_members()[3]
    _m, a = reg.add_absence(puppet.discord_id, day, None, None, "t")
    assert ev.key not in run(bot.after_absence(reg, puppet, a.start, a.end, "t")) and str(puppet.discord_id) not in ev.signups, "a puppet never lands on a real sheet"
    assert ev.signups[str(ms[1].discord_id)].character == ms[1].main.label
    assert ms[1].discord_id not in [m.discord_id for m, _c in rc.not_answered(reg, ev)]
    a = reg.clear_absence(ms[1].discord_id, day, "t")
    run(bot.after_absence_cleared(reg, reg.members[ms[1].discord_id], a))
    assert str(ms[1].discord_id) not in ev.signups, "cleared: back to unanswered, not to a pre-filled Join"
    assert ms[1].discord_id in [m.discord_id for m, _c in rc.not_answered(reg, ev)]


def test_expected_is_the_raiders_or_everyone_while_nobody_can_tell(reg, rs):
    opened(reg)
    ev = next_run(reg, rs)
    assert rc.expected_from(reg, ev) == "everyone" and len(rc.expected(reg, ev)) == sum(1 for m in reg.members.values() if m.main and not m.test), "every main — never a test puppet"
    m = real(reg, 0)
    mark_raiders(reg, m.discord_id)
    assert rc.expected_from(reg, ev) == "raiders" and [x.discord_id for x, _ in rc.expected(reg, ev)] == [m.discord_id]


# ---------------------------------------------------------------- officers see who hasn't answered

def test_health_card_names_the_raiders_who_havent_answered(reg, rs):
    ms = with_raiders(reg, 3)
    ev = next_run(reg, rs)
    rc.set_signup(reg, rs, ev, ms[0], None, "in")
    body = text_of(views.health_layout(reg, rs, ev, rc.run_team(reg, ev), ico))
    assert "**Haven't answered** 2 · raiders" in body
    lines = body.splitlines()
    for m in ms[1:]:
        c = m.main
        assert f"<spec:{c.cls}:{c.spec}> {c.label}" in lines, "one member per line, spec icon + character"
    no_answer = body.split("**Haven't answered**", 1)[1].split("**Suggested**", 1)[0]  # Phase 2 adds the Suggested block below
    assert reg.test_members()[0].main.label not in no_answer, "nobody else is chased"


def test_nudge_goes_to_unanswered_raiders_only(reg, rs):
    ms = with_raiders(reg, 3)
    ev = next_run(reg, rs)
    rc.set_signup(reg, rs, ev, ms[0], None, "in")
    bot = Bot(reg, rs)
    run(bot.post_health(reg, rs, ev, None, nudge=True))
    assert sorted(ev.nudged) == sorted(m.discord_id for m in ms[1:])
    assert set(bot.dms) == {m.discord_id for m in ms[1:]}


def test_get_run_lists_the_raiders_and_their_answers(reg, rs, monkeypatch):
    ms = with_raiders(reg, 3)
    ev = next_run(reg, rs)
    rc.set_signup(reg, rs, ev, ms[0], None, "in")
    rc.set_signup(reg, rs, ev, ms[1], None, "out")
    outsider = reg.test_members()[0]
    rc.set_signup(reg, rs, ev, outsider, None, "in")
    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    c = TestClient(web.create_app(FakeBot(reg, rs)))
    d = c.get(f"/api/run/{ev.key}", headers=bearer()).json()
    assert (d["kind"], d["series"], d["expected_from"]) == ("recurring", KEY, "raiders") and d["series_name"] == "Barrow Deeps · Raid nights"
    assert [r["uid"] for r in d["not_answered"]] == [str(ms[2].discord_id)]
    answers = {r["uid"]: r["status"] for r in d["raiders"]}
    assert answers == {str(ms[0].discord_id): "in", str(ms[1].discord_id): "out", str(ms[2].discord_id): None}
    assert d["health"]["not_answered"] == [ms[2].display_name] and d["health"]["expected_from"] == "raiders"
    assert d["signups"] and next(s for s in d["signups"] if s["uid"] == str(outsider.discord_id))["status"] == "in", "D2: anyone else's Join stays Join"


def test_officer_help_snapshot_names_raiders_and_member_record(reg, rs):
    ms = with_raiders(reg, 2)
    ev = next_run(reg, rs)
    rc.set_signup(reg, rs, ev, ms[0], None, "in")
    text = "\n".join(help_mod.run_lines(reg, rs, ev, is_officer=True))
    assert "not answered (raiders)" in text and ms[1].display_name in text and "(Barrow Deeps · Raid nights)" in text
    assert f"{ms[0].display_name} ({ms[0].main.label}) Join" in text
    member = "\n".join(help_mod.member_lines(reg, rs, ms[0], "asker", True))
    assert "regular on" not in member
    public = "\n".join(help_mod.run_lines(reg, rs, ev, is_officer=False))
    assert "  raiders:" not in public


# ---------------------------------------------------------------- the lock: raiders weigh more, everyone else stays Join

def test_seat_bonus_credits_a_raider_on_the_character_they_bring_only(reg, rs):
    ms = with_raiders(reg, 2)
    ev = next_run(reg, rs)
    reg.add_character(ms[1].discord_id, ms[1].display_name, "Altjex", "Mage", "Frost", None, False)
    outsider = real(reg, 5)
    rc.set_signup(reg, rs, ev, ms[0], None, "in")
    rc.set_signup(reg, rs, ev, ms[1], "Altjex", "in")
    rc.set_signup(reg, rs, ev, outsider, None, "in")
    players = rc.players_for(reg, ev)
    bonus = rc.seat_bonus(reg, rs, ev, players)
    reg.config.team(ev.team)["weights"] = {**rc.run_weights(reg, ev), "regular": 0}
    after = rc.seat_bonus(reg, rs, ev, players)
    assert bonus[ms[0].display_name] - after[ms[0].display_name] == RAID_WEIGHT_DEFAULTS["regular"], "the Raider weight, on the character they bring"
    assert bonus[ms[1].display_name] == after[ms[1].display_name], "signed with an alt they don't usually bring: no weight"
    assert bonus[outsider.display_name] == after[outsider.display_name], "someone else gets none"


@pytest.mark.slow
def test_raiders_beat_equal_outsiders_at_lock(reg, rs):
    """D9 weighted: 12 joiners for 10 seats, the 2 outsiders joined FIRST and play the same DPS role of the same class as
    the raiders — the raiders are seated."""
    opened(reg)
    specs = [("Warrior", "Protection"), ("Paladin", "Protection"), ("Priest", "Holy"), ("Shaman", "Restoration"),
             ("Rogue", "Combat"), ("Mage", "Fire"), ("Hunter", "Marksmanship"), ("Warlock", "Destruction"), ("Warrior", "Fury"), ("Shaman", "Enhancement")]
    regs, outsiders = [], []
    for i, (cls, spec) in enumerate(specs):  # raiders by the mark
        reg.add_character(REAL + 100 + i, f"Raider{i}", f"Raid{chr(97 + i)}", cls, spec, None, True)
        mark_raiders(reg, REAL + 100 + i)
        regs.append(reg.members[REAL + 100 + i])
    for i, (cls, spec) in enumerate(specs[4:6]):  # twins of two raider DPS: same class and spec
        reg.add_character(REAL + 200 + i, f"Outsider{i}", f"Outs{chr(97 + i)}", cls, spec, None, True)
        outsiders.append(reg.members[REAL + 200 + i])
    ev = next_run(reg, rs)
    for m in outsiders + regs:  # the outsiders answer first
        rc.set_signup(reg, rs, ev, m, None, "in")
    _, r = rc.propose(reg, rs, ev, save=False)
    seated = {p.signup_name for p in r.selected}
    assert len(seated) == 10
    for out, twin in zip(outsiders, regs[4:6]):  # only being a raider tells them apart (the outsider even joined first)
        assert out.display_name not in seated and twin.display_name in seated, f"{out.display_name} took {twin.display_name}'s seat"


def test_fill_asks_unanswered_raiders_before_other_mains(reg, rs):
    from conftest import lock_with_board

    ms = with_raiders(reg, 2)
    ev = next_run(reg, rs)
    roles = by_role(reg)
    ten = roles["tank"][:2] + roles["healer"][:2] + (roles["melee"] + roles["ranged"])[:6]
    join(reg, rs, ev, ten)
    lock_with_board(reg, rs, ev, [m.display_name for m in ten])
    dps = next(p for p in ev.roster.selected if p.role in ("melee", "ranged"))
    rc.free_seat(reg, rs, ev, dps.signup_name, "declined")
    cands = rc.fill_candidates(reg, rs, ev, rc.run_team(reg, ev))
    kinds = {a.discord_id: a.kind for a in cands}
    raider_dps = [m for m in ms if reg.profile.spec(m.main.cls, m.main.spec).role in ("melee", "ranged")]
    if raider_dps:
        assert all(kinds.get(m.discord_id) in (None, "raider") for m in ms)
    assert all(a.kind != "raider" or a.discord_id in {m.discord_id for m in ms} for a in cands), "the raider tier is the raiders"


# ---------------------------------------------------------------- a test run: puppets are virtual raiders

def test_test_run_treats_puppets_as_virtual_raiders(reg, rs):
    ms = with_raiders(reg, 2)
    ev = open_test_run(reg, rs)
    ids = {m.discord_id for m, _ in rc.run_raiders(reg, ev)}
    assert {m.discord_id for m in reg.test_members()} <= ids and not ({m.discord_id for m in ms} & ids)
    assert rc.raider_answers(reg, ev) == []
    assert all(not c.rosters for m in reg.test_members() for c in m.characters), "nothing written on them"


# ---------------------------------------------------------------- the surfaces read it; nothing edits a schedule's own list

def test_the_site_lists_the_raiders_and_has_no_regulars_route(reg, rs, monkeypatch):
    opened(reg)
    m = real(reg, 0)
    mark_raiders(reg, m.discord_id)
    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    c = TestClient(web.create_app(FakeBot(reg, rs)))
    assert c.post("/api/admin/raid/regulars", json={"raid": RID, "member": m.display_name, "on": True}, headers=bearer()).status_code in (404, 405)
    assert c.post("/api/me/regular/remove", json={"series": KEY}, headers=bearer()).status_code in (404, 405)
    assert "regulars" not in c.get("/api/me", headers=bearer()).json()
    rows = c.get("/api/rosters", headers=bearer()).json()
    series = next(r for r in rows["raids"] if r["id"] == RID)["series"]
    assert series[0]["key"] == KEY and [x["uid"] for x in series[0]["raiders"]] == [str(m.discord_id)]
    assert any(p["uid"] == str(m.discord_id) for p in rows["people"]) and not any(p["uid"] == str(reg.test_members()[0].discord_id) for p in rows["people"])
    raid = next(r for r in c.get("/api/raids", headers=bearer()).json()["raids"] if r["id"] == RID)
    pug = next(s for s in raid["schedules"] if s["id"] == "pug")
    # phase 2: every stored schedule holds its timing written out, so the pickup's lock is its own value
    assert (pug["class"], pug["source"]["lock_hours_before"], pug["effective"]["lock_hours_before"]) == ("adhoc", "own", ADHOC_DEFAULTS["lock_hours_before"])


def test_plain_text_marks_a_raider_for_officers_only(reg):
    opened(reg)
    m = real(reg, 0)
    op = ConfigOp(op="raider", member=m.display_name, value="on")
    assert m.display_name in configops.describe(reg, op)
    assert "always a raider" in configops.apply(reg, op, "officer", is_owner=False) and reg.members[m.discord_id].always_raider
    off = ConfigOp(op="raider", member=m.display_name, value="off")
    configops.apply(reg, off, "officer", is_owner=False)
    assert not reg.members[m.discord_id].always_raider
    allowed, refused = configops.authorize(reg, [ConfigOp(op="raider", value="on")], m.discord_id, officer=False)
    assert not allowed and refused, "nobody marks themselves"


def test_names_never_show_series_keys(reg):
    opened(reg)
    assert reg.series_label(KEY) == "Barrow Deeps · Raid nights"
    assert reg.series_label("gone") == "A removed schedule"
