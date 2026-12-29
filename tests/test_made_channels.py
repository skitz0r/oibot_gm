"""A channel the bot MAKES for one event (the owner, 2026-12-15, thread "Design dedicated event channels"): asked for on
a schedule, a one-off's form or a choice of times' held time (registry.NEW_CHANNEL_FIELDS), made when the event opens in
the picked category (else the guild's), named after the raid and the day unless one was typed, and then the event's own
signup sheet and board posts channel. A tick on the event moves it to the guild's Archive category some days after the
event; the guild's rule deletes channels in Archive (off unless turned on). Nothing is made, moved or deleted unasked,
and nobody gets a DM from any of it."""
from __future__ import annotations

import asyncio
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
    def __init__(self, manage: bool, roles: bool = True):
        self.manage_channels, self.manage_roles = manage, roles


class Category:
    """A Discord category: makes text channels (Rooms) that remember it; `full` makes it hold 50."""

    type = discord.ChannelType.category

    def __init__(self, bot, cid: int, name: str, manage: bool = True):
        self.bot, self.id, self.name, self.manage, self.position = bot, cid, name, manage, cid
        self.roles_ok = True
        self.made: list = []

    @property
    def channels(self):
        return [r for r in self.bot.rooms.values() if getattr(r, "category_id", None) == self.id]

    def permissions_for(self, _member):
        return Perms(self.manage, self.roles_ok)

    async def create_text_channel(self, name, **kw):
        self.bot.next_id += 1
        room = Room(self.bot, self.bot.next_id, name)
        room.category_id, room.made_with = self.id, kw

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


class Role:
    def __init__(self, rid: int, name: str):
        self.id, self.name = rid, name


RAIDERS, OFFICERS = 64001, 64002


class Guild:
    def __init__(self, bot):
        self.bot, self.me = bot, object()
        self.default_role = Role(0, "@everyone")
        self.role_map = {RAIDERS: Role(RAIDERS, "Raiders"), OFFICERS: Role(OFFICERS, "Officers")}

    def get_role(self, rid):
        return self.role_map.get(int(rid))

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


# ---------------------------------------------------------------- the schedule's own section (the owner, 2026-12-16)

def test_what_follows_the_name_is_picked_and_a_name_typed_before_it_stays_as_typed():
    from oibot_gm.registry import NEW_CHANNEL_THEN_BAD, made_then

    mon = datetime(2026, 12, 21, 19, 30)
    assert new_channel_name_for("onyxia", mon, "day_date") == "onyxia-mon-21-dec"
    assert new_channel_name_for("onyxia", mon, "date") == "onyxia-21-dec"
    assert new_channel_name_for("onyxia", mon, "name_only") == "onyxia"
    assert made_then({}) == "day_date" and made_then({"new_channel_name": "ony"}) == "name_only", "the rule before Then existed"
    assert made_then({"new_channel_name": "ony", "new_channel_then": "date"}) == "date"
    with pytest.raises(RegistryError, match=NEW_CHANNEL_THEN_BAD):
        new_channel_args({"new_channel": True, "new_channel_then": "week"})


def test_the_posts_topic_role_and_delete_days_are_validated():
    from oibot_gm.registry import NEW_CHANNEL_POSTS_NONE, NEW_CHANNEL_TOPIC_LONG

    got = new_channel_args({"new_channel": "1", "new_channel_posts": "sheet_channel,loot_log_channel", "new_channel_topic": "  Fire  res ",
                            "new_channel_role": str(RAIDERS), "delete_days": "14"})
    assert got == {"new_channel": True, "new_channel_posts": ["sheet_channel", "loot_log_channel"], "new_channel_topic": "Fire res",
                   "new_channel_role": str(RAIDERS), "delete_days": 14}
    assert "new_channel_posts" not in new_channel_args({"new_channel": "1", "new_channel_posts": ["board_channel", "sheet_channel"]}), \
        "the default is stored as nothing"
    assert new_channel_args({"new_channel": "1", "delete_days": "0"})["delete_days"] == 0, "never, whatever the guild says"
    assert "delete_days" not in new_channel_args({"new_channel": "1", "delete_days": ""}), "the guild's"
    with pytest.raises(RegistryError, match=NEW_CHANNEL_POSTS_NONE):
        new_channel_args({"new_channel": True, "new_channel_posts": ["officers_channel"]})
    with pytest.raises(RegistryError, match=NEW_CHANNEL_TOPIC_LONG):
        new_channel_args({"new_channel": True, "new_channel_topic": "x" * 1025})


