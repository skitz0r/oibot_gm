"""Assignments over plain text (spec docs/superpowers/specs/2026-12-02-board-assignments-design.md §5; plan Task 8): the
op `run_assign` (target = the event, field = [<roster>/]<job>, member, value, text) is previewed in Confirm-rule
sentences, refused in assignments' own one sentence, and applied through RaidMixin.assign; the parser's context
carries each live roster's Assignments. The bot is the real RaidMixin over a recording fake (test_parity_verbs.Bot); no
model is called (a stub provider hands back the ops)."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from conftest import OWNER, open_test_run
from test_confirm_readability import lint
from test_parity_verbs import Bot

from oibot_gm import assignments as asg
from oibot_gm import configops
from oibot_gm import raidcycle as rc
from oibot_gm.configops import ConfigOp, ConfigRequest
from oibot_gm.registry import RegistryError

# made-up people: name → (class, spec)
PEOPLE = {
    "Brakk": ("Warrior", "Protection"), "Odda": ("Rogue", "Combat"), "Sile": ("Druid", "Guardian"), "Fen": ("Druid", "Balance"),
    "Ilse": ("Hunter", "Marksmanship"), "Thorn": ("Warlock", "Affliction"), "Nyx": ("Warlock", "Destruction"),
    "Morwen": ("Paladin", "Holy"), "Tessa": ("Paladin", "Retribution"), "Aldric": ("Warrior", "Fury"), "Rook": ("Warrior", "Arms"),
}
NAMES = set(PEOPLE)
ONE_ROSTER = [["Brakk", "Odda", "Sile", "Fen", "Ilse"], ["Thorn", "Nyx", "Morwen", "Tessa"]]
TWO_ROSTERS = ONE_ROSTER + [["Aldric"], []]


def assign_event(reg, rs, layout=ONE_ROSTER, bench=("Rook",)):
    """A live Barrow Deeps event (two groups make a roster) whose officers' board is `layout`; `bench` joined, unplaced."""
    ev = open_test_run(reg, rs)
    names = [n for g in layout for n in g] + list(bench)
    ev.signups = {}
    for i, n in enumerate(names):
        cls, spec = PEOPLE[n]
        ev.signups[str(7100 + i)] = rc.Signup(discord_id=7100 + i, display_name=n, character=n, cls=cls, spec=spec,
                                               role=reg.profile.spec(cls, spec).role, status="in")
    ev.layout = [list(g) for g in layout]
    rs.save(ev, "board (t)")
    return ev


def apply(reg, bot, op):
    return asyncio.run(configops.apply_async(reg, op, "Officer", True, bot=bot, by_id=OWNER, via="web"))


def op(ev, field, member="", value="", text=""):
    return ConfigOp(op="run_assign", target=ev.key, field=field, member=member or None, value=value or None, text=text or None)


class Stub:
    """A provider that answers every parse with the ConfigRequest it was given, and keeps the context it was sent."""

    def __init__(self):
        self.users, self.req = [], None

    def complete(self, workload, system, user, schema):
        self.users.append(user)
        return self.req


def test_plain_text_examples_become_run_assign(reg, rs):
    bot = Bot(reg, rs)
    ev = assign_event(reg, rs)
    when, raid = configops.run_words(reg, ev), "Barrow Deeps"
    stub = Stub()
    cases = [
        ("put Brakk on sunder", [op(ev, "row:sunder", "Brakk")], [f"Brakk takes Sunder Armor on {raid}."]),
        ("Nyx curses recklessness", [op(ev, "kit:curse", "Nyx", "recklessness")], [f"Nyx brings Curse of Recklessness on {raid}."]),
        ("Tessa blesses everyone with kings", [op(ev, "bless:everyone", "Tessa", "kings")], [f"Tessa gives Blessing of Kings to every class on {raid}."]),
        ("add a label Interrupts with Sile, Fen", [op(ev, "label", "Sile, Fen", "add", "Interrupts")],
         [f"{raid} gets the label Interrupts. Sile and Fen go on it."]),
    ]
    for text, ops, said in cases:
        stub.req = ConfigRequest(kind="change", ops=ops, reply="")
        got = configops.parse(stub, reg, text, "Officer", officer=True)
        assert [configops.describe(reg, o, strict=True) for o in got.ops] == said, text
        assert not lint(said, NAMES), lint(said, NAMES)
        for o in got.ops:
            assert apply(reg, bot, o).startswith(f"{when}: ")
    context = stub.users[0]
    assert "Assignment ids (run_assign" in context and "armor = Sunder Armor / Expose Armor" in context and "kit curse: recklessness" in context
    assert f"{ev.key} r1" not in context, "nothing assigned yet: no per-roster block (the board names everyone)"
    ra = rs.events[ev.key].assignments["0"]
    assert ra.rows == {"armor": ["Brakk"]} and ra.kits == {"curse": {"Nyx": "recklessness"}} and ra.blessings == {"Tessa": {"*": "kings"}}
    assert [(lb.text, lb.who) for lb in ra.labels] == [("Interrupts", ["Sile", "Fen"])]
    assert any(line.endswith("(by Officer).") and "Brakk has Sunder Armor" in line for line in ev.log), "RaidMixin.assign wrote it"
    stub.req = ConfigRequest(kind="ignore", reply="")
    configops.parse(stub, reg, "hello", "Officer", officer=True)
    after = stub.users[-1]
    assert f"{ev.key} r1 armor Brakk · curse Nyx=recklessness · blessings Tessa *=kings · label Interrupts: Sile, Fen" in after, after
    assert "Odda" not in after.split("What is assigned")[1], "only what is assigned, never the candidates"


