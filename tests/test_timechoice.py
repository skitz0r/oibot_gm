"""An event with a choice of times (design §5.71): the record, answers, the spread."""
from datetime import timedelta

import pytest

from oibot_gm import raidcycle as rc
from oibot_gm import timechoice as tc
from oibot_gm.registry import Registry, RegistryError

from conftest import GUILD, by_role  # noqa: I001


@pytest.fixture
def cs(store) -> tc.ChoiceStore:
    return tc.ChoiceStore(store, GUILD)


def starts(reg: Registry, n: int = 3):
    base = (reg.now_local() + timedelta(days=3)).replace(hour=19, minute=30, second=0, microsecond=0)
    return [base + timedelta(days=i) for i in range(n)]


def post(reg, cs, n=3):
    return tc.create(reg, cs, "barrow_deeps", starts(reg, n), None, "t")


def test_post_needs_two_future_times_and_reads_back(reg: Registry, cs, store):
    with pytest.raises(RegistryError, match="at least two"):
        tc.create(reg, cs, "barrow_deeps", starts(reg, 1), None, "t")
    with pytest.raises(RegistryError):
        tc.create(reg, cs, "nope", starts(reg, 2), None, "t")
    c = post(reg, cs)
    assert len(c.times) == 3 and c.state == "open" and not c.held
    again = tc.ChoiceStore(store, GUILD)
    assert again.choices[c.key].times == c.times
    v = tc.view(reg, c)
    assert v["state_words"] == "Answers are open" and [r["could"] for r in v["times"]] == [0, 0, 0]


def test_each_person_plays_one_held_time_they_ticked(reg: Registry, cs):
    c = post(reg, cs)
    t1, t2, t3 = (t.id for t in c.times)
    roles = by_role(reg)
    alld = roles["melee"] + roles["ranged"]
    tanks, healers, dps, only2 = roles["tank"], roles["healer"], alld[:-1], alld[-1]
    both = tanks + healers + dps
    for m in both:
        tc.set_answer(reg, cs, c, m, None, [t1, t3])
    tc.set_answer(reg, cs, c, only2, None, [t2])
    with pytest.raises(RegistryError, match="hold first"):
        tc.auto_fill(reg, cs, c, "t")
    tc.set_held(reg, cs, c, [t1, t3], "t")
    assert c.plan == {}  # holding a time places nobody
    assert len(tc.view(reg, c)["left_out"]) == len(both) and not tc.view(reg, c)["any_placed"]
    tc.auto_fill(reg, cs, c, "t")
    size = tc.size_of(reg, c)
    per = {t: [u for u, x in c.plan.items() if x == t] for t in (t1, t3)}
    seats = min(2 * size, len(both))
    assert len(per[t1]) + len(per[t3]) == len(c.plan) == seats and max(len(per[t1]), len(per[t3])) <= size
    v = tc.view(reg, c)
    for row in v["times"]:  # 2 tanks and 5 healers over two times: the roles are spread evenly
        if row["held"]:
            got = {r: sum(1 for p in row["placed"] if p["role"] == r) for r in ("tank", "healer")}
            assert got["tank"] == 1 and got["healer"] in (2, 3)
            assert "1 tank" in row["short"]
    assert only2.display_name not in v["left_out"]  # they ticked no held time
    assert len(v["left_out"]) == len(both) - seats
    row2 = next(r for r in v["times"] if r["id"] == t2)
    assert row2["could"] == 1  # the unheld row counts who is still free


def test_a_hand_move_is_kept_by_auto_fill(reg: Registry, cs):
    c = post(reg, cs)
    t1, t2, _ = (t.id for t in c.times)
    ms = reg.test_members()[:16]
    for m in ms:
        tc.set_answer(reg, cs, c, m, None, [t1, t2])
    tc.set_held(reg, cs, c, [t1, t2], "t")
    first = ms[0]
    tc.move(reg, cs, c, first.discord_id, t2, "t")  # by hand before any Auto-fill: nobody else moves
    assert c.plan == c.moves == {str(first.discord_id): t2}
    tc.auto_fill(reg, cs, c, "t")
    assert len(c.plan) == 16 and c.plan[str(first.discord_id)] == t2
    count = lambda t: sum(1 for x in c.plan.values() if x == t)  # noqa: E731
    full, thin = (t1, t2) if count(t1) > count(t2) else (t2, t1)
    assert count(full) == tc.size_of(reg, c)
    who = next(m for m in ms[1:] if c.plan[str(m.discord_id)] == full)
    outsider = next(m for m in ms[1:] if c.plan[str(m.discord_id)] == thin)
    with pytest.raises(RegistryError, match="is full"):
        tc.move(reg, cs, c, outsider.discord_id, full, "t")
    before = dict(c.plan)
    tc.move(reg, cs, c, who.discord_id, thin, "t")
    assert c.plan == {**before, str(who.discord_id): thin}  # only that person moved
    tc.auto_fill(reg, cs, c, "t")  # a second Auto-fill keeps both hand placements
    assert c.plan[str(who.discord_id)] == thin and c.plan[str(first.discord_id)] == t2
    tc.move(reg, cs, c, who.discord_id, "", "t")
    assert str(who.discord_id) not in c.plan and str(who.discord_id) not in c.moves
    kept = {u for u, t in c.plan.items() if t == t1}
    tc.set_held(reg, cs, c, [t1], "t")  # unticking a time takes its people off, the others stay
    assert set(c.plan) == kept and set(c.moves) <= kept
    tc.set_held(reg, cs, c, [t1, t2], "t")


def test_a_hand_move_onto_a_time_not_picked_warns_and_stands(reg: Registry, cs):
    """The owner (2026-12-07: warn, don't block): an officer may place someone on a held time they did not pick. The
    plan says so (tc.not_picked: the site's warnings, the confirm box's line), Auto-fill keeps that hand place, and it
    gives way only when the person's own times change."""
    from oibot_gm import consequences as cq

    c = post(reg, cs)
    t1, t2, _ = (t.id for t in c.times)
    ms = reg.test_members()[:4]
    for m in ms:
        tc.set_answer(reg, cs, c, m, None, [t1])
    tc.set_held(reg, cs, c, [t1, t2], "t")
    who = ms[1]
    u = str(who.discord_id)
    tc.move(reg, cs, c, who.discord_id, t2, "t")  # not refused
    assert c.plan[u] == t2 and c.moves[u] == t2
    when = reg.local12(c.time(t2).starts_at)
    warnings, count = tc.not_picked(reg, c)
    assert warnings == [tc.NOT_PICKED.format(who=who.display_name, when=when)] and count == {t2: 1}
    assert len(warnings[0].split()) <= 20
    row = next(r for r in tc.view(reg, c)["times"] if r["id"] == t2)
    assert [p["uid"] for p in row["placed"]] == [u] and any(p["uid"] == u for g in row["groups"] for p in g)
    assert row["not_picked"] == warnings[0], "the board's block for that time says so beside the people"
    assert all(r["not_picked"] == "" for r in tc.view(reg, c)["times"] if r["id"] != t2)
    tc.auto_fill(reg, cs, c, "t")
    assert c.plan[u] == t2, "Auto-fill keeps the hand place"
    box = cq.times_confirm_box(reg, c)
    assert box["verb"] == "Confirm plan" and any(line.endswith("1 did not pick this time") for line in box["diff"])
    tc.set_answer(reg, cs, c, who, "", [t1], by="t", officer=True)  # the same times (Come as): the hand place stands
    assert c.plan.get(u) == t2
    tc.set_answer(reg, cs, c, who, None, [t1, _])  # their own times change: their word wins
    assert c.plan.get(u) != t2 and u not in c.moves and tc.not_picked(reg, c) == ([], {})


def test_times_come_and_go_and_answers_close(reg: Registry, cs):
    c = post(reg, cs, 2)
    m = reg.test_members()[0]
    with pytest.raises(RegistryError, match="at least two"):
        tc.remove_time(reg, cs, c, c.times[0].id, "t")
    new = tc.add_time(reg, cs, c, starts(reg, 5)[4], "t")
    with pytest.raises(RegistryError, match="already offered"):
        tc.add_time(reg, cs, c, starts(reg, 5)[4], "t")
    tc.set_answer(reg, cs, c, m, None, [new.id, c.times[0].id])
    tc.set_held(reg, cs, c, [new.id], "t")
    tc.auto_fill(reg, cs, c, "t")
    assert c.plan == {str(m.discord_id): new.id}
    tc.remove_time(reg, cs, c, new.id, "t")
    assert c.plan == {} and c.held == [] and c.answers[str(m.discord_id)].times == [c.times[0].id]
    c.closes_at = (reg.now_local() - timedelta(minutes=1)).isoformat()
    with pytest.raises(RegistryError, match="closed"):
        tc.set_answer(reg, cs, c, m, None, [])
    tc.set_answer(reg, cs, c, m, None, [], officer=True, by="t")
    assert tc.view(reg, c)["cannot"] == [m.display_name]
    tc.cancel(reg, cs, c, "t")
    with pytest.raises(RegistryError):
        tc.set_held(reg, cs, c, [], "t")


