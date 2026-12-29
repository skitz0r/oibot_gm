"""Officer roster wizards (flows_roster.py): confirm walk, rank, set-main — driven end to end through
tests/wizard_harness.py, officer status monkeypatched."""
import asyncio
from types import SimpleNamespace

import pytest

from oibot_gm import discord_registry, flows_roster  # noqa: F401 — importing registers the flows
from oibot_gm.wizard import FLOWS
from wizard_harness import Harness
from conftest import weekly


class Ops:
    def __init__(self):
        self.lines = []

    async def emit(self, cfg, level, text, exc=None):
        self.lines.append(text)


def harness(reg, rs):
    h = Harness(reg, rs)
    h.client.ops = Ops()
    h.dms = []

    async def fetch_user(uid):
        async def send(text):
            h.dms.append((uid, text))
        return SimpleNamespace(id=uid, send=send)
    h.client.fetch_user = fetch_user
    return h


def user(m):
    return SimpleNamespace(id=m.discord_id, display_name=m.display_name, mention=f"@{m.display_name}")


@pytest.fixture
def officer(monkeypatch):
    state = {"officer": True}
    monkeypatch.setattr(discord_registry, "is_officer", lambda i, r: state["officer"])
    return state


REAL = 300_000_000_000_000_000  # real (non-puppet) members: test puppets are never raiders


def real_member(reg, n: int, cls: str = "Priest", spec: str = "Holy", name: str | None = None):
    """A registered (non-test) member with a main; raiders are real members only."""
    uid = REAL + n
    names = ["Anabelle", "Brannoc", "Corwin", "Delphine", "Elowen", "Fintan"]
    reg.add_character(uid, f"Member{n}", name or names[n % len(names)], cls, spec, None, True)
    return reg.members[uid]


def run(coro):
    asyncio.run(coro)


# ---- /roster confirm

def pick_value(h, label):
    """The confirm walk's select values are '<uid>|<label>' (two members may share a name); pick by the label shown."""
    return next(o.value for o in h._items()[0].options if o.value.endswith("|" + label))












# ---- /roster rank: the MEMBER's rank (D25), on the main — no character pick

def test_rank_is_the_members_on_the_main(reg, rs, officer):
    m = reg.test_members()[3]  # a trial
    reg.add_character(m.discord_id, m.display_name, "Rankalt", "Mage", "Fire", None, False)
    before = m.main.rank
    h = harness(reg, rs)

    async def go():
        await FLOWS["roster_rank"](h.command(), reg, member=user(m))
        assert h.selects() == ["Pick the rank"] and "New rank?" in h.text  # straight to the rank: it is the member's
        assert [o.value for o in h._items()[0].options if o.default] == [before]
        assert "alt" not in [o.value for o in h._items()[0].options]  # never a rank an officer gives (RANK_CHOICES)
        await h.pick("Pick the rank", "core")
        assert f"{m.display_name}'s rank goes from {before} to core." in h.text and "Set the rank" in h.buttons()
        await h.press("Set the rank")
        assert "is now **core**" in h.text
    run(go())
    mm = reg.members[m.discord_id]
    assert mm.main.rank == "core" and mm.rank == "core"
    assert next(c for c in mm.characters if c.label == "Rankalt").rank == "alt"  # alts always read alt
    assert h.client.ops.lines


def test_rank_back_writes_nothing(reg, rs, officer):
    m = reg.test_members()[3]
    before = m.main.rank
    h = harness(reg, rs)

    async def go():
        await FLOWS["roster_rank"](h.command(), reg, member=user(m))
        await h.pick("Pick the rank", "core")
        await h.press("Back")
        assert "Nothing was changed" in h.text
    run(go())
    assert reg.members[m.discord_id].main.rank == before


def test_rank_of_yourself_is_refused(reg, rs, officer):
    me = reg.test_members()[3]
    h = harness(reg, rs)
    h.user = user(me)

    async def go():
        await FLOWS["roster_rank"](h.command(), reg, member=user(me))
        await h.pick("Pick the rank", "core")
        assert "Another officer sets your rank." in h.text and "Set the rank" not in h.buttons()  # refused before the decide screen
    run(go())
    assert reg.members[me.discord_id].main.rank != "core"


# ---- /roster set-main: the hub's Main (the rank moves with it)

def test_set_main(reg, rs, officer):
    m = reg.test_members()[0]  # core
    old = m.main.label
    reg.add_character(m.discord_id, m.display_name, "Newmain", "Mage", "Fire", None, False)
    h = harness(reg, rs)

    async def go():
        await FLOWS["roster_set_main"](h.command(), reg, member=user(m))  # one other character: straight to the decide screen
        assert f"Newmain becomes {m.display_name}'s main instead of {old}." in h.text and "Rank core moves to Newmain" in h.text
        await h.press("Make it the main")
        assert "Newmain is the main now" in h.text
    run(go())
    mm = reg.members[m.discord_id]
    assert mm.main.label == "Newmain" and mm.main.rank == "core"
    assert next(c for c in mm.characters if c.label == old).rank == "alt"


def test_set_main_refuses_a_retired_pick(reg, rs, officer):
    m = reg.test_members()[1]
    reg.add_character(m.discord_id, m.display_name, "Goner", "Mage", "Fire", None, False)
    h = harness(reg, rs)

    async def go():
        await FLOWS["roster_set_main"](h.command(), reg, member=user(m))
        reg.retire(m.discord_id, "Goner")  # meanwhile
        await h.press("Make it the main")
        assert "changed since you loaded them" in h.text and "Start over" in h.buttons()
    run(go())
    assert reg.members[m.discord_id].main.label != "Goner"


def test_set_main_with_no_other_character_says_so(reg, rs, officer):
    m = reg.test_members()[2]
    h = harness(reg, rs)
    run(FLOWS["roster_set_main"](h.command(), reg, member=user(m)))
    assert "no other character" in h.text and h.screen["view"] is None


# ---- officers only

@pytest.mark.parametrize("name", ["roster_rank", "roster_set_main"])
def test_non_officer_is_stopped_at_entry(reg, rs, officer, name):
    officer["officer"] = False
    h = harness(reg, rs)
    seed = {} if name == "roster_confirm" else {"member": user(reg.test_members()[0])}
    run(FLOWS[name](h.command(), reg, **seed))
    assert "Officers only" in h.text and h.screen["view"] is None


def test_non_officer_is_stopped_at_a_later_press(reg, rs, officer):
    m = reg.test_members()[0]
    rank = m.main.rank
    h = harness(reg, rs)

    async def go():
        await FLOWS["roster_rank"](h.command(), reg, member=user(m))
        officer["officer"] = False
        assert not await h.screen["view"].interaction_check(h._on_screen())
        assert "Officers only" in h.text
    run(go())
    assert reg.members[m.discord_id].main.rank == rank
