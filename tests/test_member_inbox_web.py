"""The member inbox and the officers' on-behalf routes over HTTP (web/api_me.py, design §5.40): GET /api/me's asks and
notices, a member's own answers (POST /api/me/run/{key}/answer|out, /api/me/fill/{key}, /api/me/ask/{id}) through the
SAME RaidMixin verbs as the sheet and the DM cards, member vs officer, an ask answered after its seat was freed (refused
from one place), two devices (last press wins, each reply the receipt of the state then), the on-behalf list and its rev
(GET /api/admin/actions, POST /api/admin/action), the MCP tool shapes and the run_answer re-check at apply."""
from __future__ import annotations

import asyncio
import json
import time
import types

import httpx
import pytest
from conftest import OFFICER_ROLE, OWNER, MemberDirectory, by_role, join, lock_with_board, open_test_run
from fastapi.testclient import TestClient
from itsdangerous import URLSafeSerializer
from test_raid_night import NightBot

from oibot_gm import configops
from oibot_gm import mcp_server as ms
from oibot_gm import raidcycle as rc
from oibot_gm.configops import ConfigOp
from oibot_gm.registry import RegistryError
from oibot_gm.web import app as web

TOKEN = "a" * 64
SECRET = "s" * 40
OFFICER = 300_000_000_000_000_005
OUTSIDER = 300_000_000_000_000_009


def person(uid, *roles):
    return types.SimpleNamespace(id=uid, display_name=f"u{str(uid)[-2:]}", roles=[types.SimpleNamespace(id=r) for r in roles])


class WebNightBot(NightBot):
    """The real RaidMixin verbs (NightBot: DM cards that can be edited) behind the real web app, with a member directory:
    the puppets and an officer are in the server; OUTSIDER is not."""

    def __init__(self, reg, rs):
        super().__init__(reg, rs)
        self.admit()

    def admit(self) -> None:
        reg = self.reg if hasattr(self, "reg") else next(iter(self.registries.ordered()))
        people = {(1, OFFICER): person(OFFICER, OFFICER_ROLE), (1, OWNER): person(OWNER)}
        for m in reg.test_members():
            people[(1, m.discord_id)] = person(m.discord_id)
        MemberDirectory(people).install(self, servers=(1,))

    def officiates(self, member, guild):
        return any(r.id == OFFICER_ROLE for r in getattr(member, "roles", []))


@pytest.fixture
def w(reg, rs, monkeypatch):
    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.setenv("OIBOT_WEB_SECRET", SECRET)
    monkeypatch.setenv("OIBOT_WEB_URL", "http://127.0.0.1:8788")
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    monkeypatch.delenv("OIBOT_WEB_SESSION_EPOCH", raising=False)
    bot = WebNightBot(reg, rs)
    return types.SimpleNamespace(bot=bot, c=TestClient(web.create_app(bot)), reg=reg, rs=rs)


def as_user(c, uid) -> dict:
    c.cookies.clear()
    c.cookies.set(web.COOKIE, URLSafeSerializer(SECRET, salt="session").dumps({"uid": str(uid), "name": "x", "iat": time.time()}))
    return {"X-Requested-With": "oibot"}


def locked_with_asks(reg, rs, n=10):
    ev = open_test_run(reg, rs)
    pool = reg.test_members()[:n]
    join(reg, rs, ev, pool)
    lock_with_board(reg, rs, ev, [m.display_name for m in pool])
    for m in pool:
        reg.add_placement_ask(m.discord_id, ev.team, m.main.label, "lock")
    return ev, pool


# ---------------------------------------------------------------- GET /api/me: asks and notices

