"""A channel the bot MAKES for one event (the owner, 2026-12-15, thread "Design dedicated event channels"): asked for on
a schedule, a one-off's form or a choice of times' held time (registry.NEW_CHANNEL_FIELDS), made when the event opens in
the picked category (else the guild's), named after the raid and the day unless one was typed, and then the event's own
signup sheet and board posts channel. A tick on the event moves it to the guild's Archive category some days after the
event; the guild's rule deletes channels in Archive (off unless turned on). Nothing is made, moved or deleted unasked,
and nobody gets a DM from any of it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import discord
import pytest
from conftest import first_slot, weekly
from test_event_threads import OPS, ROSTER, SIGNUP, Room, ThreadBot
from test_raid_night import run

from oibot_gm import consequences as cq
from oibot_gm import raidcycle as rc
from oibot_gm.registry import (NEW_CHANNEL_DAYS, NEW_CHANNEL_NAME_BAD, RegistryError, channel_slug, new_channel_args,
                               new_channel_name_for)

RID = "barrow_deeps"
RAID_NIGHTS, ARCHIVE, OTHER = 63001, 63002, 63003


class Perms:
    def __init__(self, manage: bool):
        self.manage_channels = manage


class Category:
    """A Discord category: makes text channels (Rooms) that remember it; `full` makes it hold 50."""

    type = discord.ChannelType.category

    def __init__(self, bot, cid: int, name: str, manage: bool = True):
        self.bot, self.id, self.name, self.manage, self.position = bot, cid, name, manage, cid
        self.made: list = []

    @property
    def channels(self):
        return [r for r in self.bot.rooms.values() if getattr(r, "category_id", None) == self.id]

    def permissions_for(self, _member):
        return Perms(self.manage)

    async def create_text_channel(self, name, **_kw):
        self.bot.next_id += 1
        room = Room(self.bot, self.bot.next_id, name)
        room.category_id = self.id

        async def edit(**kw):
            room.category_id = kw["category"].id
            room.synced = kw.get("sync_permissions")

        async def delete(**_kw):
            self.bot.rooms.pop(room.id, None)
            room.deleted_channel = True

        room.edit, room.delete = edit, delete
        self.bot.rooms[room.id] = room
        self.made.append(room)
        return room


class Guild:
    def __init__(self, bot):
        self.bot, self.me = bot, object()

    def get_channel(self, cid):
        return self.bot.cats.get(int(cid)) or self.bot.rooms.get(int(cid))

    @property
    def categories(self):
        return list(self.bot.cats.values())


class MakeBot(ThreadBot):
    """ThreadBot in a server with two categories: Raid nights (where event channels go) and Archive."""

    def __init__(self, reg, rs, *, manage: bool = True):
        super().__init__(reg, rs, roster_is_signup=False)
        self.cats = {RAID_NIGHTS: Category(self, RAID_NIGHTS, "Raid nights", manage), ARCHIVE: Category(self, ARCHIVE, "Archive", manage),
                     OTHER: Category(self, OTHER, "Alt runs", manage)}
        self.guild = Guild(self)
        self.ops_lines: list[str] = []

        class Ops:
            async def emit(_s, _cfg, _level, text):
                self.ops_lines.append(text)

        self.ops = Ops()

    def get_guild(self, _gid):
        return self.guild

    def dm_count(self) -> int:
        return len(getattr(self, "dm_log", []) or []) + sum(len(c.sent) for c in getattr(self, "dm_channels", {}).values())


@pytest.fixture
def cats(reg):
    reg.config.event_category_id, reg.config.archive_category_id = RAID_NIGHTS, ARCHIVE
    return reg


def open_made(bot, reg, rs, sid="tue", **ask):
    weekly(reg, RID, sid=sid)
    reg.set_schedule(sid, {"new_channel": True, **ask}, "t")
    return run(bot.open_run_and_post(reg, rs, RID, first_slot(reg, RID), by="t", schedule=sid))


def end(reg, rs, ev, days_ago: float):
    ev.prev_state, ev.state = ev.state, "done"
    ev.closed_at = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")
    rs.save(ev, "ended (test)")


# ---------------------------------------------------------------- the settings

def test_the_name_is_the_raid_and_the_day_unless_one_is_typed():
    assert channel_slug("Barrow Deeps!!  Thu") == "barrow-deeps-thu"
    assert new_channel_name_for("Barrow Deeps", datetime(2026, 12, 17, 19, 30)) == "barrow-deeps-thu-17-dec"
    assert new_channel_args({"new_channel": "1", "new_channel_name": "Thursday BD", "archive_days": "2"}) == \
        {"new_channel": True, "new_channel_name": "thursday-bd", "archive_days": 2}
    assert new_channel_args({"new_channel_name": "x", "archive_days": "2"}) == {}, "nothing is made unless asked"
    assert new_channel_args({"new_channel": False}) == {}
    with pytest.raises(RegistryError, match=NEW_CHANNEL_DAYS):
        new_channel_args({"new_channel": True, "archive_days": "5"})
    with pytest.raises(RegistryError, match=NEW_CHANNEL_NAME_BAD):
        new_channel_args({"new_channel": True, "new_channel_name": "!!!"})


def test_a_schedule_keeps_its_ask_and_stamps_it_on_each_event_it_opens(reg, rs):
    weekly(reg, RID, sid="tue")
    reg.set_schedule("tue", {"new_channel": "1", "new_channel_category": str(OTHER), "archive_days": "7"}, "t")
    ev = rc.open_run(reg, rs, RID, first_slot(reg, RID), by="t", schedule="tue")
    assert rc.made_channel_ask(reg, rs, ev) == {"new_channel": True, "new_channel_category": str(OTHER), "archive_days": 7}
    reg.set_schedule("tue", {"new_channel": None}, "t")
    assert "new_channel" not in reg.schedule_entry("tue")


def test_the_guild_sets_its_categories_and_the_delete_rule(reg):
    reg.set_event_channels(str(RAID_NIGHTS), str(ARCHIVE), "30", "t")
    assert (reg.config.event_category_id, reg.config.archive_category_id, reg.config.archive_delete_days) == (RAID_NIGHTS, ARCHIVE, 30)
    with pytest.raises(RegistryError):
        reg.set_event_channels(str(ARCHIVE), str(ARCHIVE), None, "t")
    reg.set_event_channels(str(RAID_NIGHTS), str(ARCHIVE), None, "t")
    assert reg.config.archive_delete_days is None


# ---------------------------------------------------------------- making it

def test_the_event_gets_its_channel_and_posts_its_sheet_there(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs)
    made = bot.cats[RAID_NIGHTS].made
    assert len(made) == 1 and made[0].name == new_channel_name_for("Barrow Deeps", ev.start.astimezone(reg.tz))
    first = rs.events[ev.key]
    assert first.made_channel_id == made[0].id and first.channel_id == made[0].id, "the sheet is in the new channel"
    assert rc.event_channel(reg, first, "sheet_channel") == made[0].id and rc.event_channel(reg, first, "board_channel") == made[0].id
    assert not bot.rooms[SIGNUP].sent, "nothing in the guild's signup channel"
    assert bot.dm_count() == 0


def test_a_typed_name_and_another_category_are_used(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    open_made(bot, reg, rs, new_channel_name="Thursday Run", new_channel_category=str(OTHER))
    assert [r.name for r in bot.cats[OTHER].made] == ["thursday-run"] and not bot.cats[RAID_NIGHTS].made


def test_without_manage_channels_the_open_is_refused_before_anything_is_written(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs, manage=False)
    weekly(reg, RID, sid="tue")
    chans = {"new_channel": True}
    with pytest.raises(RegistryError, match="Manage Channels"):
        run(bot.open_run_and_post(reg, rs, RID, first_slot(reg, RID), by="t", channels=chans))
    assert not rs.live()


def test_a_schedule_whose_channel_cant_be_made_posts_in_the_guilds_channel_and_says_so_once(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs, manage=False)
    ev = open_made(bot, reg, rs)
    first = rs.events[ev.key]
    assert first.made_channel_id is None and first.made_channel_gone and first.channel_id == SIGNUP
    assert len([x for x in bot.ops_lines if "was not made" in x]) == 1
    run(bot.make_event_channel(reg, rs, first))
    assert len([x for x in bot.ops_lines if "was not made" in x]) == 1, "never tried again"


# ---------------------------------------------------------------- after the event

def test_the_channel_moves_to_archive_the_asked_days_after_the_event(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, archive_days="2")
    first = rs.events[ev.key]
    room = bot.rooms[first.made_channel_id]
    end(reg, rs, first, days_ago=1)
    run(bot.made_channels_tick(reg, rs))
    assert room.category_id == RAID_NIGHTS, "not yet"
    end(reg, rs, first, days_ago=3)
    run(bot.made_channels_tick(reg, rs))
    assert room.category_id == ARCHIVE and room.synced and first.made_channel_archived_at
    assert bot.dm_count() == 0


def test_without_the_tick_the_channel_stays_where_it_is(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs)
    first = rs.events[ev.key]
    end(reg, rs, first, days_ago=40)
    run(bot.made_channels_tick(reg, rs))
    assert bot.rooms[first.made_channel_id].category_id == RAID_NIGHTS


def test_a_full_archive_leaves_the_channel_and_tells_the_officers_once(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, archive_days="1")
    first = rs.events[ev.key]
    for i in range(50):
        r = Room(bot, 90_000 + i, f"old-{i}")
        r.category_id = ARCHIVE
        bot.rooms[r.id] = r
    end(reg, rs, first, days_ago=2)
    run(bot.made_channels_tick(reg, rs))
    run(bot.made_channels_tick(reg, rs))
    room = bot.rooms[first.made_channel_id]
    assert room.category_id == RAID_NIGHTS
    said = [c["content"] for c in bot.rooms[ROSTER].sent if c.get("content")]
    assert said == [f"Archive is full, so #{room.name} stays where it is."]


def test_channels_in_archive_are_deleted_only_once_the_guild_turns_it_on(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, archive_days="1")
    first = rs.events[ev.key]
    end(reg, rs, first, days_ago=2)
    run(bot.made_channels_tick(reg, rs))
    first.made_channel_archived_at = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec="seconds")
    rs.save(first, "t")
    run(bot.made_channels_tick(reg, rs))
    assert first.made_channel_id in bot.rooms, "deleting is off by default"
    reg.config.archive_delete_days = 30
    run(bot.made_channels_tick(reg, rs))
    assert first.made_channel_id not in bot.rooms and first.made_channel_gone


def test_the_delete_box_says_what_goes_and_that_it_cant_be_undone():
    assert cq.archive_delete_consequence(30, 4) == ["Channels in Archive are deleted 30 days after they move there.",
                                                    "The 4 channels already past 30 days go at the next check.",
                                                    "A deleted channel can't be brought back."]
    assert len(cq.archive_delete_consequence(1, 0)) == 2


def test_the_schedule_editor_names_the_next_events_channel_per_slot_day(reg):
    from datetime import timedelta

    from oibot_gm import schedule_view
    from oibot_gm.registry import new_channel_name_for

    raid = schedule_view.editor_options(reg)["raids"][0]
    names = raid["made_names"]
    assert list(names) == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    today = reg.now_local()
    tomorrow = today + timedelta(days=1)
    assert names[tomorrow.strftime("%a")] == new_channel_name_for(raid["name"], tomorrow)
    assert names[today.strftime("%a")] == new_channel_name_for(raid["name"], today + timedelta(days=7)), "today's day means next week"
