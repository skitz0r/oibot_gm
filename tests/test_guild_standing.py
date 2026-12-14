"""Member or Guest, and the in-game rank (Jon, 2026-12-14): the Members page labels each person Member when one of their
characters is on the linked guild's armory roster and Guest when none is; the roster's rank index shows as words. Display
only: nothing decides by it."""
from __future__ import annotations

from datetime import datetime, timezone

from conftest import OWNER

from oibot_gm import discord_armory
from oibot_gm.armory import GuildFacts, RosterRow
from oibot_gm.registry import ArmoryLink

BASE = 620_000_000_000_000_000
GUILD = GuildFacts(id=418362, slug="lantern-wardens", name="Lantern Wardens", faction="Horde", kind="Normal", ruleset_id=2, members=8,
                   created=datetime(2026, 10, 26, tzinfo=timezone.utc))


def _member(reg, i: int, name: str, aid: int | None):
    uid = BASE + i
    reg.add_character(uid, name, name, "Warrior", "Protection", None, True)
    m = reg.members[uid]
    if aid is not None:
        m.characters[0].armory = ArmoryLink(id=aid, slug=name.lower(), linked_by="t", linked_at="2026-12-01T00:00:00")
    return m


def _snapshot(reg, rows):
    reg.set_armory_guild(GUILD, "Owner", by_id=OWNER)
    discord_armory._save_snapshot(reg, discord_armory._Snapshot(rows=rows, taken_at="2026-12-14T00:00:00+00:00", modified=None, guild_id=GUILD.id))


def test_rank_words():
    assert discord_armory.rank_words(None) is None
    assert discord_armory.rank_words(0) == "Guild Master"
    assert discord_armory.rank_words(2) == "Rank 3"


def test_member_guest_and_not_known(reg, tmp_path, monkeypatch):
    monkeypatch.setattr(discord_armory, "OUT", tmp_path)
    discord_armory.reset_state()
    try:
        inside, outside, unlinked = _member(reg, 0, "Bram", 700101), _member(reg, 1, "Pip", 999), _member(reg, 2, "Nyx", None)
        assert discord_armory.guild_standing(reg, inside) == (None, None), "no guild linked: nobody can tell"
        _snapshot(reg, [RosterRow(id=700101, name="Bram", surname=None, slug="bram", level=60, cls="Warrior", rank=2)])
        assert discord_armory.guild_standing(reg, inside) == ("member", 2)
        assert discord_armory.guild_standing(reg, outside) == ("guest", None)
        assert discord_armory.guild_standing(reg, unlinked) == ("guest", None), "only a linked character counts"
        reg.add_character(inside.discord_id, "Bram", "Brammy", "Priest", "Holy", None, False)
        inside.characters[-1].armory = ArmoryLink(id=700102, slug="brammy", linked_by="t", linked_at="2026-12-01T00:00:00")
        _snapshot(reg, [RosterRow(id=700101, name="Bram", surname=None, slug="bram", level=60, cls="Warrior", rank=2),
                        RosterRow(id=700102, name="Brammy", surname=None, slug="brammy", level=60, cls="Priest", rank=1)])
        assert discord_armory.guild_standing(reg, inside) == ("member", 1), "the highest rank of their characters"
        _snapshot(reg, [RosterRow(id=700101, name="Bram", surname=None, slug="bram", level=60, cls="Warrior")])
        assert discord_armory.guild_standing(reg, inside) == ("member", None), "a snapshot from before ranks were read"
    finally:
        discord_armory.reset_state()
