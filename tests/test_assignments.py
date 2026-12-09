"""Assignments on the raid board (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §3, §4): the stored
model, the candidates and the one write path (assignments.apply)."""
from __future__ import annotations

import json

import pytest

from oibot_gm import assignments as asg
from oibot_gm import raidcycle as rc
from oibot_gm.models import Player, RosterResult

# made-up people: name → (class, spec, answer)
PEOPLE = {
    "Brakk": ("Warrior", "Protection", "in"),
    "Odda": ("Rogue", "Combat", "in"),
    "Sile": ("Druid", "Guardian", "in"),
    "Fen": ("Druid", "Balance", "in"),
    "Thorn": ("Warlock", "Affliction", "in"),
    "Nyx": ("Warlock", "Destruction", "in"),
    "Morwen": ("Paladin", "Holy", "in"),
    "Tessa": ("Paladin", "Retribution", "in"),
    "Aldric": ("Warrior", "Fury", "sub"),   # a Bench answer
    "Rook": ("Warrior", "Arms", "sub"),     # a Bench answer nobody placed
    "Ilse": ("Hunter", "Marksmanship", "in"),
}


def _signups(reg, names):
    out = {}
    for i, n in enumerate(names):
        cls, spec, status = PEOPLE[n]
        uid = 9000 + i
        out[str(uid)] = rc.Signup(discord_id=uid, display_name=n, character=n, cls=cls, spec=spec,
                                  role=reg.profile.spec(cls, spec).role, status=status)
    return out


def open_event(reg, layout, extra=()):
    names = [n for g in layout for n in g] + list(extra)
    return rc.RaidEvent(key="bd-test01", team="bd-test01", instance="barrow_deeps", starts_at="2026-12-20T19:30:00-08:00",
                        signups=_signups(reg, names), layout=layout)


def locked_event(reg, rosters):
    """`rosters` = per roster its groups of names (barrow_deeps: 10 seats, two groups of five)."""
    ev = open_event(reg, [g for r in rosters for g in r])
    uid = {s.display_name: s.discord_id for s in ev.signups.values()}
    res = []
    for groups in rosters:
        sel = [Player(signup_name=n, pos=0, discord_id=uid[n], status="signed", cls=PEOPLE[n][0], spec=PEOPLE[n][1],
                      role=reg.profile.spec(PEOPLE[n][0], PEOPLE[n][1]).role) for g in groups for n in g]
        res.append(RosterResult(selected=sel, benched=[], groups=[list(g) for g in groups], group_reports=[], objective=0,
                                synergy_value=0, role_counts={}, advisories=[]))
    ev.rosters, ev.state, ev.layout = res, "locked", None
    return ev


def test_row_gives_refuses_again_takes_off_and_clears(reg):
    ev = open_event(reg, [["Brakk", "Odda", "Sile", "Fen", "Ilse"]])
    line = asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    assert line == "Brakk has Sunder Armor."
    ra = ev.assignments["0"]
    assert ra.rows == {"armor": ["Brakk"]}
    assert ra.holders["Brakk"].cls == "Warrior" and ra.holders["Brakk"].spec == "Protection" and ra.holders["Brakk"].uid
    assert ev.assign_groups == 2
    # another candidate is added beside them (Jon, 2026-12-09: two on Armor); the rogue brings the other spell
    assert asg.apply(reg, ev, 0, "row:armor", member="Odda") == "Odda has Expose Armor."
    assert ra.rows == {"armor": ["Brakk", "Odda"]} and set(ra.holders) == {"Brakk", "Odda"}
    assert [c["name"] for c in asg.candidates(reg, ev, 0, "armor") if c["on"]] == ["Brakk", "Odda"]
    # "off" takes it from that one person alone
    assert asg.apply(reg, ev, 0, "row:armor", member="Brakk", value="off") == "Brakk no longer keeps up Armor."
    assert ra.rows == {"armor": ["Odda"]} and set(ra.holders) == {"Odda"}
    # explicit intent (ruling R7): giving it to the one who has it is refused, never a toggle
    with pytest.raises(asg.AssignError, match=r"^Odda already has Expose Armor\.$"):
        asg.apply(reg, ev, 0, "row:armor", member="Odda")
    assert ra.rows == {"armor": ["Odda"]}
    # "off" takes it from someone who does not hold it: refused; from the holder: cleared
    with pytest.raises(asg.AssignError, match=r"^Brakk does not keep up Armor\.$"):
        asg.apply(reg, ev, 0, "row:armor", member="Brakk", value="off")
    asg.apply(reg, ev, 0, "row:armor", member="Odda", value="off")
    assert ra.rows == {} and ra.holders == {}
    # no member clears it whoever holds it; nobody holding it is refused
    asg.apply(reg, ev, 0, "row:attack_power", member="Sile")
    assert [c for c in asg.candidates(reg, ev, 0, "attack_power") if c["on"]][0]["spell"] == "Demoralizing Roar"
    assert asg.apply(reg, ev, 0, "row:attack_power") == "Sile no longer keeps up Attack power."
    assert ra.rows == {} and ra.holders == {}
    with pytest.raises(asg.AssignError, match=r"^Nobody keeps up Attack power, so there is nothing to clear\.$"):
        asg.apply(reg, ev, 0, "row:attack_power", value="off")
    with pytest.raises(asg.AssignError, match=r"^A debuff is given to a person or taken off them, and nothing else\.$"):
        asg.apply(reg, ev, 0, "row:armor", member="Brakk", value="on")
    # an unknown row and a person who cannot do the row are refused, in one sentence
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "row:nope", member="Brakk")
    with pytest.raises(asg.AssignError) as e:
        asg.apply(reg, ev, 0, "row:attack_power", member="Fen")  # a Balance druid has no roar
    assert str(e.value).endswith(".") and "\n" not in str(e.value)
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "nonsense", member="Brakk")