def test_a_weekly_schedule_gives_each_event_its_own_dated_name_topic_and_posts(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    reg.config.loot_channel_id = 64555
    ev = open_made(bot, reg, rs, new_channel_name="Ony", new_channel_then="date", new_channel_topic="Fire res on the tanks.",
                   new_channel_posts="sheet_channel,loot_log_channel")
    room = bot.cats[RAID_NIGHTS].made[0]
    day = ev.start.astimezone(reg.tz)
    assert room.name == f"ony-{day.day}-{day.strftime('%b').lower()}"
    assert room.made_with["topic"] == "Fire res on the tanks." and "overwrites" not in room.made_with, "the category's permissions"
    first = rs.events[ev.key]
    assert rc.event_channel(reg, first, "sheet_channel") == room.id and rc.event_channel(reg, first, "loot_log_channel") == room.id
    assert rc.event_channel(reg, first, "board_channel") is None, "board posts stay where the Channels section says"


def test_a_role_limits_the_channel_to_that_role_the_officers_and_the_bot(cats, rs):
    reg = cats
    reg.config.officer_role_ids = [OFFICERS]
    bot = MakeBot(reg, rs)
    open_made(bot, reg, rs, new_channel_role=str(RAIDERS))
    ow = bot.cats[RAID_NIGHTS].made[0].made_with["overwrites"]
    g = bot.guild
    assert ow[g.default_role].view_channel is False
    assert ow[g.role_map[RAIDERS]].view_channel and ow[g.role_map[OFFICERS]].view_channel
    assert ow[g.me].view_channel and ow[g.me].send_messages and ow[g.me].manage_channels


def test_a_role_limited_channel_keeps_its_own_permissions_in_archive(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, new_channel_role=str(RAIDERS), archive_days="1")
    first = rs.events[ev.key]
    room = bot.rooms[first.made_channel_id]
    ow = room.made_with["overwrites"]
    end(reg, rs, first, days_ago=2)
    run(bot.made_channels_tick(reg, rs))
    assert room.category_id == ARCHIVE and room.synced is False, "not synced to Archive's permissions"
    assert ow[bot.guild.default_role].view_channel is False and ow[bot.guild.me].manage_channels, "still hidden, the bot can still delete it"


def test_a_role_without_manage_permissions_refuses_a_one_off_before_anything_is_written(cats, rs):
    reg = cats
    bot = MakeBot(reg, rs)
    bot.cats[RAID_NIGHTS].roles_ok = False
    weekly(reg, RID, sid="tue")
    with pytest.raises(RegistryError, match="Manage Permissions"):
        run(bot.open_run_and_post(reg, rs, RID, first_slot(reg, RID), by="t", channels={"new_channel": True, "new_channel_role": str(RAIDERS)}))
    with pytest.raises(RegistryError, match="role picked"):
        bot.cats[RAID_NIGHTS].roles_ok = True
        run(bot.open_run_and_post(reg, rs, RID, first_slot(reg, RID), by="t", channels={"new_channel": True, "new_channel_role": "99"}))
    assert not rs.live()


def test_the_schedules_delete_days_win_over_the_guilds(cats, rs):
    reg = cats
    reg.config.archive_delete_days = 30
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, archive_days="1", delete_days="3")
    first = rs.events[ev.key]
    end(reg, rs, first, days_ago=2)
    run(bot.made_channels_tick(reg, rs))
    first.made_channel_archived_at = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat(timespec="seconds")
    rs.save(first, "t")
    run(bot.made_channels_tick(reg, rs))
    assert first.made_channel_gone, "3 days, not the guild's 30"


def test_a_schedule_that_says_never_keeps_its_channels_in_archive(cats, rs):
    reg = cats
    reg.config.archive_delete_days = 1
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, archive_days="1", delete_days="0")
    first = rs.events[ev.key]
    end(reg, rs, first, days_ago=2)
    run(bot.made_channels_tick(reg, rs))
    first.made_channel_archived_at = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec="seconds")
    rs.save(first, "t")
    run(bot.made_channels_tick(reg, rs))
    assert first.made_channel_id in bot.rooms and not first.made_channel_gone