# ---------------------------------------------------------------- the card's channel
def test_a_card_goes_to_the_named_channel_of_the_guilds_own_server_else_the_signup_channel(reg: Registry):
    from types import SimpleNamespace as NS

    from oibot_gm import discord_times as dt

    ours, theirs = NS(id=7, guild=NS(id=reg.config.discord_guild_id)), NS(id=8, guild=NS(id=reg.config.discord_guild_id + 1))
    signup = NS(id=9, guild=ours.guild)
    bot = NS(get_channel=lambda i: {7: ours, 8: theirs, 9: signup}.get(i))
    reg.config.signup_channel_id = None
    assert dt.card_channel(bot, reg, None) is None
    reg.config.signup_channel_id = 9
    assert dt.card_channel(bot, reg, None) is signup and dt.card_channel(bot, reg, 7) is ours
    for other in (8, 12345):
        with pytest.raises(RegistryError):
            dt.card_channel(bot, reg, other)


def test_the_card_is_edited_only_when_it_reads_differently(reg: Registry, cs):
    import asyncio

    import discord
    from types import SimpleNamespace as NS

    from oibot_gm import discord_times as dt

    edits = []

    shown = {}

    class Msg:
        id = 55

        @property
        def embeds(self):
            return [shown["embed"]] if shown else []

        @property
        def components(self):
            return [1] if shown.get("view") else []

        async def edit(self, **kw):
            edits.append(kw["embed"].description)
            shown.update(kw)

    class Chan:
        id, guild = 9, NS(id=reg.config.discord_guild_id)

        async def send(self, **kw):
            shown.update(kw)
            return Msg()

        async def fetch_message(self, mid):
            return Msg()

    bot = NS(get_channel=lambda i: Chan(), ico=lambda k, v: "", _times_cs={reg.key: cs}, registries=NS(ordered=lambda: [reg]))
    c = post(reg, cs)
    t1, t2, _ = (t.id for t in c.times)
    ms = reg.test_members()[:3]

    async def go():
        dt.store = lambda b, r: cs
        reg.config.signup_channel_id = 9
        assert await dt.post_card(bot, reg, c)
        await dt.refresh_card(bot, reg, c)
        assert edits == []  # the card just posted is the card
        tc.set_answer(reg, cs, c, ms[0], None, [t1, t2])
        await dt.refresh_card(bot, reg, c)
        assert len(edits) == 1  # an answer changes its counts
        tc.set_held(reg, cs, c, [t1], "t")
        await dt.refresh_card(bot, reg, c)
        tc.move(reg, cs, c, ms[0].discord_id, t1, "t")
        await dt.refresh_card(bot, reg, c)
        tc.auto_fill(reg, cs, c, "t")
        await dt.refresh_card(bot, reg, c)
        assert len(edits) == 1  # the plan is not on the card: no Discord call
        bot._times_drawn = None  # a restart forgets what was sent: a card that already reads the same is not edited
        await dt.cards_restore(bot)
        assert len(edits) == 1
        shown["embed"] = discord.Embed(title="the old look")  # a card drawn by an older version is redrawn once
        bot._times_drawn = None
        await dt.cards_restore(bot)
        assert len(edits) == 2
        await dt.cards_restore(bot)
        assert len(edits) == 2  # a second ready (a reconnect) makes no call

    real = dt.store
    try:
        asyncio.run(go())
    finally:
        dt.store = real