def test_me_lists_my_asks_and_notices_and_marks_them_read(w):
    ev, pool = locked_with_asks(w.reg, w.rs)
    m = pool[0]
    w.reg.notify(m.discord_id, "released", "Something happened.", run=ev.key)
    h = as_user(w.c, m.discord_id)
    d = w.c.get("/api/me", headers=h).json()
    (a,) = d["asks"]
    assert a["kind"] == "confirm" and a["run"] == ev.key and a["group"]["members"] and a["deadline"]
    assert [n["text"] for n in d["notices"]] == ["Something happened."] and not d["notices"][0]["read"]
    assert d["dm_sentence"].startswith("With DMs on")
    (row,) = [s for s in d["sheets"] if s["key"] == ev.key]
    assert row["may_cant"] and not row["may_answer"] and "rostered" in row["receipt"]
    r = w.c.post("/api/me/notices/read", json={}, headers=h)
    assert r.status_code == 200 and all(n["read"] for n in r.json()["notices"])


# ---------------------------------------------------------------- my own answers, through the sheet's verbs

def test_meta_carries_the_one_dm_sentence_each_way(w):
    """Design B2: the DM toggle's sentence comes from /api/meta (the same constants /me view and /me dms print)."""
    from oibot_gm import inbox

    m = w.reg.test_members()[0]
    d = w.c.get("/api/meta", headers=as_user(w.c, m.discord_id)).json()
    assert d["dm_sentences"] == {"on": inbox.DM_ON_SENTENCE, "off": inbox.DM_OFF_SENTENCE}


def test_member_answers_their_own_sheet_and_gets_the_receipt(w):
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    h = as_user(w.c, m.discord_id)
    r = w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "in"}, headers=h)
    assert r.status_code == 200, r.text
    assert "joined" in r.json()["message"] and ev.signups[str(m.discord_id)].status == "in"
    assert not w.reg.notices(m.discord_id), "my own answer is no notice"
    assert w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "perhaps"}, headers=h).status_code == 400


def test_two_devices_last_press_wins_and_each_reply_is_the_state_then(w):
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    h = as_user(w.c, m.discord_id)
    a = w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "in"}, headers=h).json()["message"]
    b = w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "sub"}, headers=h).json()["message"]
    assert "joined" in a and "Bench" in b and ev.signups[str(m.discord_id)].status == "sub"


def test_my_join_after_lock_is_refused_and_cant_make_it_frees_my_seat(w):
    ev, pool = locked_with_asks(w.reg, w.rs)
    m = pool[1]
    h = as_user(w.c, m.discord_id)
    r = w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "in"}, headers=h)
    assert r.status_code == 400 and r.json()["error"] == rc.LOCKED_JOIN
    r = w.c.post(f"/api/me/run/{ev.key}/out", json={"note": "flight delayed"}, headers=h)
    assert r.status_code == 200, r.text
    assert not ev.seat_of(m) and ev.callouts[-1].note == "flight delayed" and ev.callouts[-1].display_name == m.display_name
    assert not w.reg.notices(m.discord_id) or all("recorded that you" not in n["text"] for n in w.reg.notices(m.discord_id)), "their own callout is not 'for them'"


def test_confirm_on_the_site_and_a_second_answer_is_refused_from_one_place(w):
    ev, pool = locked_with_asks(w.reg, w.rs)
    m = pool[2]
    h = as_user(w.c, m.discord_id)
    r = w.c.post(f"/api/me/ask/{ev.key}", json={"answer": "yes"}, headers=h)
    assert r.status_code == 200 and "confirmed" in r.json()["message"]
    r = w.c.post(f"/api/me/ask/{ev.key}", json={"answer": "no"}, headers=h)
    assert r.status_code == 400 and r.json()["error"].startswith("Already answered (yes")


def test_a_web_ask_answered_after_the_seat_was_freed_is_refused(w):
    ev, pool = locked_with_asks(w.reg, w.rs)
    m = pool[3]
    rc.free_seat(w.reg, w.rs, ev, m, "board")  # an officer's board edit took the seat meanwhile
    h = as_user(w.c, m.discord_id)
    r = w.c.post(f"/api/me/ask/{ev.key}", json={"answer": "yes"}, headers=h)
    assert r.status_code == 400 and "the seat was released" in r.json()["error"]
    assert not ev.seat_of(m), "a late yes never seats them again"
    assert not [a for a in w.c.get("/api/me", headers=h).json()["asks"] if a["kind"] == "confirm"]