def test_refusal_reads_as_one_sentence(reg, rs):
    bot = Bot(reg, rs)
    ev = assign_event(reg, rs)
    for o, why in ((op(ev, "row:faerie fire", "Odda"), "Odda cannot keep up Faerie Fire."),
                   (op(ev, "row:fireball", "Brakk"), "This game has no debuff called fireball."),
                   (op(ev, "row:sunder", "Rook"), "Rook is not in a group of this roster."),
                   (op(ev, "kit:curse", "Thorn", "agony"), "Curses has no choice called agony."),
                   (op(ev, "bless:*", "Brakk", "kings"), "Brakk cannot give Blessings."),
                   (op(ev, "label", "Sile", "on", "Tanks"), "This roster has no label called Tanks."),
                   (op(ev, "kit:curse", "Nyx, Thorn", "recklessness"), configops.ASSIGN_ONE_PERSON),
                   (op(ev, "3/row:armor", "Brakk"), "This event has no roster 3.")):
        with pytest.raises(RegistryError) as e:
            configops.describe(reg, o, strict=True)
        assert str(e.value) == why
        assert not lint([why], NAMES), lint([why], NAMES)
        assert configops.describe(reg, o).endswith(": " + why), "the diff lists it as refused, naming the event"
        with pytest.raises(RegistryError, match="^" + why.replace(".", r"\.") + "$"):
            apply(reg, bot, o)
    assert rs.events[ev.key].assignments == {}, "a refusal writes nothing"
    # a label added with someone not on the roster is refused whole: the label is not added either
    with pytest.raises(RegistryError, match="Rook is not in a group"):
        apply(reg, bot, op(ev, "label", "Sile, Rook", "add", "Kicks"))
    assert rs.events[ev.key].assignments == {}


def test_every_job_previews_in_its_own_sentence(reg, rs):
    bot = Bot(reg, rs)
    ev = assign_event(reg, rs)
    when = "Barrow Deeps"  # the raid, not its time (the Confirm rule's 20 words)
    steps = [(op(ev, "row:armor", "Odda"), f"Odda takes Expose Armor on {when}."),
             (op(ev, "row:armor", "Brakk"), f"Brakk also keeps up Sunder Armor on {when}."),
             (op(ev, "row:armor", "Brakk", "remove"), f"Brakk stops keeping up Armor on {when}."),
             (op(ev, "row:ff", "Sile"), f"Sile takes Faerie Fire on {when}."),
             (op(ev, "row:ff"), f"Sile stops keeping up Faerie Fire on {when}."),
             (op(ev, "kit:judgement", "Morwen", "wisdom"), f"Morwen brings Judgement of Wisdom on {when}."),
             (op(ev, "kit:curse", "Nyx", "none"), f"Nyx brings nothing for Curses on {when}."),
             (op(ev, "bless:warriors", "Morwen", "might"), f"Morwen gives Blessing of Might to warriors on {when}."),
             (op(ev, "bless:Warrior", "Morwen"), f"Morwen gives no blessing to warriors on {when}."),
             (op(ev, "bless:all", "Tessa", ""), f"Tessa gives no blessings on {when}."),
             (op(ev, "label", "", "add", "Kicks"), f"{when} gets the label Kicks."),
             (op(ev, "label", "Ilse", "on", "kicks"), f"Ilse goes on the label Kicks on {when}."),
             (op(ev, "label", "Ilse", "off", "Kicks"), f"Ilse comes off the label Kicks on {when}."),
             (op(ev, "label", "", "remove", "Kicks"), f"{when} loses the label Kicks.")]
    for o, said in steps:
        assert configops.describe(reg, o, strict=True) == said
        assert not lint([said], NAMES), lint([said], NAMES)
        apply(reg, bot, o)