# ---------------------------------------------------------------- the site and Confirm
def test_the_site_offers_times_takes_answers_and_confirms_the_plan(reg: Registry, rs, monkeypatch):
    from fastapi.testclient import TestClient

    from oibot_gm.web import app as web
    from test_member_inbox_web import WebNightBot
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    bot = WebNightBot(reg, rs)
    reg.config.signup_channel_id = bot.signup.id
    c = TestClient(web.create_app(bot))
    h = bearer()
    new = c.get("/api/times-new", headers=h).json()
    assert any(r["id"] == "barrow_deeps" for r in new["raids"]) and new["max_times"] == 10
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 3)]
    r = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when[:1]}, headers=h)
    assert r.status_code == 400 and "at least two" in r.json()["error"]
    r = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when, "channel": "999000999"}, headers=h)
    assert r.status_code == 400 and "isn't in this guild's Discord server" in r.json()["error"]
    assert c.get("/api/times", headers=h).json()["rows"] == []
    r = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h)
    assert r.status_code == 200, r.text
    key = r.json()["key"]
    card = bot.signup.sent[-1]
    assert "Pick every time you can make" in card["embed"].description and len(card["view"].children) == 2
    assert [x["key"] for x in c.get("/api/times", headers=h).json()["rows"]] == [key]
    v = c.get(f"/api/times/{key}", headers=h).json()
    t1, t2, t3 = (t["id"] for t in v["times"])
    assert v["boxes"]["confirm"]["verb"] is None  # nothing is held
    ms = reg.test_members()
    for i, m in enumerate(ms):
        r = c.post(f"/api/times/{key}/answer", json={"member": str(m.discord_id), "times": [t1, t3] if i < 14 else [t2]}, headers=h)
        assert r.status_code == 200, r.text
    v = c.post(f"/api/times/{key}/held", json={"held": [t1, t3]}, headers=h).json()["view"]
    assert not v["any_placed"] and len(v["left_out"]) == 14 and all(not row["placed"] for row in v["times"])
    v = c.post(f"/api/times/{key}/fill", json={}, headers=h).json()["view"]
    placed = {p["uid"]: row["id"] for row in v["times"] for p in row["placed"]}
    assert v["any_placed"] and len(placed) == 14 and set(placed.values()) == {t1, t3} and not v["left_out"]
    fuller = max((t1, t3), key=lambda t: sum(1 for x in placed.values() if x == t))
    someone = next(u for u, t in placed.items() if t == fuller)
    other = t3 if fuller == t1 else t1
    placed[someone] = other
    v = c.post(f"/api/times/{key}/move", json={"uid": someone, "to": other}, headers=h).json()["view"]
    assert next(p for p in v["people"] if p["uid"] == someone)["placed"] == other
    r = c.post(f"/api/times/{key}/time", json={"add": (starts(reg, 6)[5]).strftime("%Y-%m-%d %H:%M")}, headers=h)
    assert r.status_code == 200 and len(r.json()["view"]["times"]) == 4
    r = c.post(f"/api/times/{key}/time", json={"remove": r.json()["view"]["times"][3]["id"]}, headers=h)
    assert len(r.json()["view"]["times"]) == 3
    v = c.post(f"/api/times/{key}/edit", json={"name": "Split week"}, headers=h).json()["view"]
    assert v["name"] == "Split week" and v["title"] == "Split week · 3 times"
    held_rows = [row for row in v["times"] if row["held"]]
    assert all(row["channel_section"]["fields"] and row["summary"]["groups"] for row in held_rows)
    mover = v["times"][0]["groups"][0][0]["uid"]
    v = c.post(f"/api/times/{key}/move", json={"uid": mover, "to": t1, "group": 1}, headers=h)
    assert v.status_code in (200, 400)  # the second group has room, or says it is full
    r = c.post(f"/api/times/{key}/channels", json={"time": "nope", "channels": {}}, headers=h)
    assert r.status_code == 400
    r = c.post(f"/api/times/{key}/channels", json={"time": t1, "channels": {"board_channel": "424242", "sheet_channel": ""}}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["view"]["times"][0]["channels"] == {"board_channel": "424242"}
    from oibot_gm.raidcycle import ADHOC_SCHEDULE
    t1_start = next(tc.start_of(t) for t in tc.ChoiceStore(reg.store, GUILD).choices[key].times if t.id == t1)
    mine = rc.open_run(reg, rs, "barrow_deeps", t1_start, "t", schedule=ADHOC_SCHEDULE)  # an event opened another way at a held time
    live = tc.ChoiceStore(reg.store, GUILD).choices[key]
    dup = next(u for u, t in live.plan.items() if t == t1)
    rc.set_signup(reg, rs, mine, reg.members[int(dup)], None, "in", source="officer", by="t")
    v = c.get(f"/api/times/{key}", headers=h).json()  # a placed person already answered that event: a warning, not a refusal
    assert v["warnings"] == [f"{reg.members[int(dup)].display_name} already answered Barrow Deeps {v['times'][0]['when']}. Confirm puts them on both events."]
    assert v["boxes"]["confirm"]["verb"] == "Confirm plan" and v["boxes"]["confirm"]["diff"][0].endswith("· a second event at this time, 1 also on the first")
    rc.set_signup(reg, rs, mine, reg.members[int(dup)], None, "out", source="officer", by="t")
    assert c.get(f"/api/times/{key}", headers=h).json()["warnings"] == []
    box = c.post(f"/api/times/{key}/confirm", json={"preview": True}, headers=h).json()["box"]
    assert box["verb"] == "Confirm plan" and box["sentences"][0] == "Barrow Deeps opens as 2 signup sheets with 14 people placed."
    assert [d.endswith("· a second event at this time") for d in box["diff"]] == [True, False]
    r = c.post(f"/api/times/{key}/confirm", json={"seen": "stale"}, headers=h)
    assert r.status_code == 409
    r = c.post(f"/api/times/{key}/confirm", json={"seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    evs = [rs.events[k] for k in r.json()["events"]]
    assert len(evs) == 2 and all(e.state == "open" and e.kind == "adhoc" for e in evs)
    assert mine.key not in [e.key for e in evs] and mine.state == "open" and len(rc.lives_at(rs, "barrow_deeps", t1_start)) == 2
    assert all(sg.status == "out" for sg in mine.signups.values())  # the event beside it is untouched
    for e in evs:  # the plan's groups are the event's board, and a time's channels are its event's
        tid = next(t for t, k in tc.ChoiceStore(reg.store, GUILD).choices[key].events.items() if k == e.key)
        assert rc.event_channel(reg, e, "board_channel") == (424242 if tid == t1 else None)
        want = [[reg.members[int(u)].display_name for u in g] for g in tc.ChoiceStore(reg.store, GUILD).choices[key].layout[tid]]
        assert [g for g in (e.layout or []) if g] == [g for g in want if g]
    joined = [uid for e in evs for uid, sg in e.signups.items() if sg.status == "in"]
    assert sorted(joined) == sorted(placed) and len(set(joined)) == 14  # each person in exactly one event
    ch = tc.ChoiceStore(reg.store, GUILD).choices[key]
    assert ch.state == "confirmed" and len(ch.events) == 2
    m0 = reg.members[int(someone)]
    assert any(n["kind"] == "times" and "you play" in n["text"] for n in m0.notices)
    assert c.get("/api/times", headers=h).json()["rows"] == []
    assert c.post(f"/api/times/{key}/held", json={"held": []}, headers=h).status_code == 400


# ---------------------------------------------------------------- Discord: /raid times and the card's buttons
def test_confirm_posts_each_time_as_its_own_choice(reg: Registry, rs, monkeypatch):
    """Post as per held time (the owner, 2026-12-08): a Roster time locks at Confirm with the plan's groups as they stand,
    posts only its roster (no sheet) and pings the roster when ticked; a Don't post yet time opens with nothing posted."""
    from fastapi.testclient import TestClient

    from oibot_gm.web import app as web
    from test_member_inbox_web import WebNightBot
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    bot = WebNightBot(reg, rs)
    reg.config.signup_channel_id = bot.signup.id
    c = TestClient(web.create_app(bot))
    h = bearer()
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 2)]
    key = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    v = c.get(f"/api/times/{key}", headers=h).json()
    assert [p["value"] for p in v["posts"]] == ["sheet", "roster", "event"]
    t1, t2 = (t["id"] for t in v["times"])
    assert v["times"][0]["post"] == "sheet" and v["times"][0]["lead"] == "sheet_channel"
    for i, m in enumerate(reg.test_members()):
        c.post(f"/api/times/{key}/answer", json={"member": str(m.discord_id), "times": [t1, t2]}, headers=h)
    c.post(f"/api/times/{key}/held", json={"held": [t1, t2]}, headers=h)
    c.post(f"/api/times/{key}/fill", json={}, headers=h)
    assert c.post(f"/api/times/{key}/post", json={"time": t1, "post": "nope"}, headers=h).status_code == 400
    v = c.post(f"/api/times/{key}/post", json={"time": t1, "post": "roster"}, headers=h).json()["view"]
    assert v["times"][0]["post"] == "roster" and v["times"][0]["lead"] == "board_channel"
    v = c.post(f"/api/times/{key}/ping", json={"time": t1, "on": True}, headers=h).json()["view"]
    assert v["times"][0]["ping"] is True
    v = c.post(f"/api/times/{key}/post", json={"time": t2, "post": "event"}, headers=h).json()["view"]
    assert v["times"][1]["lead"] == ""
    box = c.post(f"/api/times/{key}/confirm", json={"preview": True}, headers=h).json()["box"]
    assert box["sentences"][0].startswith("Barrow Deeps opens as 1 locked roster and 1 unposted event with ")
    assert box["diff"][0].endswith("· Roster · ping") and box["diff"][1].endswith("· Don't post yet")
    sent = len(bot.signup.sent)
    r = c.post(f"/api/times/{key}/confirm", json={"seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    assert "1 locked roster and 1 unposted event opened" in r.json()["message"]
    ch = tc.ChoiceStore(reg.store, GUILD).choices[key]
    roster, unposted = rs.events[ch.events[t1]], rs.events[ch.events[t2]]
    assert roster.state == "locked" and roster.board_channel_id and not roster.message_id, "only the roster is posted"
    rostered = sorted(int(x.discord_id) for r_ in roster.all_rosters for x in r_.selected)
    assert rostered == sorted(int(u) for g in ch.layout[t1] for u in g), "exactly the plan's people, nobody added"
    assert any("<@" in str(m.get("content")) for m in bot.signup.sent[sent:]), "the roster is pinged under its post"
    assert unposted.state == "open" and not unposted.message_id and not unposted.board_channel_id, "nothing posted yet"


def test_the_wizard_offers_times_holds_two_and_confirms(reg: Registry, rs, monkeypatch):
    import asyncio

    from oibot_gm import discord_registry
    from oibot_gm import discord_times as dt
    from types import SimpleNamespace

    import discord

    from oibot_gm import flows_times  # noqa: F401 — registers the flow
    from oibot_gm.wizard import FLOWS
    from test_setup import pick_widget
    from test_member_inbox_web import WebNightBot
    from wizard_harness import Harness

    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)
    bot = WebNightBot(reg, rs)
    reg.config.signup_channel_id = bot.signup.id
    h = Harness(reg, rs, client=bot)
    day = (reg.now_local() + timedelta(days=3)).date()

    async def go():
        await FLOWS["raid_times"](h.command(), reg)
        assert h.buttons() == ["Offer new times", "Close"] and "No choice of times is open" in h.text
        await h.press("Offer new times")
        await h.pick("Raid", "barrow_deeps")
        assert "No time is added" in h.text
        for i in range(3):
            await h.press("Add a time")
            await h.submit(day=(day + timedelta(days=i)).isoformat(), hour="19", minute="30")
        await h.pick("Remove a time", "2")
        assert h.text.count("<t:") == 2
        await h.press("Post")
        assert "2 times are offered" in h.text
        c = dt.store(bot, reg).live()[0]
        t1, t2 = (t.id for t in c.times)
        for i, m in enumerate(reg.test_members()[:12]):
            await dt.answer(bot, reg, c, m, None, [t1, t2] if i < 8 else [t1])
        await FLOWS["raid_times"](h.command(), reg)
        await h.pick("Open a plan", c.key)
        assert "☐" in h.text and "could play" in h.text
        await h.pick("Times to hold", t1, t2)
        assert h.text.count("☑") == 2 and c.plan == {} and "Not placed: " in h.text
        await h.press("Auto-fill")
        assert len(c.plan) == 12 and "Not placed: " not in h.text
        await h.press("Confirm plan")
        assert "**Barrow Deeps** · Channels" in h.text and h.text.count("the guild's channels") == 2  # the site's Channels step first
        assert "Pick a time" in h.selects() and "Channels" not in h.selects() and "Post as" not in h.selects()
        await h.pick("Pick a time", t2)
        await h.pick("Post as", "roster")
        assert c.post_as == {t2: "roster"} and "Roster" in h.selects()
        await h.pick("Roster", "ping")
        assert c.pings == [t2] and c.keep_open == []
        await h.pick("Post as", "sheet")
        assert c.post_as == {} and "Roster" not in h.selects()
        await h.pick("Pick a time", t1)
        await h.pick("Channels", "loot_log_channel")
        await pick_widget(h, discord.ui.ChannelSelect, "Pick the channel", SimpleNamespace(id=62004, name="alt-loot"))
        assert "Loot log: <#62004>" in h.text and "Loot log <#62004>" in h.text
        assert c.channels == {t1: {"loot_log_channel": "62004"}}
        await h.pick("Channels", "loot_log_channel")
        await h.press("Use the guild's channel")
        assert c.channels == {} and h.text.count("the guild's channels") == 2
        await h.pick("Channels", "board_channel")
        await pick_widget(h, discord.ui.ChannelSelect, "Pick the channel", SimpleNamespace(id=62005, name="alt-board"))
        await h.press("Continue")
        assert "**Confirm the plan for Barrow Deeps?**" in h.text
        await h.press("Confirm plan")
        assert "2 signup sheets opened, 12 placed" in h.text
    asyncio.run(go())
    evs = [e for e in rs.live() if e.instance == "barrow_deeps"]
    assert len(evs) == 2 and sorted(rc.event_channel(reg, e, "board_channel") or 0 for e in evs) == [0, 62005]
    embed = bot.signup.sent[0]["embed"]
    assert embed.title == "Barrow Deeps" and "Pick every time you can make" in embed.description


def test_the_card_counts_roles_per_time_and_ends_as_its_final_state(reg: Registry, cs):
    from oibot_gm import discord_times as dt

    c = post(reg, cs, 2)
    t1, _t2 = (t.id for t in c.times)
    for m in reg.test_members()[:5]:
        tc.set_answer(reg, cs, c, m, None, [t1])
    e, view = dt.card(reg, c, lambda kind, key: f"[{key}]")
    head, *zones = e.footer.text.split("\n")
    assert head == "Answers are open" or head.startswith("Answers close")
    assert e.fields[0].name == "5 answered" and len(e.fields[0].value.splitlines()) == 5
    assert zones[0] == "Event times are shown in your local timezone." and len(zones) == 1 + len(c.times) and zones[1].endswith(" EST")
    roles = by_role(reg, reg.test_members()[:5])
    assert f"[melee][ranged]\u00a0{len(roles['melee']) + len(roles['ranged'])}" in e.description  # damage dealers are counted
    first, counts = e.description.splitlines()[2:4]  # each time: the day in bold and the native short time, its counts under it
    assert first.startswith(f"**{reg.day_label(c.times[0].starts_at[:10]).replace(' ', '\u00a0')}**") and first.endswith(":t>\u00a0(your time)") and counts.startswith("[tank]")
    assert [b.item.label for b in view.children] == ["Pick my times", "Can't make any"]
    c.closes_at = (reg.now_local() - timedelta(minutes=1)).isoformat()
    assert dt.card(reg, c, lambda kind, key: "")[1] is None and "Answers closed" in dt.card(reg, c, lambda k, x: "")[0].footer.text
    tc.cancel(reg, cs, c, "t")
    e, view = dt.card(reg, c, lambda kind, key: "")
    assert e.description == "Cancelled" and view is None


# ---------------------------------------------------------------- groups, the plan's name, its events' channels
def _filled(reg, cs, n=16):
    c = post(reg, cs)
    t1, t2, _ = (t.id for t in c.times)
    ms = reg.test_members()[:n]
    for m in ms:
        tc.set_answer(reg, cs, c, m, None, [t1, t2])
    tc.set_held(reg, cs, c, [t1, t2], "t")
    tc.auto_fill(reg, cs, c, "t")
    return c, t1, t2, ms


def test_auto_fill_builds_groups_and_the_board_reads_their_auras(reg: Registry, cs):
    c, t1, t2, ms = _filled(reg, cs)
    cap, n = tc.group_size(reg), tc.n_groups(reg, c)
    assert set(c.layout) == {t1, t2}
    for t, gs in c.layout.items():
        assert len(gs) <= n and all(len(g) <= cap for g in gs)
    assert c.plan == {u: t for t, gs in c.layout.items() for g in gs for u in g} and len(c.plan) == 16
    v = tc.view(reg, c)
    assert v["n_groups"] == n and v["group_size"] == cap
    for row in v["times"]:
        if not row["held"]:
            assert row["groups"] == [] and row["summary"] is None
            continue
        assert len(row["groups"]) == n and sum(len(g) for g in row["groups"]) == len(row["placed"])
        sm = row["summary"]
        assert len(sm["groups"]) == n and sm["raid"] and set(sm["roles"]) == {"tank", "healer", "melee", "ranged"}
        assert [m["member"] for m in sm["groups"][0]["members"]] == [p["name"] for p in row["groups"][0]]
    assert all("chars" in p and p["chars"] for p in v["people"])
    assert c.layout == {t: gs for t, gs in c.layout.items() if any(gs)}  # a read stores no padding


def test_a_drop_picks_a_group_swaps_and_a_full_group_refuses(reg: Registry, cs):
    c, t1, t2, ms = _filled(reg, cs)
    cap = tc.group_size(reg)
    full_t = next(t for t, gs in c.layout.items() if sum(len(g) for g in gs) == tc.size_of(reg, c))
    thin_t = t2 if full_t == t1 else t1
    g0 = list(c.layout[full_t][0])
    tc.move(reg, cs, c, int(g0[0]), full_t, "t", group=0, index=3)  # onto a person of their own group: reordered, nobody leaves
    assert c.layout[full_t][0] == [g0[1], g0[2], g0[3], g0[0], g0[4]] and g0[3] not in c.moves
    tc.move(reg, cs, c, int(g0[4]), full_t, "t", group=0, index=0)
    assert c.layout[full_t][0] == [g0[4], g0[1], g0[2], g0[3], g0[0]]
    tc.move(reg, cs, c, int(g0[4]), full_t, "t", group=0)  # no place named in their own group: the last one
    assert c.layout[full_t][0] == [g0[1], g0[2], g0[3], g0[0], g0[4]]
    a, b = c.layout[full_t][0][0], c.layout[full_t][1][0]
    tc.move(reg, cs, c, int(a), full_t, "t", group=1, index=0)  # onto b: the two change groups
    assert c.layout[full_t][1][0] == a and c.layout[full_t][0][0] == b and c.moves[a] == full_t and c.moves[b] == full_t
    out = c.layout[thin_t][0][0]
    with pytest.raises(RegistryError, match="is full"):
        tc.move(reg, cs, c, int(out), full_t, "t", group=0)  # the time is full and nobody is swapped
    with pytest.raises(RegistryError, match="Group 1 is full"):
        tc.move(reg, cs, c, int(a), full_t, "t", group=0)  # inside the time: the group is full
    other = c.layout[full_t][0][1]
    tc.move(reg, cs, c, int(out), full_t, "t", group=0, index=1)  # onto a person of a full group, from the other time
    assert c.plan[out] == full_t and c.plan[other] == thin_t and c.layout[thin_t][0][0] == other
    assert len([u for u in c.plan.values() if u == full_t]) == 10
    tc.move(reg, cs, c, int(out), "", "t")
    assert out not in c.plan
    tc.move(reg, cs, c, int(out), full_t, "t")  # no group named: the first with room
    assert c.plan[out] == full_t and all(len(g) <= cap for g in c.layout[full_t])
    tc.clear(reg, cs, c, "t")
    assert c.plan == {} and c.layout == {} and c.moves == {} and c.held == [t1, t2]


def test_a_hand_placed_group_survives_auto_fill(reg: Registry, cs):
    c = post(reg, cs)
    t1, t2, _ = (t.id for t in c.times)
    ms = reg.test_members()[:10]
    for m in ms:
        tc.set_answer(reg, cs, c, m, None, [t1])
    tc.set_held(reg, cs, c, [t1], "t")
    u = str(ms[0].discord_id)
    tc.move(reg, cs, c, ms[0].discord_id, t1, "t", group=1)
    assert c.layout[t1] == [[], [u]]
    tc.auto_fill(reg, cs, c, "t")
    assert u in c.layout[t1][1] and len(c.plan) == 10


def test_a_plan_is_named_and_its_times_take_channels(reg: Registry, cs):
    c = post(reg, cs)
    t1 = c.times[0].id
    tc.rename(reg, cs, c, "  Split   week ", "t")
    assert c.name == "Split week" and tc.view(reg, c)["title"].startswith("Split week · ") and tc.list_rows(reg, cs)[0]["title"] == "Split week"
    assert "Barrow Deeps" in tc.list_rows(reg, cs)[0]["subtitle"]
    with pytest.raises(RegistryError, match="60 characters"):
        tc.rename(reg, cs, c, "x" * 61, "t")
    tc.rename(reg, cs, c, "", "t")
    assert c.name is None and tc.view(reg, c)["title"].startswith("Barrow Deeps")
    tc.set_channels(reg, cs, c, t1, {"sheet_channel": "4242", "nope": "1"}, "t")
    assert c.channels == {t1: {"sheet_channel": "4242"}} and tc.view(reg, c)["times"][0]["channels"] == {"sheet_channel": "4242"}
    from oibot_gm import consequences as cq
    tc.set_held(reg, cs, c, [t1], "t")
    box = cq.times_confirm_box(reg, c, lambda cid: f"#chan-{cid}")
    assert box["diff"][0].endswith("· #chan-4242")
    fp = box["fp"]
    tc.set_channels(reg, cs, c, t1, {}, "t")
    assert c.channels == {} and cq.times_confirm_box(reg, c)["fp"] != fp


def test_the_plans_channels_reach_every_event_and_a_times_own_win(reg: Registry, cs):
    from oibot_gm import consequences as cq

    c = post(reg, cs)
    t1, t2, _t3 = (t.id for t in c.times)
    tc.set_held(reg, cs, c, [t1, t2], "t")
    fp = cq.times_confirm_box(reg, c)["fp"]
    n = len(c.history)
    tc.edit(reg, cs, c, "t", channels={"sheet_channel": "4242", "loot_log_channel": "", "nope": "1"})
    assert c.event_channels == {"sheet_channel": "4242"} and c.name is None and len(c.history) == n + 1
    tc.edit(reg, cs, c, "t", name="", channels={"sheet_channel": "4242"})
    assert len(c.history) == n + 1, "nothing changed, so no line"
    tc.set_channels(reg, cs, c, t2, {"sheet_channel": "4343", "board_channel": "4444"}, "t")
    assert tc.channels_for(c, t1) == {"sheet_channel": "4242"}
    assert tc.channels_for(c, t2) == {"sheet_channel": "4343", "board_channel": "4444"}
    box = cq.times_confirm_box(reg, c, lambda cid: f"#chan-{cid}")
    assert [d.rsplit(" · ", 1)[1] for d in box["diff"]] == ["#chan-4242", "#chan-4343"] and box["fp"] != fp
    # a channel the bot makes for one time keeps that time's sheet and board; the plan's loot log still applies
    tc.edit(reg, cs, c, "t", channels={"sheet_channel": "4242", "loot_log_channel": "4545"})
    tc.set_channels(reg, cs, c, t2, {"new_channel": "1"}, "t")
    assert tc.channels_for(c, t2) == {"new_channel": True, "loot_log_channel": "4545"}
    # the officers' cards never share a sheet's channel: the plan's own two, or the plan's beside a time's
    tc.set_channels(reg, cs, c, t2, {"sheet_channel": "4646"}, "t")
    with pytest.raises(RegistryError, match="^The officers' cards"):
        tc.edit(reg, cs, c, "t", name="Kept out", channels={"sheet_channel": "4747", "officers_channel": "4747"})
    with pytest.raises(RegistryError, match="^On .* would share a channel. Pick another channel"):
        tc.edit(reg, cs, c, "t", channels={"officers_channel": "4646"})
    tc.edit(reg, cs, c, "t", channels={"officers_channel": "4848"})
    with pytest.raises(RegistryError, match="officers' cards"):
        tc.set_channels(reg, cs, c, t2, {"sheet_channel": "4848"}, "t")
    assert c.name is None and c.event_channels == {"officers_channel": "4848"}


def test_a_plan_with_a_made_channel_reads_back_after_a_restart(reg: Registry, cs, store):
    c = post(reg, cs)
    ask = {"new_channel": "1", "archive_days": "2", "new_channel_posts": "sheet_channel"}
    tc.set_channels(reg, cs, c, c.times[0].id, ask, "t")
    again = tc.ChoiceStore(store, GUILD)
    assert again.choices[c.key].channels == c.channels == {c.times[0].id: {"new_channel": True, "archive_days": 2, "new_channel_posts": ["sheet_channel"]}}


class Room:
    """A text channel of guild 1 whose messages can be read and deleted; `fail` refuses the next send."""

    def __init__(self, cid, name):
        import types

        self.id, self.name, self.guild, self.msgs, self.fail = cid, name, types.SimpleNamespace(id=1), {}, False

    async def send(self, content=None, **kw):
        import types

        import discord
        if self.fail:
            raise discord.Forbidden(types.SimpleNamespace(status=403, reason="Forbidden"), "Missing Access")
        mid = self.id * 100 + len(self.msgs)

        async def delete():
            del self.msgs[mid]
        self.msgs[mid] = types.SimpleNamespace(id=mid, embeds=[kw["embed"]], components=[1], delete=delete, edit=self._edit)
        return self.msgs[mid]

    async def _edit(self, **kw):
        return None

    async def fetch_message(self, mid):
        return self.msgs[mid]


def _rooms(reg, rs):
    from types import SimpleNamespace

    from test_member_inbox_web import WebNightBot

    bot = WebNightBot(reg, rs)
    rooms = {i: Room(i, n) for i, n in ((501, "raid-signups"), (502, "split-week"), (503, "loot"))}
    bot.channels.update(rooms)
    bot.get_guild = lambda gid: SimpleNamespace(unavailable=False)
    bot.guild_channels = lambda reg_: [{"id": str(i), "name": r.name} for i, r in rooms.items()]
    reg.config.signup_channel_id = 501
    return bot, rooms


def test_edit_plan_moves_the_card_and_its_channels_reach_the_events(reg: Registry, rs, monkeypatch):
    from fastapi.testclient import TestClient

    from oibot_gm.web import app as web
    from test_mcp import TOKEN
    from test_mcp import bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    bot, rooms = _rooms(reg, rs)
    h, c = bearer(), TestClient(web.create_app(bot))
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 3)]
    key = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    v = c.get(f"/api/times/{key}", headers=h).json()
    assert v["card_channel"] == "501" and v["card_channel_label"] == "#raid-signups" and v["event_channels"] == {}
    assert v["channel_section"]["title"] == "Channels for the events this plan opens" and "new_channel" not in v["channel_section"]
    assert len(v["channel_section"]["fields"]) == 4 and len(rooms[501].msgs) == 1
    url = f"/api/times/{key}/edit"
    rooms[502].fail = True
    r = c.post(url, json={"card_channel": "502"}, headers=h)
    assert r.status_code == 400 and r.json()["error"] == "The bot couldn't post the times in #split-week, so the post stays where it was. Pick another channel." and len(rooms[501].msgs) == 1
    r = c.post(url, json={"card_channel": "502", "name": "Kept"}, headers=h)
    assert r.json()["error"].endswith("Pick another channel. Your other changes are saved.")
    rooms[502].fail = False
    assert c.post(url, json={"card_channel": "999"}, headers=h).status_code == 400
    v = c.post(url, json={"name": "Split week", "card_channel": "502", "channels": {"sheet_channel": "502", "loot_log_channel": "503"}}, headers=h).json()["view"]
    assert v["card_channel"] == "502" and not rooms[501].msgs and len(rooms[502].msgs) == 1 and v["name"] == "Split week"
    assert v["event_channels"] == {"sheet_channel": "502", "loot_log_channel": "503"}
    assert [x["what"] for x in v["history"]][:3] == ["Moved the post with the times to #split-week", "Set the channels for the events this plan opens", "Named the plan Split week"]
    c.post(url, json={"card_channel": "502"}, headers=h)
    assert len(rooms[502].msgs) == 1, "already there"
    t1 = v["times"][0]["id"]
    v = c.post(f"/api/times/{key}/held", json={"held": [t1]}, headers=h).json()["view"]
    sect = {f["key"]: f["empty"] for f in v["times"][0]["channel_section"]["fields"]}
    assert sect["sheet_channel"] == "#split-week (the plan's)" and "(the plan's)" not in sect["officers_channel"]
    box = c.post(f"/api/times/{key}/confirm", json={"preview": True}, headers=h).json()["box"]
    assert box["diff"][0].endswith("· #split-week")
    r = c.post(f"/api/times/{key}/confirm", json={"seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ev = rs.events[r.json()["events"][0]]
    assert rc.event_channel(reg, ev, "sheet_channel") == 502 and rc.event_channel(reg, ev, "loot_log_channel") == 503 and ev.channel_id == 502


def test_the_wizards_edit_plan_has_the_sites_channels(reg: Registry, rs, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import discord

    from oibot_gm import discord_registry, flows_times  # noqa: F401 — registers the flow
    from oibot_gm import discord_times as dt
    from oibot_gm.wizard import FLOWS
    from test_setup import pick_widget
    from wizard_harness import Harness

    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)
    bot, rooms = _rooms(reg, rs)
    h = Harness(reg, rs, client=bot)

    async def go():
        c, _posted = await dt.post(bot, reg, "barrow_deeps", starts(reg, 2), None, "t")
        await FLOWS["raid_times"](h.command(), reg)
        await h.pick("Open a plan", c.key)
        await h.press("Edit plan")
        assert "Where members pick times: <#501>" in h.text and "Signup sheet: <#501> (the guild's)" in h.text
        await h.press("Name")
        await h.submit(name="Split week")
        assert c.name == "Split week" and "**Split week** · Edit plan" in h.text
        await h.pick("Channels", "card")
        await pick_widget(h, discord.ui.ChannelSelect, "Pick the channel", SimpleNamespace(id=502, name="split-week"))
        assert c.channel_id == 502 and not rooms[501].msgs and "Where members pick times: <#502>" in h.text
        await h.pick("Channels", "sheet_channel")
        await pick_widget(h, discord.ui.ChannelSelect, "Pick the channel", SimpleNamespace(id=502, name="split-week"))
        assert c.event_channels == {"sheet_channel": "502"} and "Signup sheet: <#502>" in h.text
        await h.press("Back")
        await h.pick("Times to hold", c.times[0].id)
        await h.press("Confirm plan")
        assert "Signup sheet: <#502> (the plan's)" in h.text
        await h.press("Back")
        await h.press("Edit plan")
        await h.pick("Channels", "sheet_channel")
        await h.press("Use the guild's channel")
        assert c.event_channels == {}
    asyncio.run(go())


def test_a_plan_stored_before_groups_is_poured_into_groups(reg: Registry, cs, store):
    c, t1, t2, ms = _filled(reg, cs, 12)
    old = c.model_dump()
    old.pop("layout")
    again = tc.TimeChoice.model_validate(old)
    assert again.plan == c.plan and all(len(g) <= 5 for gs in again.layout.values() for g in gs)
    assert sorted(u for gs in again.layout.values() for g in gs for u in g) == sorted(c.plan)


# ---------------------------------------------------------------- Answer for someone (officers, the site and /raid times)
def test_answer_for_someone_lists_every_registered_member_with_their_answer(reg: Registry, cs):
    c = post(reg, cs, 2)
    t1, t2 = (t.id for t in c.times)
    m = reg.test_members()[0]
    tc.set_answer(reg, cs, c, m, None, [t2], officer=True, by="t")
    rows = tc.answerable(reg, c)
    assert {r["uid"] for r in rows} == {str(x.discord_id) for x in reg.members.values() if x.active()}
    assert [r["display_name"] for r in rows if not reg.members[int(r["uid"])].test] == sorted(
        (x.display_name for x in reg.members.values() if x.active() and not x.test), key=str.lower)  # the real ones first, by name
    mine = next(r for r in rows if r["uid"] == str(m.discord_id))
    assert mine["answer"]["times"] == [t2] and mine["chars"][0]["label"] == mine["answer"]["character"]
    assert all(r["answer"] is None for r in rows if r["uid"] != str(m.discord_id))
    assert c.answers[str(m.discord_id)].source == "officer"
    tc.cancel(reg, cs, c, "t")
    assert tc.answerable(reg, c) == []


def test_the_wizard_answers_for_someone(reg: Registry, rs, monkeypatch):
    import asyncio

    from oibot_gm import discord_registry
    from oibot_gm import discord_times as dt
    from oibot_gm import flows_times  # noqa: F401 — registers the flow
    from oibot_gm.wizard import FLOWS
    from test_member_inbox_web import WebNightBot
    from wizard_harness import Harness

    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)
    bot = WebNightBot(reg, rs)
    h = Harness(reg, rs, client=bot)
    c = post(reg, dt.store(bot, reg), 3)
    t1, t2, t3 = (t.id for t in c.times)
    m = reg.test_members()[0]

    async def go():
        await FLOWS["raid_times"](h.command(), reg)
        await h.pick("Open a plan", c.key)
        await h.press("Answer for someone")
        assert "Answer for someone" in h.text
        await h.pick(h.selects()[0], str(m.discord_id))
        assert f"Answer for {m.display_name}" in h.text and "No time is ticked" in h.text
        assert "Times they can make" in h.selects()
        await h.pick("Times they can make", t1, t3)
        assert str(m.discord_id) not in c.answers  # nothing is written before Save
        await h.press("Save")
        assert "✅ " in h.text and "2 of 3 times" in h.text and "1 answered" in h.text
        a = c.answers[str(m.discord_id)]
        assert a.times == [t1, t3] and a.source == "officer"
        await h.press("Answer for someone")
        await h.pick(h.selects()[0], str(m.discord_id))
        assert h.text.count("<t:") == 2  # their answer so far is drawn
        await h.press("Can't make any")
        assert "none of the times" in h.text and c.answers[str(m.discord_id)].times == []
    asyncio.run(go())


def test_the_site_answers_for_someone_officers_only(reg: Registry, rs, monkeypatch):
    from fastapi.testclient import TestClient

    from oibot_gm.web import app as web
    from test_member_inbox_web import WebNightBot
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    bot = WebNightBot(reg, rs)
    c = TestClient(web.create_app(bot))
    h = bearer()
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 2)]
    key = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    v = c.get(f"/api/times/{key}", headers=h).json()
    m = reg.test_members()[0]
    row = next(x for x in v["members"] if x["uid"] == str(m.discord_id))
    assert row["answer"] is None and row["chars"]
    r = c.post(f"/api/times/{key}/answer", json={"member": str(m.discord_id), "times": [v["times"][0]["id"]]}, headers=h)
    assert r.status_code == 200 and r.json()["message"].endswith(": 1 of 2 times.") and m.display_name in r.json()["message"]
    v = c.get(f"/api/times/{key}", headers=h).json()
    assert next(x for x in v["members"] if x["uid"] == str(m.discord_id))["answer"]["times"] == [v["times"][0]["id"]]