def test_my_fill_ask_on_the_site(w):
    w.reg.seed_test_members(24, "t")
    w.bot.admit()  # the new puppets are in the server too
    ev = open_test_run(w.reg, w.rs)
    roles = by_role(w.reg)
    seated = roles["tank"][:2] + roles["healer"][:3] + (roles["melee"] + roles["ranged"])[:5]
    join(w.reg, w.rs, ev, seated)
    lock_with_board(w.reg, w.rs, ev, [m.display_name for m in seated])
    rc.free_seat(w.reg, w.rs, ev, seated[0], "declined")
    team = rc.run_team(w.reg, ev)
    first = rc.fill_batch(w.reg, w.rs, ev, team)[0]
    w.reg.members[first.discord_id].dm_opt_out = True
    asyncio.run(w.bot.run_fill(w.reg, w.rs, ev, team, by="t"))
    h = as_user(w.c, first.discord_id)
    (a,) = [x for x in w.c.get("/api/me", headers=h).json()["asks"] if x["kind"] in ("fill", "swap")]
    assert a["channel"] == "web"
    r = w.c.post(f"/api/me/fill/{ev.key}", json={"answer": "yes"}, headers=h)
    assert r.status_code == 200, r.text
    assert ev.seat_of(w.reg.members[first.discord_id])
    r = w.c.post(f"/api/me/fill/{ev.key}", json={"answer": "yes"}, headers=h)
    assert r.status_code == 400, "nothing open any more"


def test_member_routes_need_a_registered_member_and_officer_routes_an_officer(w):
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    h = as_user(w.c, OFFICER)
    assert w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "in"}, headers=h).status_code == 400, "not registered"
    h = as_user(w.c, m.discord_id)
    assert w.c.get(f"/api/admin/actions?run={ev.key}&member={m.discord_id}", headers=h).status_code == 403
    assert w.c.post("/api/admin/action", json={"run": ev.key, "member": str(m.discord_id), "action": "join"}, headers=h).status_code == 403
    assert w.c.get(f"/api/admin/inbox?member={m.discord_id}", headers=h).status_code == 403


# ---------------------------------------------------------------- officers on behalf

def test_officer_actions_list_and_record_with_rev(w):
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    h = as_user(w.c, OFFICER)
    d = w.c.get(f"/api/admin/actions?run={ev.key}&member={m.discord_id}", headers=h).json()
    assert [a["key"] for a in d["actions"]] == ["callout", "join", "tentative", "bench", "no_thanks"] and d["now"] == "no answer yet"
    assert all(a["consequence"] for a in d["actions"])
    join(w.reg, w.rs, ev, [m], "sub")  # the member answers while the officer's menu is open
    r = w.c.post("/api/admin/action", json={"run": ev.key, "member": str(m.discord_id), "action": "join", "rev": d["rev"]}, headers=h)
    assert r.status_code == 409 and "is now Bench" in r.json()["error"] and ev.signups[str(m.discord_id)].status == "sub"
    d = w.c.get(f"/api/admin/actions?run={ev.key}&member={m.discord_id}", headers=h).json()
    r = w.c.post("/api/admin/action", json={"run": ev.key, "member": str(m.discord_id), "action": "callout", "note": "told me on vent", "rev": d["rev"]}, headers=h)
    assert r.status_code == 200, r.text
    assert ev.signups[str(m.discord_id)].status == "out" and ev.callouts[-1].note == "told me on vent"
    assert any("recorded that you can't make it" in n["text"] for n in w.reg.notices(m.discord_id))
    inbox_d = w.c.get(f"/api/admin/inbox?member={m.discord_id}", headers=h).json()
    assert inbox_d["notices"] and inbox_d["asks"] == []