def test_second_roster_is_written_by_its_prefix(reg, rs):
    bot = Bot(reg, rs)
    ev = assign_event(reg, rs, TWO_ROSTERS, bench=())
    when = "Barrow Deeps"
    assert configops.describe(reg, op(ev, "2/row:sunder", "Aldric"), strict=True) == f"Aldric takes Sunder Armor on roster 2 of {when}."
    assert configops.describe(reg, op(ev, "row:sunder", "Brakk"), strict=True) == f"Brakk takes Sunder Armor on roster 1 of {when}."
    apply(reg, bot, op(ev, "2/row:sunder", "Aldric"))
    assert rs.events[ev.key].assignments["1"].rows == {"armor": ["Aldric"]} and "0" not in rs.events[ev.key].assignments
    with pytest.raises(RegistryError, match="Rosters are counted from 1."):
        configops.describe(reg, op(ev, "0/row:sunder", "Aldric"), strict=True)
    assert configops.assignments_text(reg, rs.events[ev.key]) == ["r2 armor Aldric"]


def test_run_assign_is_registered_as_a_run_op():
    assert "run_assign" in configops.RUN_OPS and configops.OP_GROUP["run_assign"] == "runs"
    assert "run_assign" not in configops.RUN_VERBS_AUDITED, "RaidMixin.assign writes no ops line: configops' audit line stands (ruling R6)"
    assert "run_assign" in configops.ConfigOp.model_fields["op"].description and "run_assign:" in configops.SCHEMA_TEXT
    assert "run_assign" not in configops.PARITY_PENDING, "Task 9 added the Discord path: /raid assign (flows_assign)"


def test_no_assignment_lists_no_context(reg, rs, monkeypatch):
    ev = assign_event(reg, rs)
    monkeypatch.setattr(reg.profile, "assignments", type(reg.profile.assignments)())
    assert configops.assignments_text(reg, ev) == []
    assert "Assignment ids" not in configops.live_runs_text(reg, rs)


def test_nothing_assigned_no_roster_block_and_the_preview_still_reads(reg, rs):
    """With nothing assigned the parser's context carries the game's ids once and no per-roster block; "put Brakk on
    sunder" still previews and applies (stub provider: resolve_words and apply do the work, not the context)."""
    bot = Bot(reg, rs)
    ev = assign_event(reg, rs)
    assert configops.assignments_text(reg, ev) == []
    ctx = configops.live_runs_text(reg, rs)
    assert ctx.count("Assignment ids (run_assign") == 1 and "What is assigned" not in ctx and f"{ev.key} r1" not in ctx
    stub = Stub()
    stub.req = ConfigRequest(kind="change", ops=[op(ev, "row:sunder", "Brakk")], reply="")
    got = configops.parse(stub, reg, "put Brakk on sunder", "Officer", officer=True)
    assert [configops.describe(reg, o, strict=True) for o in got.ops] == ["Brakk takes Sunder Armor on Barrow Deeps."]
    apply(reg, bot, got.ops[0])
    assert configops.assignments_text(reg, rs.events[ev.key]) == ["r1 armor Brakk"]


def test_resolve_words_is_a_noop_on_ids(reg):
    for field, value in (("row:armor", ""), ("kit:curse", "elements"), ("bless:*", "might"), ("bless:Paladin", "wisdom"), ("label", "add")):
        assert asg.resolve_words(reg, field, value) == (field, value)


def test_row_refusals_are_explicit_never_a_toggle(reg, rs):
    """Ruling R7: "put Brakk on sunder" when Brakk has it, "take Brakk off sunder" when someone else has it and "clear
    sunder" when nobody has it are each refused in one sentence — never the opposite write."""
    bot = Bot(reg, rs)
    ev = assign_event(reg, rs)
    apply(reg, bot, op(ev, "row:sunder", "Brakk"))
    for o, why in ((op(ev, "row:sunder", "Brakk"), "Brakk already has Sunder Armor."),
                   (op(ev, "row:sunder", "Odda", "off"), "Odda does not keep up Armor."),
                   (op(ev, "row:ff"), "Nobody keeps up Faerie Fire, so there is nothing to clear.")):
        with pytest.raises(RegistryError) as e:
            configops.describe(reg, o, strict=True)
        assert str(e.value) == why and not lint([why], NAMES)
    assert rs.events[ev.key].assignments["0"].rows == {"armor": ["Brakk"]}