def test_the_plan_view_says_who_is_a_member_or_guest_for_not_answered(reg: Registry, rs, monkeypatch):
    """The owner, 2026-12-15: the plan page's Answers section lists who has not answered, Members then Guests, as the
    Members page splits them. Each `members` row carries `standing` (discord_armory.guild_standing; None for a puppet)
    and `test`, so the page can leave the test bench out."""
    from fastapi.testclient import TestClient

    from oibot_gm import discord_armory
    from oibot_gm.web import app as web
    from test_member_inbox_web import WebNightBot
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    puppets = reg.test_members()
    real = puppets[:2]
    for m in real:  # two of the bench stand in for real members (the fixture seeds puppets only)
        m.test = False
    guest, member, puppet = real[0], real[1], puppets[2]
    monkeypatch.setattr(discord_armory, "guild_standing", lambda r, m: ("guest", None) if m is guest else ("member", 2))
    c = TestClient(web.create_app(WebNightBot(reg, rs)))
    h = bearer()
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 2)]
    key = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    rows = {x["uid"]: x for x in c.get(f"/api/times/{key}", headers=h).json()["members"]}
    assert (rows[str(guest.discord_id)]["standing"], rows[str(guest.discord_id)]["test"]) == ("guest", False)
    assert (rows[str(member.discord_id)]["standing"], rows[str(member.discord_id)]["test"]) == ("member", False)
    assert (rows[str(puppet.discord_id)]["standing"], rows[str(puppet.discord_id)]["test"]) == (None, True)