def test_pin_route_refreshes_the_sheet_footer(w, monkeypatch):
    """Regression: POST /api/run/{key}/pin (also MCP `pin`) saved the pin without re-rendering the Discord sheet, so its
    'Pinned: N' footer went stale; it is inbox.pin_member now."""
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    join(w.reg, w.rs, ev, [m])
    got = []

    async def refresh_sheet(reg, e):
        got.append(rc.pin_counts(e))
    monkeypatch.setattr(w.bot, "refresh_sheet", refresh_sheet)
    h = as_user(w.c, OFFICER)
    r = w.c.post(f"/api/run/{ev.key}/pin", json={"member": m.display_name, "pin": "in"}, headers=h)
    assert r.status_code == 200 and r.json()["message"] == f"{m.display_name}: pinned in", r.text
    assert got == ["Pinned: 1"]
    r = w.c.post(f"/api/run/{ev.key}/pin", json={"member": m.display_name, "pin": None}, headers=h)
    assert r.status_code == 200 and got[-1] == "" and str(m.discord_id) not in ev.pins


def test_officer_actions_on_their_own_record_promise_no_notice(w):
    """The consequence sentence the site prints is truthful when the officer is the member (their own answer)."""
    ev = open_test_run(w.reg, w.rs)
    h = as_user(w.c, OFFICER)
    w.reg.add_character(OFFICER, "Officer", "Offichar", "Priest", "Holy", None, True)
    w.reg.config.rosters[-1]["test_by"] = OFFICER  # the officer is this test run's tester: on its side of the bench
    d = w.c.get(f"/api/admin/actions?run={ev.key}&member={OFFICER}", headers=h).json()
    assert d["actions"] and all("notice on their Me page" not in a["consequence"] for a in d["actions"]), d


def test_officer_confirms_for_a_member_and_their_dm_card_is_edited(w):
    ev, pool = locked_with_asks(w.reg, w.rs)
    m = pool[4]
    h = as_user(w.c, OFFICER)
    r = w.c.post("/api/admin/action", json={"run": ev.key, "member": str(m.discord_id), "action": "confirm_yes"}, headers=h)
    assert r.status_code == 200, r.text
    ask = next(a for a in w.reg.members[m.discord_id].placement_asks if a["roster"] == ev.team)
    assert ask["answer"] == "yes"
    assert any("confirmed your seat" in n["text"] for n in w.reg.notices(m.discord_id))


# ---------------------------------------------------------------- MCP: set_answer's callout flag, member_inbox

@pytest.fixture
def mocked():
    calls: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read() or b"{}") if request.method != "GET" else dict(request.url.params)
        calls.append((request.method, request.url.path, body))
        return httpx.Response(200, json={"message": "ok", "asks": [], "notices": []})

    ms.use(ms.Api(url="http://bot", token=TOKEN, transport=httpx.MockTransport(handler)))
    yield calls
    ms.use(None)


def test_mcp_set_answer_callout_flag_and_member_inbox(mocked):
    ms.set_answer("r1", "Kestrel", "out")
    ms.set_answer("r1", "Kestrel", "out", callout=False)
    ms.set_answer("r1", "Kestrel", "out", note="flight")
    bodies = [b for _m, p, b in mocked if p == "/api/run/r1/set"]
    assert bodies[0].get("callout") is True, "out defaults to Can't make it (a callout)"
    assert "callout" not in bodies[1], "callout=False is a plain No thanks"
    assert bodies[2].get("note") == "flight" and bodies[2].get("callout") is True
    with pytest.raises(Exception, match="callout"):
        ms.set_answer("r1", "Kestrel", "out", callout=False, note="x")
    ms.member_inbox("Kestrel")
    assert mocked[-1] == ("GET", "/api/admin/inbox", {"member": "Kestrel"})


# ---------------------------------------------------------------- run_answer re-checks the lock at apply (B1)