def test_row_offers_only_eligible_people_on_that_roster(reg):
    ev = open_event(reg, [["Brakk", "Odda", "Fen", "Aldric"]], extra=["Rook"])
    asg.stamp_groups(reg, ev)
    names = [c["name"] for c in asg.candidates(reg, ev, 0, "armor")]
    assert names == ["Brakk", "Odda", "Aldric"]  # a hand-placed Bench answer is offered; Rook (unplaced) is not
    c = asg.candidates(reg, ev, 0, "armor")[1]
    assert c == {"name": "Odda", "cls": "Rogue", "spell": "Expose Armor", "art": "ability_warrior_riposte", "abbr": "EA", "on": False}
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "row:armor", member="Rook")
    assert asg.candidates(reg, ev, 0, "faerie_fire")[0]["name"] == "Fen"
    assert asg.candidates(reg, ev, 0, "hunters_mark") == []
    assert [p["name"] for p in asg.people(reg, ev, 0, ["Warrior:*"])] == ["Brakk", "Aldric"]


def test_kit_choice_per_person_and_same_choice_twice_is_allowed(reg):
    ev = open_event(reg, [["Thorn", "Nyx", "Brakk"]])
    assert asg.apply(reg, ev, 0, "kit:curse", member="Thorn", value="elements") == "Thorn brings Curse of the Elements."
    asg.apply(reg, ev, 0, "kit:curse", member="Nyx", value="elements")
    ra = ev.assignments["0"]
    assert ra.kits == {"curse": {"Thorn": "elements", "Nyx": "elements"}}
    asg.apply(reg, ev, 0, "kit:curse", member="Nyx", value="recklessness")
    assert ra.kits["curse"]["Nyx"] == "recklessness"
    asg.apply(reg, ev, 0, "kit:curse", member="Thorn", value="")
    assert ra.kits == {"curse": {"Nyx": "recklessness"}} and set(ra.holders) == {"Nyx"}
    for bad in (dict(member="Brakk", value="elements"), dict(member="Nyx", value="shadow")):
        with pytest.raises(asg.AssignError):
            asg.apply(reg, ev, 0, "kit:curse", **bad)
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "kit:nope", member="Nyx", value="elements")