def test_the_history_keeps_every_answer_change_and_officer_action(reg: Registry, cs, store):
    """The owner, 2026-12-15: "maintain history with visible audit log … need to see when people answer, change answers,
    etc". Each answer, change and officer action is one Entry, newest first in history_rows; nothing changed = no line;
    a plan saved before Entry still shows its old lines."""
    c = post(reg, cs)
    t1, t2, t3 = (t.id for t in c.times)
    day = lambda t: reg.local12(c.time(t).starts_at, "%a %d")  # noqa: E731
    m, o = reg.test_members()[:2]
    tc.set_answer(reg, cs, c, m, None, [t1, t2])
    tc.set_answer(reg, cs, c, m, None, [t1, t2])  # the same answer again: no new line
    tc.set_answer(reg, cs, c, m, None, [t2, t3])
    tc.set_answer(reg, cs, c, o, None, [], by="Officer Jane", officer=True)
    tc.set_held(reg, cs, c, [t2], "Officer Jane")
    tc.move(reg, cs, c, m.discord_id, t2, "Officer Jane")
    rows = tc.history_rows(reg, tc.ChoiceStore(store, GUILD).choices[c.key])  # read back from the data repo
    what = [(r["by"], r["uid"], r["kind"], r["what"]) for r in rows]
    a = c.answers[str(m.discord_id)]
    assert what == [
        ("Officer Jane", str(m.discord_id), "plan", f"Placed on {day(t2)} · Group 1"),
        ("Officer Jane", None, "plan", f"Held {reg.local12(c.time(t2).starts_at)}"),
        ("Officer Jane", str(o.discord_id), "answer", "Can't make any"),
        (m.display_name, str(m.discord_id), "answer", f"Added {day(t3)}, dropped {day(t1)}"),
        (m.display_name, str(m.discord_id), "answer", f"Picked {day(t1)}, {day(t2)}"),
        ("t", None, "plan", f"Offered {day(t1)}, {day(t2)}, {day(t3)}"),
    ]
    assert [r["for"] for r in rows] == [True, False, True, False, False, False]
    assert rows[0]["who"] == a.character and rows[0]["cls"] == a.cls and rows[0]["when"].endswith(("AM", "PM"))
    c.history, c.log = [], ["2026-12-01T10:00:00+00:00 Officer Jane: posted 3 times"]
    assert tc.history_rows(reg, c) == [{"when": reg.local12("2026-12-01T10:00:00+00:00"), "by": "Officer Jane", "for": False, "uid": None, "who": None,
                                        "cls": None, "spec": None, "kind": "plan", "what": "Posted 3 times"}]


