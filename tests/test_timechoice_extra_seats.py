"""Officers slot a member's main, alt or both on a choice of times (the owner, 2026-12-19: "players should just sign
up and it'll be at the officers liberty to slot main or alt or both"): the member answers with one character, an
officer adds another of their characters on another held time (tc.add_seat)."""
from datetime import timedelta

import pytest

from oibot_gm import timechoice as tc
from oibot_gm.registry import Registry, RegistryError

from conftest import GUILD  # noqa: I001


@pytest.fixture
def cs(store) -> tc.ChoiceStore:
    return tc.ChoiceStore(store, GUILD)


def starts(reg: Registry, n: int = 3, gap_hours: float = 24):
    base = (reg.now_local() + timedelta(days=3)).replace(hour=19, minute=30, second=0, microsecond=0)
    return [base + timedelta(hours=gap_hours * i) for i in range(n)]


def with_alt(reg: Registry, m, name: str = "Altbo"):
    cls = next(c for c in reg.profile.classes if c != m.main.cls)
    spec = next(iter(reg.profile.classes[cls]))
    reg.add_character(m.discord_id, m.display_name, name, cls, spec, None, False)
    return next(x for x in reg.members[m.discord_id].active() if x.label == name)


def setup(reg, cs, gap_hours: float = 24):
    c = tc.create(reg, cs, "barrow_deeps", starts(reg, 3, gap_hours), None, "t")
    t1, t2, t3 = (t.id for t in c.times)
    ms = reg.test_members()[:12]
    for m in ms:
        tc.set_answer(reg, cs, c, m, None, [t1, t2])
    tc.set_held(reg, cs, c, [t1, t2], "t")
    return c, (t1, t2, t3), ms


def test_an_officer_adds_an_alt_on_another_time(reg: Registry, cs):
    c, (t1, t2, t3), ms = setup(reg, cs)
    bo = ms[0]
    alt = with_alt(reg, bo)
    tc.move(reg, cs, c, bo.discord_id, t1, "t")
    seat = tc.add_seat(reg, cs, c, bo.discord_id, alt.label, t2, "t")
    assert seat == f"{bo.discord_id}+{alt.label}" and c.plan[seat] == t2 and c.plan[str(bo.discord_id)] == t1
    with pytest.raises(RegistryError, match="already plays"):  # one character per person on one time
        tc.move(reg, cs, c, seat, t1, "t")
    with pytest.raises(RegistryError, match="already on the plan"):
        tc.add_seat(reg, cs, c, bo.discord_id, alt.label, t1, "t")
    with pytest.raises(RegistryError, match="already on the plan"):  # their own answer's character
        tc.add_seat(reg, cs, c, bo.discord_id, bo.main.label, t2, "t")
    with pytest.raises(RegistryError, match="no character named"):
        tc.add_seat(reg, cs, c, bo.discord_id, "Nobody", t2, "t")
    with pytest.raises(RegistryError, match="hold first"):
        tc.add_seat(reg, cs, c, ms[1].discord_id, with_alt(reg, ms[1], "Altcy").label, t3, "t")
    v = tc.view(reg, c)
    row2 = next(r for r in v["times"] if r["id"] == t2)
    mine = next(p for p in row2["placed"] if p["uid"] == seat)
    assert mine["extra"] and mine["member"] == str(bo.discord_id) and mine["character"] == alt.label and mine["by_hand"]
    assert any(p["uid"] == seat for g in row2["groups"] for p in g)
    assert [p["uid"] for p in v["extras"]] == [seat] and v["overlaps"] == []
    assert all(p["uid"] != seat for p in v["people"])  # the Answers and Not placed lists stay one row per person
    # Auto-fill keeps the extra seat and never puts its person's own seat on that time
    tc.move(reg, cs, c, bo.discord_id, "", "t")
    tc.auto_fill(reg, cs, c, "t")
    assert c.plan[seat] == t2 and c.plan.get(str(bo.discord_id)) in (t1, None)
    # Not placed takes the extra seat off the plan for good
    tc.move(reg, cs, c, seat, "", "t")
    assert seat not in c.plan and seat not in c.extras
    again = tc.ChoiceStore(reg.store, GUILD).choices[c.key]
    assert seat not in again.extras


def test_their_own_answer_on_that_character_drops_the_extra(reg: Registry, cs):
    c, (t1, t2, _), ms = setup(reg, cs)
    bo = ms[0]
    alt = with_alt(reg, bo)
    seat = tc.add_seat(reg, cs, c, bo.discord_id, alt.label, t2, "t")
    tc.set_answer(reg, cs, c, reg.members[bo.discord_id], alt.label, [t1, t2])
    assert seat not in c.extras and seat not in c.plan