def test_blessing_all_then_cell_override_then_all_clears_overrides(reg):
    ev = open_event(reg, [["Morwen", "Tessa", "Brakk", "Thorn"]])
    asg.apply(reg, ev, 0, "bless:*", member="Morwen", value="kings")
    ra = ev.assignments["0"]
    assert asg.blessing_of(ra, "Morwen", "Warrior") == "kings"
    asg.apply(reg, ev, 0, "bless:Warrior", member="Morwen", value="might")
    asg.apply(reg, ev, 0, "bless:Warlock", member="Morwen", value="")
    assert asg.blessing_of(ra, "Morwen", "Warrior") == "might"
    assert asg.blessing_of(ra, "Morwen", "Warlock") == ""  # none, over the row's All
    assert asg.blessing_of(ra, "Morwen", "Priest") == "kings"
    assert asg.blessing_of(ra, "Tessa", "Warrior") == ""
    asg.apply(reg, ev, 0, "bless:*", member="Morwen", value="wisdom")
    assert ra.blessings == {"Morwen": {"*": "wisdom"}}
    assert asg.blessing_of(ra, "Morwen", "Warrior") == "wisdom"
    asg.apply(reg, ev, 0, "bless:*", member="Morwen", value="")
    assert ra.blessings == {} and ra.holders == {}
    for field, kw in (("bless:*", dict(member="Brakk", value="kings")), ("bless:*", dict(member="Tessa", value="salvation")),
                      ("bless:Gnome", dict(member="Tessa", value="kings"))):
        with pytest.raises(asg.AssignError):
            asg.apply(reg, ev, 0, field, **kw)


def test_label_add_people_drop(reg):
    ev = open_event(reg, [["Brakk", "Odda", "Fen"]])
    asg.apply(reg, ev, 0, "label", value="add", text="  Kick rotation ")
    ra = ev.assignments["0"]
    assert [lb.text for lb in ra.labels] == ["Kick rotation"]
    asg.apply(reg, ev, 0, "label", member="Odda", value="on", text="kick rotation")
    asg.apply(reg, ev, 0, "label", member="Brakk", value="on", text="Kick rotation")
    first = asg.apply(reg, ev, 0, "label", member="Odda", value="on", text="Kick rotation")
    assert ra.labels[0].who == ["Odda", "Brakk"]  # added order, no doubles
    assert first.endswith(".")
    assert set(ra.holders) == {"Odda", "Brakk"}
    asg.apply(reg, ev, 0, "label", member="Odda", value="off", text="Kick rotation")
    assert ra.labels[0].who == ["Brakk"] and set(ra.holders) == {"Brakk"}
    for text in ("**x**\n@everyone", "a\u2028b", "a\x0bb", "tab\there", "x" * 41, "   ", "KICK ROTATION"):
        with pytest.raises(asg.AssignError):
            asg.apply(reg, ev, 0, "label", value="add", text=text)
    asg.apply(reg, ev, 0, "label", value="add", text="**x** @everyone")  # one line: kept as typed, escaped where printed
    assert ra.labels[1].text == "**x** @everyone"
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "label", member="Odda", value="on", text="Interrupts")
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "label", member="Rook", value="on", text="Kick rotation")
    asg.apply(reg, ev, 0, "label", value="drop", text="Kick rotation")
    assert [lb.text for lb in ra.labels] == ["**x** @everyone"] and ra.holders == {}


def test_two_rosters_keep_separate_sets(reg):
    a, b = ["Brakk", "Odda", "Thorn", "Morwen", "Fen"], ["Sile", "Nyx", "Tessa", "Aldric", "Ilse"]
    ev = open_event(reg, [a, [], b, []])
    asg.apply(reg, ev, 1, "row:armor", member="Aldric")
    assert asg.roster_names(ev) == [set(a), set(b)]
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "row:armor", member="Aldric")  # on the other roster
    asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    assert ev.assignments["0"].rows == {"armor": ["Brakk"]} and ev.assignments["1"].rows == {"armor": ["Aldric"]}
    # locked: the rosters are the truth
    lk = locked_event(reg, [[a, []], [b, []]])
    assert asg.roster_names(lk) == [set(a), set(b)]
    asg.apply(reg, lk, 1, "kit:curse", member="Nyx", value="weakness")
    with pytest.raises(asg.AssignError):
        asg.apply(reg, lk, 0, "kit:curse", member="Nyx", value="weakness")
    assert "0" not in lk.assignments
    with pytest.raises(asg.AssignError):
        asg.apply(reg, lk, 5, "label", value="add", text="Interrupts")


def test_old_event_file_loads_empty(reg):
    ev = open_event(reg, [["Brakk"]])
    doc = json.loads(ev.model_dump_json())
    doc.pop("assignments"), doc.pop("assign_groups")
    old = rc.RaidEvent.model_validate(doc)
    assert old.assignments == {} and old.assign_groups == 0
    asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    back = rc.RaidEvent.model_validate_json(ev.model_dump_json())
    assert back.assignments["0"].rows == {"armor": ["Brakk"]} and back.assign_groups == 2