def test_the_schedule_editor_gets_the_next_three_dates_per_day(reg):
    from oibot_gm import schedule_view

    opts = schedule_view.editor_options(reg)
    dates = opts["made_dates"]["Mon"]
    assert len(dates) == 3 and all(d["day_date"].startswith("mon-") for d in dates)
    assert dates[0]["day_date"].endswith(dates[0]["date"])
    assert opts["raids"][0]["made_base"]
    block = opts["channels"]["new_channel"]
    assert block["fields"] == ["sheet_channel", "board_channel", "loot_log_channel"]
    assert all(block["help"][k] for k in ("new_channel", "new_channel_then", "new_channel_posts", "new_channel_role", "delete_days"))


# ---------------------------------------------------------------- Edit event: the made channel's own settings

def edit_bot(reg, rs, **ask):
    bot = MakeBot(reg, rs)
    ev = open_made(bot, reg, rs, **ask)
    first = rs.events[ev.key]
    room = bot.rooms[first.made_channel_id]
    room.topics = []

    async def edit(**kw):
        room.topics.append(kw["topic"])
    room.edit = edit
    return bot, first, room


def test_edit_event_shows_and_changes_the_made_channels_settings(cats, rs):
    from oibot_gm import consequences as cq
    from oibot_gm import event_view

    reg = cats
    bot, first, room = edit_bot(reg, rs, new_channel_topic="Fire res", archive_days="2")
    made = event_view.made_edit(reg, first, {str(room.id): room.name})
    assert made["name"] == f"#{room.name}" and made["values"] == {"new_channel_topic": "Fire res", "archive_days": "2", "delete_days": None}
    want = {"new_channel_topic": "Frost res", "archive_days": "7", "delete_days": "14"}
    box = cq.reschedule_box(reg, rs, first, None, want, edit=True)
    assert box["verb"] == "Save" and box["sentences"][0] == "Three settings of the event's channel change."
    assert box["diff"] == ["Channel topic: Fire res → Frost res", "Move the event's channel to Archive: 2 days after the event → 7 days after the event",
                           "Delete the event's channel from Archive: Off, the channel stays in Archive → 14 days after the move"]
    said = run(bot.reschedule_event(reg, rs, first, timing=want, by="t"))
    assert said == ["The settings of the channel made for Barrow Deeps are saved."]
    assert room.topics == ["Frost res"] and (first.made_channel_archive_days, first.made_channel_delete_days) == (7, 14)
    assert rc.made_settings(reg, first) == {"new_channel_topic": "Frost res", "archive_days": 7, "delete_days": 14}
    assert rc.reschedule_refusal(reg, rs, first, None, want) == rc.MADE_SAME
    run(bot.reschedule_event(reg, rs, first, timing={"archive_days": ""}, by="t"))
    assert first.made_channel_archive_days is None and room.topics == ["Frost res"], "the topic is not sent again"
    assert bot.dm_count() == 0


def test_a_topic_discord_refuses_saves_nothing(cats, rs):
    reg = cats
    bot, first, room = edit_bot(reg, rs, archive_days="2")

    async def refuse(**_kw):
        raise RuntimeError("Missing Permissions")
    room.edit = refuse
    with pytest.raises(RegistryError, match="Discord refused the new topic"):
        run(bot.reschedule_event(reg, rs, first, timing={"new_channel_topic": "x", "archive_days": "7"}, by="t"))

    async def slow(**_kw):
        await asyncio.sleep(5)
    room.edit, bot.MADE_TOPIC_WAIT_S = slow, 0.01
    with pytest.raises(RegistryError, match="two topic changes in ten minutes"):
        run(bot.reschedule_event(reg, rs, first, timing={"new_channel_topic": "x"}, by="t"))
    assert rc.made_settings(reg, first) == {"new_channel_topic": None, "archive_days": 2, "delete_days": None}


def test_the_made_channels_settings_change_after_the_start_until_the_event_ends(cats, rs):
    from oibot_gm import event_view

    reg = cats
    bot, first, _room = edit_bot(reg, rs, archive_days="2")
    rc.place_run(reg, first, datetime.now(timezone.utc) - timedelta(hours=1), reg.config.team(first.team))
    first.state = "locked"
    run(bot.reschedule_event(reg, rs, first, timing={"archive_days": "7"}, by="t"))
    assert first.made_channel_archive_days == 7
    end(reg, rs, first, days_ago=0)
    assert rc.reschedule_refusal(reg, rs, first, None, {"archive_days": "2"}) == rc.CHANNELS_CLOSED
    first.state, first.made_channel_gone = "open", True
    assert event_view.made_edit(reg, first, {}) is None
    assert rc.reschedule_refusal(reg, rs, first, None, {"archive_days": "2"}) == rc.MADE_NONE
