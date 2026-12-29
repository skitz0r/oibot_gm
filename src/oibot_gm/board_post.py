"""The event's board post (design 2026-11-27-post-board): an officer's Post board on the event page posts every raid's
board to a Discord channel — one message per raid, in lineup order (raid_views.board_post_embeds) — and the bot keeps it
true as the event changes, until the event ends or is cancelled.

`BoardPostMixin` sits under RaidMixin (every client and test bot that has the raid verbs has it):

- `post_board` = THE press of the box (POST /api/event/{key}/board): the first post, an update in place, or — another
  channel picked while a post is up — the move, through RaidMixin.reschedule_event (the event's own Board posts channel,
  `board_channel`, is the fourth place of the event-channels machinery: channels_pending, move_channels → move_board,
  finish_channel_moves after a restart). A first post to a picked channel writes that channel as the event's own
  (rc.set_own_channel) once the post is up.
- `remove_board_post` = More › Remove board post: the messages deleted, the updates stop.
- `refresh_board_post` = the live update: every RaidStore.save of a raid of an event with a post (rc.RUN_LISTENERS,
  `install_board_posts`) schedules ONE debounced redraw (BOARD_DEBOUNCE_S) per event. It edits each raid's messages in
  place (a message whose content is unchanged is not touched), posts a message someone deleted by hand again, adds a
  message for a raid added to the lineup and deletes a removed raid's. Once every raid has ended or is cancelled it edits
  one last time (`board_done`) and stops. It never runs inside an interaction: the store write comes first, the Discord
  edits after the debounce.
- `move_board` (called by move_channels, under every raid's board lock): post new, verify, delete old.

Discipline: the event's own post lock (one writer of its messages at a time), and each raid's board lock only around a
render and around writing the ids — never across Discord calls — so a lock, an unlock, a move or a board drag never
waits on Discord here. A redraw that finds the post moved or removed while it was editing takes back what it posted.
Nobody is DMed, told or mentioned by any of it, except the pings an officer ticks (post_board's `ping` and `ping_jobs`) and an
officer's Message the roster (`message_roster`: their words in the roster thread, mentioning the roster); the first post, a move and a removal write one line in the event's log
and the ops feed (a live update writes none)."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging

import discord

from . import ops as ops_mod, raidcycle as rc, teamrun
from .jobs_post import has_jobs
from .raid_views import board_post_embeds, run_title
from .registry import RegistryError

log = logging.getLogger(__name__)

BOARD_DEBOUNCE_S = 3.0  # a burst of changes (a drag, Auto-fill groups, a lock's saves) redraws the post once

# the words the site shows (event_view.event_json `board_post`, consequences.board_post_box) and the press's answers
BOARD_POST = "Post board"
BOARD_UPDATE = "Update board post"
BOARD_REMOVE = "Remove board post"
# a Raid team event's words for the same three: posting is what fixes its roster
ROSTER_POST = "Post roster"
ROSTER_UPDATE = "Update roster post"
ROSTER_REMOVE = "Remove roster post"
BOARD_MOVE = "Move board post"
BOARD_MOVED_DOWN = "The board post is now the newest message in {channel}."  # plain text's review of a Post board that moves an existing post to another channel
BOARD_OVER = "This event is over, so its board can't be posted."
BOARD_NONE = "This event has no board post to remove."
BOARD_NOWHERE = "No channel is set for board posts or the signup sheet, so pick one from the list."
BOARD_POSTED = "The board is posted in {channel}, and it stays current as the event changes."
BOARD_CURRENT = "The board post in {channel} is up to date."
BOARD_REMOVED = "The board post is removed from {channel}, and it no longer updates."
BOARD_STAYS = "This event is over, so its board post stays as it ended."
BOARD_REPOSTED_ONE = "A message of the board post was gone, so it is posted again in {channel}."
BOARD_REPOSTED = "{n} messages of the board post were gone, so they are posted again in {channel}."
BOARD_FAILED = "The bot couldn't edit the board post in {channel}, so it tries again at the next change."
# Post and ping (the box's `ping` tick, Discord's Post and ping): ONE message under the post mentioning everyone on the roster
BOARD_PINGED = "{n} people on the roster are pinged in {channel}."
BOARD_PINGED_ONE = "1 person on the roster is pinged in {channel}."
BOARD_PING_NOBODY = "Nobody is on the roster, so nobody is pinged."
BOARD_PING_FAILED = "The bot couldn't ping the roster in {channel}."
# a Raid team event's `confirm` tick, when the press changed it
CONFIRM_ON = "The post now asks everyone on the roster to confirm."
CONFIRM_OFF = "The post no longer asks anyone to confirm."
# the box's `ping_jobs` tick (Jon, 2026-12-21): the mentions in the assignments' own post (jobs_post.ping_jobs)
BOARD_JOBS_PINGED = "{n} people with an assignment are pinged in the roster thread."
BOARD_JOBS_PINGED_ONE = "1 person with an assignment is pinged in the roster thread."
BOARD_JOBS_PING_NOBODY = "Nobody has an assignment yet, so the bot pings people when they get one."
BOARD_JOBS_PING_TEST = "This is a test event, so nobody with an assignment is pinged."
BOARD_JOBS_PING_FAILED = "The bot couldn't ping the people with an assignment, so it tries again at the next change."
# Message the roster (Jon, 2026-12-13): an officer's own words in the roster thread, pinging everyone on the roster
ROSTER_MESSAGE = "Message the roster"
ROSTER_MESSAGE_LABEL = "Message"  # the box's one text field
ROSTER_MESSAGE_MAX = 1500
ROSTER_MESSAGE_SENT = "Your message is posted in the roster thread and pings {n} people."
ROSTER_MESSAGE_SENT_ONE = "Your message is posted in the roster thread and pings 1 person."
ROSTER_MESSAGE_NO_POST = "This event has no board post, so post the board first to start its roster thread."
ROSTER_MESSAGE_NOBODY = "Nobody is on the roster, so there is nobody to message."
ROSTER_MESSAGE_EMPTY = "Write a message to send."
ROSTER_MESSAGE_LONG = "A message can be at most 1500 characters."
ROSTER_MESSAGE_FAILED = "The bot couldn't post in the roster thread, so nobody was pinged."
ROSTER_MESSAGE_OVER = "This event is over, so its roster can't be messaged."
# the ops line when the post's own channel was deleted (or closed to the bot) and it went up again where Board posts go now
BOARD_GONE = "{title}: the board post's channel is gone, so it is posted again in {channel}."


def post_words(reg, first) -> tuple[str, str, str]:
    """(post, update, remove) as `first`'s event calls them: a Raid team posts its roster, any other event its board."""
    return (ROSTER_POST, ROSTER_UPDATE, ROSTER_REMOVE) if rc.raid_team(reg, first) else (BOARD_POST, BOARD_UPDATE, BOARD_REMOVE)