def test_the_picker_opens_with_what_the_member_answered(reg: Registry, cs):
    """Jon 2026-12-15: the card is shared, so Pick my times says what you picked (native stamps, your own clock)."""
    from oibot_gm import discord_times as dt

    c = post(reg, cs)
    m = reg.test_members()[0]
    assert dt.my_answer(c, m) == dt.NOT_PICKED
    tc.set_answer(reg, cs, c, m, None, [])
    assert dt.my_answer(c, m) == dt.PICKED_NONE
    tc.set_answer(reg, cs, c, m, None, [c.times[2].id, c.times[0].id])
    a = c.answers[str(m.discord_id)]
    lines = dt.my_answer(c, m).split("\n")
    assert lines[0] == f"You picked, as {a.character} · {a.spec}:"
    assert lines[1:] == [f"<t:{int(tc.start_of(t).timestamp())}:F>" for t in (c.times[0], c.times[2])]
    assert dt.picker_text(reg, c, m).startswith(f"**{tc.label(reg, c)}**\nYou picked")


def test_one_time_posts_early_with_signups_open_and_the_plan_goes_on(reg: Registry, rs, monkeypatch):
    """Post this roster now (the owner, 2026-12-15): one held time opens as its event with its roster posted and its
    signups open (no lock); the plan keeps taking answers for its other times, the posted time's people stay put, and
    Confirm later opens only the rest."""
    from fastapi.testclient import TestClient

    from oibot_gm import discord_times as dt
    from oibot_gm.web import app as web
    from test_member_inbox_web import WebNightBot
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    bot = WebNightBot(reg, rs)
    reg.config.signup_channel_id = bot.signup.id
    c = TestClient(web.create_app(bot))
    h = bearer()
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 3)]
    key = c.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    t1, t2, t3 = (t["id"] for t in c.get(f"/api/times/{key}", headers=h).json()["times"])
    ms = reg.test_members()
    for i, m in enumerate(ms):
        c.post(f"/api/times/{key}/answer", json={"member": str(m.discord_id), "times": [t1, t2]}, headers=h)
    assert c.post(f"/api/times/{key}/post-now", json={"time": t1, "preview": True}, headers=h).status_code == 400  # not held
    c.post(f"/api/times/{key}/held", json={"held": [t1, t2]}, headers=h)
    c.post(f"/api/times/{key}/fill", json={}, headers=h)
    c.post(f"/api/times/{key}/post", json={"time": t1, "post": "roster"}, headers=h)
    v = c.post(f"/api/times/{key}/keep-open", json={"time": t1, "on": True}, headers=h).json()["view"]
    assert v["times"][0]["keep_open"] is True and v["keep_open_label"] == "Keep signups open"
    box = c.post(f"/api/times/{key}/post-now", json={"time": t1, "preview": True}, headers=h).json()["box"]
    k = sum(1 for row in v["times"] if row["id"] == t1 for _ in row["placed"])
    assert box["verb"] == "Post now" and box["sentences"][0].endswith(f"opens with its roster of {k} posted and signups open.")
    assert box["sentences"][1] == "The plan keeps taking answers for its other times."
    assert box["diff"][0].endswith("· Roster, signups open")
    r = c.post(f"/api/times/{key}/post-now", json={"time": t1, "seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ch = tc.ChoiceStore(reg.store, GUILD).choices[key]
    assert ch.state == "open" and set(ch.events) == {t1} and tc.posted(ch) == {t1}
    ev = rs.events[ch.events[t1]]
    assert ev.state == "open" and ev.message_id and ev.board_channel_id, "the sheet and the roster are both up, nothing locked"
    on_t1 = sorted(u for u, t in ch.plan.items() if t == t1)
    assert sorted(u for u, sg in ev.signups.items() if sg.status == "in") == on_t1
    # the posted time is frozen: no move, no let-go, no re-post; Auto-fill and Reset keep its people
    who = on_t1[0]
    r = c.post(f"/api/times/{key}/move", json={"uid": who, "to": t2}, headers=h)
    assert r.status_code == 400 and "already posted" in r.json()["error"]
    assert c.post(f"/api/times/{key}/held", json={"held": [t2]}, headers=h).status_code == 400
    assert c.post(f"/api/times/{key}/post-now", json={"time": t1, "preview": True}, headers=h).status_code == 400
    c.post(f"/api/times/{key}/clear", json={}, headers=h)
    c.post(f"/api/times/{key}/fill", json={}, headers=h)
    ch = tc.ChoiceStore(reg.store, GUILD).choices[key]
    assert sorted(u for u, t in ch.plan.items() if t == t1) == on_t1, "a posted time's people stay put and play nothing else"
    # a member changing their answer keeps their seat on the posted time
    m = reg.members[int(who)]
    c.post(f"/api/times/{key}/answer", json={"member": who, "times": [t2]}, headers=h)
    assert tc.ChoiceStore(reg.store, GUILD).choices[key].plan.get(who) == t1
    # the card strikes the posted time and still takes answers for the others
    live = tc.ChoiceStore(reg.store, GUILD).choices[key]
    embed, view = dt.card(reg, live, bot.ico)
    assert "~~" in embed.description and view is not None
    # Confirm opens only the other held time
    box = c.post(f"/api/times/{key}/confirm", json={"preview": True}, headers=h).json()["box"]
    assert len(box["diff"]) == 1
    r = c.post(f"/api/times/{key}/confirm", json={"seen": box["fp"]}, headers=h)
    assert r.status_code == 200, r.text
    ch = tc.ChoiceStore(reg.store, GUILD).choices[key]
    assert ch.state == "confirmed" and set(ch.events) == {t1, t2} and ch.events[t1] == ev.key
    assert m.display_name not in {sg.display_name for sg in rs.events[ch.events[t2]].signups.values() if sg.status == "in"}


def test_the_wizard_posts_one_time_now_and_the_plan_stays_open(reg: Registry, rs, monkeypatch):
    import asyncio

    from oibot_gm import discord_registry
    from oibot_gm import discord_times as dt
    from oibot_gm import flows_times  # noqa: F401 — registers the flow
    from oibot_gm.wizard import FLOWS
    from test_member_inbox_web import WebNightBot
    from wizard_harness import Harness

    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)
    bot = WebNightBot(reg, rs)
    reg.config.signup_channel_id = bot.signup.id
    h = Harness(reg, rs, client=bot)

    async def go():
        c, _ = await dt.post(bot, reg, "barrow_deeps", starts(reg, 2), None, "t")
        t1, t2 = (t.id for t in c.times)
        for m in reg.test_members()[:12]:
            await dt.answer(bot, reg, c, m, None, [t1, t2])
        tc.set_held(reg, dt.store(bot, reg), c, [t1, t2], "t")
        tc.auto_fill(reg, dt.store(bot, reg), c, "t")
        await FLOWS["raid_times"](h.command(), reg)
        await h.pick("Open a plan", c.key)
        await h.press("Post one time now")
        await h.pick("Pick a time", t1)
        await h.pick("Post as", "roster")
        await h.pick("Roster", "keep")
        assert c.keep_open == [t1]
        await h.press("Continue")
        assert "**Post " in h.text and "signups open" in h.text
        await h.press("Post now")
        assert "roster with signups open opened" in h.text and "~~<t:" in h.text
        assert c.state == "open" and tc.posted(c) == {t1}
        assert h.buttons().count("Post one time now") == 1
        return c, t1
    c, t1 = asyncio.run(go())
    ev = rs.events[c.events[t1]]
    assert ev.state == "open" and ev.board_channel_id


def test_closing_the_times_dropdown_saves_the_answer(reg: Registry, cs, monkeypatch):
    """Video 2026-12-20 ('I signed up but it shows I didn't'): a member ticked four times and pressed Save with the
    dropdown open. That click only closed the dropdown, so nothing was saved. Closing the dropdown now saves: the view
    is redrawn at once, the answer written once, the header then names the saved times, and the card is redrawn after.
    There is no Save button left to press in vain."""
    import asyncio

    from types import SimpleNamespace as NS

    import discord

    from oibot_gm import discord_times as dt

    c = post(reg, cs)
    m = reg.test_members()[0]
    calls, order = [], []
    real = tc.set_answer

    def counted(*a, **kw):
        calls.append((a[4], a[5], kw.get("spec")))
        return real(*a, **kw)

    async def redraw(bot, r, ch):
        order.append("card")

    monkeypatch.setattr(tc, "set_answer", counted)
    monkeypatch.setattr(dt, "store", lambda b, r: cs)
    monkeypatch.setattr(dt, "refresh_card", redraw)

    class Resp:
        def __init__(self, log):
            self.log = log

        async def edit_message(self, **kw):
            order.append("view")
            self.log.append(("edit", kw))

    def inter(log):
        async def edit_original_response(**kw):
            order.append("header")
            log.append(("final", kw))
        return NS(response=Resp(log), edit_original_response=edit_original_response)

    async def go():
        view = dt.picker(NS(), reg, c, m, inter([]))
        assert not [x for x in view.children if isinstance(x, discord.ui.Button)]
        times = next(x for x in view.children if getattr(x, "placeholder", None) == "Times")
        times._values = [c.times[0].id, c.times[2].id]
        log = []
        await times.callback(inter(log))
        await asyncio.sleep(0)
        assert [x[0] for x in log] == ["edit", "final"]
        assert len(calls) == 1 and sorted(calls[0][1]) == sorted([c.times[0].id, c.times[2].id])
        assert order == ["view", "header", "card"]
        assert log[-1][1]["content"] == dt.picker_text(reg, c, m) and "You picked" in log[-1][1]["content"]
        again = next(x for x in view.children if getattr(x, "placeholder", None) == "Times")
        assert {o.value for o in again.options if o.default} == {c.times[0].id, c.times[2].id}
    asyncio.run(go())


def test_the_card_lists_who_answered_and_which_members_have_not(reg: Registry, cs, monkeypatch):
    """Jon 2026-12-19: the card is shared, so it lists everyone who answered and every raider who hasn't, one per line
    with a spec icon, so a member finds their own name. Guests, members below the raider rank (Jon 2026-12-28), test
    puppets and people who left are not chased; with no guild roster read, everyone registered is."""
    from oibot_gm import discord_armory
    from oibot_gm import discord_times as dt
    from oibot_gm import standing

    puppets = reg.test_members()
    waiting, guest, gone, answered, low = [*puppets[:4], puppets[6]]
    for m in (waiting, guest, gone, answered, low):
        m.test = False
    gone.left_at = "2026-12-01T00:00:00+00:00"
    monkeypatch.setattr(discord_armory, "guild_standing", lambda r, m: ("guest", None) if m is guest else ("member", 3 if m is low else 2))
    monkeypatch.setattr(standing, "guild_ranks_in_use", lambda r: True)
    c = post(reg, cs, 2)
    tc.set_answer(reg, cs, c, answered, None, [c.times[0].id])
    tc.set_answer(reg, cs, c, puppets[5], None, [])
    e, _ = dt.card(reg, c, lambda kind, key: f"[{key}]")
    got = {f.name: f.value.splitlines() for f in e.fields}
    a, p5 = c.answers[str(answered.discord_id)], c.answers[str(puppets[5].discord_id)]
    assert got["2 answered"] == sorted([f"[{x.cls}:{x.spec}] {x.character}" for x in (a, p5)], key=lambda l: l.split("] ")[1].lower())
    main = tc.characters(reg, waiting)[0]
    assert got["1 raider not answered"] == [f"[{main['cls']}:{main['spec']}] {main['label']}"]
    names = lambda: {f.name for f in dt.card(reg, c, lambda kind, key: "")[0].fields}  # noqa: E731
    reg.config.raider_rank = 4
    assert "2 raiders not answered" in names(), "the cutoff is Config's"
    monkeypatch.setattr(discord_armory, "guild_standing", lambda r, m: (None, None))
    monkeypatch.setattr(standing, "guild_ranks_in_use", lambda r: False)
    assert "3 not answered" in names(), "no roster read: everyone registered"
    assert all(f.inline for f in e.fields)


def test_a_long_name_list_stays_inside_one_field(reg: Registry):
    from oibot_gm import discord_times as dt

    people = [{"character": f"Character{i:03d}", "cls": "Warrior", "spec": "Fury"} for i in range(60)]
    text = dt._names(lambda k, v: "<:warrior_fury:123456789012345678>", people)
    assert len(text) <= dt.FIELD_MAX and text.splitlines()[-1].startswith("and ") and text.endswith(" more")
    shown = len(text.splitlines()) - 1
    assert text.splitlines()[-1] == f"and {60 - shown} more"


def test_edit_plan_changes_when_answers_close(reg: Registry, cs):
    from datetime import datetime, timedelta, timezone

    c = post(reg, cs)
    n, soon = len(c.history), datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=3)
    tc.edit(reg, cs, c, "t", closes=soon)
    assert datetime.fromisoformat(c.closes_at) == soon and c.history[-1].text == f"Set answers to close {reg.local12(soon)}"
    tc.edit(reg, cs, c, "t", closes=soon.astimezone(reg.tz))
    assert len(c.history) == n + 1, "the same moment is no change"
    with pytest.raises(RegistryError, match="can't close in the past"):
        tc.edit(reg, cs, c, "t", name="Kept out", closes=soon - timedelta(hours=4))
    assert c.name is None and datetime.fromisoformat(c.closes_at) == soon
    c.closes_at = (soon - timedelta(hours=9)).isoformat()
    assert tc.closed(c)
    tc.edit(reg, cs, c, "t", closes=soon)
    assert not tc.closed(c), "a later time opens the answers again"
    tc.edit(reg, cs, c, "t", closes="")
    assert c.closes_at is None and tc.state_words(reg, c) == "Answers are open"