def test_refused_kit_choice_leaves_no_empty_kit(reg):
    ev = open_event(reg, [["Thorn", "Brakk"]])
    asg.apply(reg, ev, 0, "label", value="add", text="Interrupts")
    with pytest.raises(asg.AssignError):
        asg.apply(reg, ev, 0, "kit:curse", member="Thorn", value="shadow")
    assert ev.assignments["0"].kits == {}


def test_holder_record_kept_when_one_of_two_jobs_goes(reg):
    ev = open_event(reg, [["Brakk", "Odda"]])
    asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    asg.apply(reg, ev, 0, "label", value="add", text="Kick rotation")
    asg.apply(reg, ev, 0, "label", member="Brakk", value="on", text="Kick rotation")
    ra = ev.assignments["0"]
    ev.signups[next(k for k, s in ev.signups.items() if s.display_name == "Brakk")].spec = "Fury"
    asg.apply(reg, ev, 0, "row:armor", member="Brakk", value="off")  # the row goes, the label stays
    assert ra.rows == {} and ra.labels[0].who == ["Brakk"]
    assert ra.holders["Brakk"].spec == "Protection"  # the record of when they got their first job


def test_label_of_forty_characters_and_refusals_read_as_sentences(reg):
    ev = open_event(reg, [["Brakk"]])
    asg.apply(reg, ev, 0, "label", value="add", text="y" * 40)
    assert ev.assignments["0"].labels[0].text == "y" * 40
    with pytest.raises(asg.AssignError) as e:
        asg.apply(reg, ev, 0, "label", member="Brakk", value="on", text="  ")
    assert "called ." not in str(e.value) and str(e.value).endswith(".")
    with pytest.raises(asg.AssignError) as e:
        asg.apply(reg, ev, 0, "nonsense", member="Brakk")
    assert "bring" in str(e.value)


def test_view_writes_nothing_on_the_event(reg):
    """A read is pure (Task 4 review): view cuts the board by the registry's count but never stamps assign_groups."""
    a, b = ["Brakk", "Odda", "Thorn", "Morwen", "Fen"], ["Sile", "Nyx", "Tessa", "Aldric", "Ilse"]
    ev = open_event(reg, [a, [], b, []])
    before = ev.model_dump()
    assert ev.assign_groups == 0
    second = asg.view(reg, ev, 1)
    assert {p["name"] for p in second["people"]} == set(b)  # still cut into two rosters
    asg.candidates(reg, ev, 0, "armor")
    asg.people(reg, ev, 0, ["Warlock:*"])
    assert ev.assign_groups == 0 and ev.model_dump() == before


def test_resolve_words_names_rows_choices_and_classes(reg):
    """Plain text's words onto the field grammar's ids (configops' run_assign): a spell, its abbreviation or a row's
    name finds the row; one word of a choice's name finds the choice; a class by its plural; words that name nothing
    (or several things) stay as written, so apply refuses them in its own sentence."""
    r = asg.resolve_words
    assert r(reg, "row:sunder") == ("row:armor", "") and r(reg, "row:Expose Armor") == ("row:armor", "")
    assert r(reg, "row:FF") == ("row:faerie_fire", "") and r(reg, "row:demoralizing") == ("row:attack_power", "")
    assert r(reg, "row:fireball") == ("row:fireball", "")
    assert r(reg, "kit:Curses", "recklessness") == ("kit:curse", "recklessness") and r(reg, "kit:curse", "CoE") == ("kit:curse", "elements")
    assert r(reg, "kit:curse", "none") == ("kit:curse", "") and r(reg, "kit:curse", "of") == ("kit:curse", "of"), "several choices: as written"
    assert r(reg, "bless:everyone", "kings") == ("bless:*", "kings") and r(reg, "bless:warriors", "Blessing of Might") == ("bless:Warrior", "might")
    assert r(reg, "label", "add") == ("label", "add")
    assert asg.roster_count(reg, open_event(reg, [["Brakk", "Odda"], ["Sile"]])) == 1