def test_plain_run_answer_rechecks_the_lock_at_apply(w):
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    op = ConfigOp(op="run_answer", target=ev.key, member=m.display_name, value="in")
    lock_with_board(w.reg, w.rs, ev, [])  # previewed while open, Applied after the lock
    with pytest.raises(RegistryError, match="locked"):
        asyncio.run(configops.apply_async(w.reg, op, m.display_name, is_owner=False, bot=w.bot, by_id=m.discord_id))
    assert str(m.discord_id) not in ev.signups or ev.signups[str(m.discord_id)].status != "in"


# ---------------------------------------------------------------- B x C: Join while away keeps its sentence

def test_join_while_away_keeps_its_sentence_on_the_sheet_button_and_the_me_page(w):
    """Regression (merge of the inbox and people builds): apply_signup and the Me page swap set_answer's line for the
    receipt on an open sheet, which dropped join_while_away's note — a bare 'I'm back' button with no reason. The receipt
    carries it now."""
    ev = open_test_run(w.reg, w.rs)
    m, other = w.reg.test_members()[:2]
    day = rc.run_day(w.reg, ev)
    for x in (m, other):
        w.reg.add_absence(x.discord_id, day, None, None, x.display_name)
    h = as_user(w.c, m.discord_id)
    msg = w.c.post(f"/api/me/run/{ev.key}/answer", json={"status": "in"}, headers=h).json()["message"]
    assert "joined" in msg and "marked away" in msg and "still stands" in msg, msg

    class Resp:
        def is_done(self):
            return True

    class Followup:
        def __init__(self):
            self.sent = []

        async def send(self, content=None, **kw):
            self.sent.append((content, kw))

    itx = types.SimpleNamespace(response=Resp(), followup=Followup())
    asyncio.run(w.bot.apply_signup(itx, w.reg, w.rs, ev, other, None, "in"))
    (content, kw), = itx.followup.sent
    assert "marked away" in content and "still stands" in content and kw.get("view") is not None, "the I'm back button says why it is there"
    assert "marked away" not in rc.answer_receipt(w.reg, ev, w.reg.test_members()[2]), "no note for someone not away"