def test_seat_as_changes_what_an_extra_seat_comes_as(reg: Registry, cs):
    c, (_, t2, _), ms = setup(reg, cs)
    bo = ms[0]
    a1, a2 = with_alt(reg, bo, "Altone"), with_alt(reg, bo, "Alttwo")
    seat = tc.add_seat(reg, cs, c, bo.discord_id, a1.label, t2, "t")
    where = tc._seat(c, seat)
    new = tc.seat_as(reg, cs, c, seat, a2.label, None, "t")
    assert new == f"{bo.discord_id}+{a2.label}" and seat not in c.extras and tc._seat(c, new) == where
    with pytest.raises(RegistryError, match="already on the plan"):
        tc.seat_as(reg, cs, c, new, bo.main.label, None, "t")


def test_overlapping_seats_warn_and_are_allowed(reg: Registry, cs):
    c, (t1, t2, _), ms = setup(reg, cs, gap_hours=1)  # 1 h apart, the raid runs 3 h
    bo = ms[0]
    alt = with_alt(reg, bo)
    tc.move(reg, cs, c, bo.discord_id, t1, "t")
    tc.add_seat(reg, cs, c, bo.discord_id, alt.label, t2, "t")
    w = tc.view(reg, c)["overlaps"]
    assert w == [f"{bo.display_name} plays {reg.local12(c.time(t1).starts_at)} and {reg.local12(c.time(t2).starts_at)}, and those times overlap."]


def test_confirm_joins_each_seat_to_its_own_event(reg: Registry, rs, monkeypatch):
    from fastapi.testclient import TestClient

    from oibot_gm.web import app as web
    from test_member_inbox_web import WebNightBot
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    bot = WebNightBot(reg, rs)
    reg.config.signup_channel_id = bot.signup.id
    client = TestClient(web.create_app(bot))
    h = bearer()
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 2)]
    key = client.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    v = client.get(f"/api/times/{key}", headers=h).json()
    t1, t2 = (t["id"] for t in v["times"])
    ms = reg.test_members()[:10]
    for m in ms:
        client.post(f"/api/times/{key}/answer", json={"member": str(m.discord_id), "times": [t1, t2]}, headers=h)
    client.post(f"/api/times/{key}/held", json={"held": [t1, t2]}, headers=h)
    bo = ms[0]
    alt = with_alt(reg, bo)
    client.post(f"/api/times/{key}/move", json={"uid": str(bo.discord_id), "to": t1}, headers=h)
    r = client.post(f"/api/times/{key}/seat", json={"uid": str(bo.discord_id), "character": alt.label, "time": t1}, headers=h)
    assert r.status_code == 400 and "already plays" in r.json()["error"]
    r = client.post(f"/api/times/{key}/seat", json={"uid": str(bo.discord_id), "character": alt.label, "time": t2}, headers=h)
    assert r.status_code == 200, r.text
    seat = f"{bo.discord_id}+{alt.label}"
    assert any(p["uid"] == seat for p in r.json()["view"]["extras"])
    spec2 = next((s for s in reg.profile.classes[alt.cls] if s != alt.spec), alt.spec)
    r = client.post(f"/api/times/{key}/seat-as", json={"seat": seat, "character": alt.label, "spec": spec2}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/times/{key}/move", json={"uid": seat, "to": t2, "group": 1}, headers=h)
    assert r.status_code == 200, r.text
    client.post(f"/api/times/{key}/fill", json={}, headers=h)
    box = client.post(f"/api/times/{key}/confirm", json={"preview": True}, headers=h).json()["box"]
    r = client.post(f"/api/times/{key}/confirm", json={"seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ch = tc.ChoiceStore(reg.store, GUILD).choices[key]
    e1, e2 = rs.events[ch.events[t1]], rs.events[ch.events[t2]]
    u = str(bo.discord_id)
    assert e1.signups[u].character == bo.main.label and e1.signups[u].status == "in"
    assert e2.signups[u].character == alt.label and e2.signups[u].status == "in" and e2.signups[u].spec == spec2
    assert any(e2.signups[u].display_name in g for g in (e2.layout or []))  # the extra seat's group is on the board
    assert any(n["kind"] == "times" and n["text"].endswith(f"as {alt.label}.") for n in reg.members[bo.discord_id].notices)