def test_mine_lists_rows_kits_blessings_then_labels(reg):
    """A member's own jobs (Task 7): debuff spells, kit choices, their blessing line without their name, labels — plain
    names, no markdown, only the roster they are on."""
    ev = locked_event(reg, [[["Brakk", "Odda", "Thorn", "Tessa", "Fen"]], [["Nyx", "Morwen", "Sile", "Ilse", "Aldric"]]])
    asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    asg.apply(reg, ev, 0, "row:thunder_clap", member="Brakk")
    asg.apply(reg, ev, 0, "kit:judgement", member="Tessa", value="wisdom")
    asg.apply(reg, ev, 0, "bless:*", member="Tessa", value="kings")
    asg.apply(reg, ev, 0, "bless:Warrior", member="Tessa", value="might")
    asg.apply(reg, ev, 0, "label", value="add", text="**Kicks** _now_")
    asg.apply(reg, ev, 0, "label", member="Tessa", value="on", text="**Kicks** _now_")
    asg.apply(reg, ev, 0, "label", member="Brakk", value="on", text="**Kicks** _now_")
    asg.apply(reg, ev, 1, "kit:curse", member="Nyx", value="elements")
    assert asg.mine(reg, ev, "Brakk") == ["Sunder Armor", "Thunder Clap", "**Kicks** _now_"]
    tessa = asg.mine(reg, ev, "Tessa")
    assert tessa[0] == "Judgement of Wisdom" and tessa[-1] == "**Kicks** _now_" and len(tessa) == 3
    assert tessa[1].startswith("Might: warriors") and tessa[1].endswith("Kings: everyone else") and "Tessa" not in tessa[1]
    assert asg.mine(reg, ev, "Nyx") == ["Curse of the Elements"]
    assert asg.mine(reg, ev, "Nyx", roster=0) == [] and asg.mine(reg, ev, "Odda") == [] and asg.mine(reg, ev, "Rook") == []
    # the post still prints the paladin's name, escaped
    from oibot_gm.constants import PAGE_WORDS

    post = dict(asg.post_sections(reg, ev, 0))
    assert post[PAGE_WORDS["assignments"]["blessings"]] == [f"**Tessa** — {tessa[1]}"]


def test_mine_with_no_assignments_works_out_no_roster(reg, monkeypatch):
    """An event with no assignments answers [] before any roster is worked out (M1); mine_all reads a roster once for
    every seat and agrees with mine (M2)."""
    ev = locked_event(reg, [[["Brakk", "Odda", "Thorn", "Tessa", "Fen"]]])
    calls = []
    real = asg.groups_of
    monkeypatch.setattr(asg, "groups_of", lambda r, e: calls.append(e.key) or real(r, e))
    assert asg.mine(reg, ev, "Brakk") == [] and asg.jobs_of(reg, ev, 9000) == [] and calls == []
    asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    asg.apply(reg, ev, 0, "kit:curse", member="Thorn", value="elements")
    calls.clear()
    everyone = asg.mine_all(reg, ev, 0)
    assert len(calls) == 1
    assert everyone == {"Brakk": ["Sunder Armor"], "Thorn": ["Curse of the Elements"]}
    assert all(asg.mine(reg, ev, n) == everyone.get(n, []) for n in ("Brakk", "Odda", "Thorn", "Tessa", "Fen"))