def in_event_words(reg, first, text: str) -> str:
    """One of the answers above as `first`'s event says it: a Raid team's post is its roster, never a board."""
    return text.replace("The board is", "The roster is").replace("board post", "roster post") if rc.raid_team(reg, first) else text


def _closed(p) -> bool:
    return p.state in ("done", "cancelled")


def board_where(reg, first) -> int | None:
    """The channel id the box opens on: where the post is now, else where it would go (rc.channel_of). Discord's select
    opens on it and plain text's review names it."""
    return first.board_channel_id or rc.channel_of(reg, first, "board_channel")


def remove_refusal(rs, first) -> str | None:
    """Why Remove board post can't be done on `first`'s event (one sentence), else None: no post up (BOARD_NONE), or the
    event is over and its post stays as it ended (BOARD_STAYS). remove_board_post and plain text's review read it."""
    if not first.board_channel_id:
        return BOARD_NONE
    if all(_closed(p) for p in rc.event_parts(rs, first)):
        return BOARD_STAYS
    return None


def roster_ids(reg, rs, first) -> list[int]:
    """Everyone on the roster of `first`'s event, once each, in lineup and group order: what the board post shows — the
    officers' groups before the lock (rc.board_rosters), the locked roster after it; a cancelled raid holds nobody. The
    people Post and ping mentions."""
    out: list[int] = []
    for p in rc.event_parts(rs, first):
        if p.state == "cancelled":
            continue
        rosters = rc.board_rosters(reg, p, rc.board_layout(reg, p), rc.run_size(reg, p)) if p.state == "open" else list(p.all_rosters)
        for r in rosters:
            for x in r.selected:
                if x.discord_id and int(x.discord_id) not in out:
                    out.append(int(x.discord_id))
    return out


def message_refusal(reg, rs, first) -> str | None:
    """Why Message the roster can't be sent on `first`'s event (one sentence), else None: the event is over, no board
    post is up (the roster thread starts on it), or nobody is on the roster. The box and the press read it."""
    if all(_closed(p) for p in rc.event_parts(rs, first)):
        return ROSTER_MESSAGE_OVER
    if not first.board_channel_id or not first.board_posts:
        return ROSTER_MESSAGE_NO_POST
    if not roster_ids(reg, rs, first):
        return ROSTER_MESSAGE_NOBODY
    return None


def roster_message_texts(by: str, text: str, uids: list[int]) -> list[str]:
    """The messages Message the roster sends: the officer's name and words, then the mentions — in one message when it
    fits Discord's 2000 characters, else the words first and the mentions after."""
    head = f"**{by}:** {text}"
    mentions = _mention_chunks(uids)
    if len(mentions) == 1 and len(head) + 1 + len(mentions[0]) <= 2000:
        return [f"{head}\n{mentions[0]}"]
    return [head, *mentions]


def _mention_chunks(uids: list[int], limit: int = 1900) -> list[str]:
    out, cur = [], ""
    for u in uids:
        m = f"<@{u}>"
        if cur and len(cur) + len(m) + 1 > limit:
            out.append(cur)
            cur = m
        else:
            cur = f"{cur} {m}" if cur else m
    return [*out, cur] if cur else out


class RosterEmbed(discord.Embed):
    """A message of a Raid team event's roster post: `buttons` = (guild key, event key) on the one message that carries
    I'll be there / Can't make it (the post's last), None on every other — an edit then takes old buttons off."""

    buttons: tuple[str, str] | None = None

    @classmethod
    def of(cls, embed: discord.Embed, buttons: tuple[str, str] | None) -> "RosterEmbed":
        e = cls.from_dict(embed.to_dict())
        e.buttons = buttons
        return e


def _view_kw(embed: discord.Embed, *, edit: bool = False) -> dict:
    """The message's buttons, for a send or an edit: nothing at all on an event that is no Raid team."""
    if not isinstance(embed, RosterEmbed):
        return {}
    if embed.buttons:
        from .discord_team import confirm_view

        return {"view": confirm_view(*embed.buttons)}
    return {"view": None} if edit else {}


def _fp(embed: discord.Embed) -> str:
    shown = {**embed.to_dict(), **({"buttons": embed.buttons} if isinstance(embed, RosterEmbed) else {})}
    return hashlib.sha1(json.dumps(shown, sort_keys=True, default=str).encode()).hexdigest()[:16]