def test_edit_plans_answers_close_on_the_site_redraws_a_closed_card(reg: Registry, rs, monkeypatch):
    import asyncio
    from datetime import timedelta

    from fastapi.testclient import TestClient

    from oibot_gm import discord_times as dt
    from oibot_gm.web import app as web
    from test_mcp import TOKEN, bearer

    monkeypatch.setenv(web.MCP_TOKEN_ENV, TOKEN)
    bot, _r = _rooms(reg, rs)
    h, cl = bearer(), TestClient(web.create_app(bot))
    when = [s.strftime("%Y-%m-%d %H:%M") for s in starts(reg, 3)]
    key = cl.post("/api/times", json={"raid": "barrow_deeps", "starts": when}, headers=h).json()["key"]
    c = dt.store(bot, reg).choices[key]
    c.closes_at = (reg.now_local() - timedelta(hours=1)).isoformat()
    asyncio.run(dt.close_due(bot, reg))
    assert (reg.key, key) in dt._CLOSED_DRAWN
    r = cl.post(f"/api/times/{key}/edit", json={"closes": when[0]}, headers=h)
    v = r.json()["view"]
    assert v["closes_local"] == when[0] and not v["closed"] and v["today"] == reg.now_local().strftime("%Y-%m-%d")
    assert (reg.key, key) not in dt._CLOSED_DRAWN, "drawn once more when they close again"
    assert cl.post(f"/api/times/{key}/edit", json={"closes": "2020-01-01 10:00"}, headers=h).status_code == 400
    assert cl.post(f"/api/times/{key}/edit", json={"closes": ""}, headers=h).json()["view"]["closes_local"] is None