def test_parity_one_write_path(reg, rs, monkeypatch):
    """Every officer surface reaches RaidMixin.assign, the one write (plan: "All four officer surfaces call one write"):
    the site's route, the MCP tool (through that route), configops' apply (plain text) and the /raid assign wizard. A spy
    on RaidMixin.assign records each call, then runs the real write."""
    import asyncio

    import httpx
    from conftest import OWNER
    from fastapi.testclient import TestClient
    from test_assignments_ops import assign_event
    from test_member_inbox_web import OFFICER, SECRET, TOKEN, WebNightBot, as_user
    from test_parity_verbs import Bot
    from wizard_harness import Harness

    from oibot_gm import configops, discord_registry
    from oibot_gm import mcp_server as ms
    from oibot_gm import wizard_flows  # noqa: F401 — registers the flows
    from oibot_gm.configops import ConfigOp
    from oibot_gm.constants import PAGE_WORDS
    from oibot_gm.discord_raid import RaidMixin
    from oibot_gm.web import app as web
    from oibot_gm.wizard import FLOWS

    calls, real = [], RaidMixin.assign

    async def spy(self, reg_, rs_, ev, r, field, member="", value="", text="", **kw):
        calls.append((field, member, value, text, kw["via"]))
        return await real(self, reg_, rs_, ev, r, field, member, value, text, **kw)
    monkeypatch.setattr(RaidMixin, "assign", spy)
    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: True)
    for k, v in ((web.MCP_TOKEN_ENV, TOKEN), ("OIBOT_WEB_SECRET", SECRET), ("OIBOT_WEB_URL", "http://127.0.0.1:8788")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("OIBOT_WEB_DEV", raising=False)
    monkeypatch.delenv("OIBOT_WEB_SESSION_EPOCH", raising=False)
    ev = assign_event(reg, rs)
    c = TestClient(web.create_app(WebNightBot(reg, rs)))

    # the site's press
    r = c.post(f"/api/run/{ev.key}/assign", json={"field": "row:armor", "member": "Brakk"}, headers=as_user(c, OFFICER))
    assert r.status_code == 200, r.text
    # MCP's assign: the tool posts the same route
    def forward(request: httpx.Request) -> httpx.Response:
        got = c.request(request.method, request.url.path, content=request.content, headers=dict(request.headers))
        return httpx.Response(got.status_code, content=got.content, headers={"content-type": "application/json"})
    ms.use(ms.Api(url="http://bot", token=TOKEN, transport=httpx.MockTransport(forward)))
    try:
        assert ms.assign(ev.key, "row:faerie_fire", "Sile") == "Sile has Faerie Fire."
    finally:
        ms.use(None)
    # plain text: configops' apply
    op = ConfigOp(op="run_assign", target=ev.key, field="kit:curse", member="Nyx", value="recklessness")
    asyncio.run(configops.apply_async(reg, op, "Officer", True, bot=Bot(reg, rs), by_id=OWNER, via="web"))
    # the wizard
    h = Harness(reg, rs, client=Bot(reg, rs))

    async def wizard():
        await FLOWS["raid_assign"](h.command(), reg)
        await h.press(PAGE_WORDS["assignments"]["blessings"])
        sel = h.screen["view"].children[0]
        await h.pick("Pick a paladin", next(o.value for o in sel.options if o.label == "Tessa"))
        sel = next(s for s in h.screen["view"].children if getattr(s, "placeholder", "") == PAGE_WORDS["assignments"]["all"])
        await h.pick(PAGE_WORDS["assignments"]["all"], next(o.value for o in sel.options if o.label == "Blessing of Kings"))
    asyncio.run(wizard())

    assert [cl[:3] for cl in calls] == [("row:armor", "Brakk", ""), ("row:faerie_fire", "Sile", ""), ("kit:curse", "Nyx", "recklessness"),
                                       ("bless:*", "Tessa", "kings")], calls
    assert calls[-1][-1] == "discord"
    ra = rs.events[ev.key].assignments["0"]
    assert ra.rows == {"armor": ["Brakk"], "faerie_fire": ["Sile"]} and ra.kits == {"curse": {"Nyx": "recklessness"}} and ra.blessings == {"Tessa": {"*": "kings"}}


def test_a_row_holds_several_people_and_the_post_reads_each_spell(reg):
    ev = open_event(reg, [["Brakk", "Odda", "Sile", "Fen", "Ilse"]])
    asg.apply(reg, ev, 0, "row:armor", member="Brakk")
    asg.apply(reg, ev, 0, "row:armor", member="Odda")
    ra = ev.assignments["0"]
    assert ra.rows == {"armor": ["Brakk", "Odda"]}
    debuffs = dict(asg.post_sections(reg, ev, 0))["Debuffs"]
    assert debuffs == ["Sunder Armor — **Brakk**", "Expose Armor — **Odda**"]
    assert asg.mine(reg, ev, "Brakk") == ["Sunder Armor"] and asg.mine(reg, ev, "Odda") == ["Expose Armor"]
    # no member clears it from everyone
    assert asg.apply(reg, ev, 0, "row:armor") == "Brakk and Odda no longer keep up Armor."
    assert ra.rows == {} and ra.holders == {}


def test_a_row_saved_with_one_name_reads_as_a_list():
    from oibot_gm.assignments import RosterAssignments

    assert RosterAssignments.model_validate({"rows": {"armor": "Brakk", "faerie_fire": ""}}).rows == {"armor": ["Brakk"]}