def test_apply_after_another_officers_change_does_what_it_said_or_refuses(reg, rs):
    """The Discord confirm path (ConfigConfirmView): the preview said "Brakk takes Sunder Armor.", another officer gives
    Brakk the row meanwhile, Apply → the "already" refusal and nothing written twice. No fingerprint: the intent is explicit."""
    from oibot_gm import discord_policy
    from test_parity_ops_board import CH, PressBot, press

    bot = PressBot(reg, rs)
    ev = assign_event(reg, rs)
    ops = [op(ev, "row:sunder", "Brakk")]
    assert configops.describe(reg, ops[0], strict=True) == "Brakk takes Sunder Armor on Barrow Deeps."
    asyncio.run(bot.assign(reg, rs, ev, 0, "row:armor", "Brakk", by="another officer", via="web"))
    n_log = len(ev.log)
    log = []
    view = discord_policy.ConfigConfirmView(reg, ConfigRequest(kind="change", reply="", ops=ops), None, bot.ops, OWNER, "Owner", CH)
    asyncio.run(view.apply.callback(press(bot, OWNER, log)))
    assert "Brakk already has Sunder Armor." in log[0], log
    assert rs.events[ev.key].assignments["0"].rows == {"armor": ["Brakk"]} and len(ev.log) == n_log, "nothing written"


def test_a_label_stands_as_typed_and_is_escaped_only_where_discord_renders_it(reg, rs):
    """The shared sentence (the site's plain-text box, MCP's plain_change) prints a label as the officer typed it; the
    Discord diff (discord_policy.preview_line) and the Apply reply escape it, so its ** / || / masked link never render."""
    from oibot_gm import discord_policy
    from test_parity_ops_board import CH, PressBot, press

    ev = assign_event(reg, rs)
    typed = "**Kick** ||me|| [x](https://e.x) l_s"
    add = op(ev, "label", "", "add", typed)
    said = configops.describe(reg, add, strict=True)
    assert said == f"Barrow Deeps gets the label {typed}.", "no backslash on the site or MCP"
    shown = discord_policy.preview_line(reg, add)
    assert "\\*\\*Kick\\*\\*" in shown and "\\|\\|me\\|\\|" in shown and "l\\_s" in shown
    assert "\\[x](https" in shown and " [x](" not in shown, "a masked link is escaped too"
    bot = PressBot(reg, rs)
    log = []
    view = discord_policy.ConfigConfirmView(reg, ConfigRequest(kind="change", reply="", ops=[add]), None, bot.ops, OWNER, "Owner", CH)
    asyncio.run(view.apply.callback(press(bot, OWNER, log)))
    assert "\\*\\*Kick\\*\\*" in log[0] and "l\\_s" in log[0], log
    assert [lb.text for lb in rs.events[ev.key].assignments["0"].labels] == [typed], "stored as typed"


def test_the_preview_names_the_day_when_another_live_event_has_the_raid(reg, rs):
    """Two live Barrow Deeps: the preview adds the day (Registry.local12, the Clock rule); on the same day, the time."""
    ev = assign_event(reg, rs)
    assert configops.describe(reg, op(ev, "row:sunder", "Brakk"), strict=True) == "Brakk takes Sunder Armor on Barrow Deeps."
    other = open_test_run(reg, rs, days=6)
    day = reg.local12(ev.start, "%a %d %b")
    said = configops.describe(reg, op(ev, "row:sunder", "Brakk"), strict=True)
    assert said == f"Brakk takes Sunder Armor on Barrow Deeps {day}." and ":" not in said
    assert not lint([said], NAMES), lint([said], NAMES)
    other.starts_at = (ev.start + timedelta(minutes=1)).isoformat()
    rs.save(other, "moved (t)")
    said = configops.describe(reg, op(ev, "row:sunder", "Brakk"), strict=True)
    assert said == f"Brakk takes Sunder Armor on Barrow Deeps {reg.local12(ev.start, '%I:%M %p')}." and not lint([said], NAMES)
    assert "M." in said and ":" in said.split("Deeps ")[1], "a 12-hour time, never 24-hour"


def test_plain_text_gives_one_row_to_several_people(reg, rs):
    ev = assign_event(reg, rs)
    said = configops.describe(reg, op(ev, "row:sunder", "Brakk, Odda"), strict=True)
    assert said == "Brakk and Odda keep up Armor on Barrow Deeps."
    assert configops._assign_calls(reg, ev, op(ev, "row:sunder", "Brakk, Odda")) == [
        (0, "row:armor", "Brakk", "", ""), (0, "row:armor", "Odda", "", "")]


def test_a_clear_of_many_people_counts_them(reg, rs):
    ev = assign_event(reg, rs)
    said = configops._assign_sentence(reg, ev, (0, "row:armor", "", "", ""), ["Brakk", "Odda", "Grom", "Kal"], "Barrow Deeps")
    assert said == "The 4 people on Armor stop keeping it up on Barrow Deeps."