def test_the_sheet_join_offers_another_spec_and_records_any_spec_of_the_class(w):
    """The owner, 2026-11-28: a Join's receipt carries Play another spec, and the pick may be a spec the character
    never registered. The receipt names it, and no second button follows a pick."""
    ev = open_test_run(w.reg, w.rs)
    m = w.reg.test_members()[0]
    c = m.main
    spec = next(sp for sp in w.reg.profile.classes[c.cls] if sp not in (c.spec, c.offspec))

    class Resp:
        def is_done(self):
            return True

    class Followup:
        def __init__(self):
            self.sent = []

        async def send(self, content=None, **kw):
            self.sent.append((content, kw))

    async def go(spec=None):
        itx = types.SimpleNamespace(response=Resp(), followup=Followup(), guild_id=1)
        await w.bot.apply_signup(itx, w.reg, w.rs, ev, m, None, "in", spec=spec)
        return itx.followup.sent[0]
    content, kw = asyncio.run(go())
    assert [b.label for b in kw["view"].children] == ["Play another spec"] and f"({c.spec})" in content
    content, kw = asyncio.run(go(spec))
    assert f"({spec})" in content and kw.get("view") is None, content
    assert w.rs.events[ev.key].signups[str(m.discord_id)].role == w.reg.profile.spec(c.cls, spec).role


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def test_no_route_answer_carries_a_discord_time_stamp(w):
    """The final review: Answer for someone's toast showed a raw Discord stamp (<t:…:F>) from set_answer's run_label.
    Every site route that returns a raid verb's line answers in the guild's 12-hour words (rc.site_words). Each walked
    route SUCCEEDS (200) — a refusal would prove nothing — and no string of any answer holds `<t:`. Walked: POST
    /api/me/run/{key}/answer and /out, /api/admin/action (join, callout, confirm_yes), /api/run/{key}/set, /pin, /lock,
    /pause, /remind, /withdraw, /sheet, /reopen, /cancel, /api/admin/placement, /api/admin/fill-answer, /api/me/placement."""
    from test_raid_night import short_one

    said: dict[str, object] = {}
    reg, rs, c = w.reg, w.rs, w.c
    reg.config.signup_channel_id = w.bot.signup.id
    ev = open_test_run(reg, rs)
    a, b, p, d = reg.test_members()[:4]
    h = as_user(c, a.discord_id)
    said["me answer"] = c.post(f"/api/me/run/{ev.key}/answer", json={"status": "in"}, headers=h)
    said["me out"] = c.post(f"/api/me/run/{ev.key}/out", json={"note": ""}, headers=h)
    h = as_user(c, OFFICER)
    said["admin action join"] = c.post("/api/admin/action", json={"run": ev.key, "member": str(b.discord_id), "action": "join"}, headers=h)
    said["admin action callout"] = c.post("/api/admin/action", json={"run": ev.key, "member": str(b.discord_id), "action": "callout", "note": "x"},
                                          headers=h)
    said["run set"] = c.post(f"/api/run/{ev.key}/set", json={"member": str(p.discord_id), "status": "in"}, headers=h)
    said["run pin"] = c.post(f"/api/run/{ev.key}/pin", json={"member": p.display_name, "pin": "in"}, headers=h)
    said["run sheet"] = c.post(f"/api/run/{ev.key}/sheet", json={}, headers=h)
    said["run cancel"] = c.post(f"/api/run/{ev.key}/cancel", json={"reason": "x"}, headers=h)
    to_lock = open_test_run(reg, rs, days=4)
    join(reg, rs, to_lock, reg.test_members()[:10])
    said["run lock"] = c.post(f"/api/run/{to_lock.key}/lock", json={"fill": True}, headers=h)  # nobody placed: the lock that fills
    s, seated = short_one(reg, rs)  # locked, one seat freed, the bench joined
    for m in seated[:-1]:
        reg.add_placement_ask(m.discord_id, s.team, m.main.label, "lock")
    said["run pause"] = c.post(f"/api/run/{s.key}/pause", json={"paused": True}, headers=h)
    said["run remind"] = c.post(f"/api/run/{s.key}/remind", json={}, headers=h)
    said["admin action confirm"] = c.post("/api/admin/action", json={"run": s.key, "member": str(seated[1].discord_id), "action": "confirm_yes"},
                                          headers=h)
    said["admin placement"] = c.post("/api/admin/placement", json={"run": s.key, "member": str(seated[2].discord_id), "answer": "yes"}, headers=h)
    said["me placement"] = c.post("/api/me/placement", json={"roster": s.team, "answer": "yes"}, headers=as_user(c, seated[3].discord_id))
    h = as_user(c, OFFICER)
    plan = rc.role_plan(reg, rs, s)
    asyncio.run(w.bot.send_plan(reg, rs, s, rev=plan.rev, by="Jon"))  # an officer's send goes while paused
    out = [x for x in s.fill_asks if x.pending]
    assert out, "the premise: an ask is out"
    said["admin fill-answer"] = c.post("/api/admin/fill-answer", json={"run": s.key, "member": str(out[0].discord_id), "yes": False}, headers=h)
    asyncio.run(w.bot.send_plan(reg, rs, s, rev=rc.role_plan(reg, rs, s).rev, by="Jon"))  # the next one asked
    nxt = next(x for x in s.fill_asks if x.pending)
    said["run withdraw"] = c.post(f"/api/run/{s.key}/withdraw", json={"member": str(nxt.discord_id)}, headers=h)
    rc.end_run(reg, rs, s, "Jon")
    said["run reopen"] = c.post(f"/api/run/{s.key}/reopen", json={}, headers=h)
    failed = {k: (r.status_code, r.text[:200]) for k, r in said.items() if r.status_code != 200}
    assert not failed, failed
    leaks = {k: x for k, r in said.items() for x in _strings(r.json()) if "<t:" in x}
    assert not leaks, leaks