class BoardPostMixin:
    BOARD_DEBOUNCE_S = BOARD_DEBOUNCE_S

    # ---- where it goes
    def board_channel(self, reg, first, *, quiet: bool = False):
        """THE channel a board post of `first`'s event goes to when it is (re)posted: the event's own Board posts channel
        (rc.event_channel; gone or closed to the bot → one ops line and the next), else the guild's, else the event's
        signup sheet channel (RaidMixin.sheet_channel). None = nowhere."""
        mine = rc.event_channel(reg, first, "board_channel")
        if mine:
            if (ch := self._usable(mine)) is not None:
                return ch
            if not quiet:  # a redraw says it in its own line (BOARD_GONE)
                self._own_channel_gone(reg, first, "board_channel", mine)
        g = reg.config.board_channel_id
        if g and (ch := self._usable(g)) is not None:
            return ch
        return self.sheet_channel(reg, first)

    def board_where(self, reg, first) -> int | None:
        """The channel id the box opens on (module board_where)."""
        return board_where(reg, first)

    # ---- locks
    def _board_post_lock(self, reg, key: str) -> asyncio.Lock:
        return self.__dict__.setdefault("_board_post_locks", {}).setdefault((reg.key, key), asyncio.Lock())

    @contextlib.asynccontextmanager
    async def _boards_held(self, reg, rs, first):
        """Every raid's board lock of `first`'s event, in the one order (no lock cycle with a lock, an unlock or a move)."""
        async with contextlib.AsyncExitStack() as stack:
            for key in sorted(p.key for p in rc.event_parts(rs, first)):
                await stack.enter_async_context(self.board_lock(reg, key))
            yield

    def _dropped_of(self, rs, first) -> list:
        """The raids taken out of `first`'s event's lineup that still hold a board message (deleted at the next redraw)."""
        eid = rc.event_id(first)
        return [e for e in rs.events.values() if e.dropped and e.board_posts and (e.event or e.follows) == eid]

    def _render(self, reg, rs, first) -> dict[str, list[discord.Embed]]:
        parts = rc.event_parts(rs, first)
        if not rc.raid_team(reg, first):
            return {p.key: board_post_embeds(reg, p, self.ico) for p in parts}
        asks = rc.confirm_buttons(reg, first)
        ticks = {int(u) for u in first.confirms} if asks else None
        drawn = {p.key: board_post_embeds(reg, p, self.ico, ticks=ticks) for p in parts}
        live = asks and first.state == "locked"
        if live and (last := drawn[parts[-1].key][-1]) is not None:
            foot = last.footer.text if last.footer else None
            words = f"✅ {teamrun.tally_words(rs, first)}"
            last.set_footer(text=f"{words}\n{foot}" if foot else words)
        buttons = (reg.key, first.key) if live else None
        end = (parts[-1].key, len(drawn[parts[-1].key]) - 1)
        return {k: [RosterEmbed.of(e, buttons if (k, i) == end else None) for i, e in enumerate(es)] for k, es in drawn.items()}

    @staticmethod
    def _board_send_kw(reg, first, p, i: int) -> dict:
        return {"allowed_mentions": discord.AllowedMentions.none()}

    def _sent(self) -> dict:
        """(guild, message id) → the fingerprint of what it shows now (an unchanged message is never edited)."""
        return self.__dict__.setdefault("_board_sent", {})

    async def _board_channel_obj(self, cid: int | None):
        ch = self.get_channel(int(cid)) if cid else None
        if ch is None and cid and hasattr(self, "fetch_channel"):
            with contextlib.suppress(Exception):
                ch = await self.fetch_channel(int(cid))
        return ch

    async def _board_edit(self, ch, mid: int, embed, **view) -> str:
        """One board message edited through a partial message (no history read: the "board" kind needs only View, Send
        and Embed) → "ok", "gone" (ONLY discord.NotFound: deleted by hand, posted again by the caller) or "failed" (any
        other error — Forbidden, a 5xx, a timeout: the id is kept, nothing new is posted, the next change tries again)."""
        try:
            await ch.get_partial_message(int(mid)).edit(embed=embed, **{**_view_kw(embed, edit=True), **view})
            return "ok"
        except discord.NotFound:
            return "gone"
        except Exception as e:  # noqa: BLE001 — kept, tried again at the next change
            log.warning("board message %s not edited (%s): %s", mid, getattr(ch, "id", None), e)
            return "failed"

    async def _board_delete(self, cid: int | None, mid: int, key: str) -> None:
        """One board message deleted through a partial message (no history read); one already gone is fine."""
        ch = await self._board_channel_obj(cid)
        if ch is None:
            return
        try:
            await ch.get_partial_message(int(mid)).delete()
        except discord.NotFound:
            pass
        except Exception as e:  # noqa: BLE001 — a message left behind is logged, never raised
            log.warning("board message delete failed (%s, %s/%s): %s", key, cid, mid, e)

    # ---- the press
    async def post_board(self, reg, rs, ev, *, channel: int | None = None, by: str, by_id: int | None = None, via: str = "web",
                         seen: str | None = None, fp=None, ping: bool = False, ping_jobs: bool | None = None,
                         confirm: bool | None = None) -> str:
        """The box's Post (_post_board: the first post, an update in place, or a move). `ping` (the box's tick, unticked by
        default; Discord's Post and ping): then ONE message under the post mentions everyone on the roster (ping_roster),
        and the answer says how many. Only the press pings: a live update, a move or a repost never mentions anyone.
        `ping_jobs` (the box's other tick) → everyone with an assignment is mentioned in the assignments' own post now,
        and whoever gets their first one later (jobs_post.ping_jobs). A Raid team event not posted yet: its board locks
        first, exactly as it stands (discord_team.TeamMixin.team_lock). Not ticked on a first post: nobody is, and on a
        later press what the post was put up with stands. `confirm` (a Raid team event's tick; None = as it is) sets the
        event's own Confirmation buttons before the post is drawn, and puts them back when the post is refused."""
        if rc.raid_team(reg, ev):  # Post roster: the roster stands from here on, then its post goes up
            fp = await self.team_lock(reg, rs, ev, channel=channel, by=by, seen=seen, fp=fp)
        fresh_post = not (rs.events.get(rc.first_part(rs, ev).key) or ev).board_posts
        was = rc.confirm_buttons(reg, ev)
        flip = confirm is not None and rc.raid_team(reg, ev) and bool(confirm) != was
        if flip:
            await asyncio.to_thread(rc.set_confirm_buttons, reg, rs, ev, not was)
        try:
            line = await self._post_board(reg, rs, ev, channel=channel, by=by, by_id=by_id, via=via, seen=seen, fp=fp)
        except Exception:
            if flip:
                await asyncio.to_thread(rc.set_confirm_buttons, reg, rs, ev, was)
            raise
        if flip:
            key, said = rc.first_part(rs, ev).key, f"confirmation buttons turned {'off' if was else 'on'} by {by}"
            async with self.board_lock(reg, key):
                rs.events[key].log.append(said)
                await asyncio.to_thread(rs.save, rs.events[key], said)
            await ops_mod.audited(self.ops, reg, by, f"turned confirmation buttons {'off' if was else 'on'} for {run_title(reg, rs.events[key])}", via=via, by_id=by_id)
            line += f" {CONFIRM_OFF if was else CONFIRM_ON}"
        if ping:
            first = rc.first_part(rs, ev)
            cid = int(channel) if channel else (rs.events.get(first.key) or first).board_channel_id
            line += " " + await self.ping_roster(reg, rs, first, cid, by=by, by_id=by_id, via=via)
        if fresh_post or ping_jobs:
            said = await self._post_jobs_ping(reg, rs, rc.first_part(rs, ev).key, bool(ping_jobs), fresh_post)
            line += f" {said}" if said else ""
        return line

    async def _post_jobs_ping(self, reg, rs, key: str, on: bool, fresh_post: bool) -> str:
        """Keep the box's `ping_jobs` tick on the event (a first post starts over: nobody notified yet) and, ticked, ping
        now. → the sentence for the answer, "" when not ticked."""
        first = rs.events[key]
        async with self.board_lock(reg, key):
            first = rs.events[key]
            was = (first.jobs_ping, list(first.jobs_pinged))
            first.jobs_ping = on
            if fresh_post:
                first.jobs_pinged = []
            if was != (first.jobs_ping, first.jobs_pinged):
                await asyncio.to_thread(rs.save, first, f"people with an assignment are {'pinged' if on else 'not pinged'}")
        if not on:
            return ""
        if all(rc.is_test_run(reg, p) for p in rc.event_parts(rs, first)):
            return BOARD_JOBS_PING_TEST
        n = await self.ping_jobs(reg, rs, key, everyone=True)
        if n is None:
            return BOARD_JOBS_PING_FAILED
        return BOARD_JOBS_PING_NOBODY if n == 0 else BOARD_JOBS_PINGED_ONE if n == 1 else BOARD_JOBS_PINGED.format(n=n)

    async def ping_roster(self, reg, rs, first, cid: int | None, *, by: str, by_id: int | None = None, via: str = "web") -> str:
        """Post and ping: one message in `cid` (the board post's channel) that is only the mentions of everyone on the
        roster (roster_ids), users only — never @everyone or a role. Not remembered with the post: it is an announcement,
        not part of the board, so a redraw, a move or Remove board post leaves it. → the sentence for the answer."""
        from .discord_pool import channel_name

        uids = roster_ids(reg, rs, rs.events.get(first.key) or first)
        if not uids:
            return BOARD_PING_NOBODY
        where = channel_name(self, cid)
        ch = await self._board_channel_obj(cid)
        if ch is None:
            return BOARD_PING_FAILED.format(channel=where)
        try:
            for text in _mention_chunks(uids):
                await ch.send(text, allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True))
        except Exception as e:  # noqa: BLE001 — the board is up; only the ping failed, and the answer says so
            log.warning("board ping failed (%s → %s): %s", first.key, cid, e)
            return BOARD_PING_FAILED.format(channel=where)
        await ops_mod.audited(self.ops, reg, by, f"pinged {len(uids)} on the roster of {run_title(reg, first)} in {where}", via=via, by_id=by_id)
        return (BOARD_PINGED_ONE if len(uids) == 1 else BOARD_PINGED).format(n=len(uids), channel=where)

    async def message_roster(self, reg, rs, ev, text: str, *, by: str, by_id: int | None = None, via: str = "web") -> str:
        """Message the roster (Jon, 2026-12-13): the officer's words posted in the roster thread (jobs_post.roster_thread,
        the thread on the board post's first message), mentioning everyone on the roster (roster_ids) and nobody else —
        the typed words can't ping a role, @everyone or anyone off the roster. Refused (RegistryError, one sentence) by
        message_refusal, an empty or too long message, or a thread the bot can't post in. One ops line; nothing stored.
        → the answer."""
        first = rs.events.get(rc.first_part(rs, ev).key) or rc.first_part(rs, ev)
        words = str(text or "").strip()
        if (why := message_refusal(reg, rs, first)):
            raise RegistryError(why)
        if not words:
            raise RegistryError(ROSTER_MESSAGE_EMPTY)
        if len(words) > ROSTER_MESSAGE_MAX:
            raise RegistryError(ROSTER_MESSAGE_LONG)
        uids = roster_ids(reg, rs, first)
        thread = await self.roster_thread(reg, first)
        if thread is None:
            raise RegistryError(ROSTER_MESSAGE_FAILED)
        allowed = discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(u) for u in uids])
        try:
            for body in roster_message_texts(by, words, uids):
                await thread.send(body, allowed_mentions=allowed)
        except Exception as e:  # noqa: BLE001 — told as one sentence, logged with the event key
            log.warning("roster message failed (%s): %s", first.key, e)
            raise RegistryError(ROSTER_MESSAGE_FAILED) from e
        await ops_mod.audited(self.ops, reg, by, f"messaged {len(uids)} on the roster of {run_title(reg, first)} in its roster thread",
                              via=via, by_id=by_id)
        return ROSTER_MESSAGE_SENT_ONE if len(uids) == 1 else ROSTER_MESSAGE_SENT.format(n=len(uids))

    async def _post_board(self, reg, rs, ev, *, channel: int | None = None, by: str, by_id: int | None = None, via: str = "web",
                          seen: str | None = None, fp=None) -> str:
        """The box's Post (officers; the route checks who), under the event's post lock: `seen` = the fp of the box
        pressed, checked against `fp(first)` (the box as it is now) once the lock is held — a press another officer's
        got ahead of raises rc.BoardChanged and writes nothing. No post yet → every raid's board posted in `channel` (the
        box's pick; None = where the event's Board posts resolve), and a picked channel that is not that one becomes the
        event's own once the post is up; a post up in that channel → every message checked now (a missing one posted
        again); a post up elsewhere → moved there (RaidMixin.reschedule_event with the event's own board_channel). Refused
        (RegistryError, one sentence) once every raid has ended or is cancelled. → the answer, true to what happened."""
        from .discord_pool import channel_name

        first = rc.first_part(rs, ev)
        async with self._board_post_lock(reg, first.key):
            first = rs.events.get(first.key) or first
            if fp is not None and seen is not None and fp(first) != seen:
                raise rc.BoardChanged()
            if all(_closed(p) for p in rc.event_parts(rs, first)):
                raise RegistryError(BOARD_OVER)
            if first.board_channel_id:
                if channel and int(channel) != int(first.board_channel_id):
                    said = await self.reschedule_event(reg, rs, first, timing={"board_channel": str(int(channel))}, by=by, by_id=by_id, via=via)
                    return " ".join(said)
                res = await self._refresh_locked(reg, rs, first.key, verify=True)
                where = channel_name(self, rs.events[first.key].board_channel_id or first.board_channel_id)
                if res["failed"]:
                    return in_event_words(reg, first, BOARD_FAILED.format(channel=where))
                if res["reposted"] == 1:
                    return in_event_words(reg, first, BOARD_REPOSTED_ONE.format(channel=where))
                if res["reposted"]:
                    return in_event_words(reg, first, BOARD_REPOSTED.format(n=res["reposted"], channel=where))
                return in_event_words(reg, first, BOARD_CURRENT.format(channel=where))
            resolved = rc.channel_of(reg, first, "board_channel")
            own = None
            if channel and int(channel) != (resolved or 0):
                if why := await self.channel_setting_refusal(reg, {"board_channel": str(int(channel))}):
                    raise RegistryError(why)
                ch = self.get_channel(int(channel))
                own = str(int(channel))
            else:
                ch = self.board_channel(reg, first)
            if ch is None:
                raise RegistryError(BOARD_NOWHERE)
            async with self._boards_held(reg, rs, first):
                first = rs.events.get(first.key) or first
                parts = rc.event_parts(rs, first)
                drawn = self._render(reg, rs, first)
            posted: dict[str, list] = {}

            async def take_back():
                for m in [m for ms in posted.values() for m in ms]:
                    with contextlib.suppress(Exception):
                        await m.delete()
            try:
                for p in parts:
                    posted[p.key] = [await ch.send(embed=e, **self._board_send_kw(reg, first, p, i), **_view_kw(e)) for i, e in enumerate(drawn[p.key])]
            except Exception as e:  # noqa: BLE001 — nothing is kept: every message just posted comes down again
                log.warning("board post failed (%s → %s): %s", first.key, getattr(ch, "id", None), e)
                await take_back()
                raise RegistryError(self._send_refusal(ch)) from e
            where = f"#{getattr(ch, 'name', ch.id)}"
            try:
                async with self._boards_held(reg, rs, first):
                    if own:  # the event remembers where its post is: its own Board posts channel (M6: under config_lock)
                        await asyncio.to_thread(rc.set_own_channel, reg, rs, first, "board_channel", own)
                    for p in sorted(parts, key=lambda x: x is first):  # the first raid last: its save carries the log line
                        p = rs.events.get(p.key) or p
                        p.board_posts = [m.id for m in posted[p.key]]
                        if p.key == first.key:
                            p.board_channel_id, p.board_done = ch.id, False
                            p.log.append(f"board posted in {where} by {by}" + (f", who made {where} this event's Board posts channel" if own else ""))
                        await asyncio.to_thread(rs.save, p, f"board posted in {where}")
            except Exception:
                await take_back()  # nothing remembers these messages: they come down rather than stay orphaned
                raise
            for p in parts:
                for m, e in zip(posted[p.key], drawn[p.key]):
                    self._sent()[(reg.key, m.id)] = _fp(e)
        await ops_mod.audited(self.ops, reg, by, f"posted the board of {run_title(reg, first)} in {where}"
                              + (f" and made {where} its Board posts channel" if own else ""), via=via, by_id=by_id)
        return in_event_words(reg, first, BOARD_POSTED.format(channel=where))

    async def remove_board_post(self, reg, rs, ev, *, by: str, by_id: int | None = None, via: str = "web",
                                seen: str | None = None, fp=None) -> str:
        """More › Remove board post on a live event: every raid's messages deleted (a later raid's and a removed raid's
        too) and the updates stop; nobody is told. Refused (RegistryError) when there is none, and once the event is over
        (nothing could post it again: its last state stays). `seen` / `fp` as post_board's: the box the press was made
        on, checked under the post lock (rc.BoardChanged, nothing removed). → the answer."""
        first = rc.first_part(rs, ev)
        if why := remove_refusal(rs, first):
            raise RegistryError(why)
        from .discord_pool import channel_name

        async with self._board_post_lock(reg, first.key):
            if fp is not None and seen is not None and fp(rs.events.get(first.key) or first) != seen:
                raise rc.BoardChanged()
            async with self._boards_held(reg, rs, first):
                first = rs.events.get(first.key) or first
                cid = first.board_channel_id
                if not cid:
                    raise RegistryError(BOARD_NONE)
                where = channel_name(self, cid)
                gone = []
                for p in sorted([*rc.event_parts(rs, first), *self._dropped_of(rs, first)], key=lambda x: x is first):
                    gone += p.board_posts
                    p.board_posts = []
                    if p.key == first.key:
                        p.board_channel_id, p.board_done = None, False
                        p.log.append(f"board post removed from {where} by {by}")
                    await asyncio.to_thread(rs.save, p, "board post removed")
            for mid in gone:
                await self._board_delete(cid, mid, first.key)
                self._sent().pop((reg.key, mid), None)
        await ops_mod.audited(self.ops, reg, by, f"removed the board post of {run_title(reg, first)} from {where}", via=via, by_id=by_id)
        return in_event_words(reg, first, BOARD_REMOVED.format(channel=where))

    # ---- the move (move_channels, under every raid's board lock)
    async def move_board(self, reg, rs, first) -> str | None:
        """The event's board post into where its Board posts resolve now (board_channel) — POST NEW, VERIFY, THEN DELETE
        OLD: every raid's messages are posted there first; one send failing takes the new ones down again and leaves the
        old post and its ids as they were (→ the sentence why; move_channels puts the setting back). Then the ids and the
        channel are written and the old messages deleted. No post up, or already there: nothing to do. The caller
        (move_channels) holds every raid's board lock, so this never takes them — nor the post lock (a redraw holding it
        waits for these board locks): a redraw still editing the old messages finds the channel changed when it writes,
        and takes back what it posted. Also called when the signup sheet moves and the post inherits its channel."""
        if not first.board_channel_id:
            return None
        ch = self.board_channel(reg, first)
        if ch is None or int(first.board_channel_id) == ch.id:
            return None
        return await self._repost_board(reg, rs, first, ch, f"board post moved to #{getattr(ch, 'name', ch.id)}")

    async def _repost_board(self, reg, rs, first, ch, why: str) -> str | None:
        """THE re-post of the whole board post into `ch` (move_board's channel move, move_board_down's Move down; the
        caller holds every raid's board lock): every raid's messages posted first, one send failing takes the new ones
        down and leaves the old post and ids as they were (→ the sentence why); then the ids and channel written, the old
        messages deleted."""
        parts = rc.event_parts(rs, first)
        drawn = self._render(reg, rs, first)
        posted: dict[str, list] = {}
        try:
            for p in parts:
                posted[p.key] = [await ch.send(embed=e, **self._board_send_kw(reg, first, p, i), **_view_kw(e)) for i, e in enumerate(drawn[p.key])]
        except Exception as e:  # noqa: BLE001 — every new message comes down again; the old post stands
            log.warning("board move failed (%s → %s): %s", first.key, ch.id, e)
            for m in [m for ms in posted.values() for m in ms]:
                with contextlib.suppress(Exception):
                    await m.delete()
            return self._send_refusal(ch)
        old_cid = first.board_channel_id
        old = [mid for p in [*parts, *self._dropped_of(rs, first)] for mid in p.board_posts]
        for p in parts:
            for m, e in zip(posted[p.key], drawn[p.key]):
                self._sent()[(reg.key, m.id)] = _fp(e)
        for p in sorted([*parts, *self._dropped_of(rs, first)], key=lambda x: x is first):
            p.board_posts = [m.id for m in posted.get(p.key, [])]
            if p.key == first.key:
                p.board_channel_id = ch.id
            await asyncio.to_thread(rs.save, p, why)
        for mid in old:
            await self._board_delete(old_cid, mid, first.key)
            self._sent().pop((reg.key, mid), None)
        return None

    async def move_board_down(self, reg, rs, ev) -> str:
        """/raid move's roster (officers; the flow checks who): the whole board post
        posted again in its own channel, so it is the newest there, and the old messages deleted (_repost_board aimed at
        the channel it is in). Under the event's post lock and every raid's board lock, so no redraw, lock or channel
        move interleaves. Refused (RegistryError) with no post up (BOARD_NONE) or once the event is over (BOARD_OVER).
        Nobody is told. → the answer."""
        first = rc.first_part(rs, ev)
        async with self._board_post_lock(reg, first.key):
            async with self._boards_held(reg, rs, first):
                first = rs.events.get(first.key) or first
                if not first.board_channel_id:
                    raise RegistryError(BOARD_NONE)
                if all(_closed(p) for p in rc.event_parts(rs, first)):
                    raise RegistryError(BOARD_OVER)
                ch = await self._board_channel_obj(first.board_channel_id)
                if ch is None:
                    raise RegistryError(BOARD_NOWHERE)
                why = await self._repost_board(reg, rs, first, ch, "board post moved down")
        if why:
            raise RegistryError(why)
        return BOARD_MOVED_DOWN.format(channel=f"#{getattr(ch, 'name', ch.id)}")

    # ---- live
    async def refresh_board_post(self, reg, rs, key: str) -> dict:
        """Redraw the board post of the event `key` belongs to (any raid's key), under the event's post lock
        (_refresh_locked). → {edited, reposted, failed}."""
        ev = rs.events.get(key)
        if ev is None:
            return {"edited": 0, "reposted": 0, "failed": 0}
        if ev.dropped:  # a raid taken out of the lineup: its event's redraw deletes its message
            ev = rs.events.get(rc.event_id(ev)) or ev
        first = rc.first_part(rs, ev)
        async with self._board_post_lock(reg, first.key):
            return await self._refresh_locked(reg, rs, first.key, verify=False)

    async def _refresh_locked(self, reg, rs, key: str, *, verify: bool) -> dict:
        """The redraw (the caller holds the post lock): each raid's messages edited in place when what they show changed
        — every one when `verify` (Update board post: each is checked, whatever it last showed) —, a message Discord says
        is gone (NotFound) posted again, one Discord refused or failed kept as it is (tried again at the next change), a
        raid added to the lineup given its message, a removed raid's deleted, extra messages trimmed. A raid that gains a
        message (its first assignments) while a later raid has messages: the later raids' messages are posted again
        below it (restack: post new, verify, then delete old), so the post stays in lineup order. The post's channel
        gone: posted again where Board posts resolve now, with ONE ops line — never once the event is over. Every raid
        ended or cancelled: this last edit marks the post done and later redraws do nothing (a reopened raid starts it
        again). Board locks only around the render and the id write; every Discord call outside them."""
        out = {"edited": 0, "reposted": 0, "failed": 0}
        first = rs.events.get(key)
        if first is None:
            return out
        async with self._boards_held(reg, rs, first):
            first = rs.events.get(first.key) or first
            cid = first.board_channel_id
            parts = rc.event_parts(rs, first)
            closed = all(_closed(p) for p in parts)
            if not cid or (closed and first.board_done):
                return out
            drawn = self._render(reg, rs, first)
            ids = {p.key: list(p.board_posts) for p in parts}
            dropped = {p.key: list(p.board_posts) for p in self._dropped_of(rs, first)}
        ch = await self._board_channel_obj(cid)
        moved_to = None
        if ch is None:
            if closed:  # an ended event's post is never posted again elsewhere: it is done where it was
                async with self._boards_held(reg, rs, first):
                    first = rs.events.get(first.key) or first
                    if first.board_channel_id == cid and not first.board_done:
                        first.board_done = True
                        await asyncio.to_thread(rs.save, first, "board post done (its channel is gone)")
                return out
            ch = self.board_channel(reg, first, quiet=True)
            if ch is None:
                log.warning("board post of %s/%s: its channel is gone and there is nowhere to post it", reg.key, first.key)
                return out
            moved_to, ids = ch, {k: [] for k in ids}
        sent = self._sent()
        new_ids: dict[str, list[int]] = {}
        fresh: list = []  # messages posted by this redraw (taken back if the post moved meanwhile)
        trim: list[int] = []
        restacked: list[int] = []  # later raids' old messages, re-posted below a raid that grew: deleted after the save

        async def keep(p, i, e, got) -> None:
            mid = ids[p.key][i] if i < len(ids[p.key]) else None
            fp = _fp(e)
            if mid and not verify and sent.get((reg.key, mid)) == fp:
                got.append(mid)
                return
            if mid:
                r = await self._board_edit(ch, mid, e)
                if r == "ok":
                    sent[(reg.key, mid)] = fp
                    got.append(mid)
                    out["edited"] += 1
                    return
                if r == "failed":
                    sent.pop((reg.key, mid), None)
                    got.append(mid)
                    out["failed"] += 1
                    return
                sent.pop((reg.key, mid), None)  # gone: posted again
            try:
                m = await ch.send(embed=e, **self._board_send_kw(reg, first, p, i), **_view_kw(e))
            except Exception as ex:  # noqa: BLE001 — the next change tries again
                log.warning("board post of %s not posted again (%s): %s", p.key, getattr(ch, "id", None), ex)
                out["failed"] += 1
                if mid:
                    got.append(mid)
                return
            fresh.append(m)
            sent[(reg.key, m.id)] = fp
            got.append(m.id)
            out["reposted" if mid else "edited"] += 1

        async def restack(j: int, p) -> list | None:
            """Raid j grew a message (its first assignments, an overflow) while a later raid already has messages: a
            message sent now would land below them. So its new messages AND every later raid's are posted in lineup
            order — POST NEW, VERIFY, THEN DELETE OLD (the old ones go after the ids are saved). A send failing takes
            the new ones down again and → None: the old messages stay, the later raids are kept current in place."""
            have = len(ids[p.key])
            batch = [(p.key, e) for e in drawn[p.key][have:]] + [(q.key, e) for q in parts[j + 1:] for e in drawn[q.key]]
            done: list = []
            try:
                for k, e in batch:
                    done.append((k, await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none(), **_view_kw(e)), e))
            except Exception as ex:  # noqa: BLE001 — nothing new is kept: the next change tries again
                log.warning("board post of %s not re-posted in lineup order (%s): %s", p.key, getattr(ch, "id", None), ex)
                for _, m, _ in done:
                    with contextlib.suppress(Exception):
                        await m.delete()
                out["failed"] += 1
                return None
            for k, m, e in done:
                fresh.append(m)
                sent[(reg.key, m.id)] = _fp(e)
                out["edited"] += 1
            return done

        regrown = False
        for j, p in enumerate(parts):
            got: list[int] = []
            have = len(ids[p.key])
            grows = (not regrown and moved_to is None and len(drawn[p.key]) > have
                     and any(ids[q.key] for q in parts[j + 1:]))
            for i, e in enumerate(drawn[p.key][:have] if grows else drawn[p.key]):
                await keep(p, i, e, got)
            if grows:
                done = await restack(j, p)
                if done is not None:
                    regrown = True
                    new_ids[p.key] = got + [m.id for k, m, _ in done if k == p.key]
                    for q in parts[j + 1:]:
                        new_ids[q.key] = [m.id for k, m, _ in done if k == q.key]
                        restacked += ids[q.key]
                    break
            trim += ids[p.key][len(drawn[p.key]):]
            new_ids[p.key] = got
        if moved_to is not None and not fresh:  # the fallback refused every send too: nothing was posted again, so
            # nothing is saved or said — the post keeps pointing where it was and the next change tries again
            log.warning("board post of %s/%s: its channel is gone and #%s refused it", reg.key, first.key, getattr(moved_to, "name", moved_to.id))
            return out
        takeback = False
        async with self._boards_held(reg, rs, first):
            first = rs.events.get(first.key) or first
            if first.board_channel_id != cid:  # moved or removed while this redraw ran: take back what it posted
                takeback = True
            else:
                saves = []
                for p in rc.event_parts(rs, first):
                    if p.key in new_ids and p.board_posts != new_ids[p.key]:
                        p.board_posts = new_ids[p.key]
                        saves.append(p)
                for k in dropped:
                    if (d := rs.events.get(k)) is not None:
                        d.board_posts = []
                        saves.append(d)
                done = all(_closed(p) for p in rc.event_parts(rs, first)) and not out["failed"]
                if first.board_channel_id != ch.id or first.board_done != done:
                    first.board_channel_id, first.board_done = ch.id, done
                    if first not in saves:
                        saves.append(first)
                for p in sorted(saves, key=lambda x: x is first):
                    await asyncio.to_thread(rs.save, p, "board post kept current")
        if takeback:  # no board lock held for these Discord calls (M5)
            for m in fresh:
                with contextlib.suppress(Exception):
                    await m.delete()
                sent.pop((reg.key, m.id), None)
            return {"edited": 0, "reposted": 0, "failed": 0}
        if moved_to is None:
            for mid in trim + restacked + [m for ms in dropped.values() for m in ms]:
                await self._board_delete(cid, mid, first.key)
                sent.pop((reg.key, mid), None)
        else:
            await self.ops.emit(reg.config, "warn", BOARD_GONE.format(title=run_title(reg, first), channel=f"#{getattr(moved_to, 'name', moved_to.id)}"))
        return out

    def install_board_posts(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        """Listen to every run save (rc.RUN_LISTENERS) on `loop` (the client's, or the running one): a raid of an event
        with a board post schedules its event's redraw. One listener per process, the newest client wins."""
        self.__dict__["_board_loop"] = loop or asyncio.get_running_loop()

        def board_run_saved(gk: str, run_key: str, bot=self) -> None:
            bot.board_saved(gk, run_key)

        rc.RUN_LISTENERS[:] = [f for f in rc.RUN_LISTENERS if getattr(f, "__name__", "") != board_run_saved.__name__] + [board_run_saved]

    def board_saved(self, gk: str, run_key: str) -> None:
        """A run was saved (any thread): its event's redraw, debounced, on the client's loop."""
        loop = self.__dict__.get("_board_loop")
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._board_schedule, gk, run_key)
        except RuntimeError:  # the loop is shutting down
            pass

    def _board_schedule(self, gk: str, run_key: str) -> None:
        regs = getattr(self, "registries", None)
        reg = regs.by_key.get(gk) if regs is not None and hasattr(regs, "by_key") else None
        if reg is None:
            return
        rs = self.raids.store(reg)
        ev = rs.events.get(run_key)
        if ev is None:
            return
        first = rs.events.get(rc.event_id(ev)) if ev.dropped else rc.first_part(rs, ev)
        if first is None:
            return
        closed = all(_closed(p) for p in rc.event_parts(rs, first))
        board = bool(first.board_channel_id) and not (first.board_done and closed)
        jobs = not closed and hasattr(self, "refresh_jobs_post") and has_jobs(rs, first)  # the assignments in the roster post's thread
        if not board and not jobs:
            return
        loop = self.__dict__["_board_loop"]
        timers: dict = self.__dict__.setdefault("_board_timers", {})
        k = (gk, first.key)
        if (t := timers.pop(k, None)) is not None:
            t.cancel()

        def fire():
            timers.pop(k, None)
            tasks: set = self.__dict__.setdefault("_board_tasks", set())
            kept: set = self.__dict__.setdefault("_finishing", set())  # finish_pending waits for it at shutdown
            task = loop.create_task(self._board_redraw(reg, rs, first.key), name=f"the board post of {gk}/{first.key}")
            for s in (tasks, kept):
                s.add(task)
                task.add_done_callback(s.discard)

        timers[k] = loop.call_later(self.BOARD_DEBOUNCE_S, fire)

    async def _board_redraw(self, reg, rs, key: str) -> None:
        try:
            await self.refresh_board_post(reg, rs, key)
        except Exception:  # noqa: BLE001 — the next change tries again
            log.warning("board post of %s/%s not redrawn", reg.key, key, exc_info=True)
        if hasattr(self, "refresh_jobs_post"):  # JobsPostMixin (RaidMixin's): the assignments in the sheet thread
            try:
                await self.refresh_jobs_post(reg, rs, key)
            except Exception:  # noqa: BLE001 — the next change tries again
                log.warning("assignments in the sheet thread of %s/%s not redrawn", reg.key, key, exc_info=True)

    async def board_settle(self, rounds: int = 20) -> None:
        """Wait for every scheduled redraw and the ones they schedule (tests, and a shutdown that wants them out)."""
        for _ in range(rounds):
            tasks = [t for t in self.__dict__.get("_board_tasks", set()) if not t.done()]
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            elif self.__dict__.get("_board_timers"):
                await asyncio.sleep(self.BOARD_DEBOUNCE_S + 0.01)
            else:
                await asyncio.sleep(0)
                if not self.__dict__.get("_board_timers") and not any(not t.done() for t in self.__dict__.get("_board_tasks", set())):
                    return

    async def boards_restore(self, reg) -> int:
        """The first ready: every event with a board post not yet done redrawn as this version draws it (an event that
        ended while the bot was down gets its last edit), and every live event's assignments in the roster post's thread
        brought up to date (refresh_jobs_post). → board posts touched."""
        rs = self.raids.store(reg)
        n = 0
        for ev in list(rs.events.values()):
            if ev.board_channel_id and not ev.board_done and not rc.is_follow(ev):
                try:
                    await self.refresh_board_post(reg, rs, ev.key)
                    n += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("board post restore failed (%s %s): %s", reg.key, ev.key, e)
            if hasattr(self, "refresh_jobs_post") and not rc.is_follow(ev) and not all(_closed(p) for p in rc.event_parts(rs, ev)) and has_jobs(rs, ev):
                try:  # the assignments in the roster post's thread catch up (an event from before a deploy)
                    await self.refresh_jobs_post(reg, rs, ev.key)
                except Exception as e:  # noqa: BLE001
                    log.warning("assignments restore failed (%s %s): %s", reg.key, ev.key, e)
        return n
