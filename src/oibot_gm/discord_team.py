"""The Discord side of a Raid team event (teamrun.py has the rules): Post roster's lock, I'll be there / Can't make it on
the roster post (TeamButton, a persistent DynamicItem whose id carries its guild), the confirmation reminder an officer
sends or the clock sends once, and the scheduler's minute. `TeamMixin` sits under RaidMixin.

Nobody is DMed by any of it. The reminder is a message in the roster post's channel that mentions only the rostered who
have not answered; officers hear a Can't make it in the event's updates thread, as they hear every callout."""
from __future__ import annotations

import logging
import re

import discord

from . import ops as ops_mod, raidcycle as rc, teamrun
from .guild_routing import resolve_button
from .raid_views import run_title, sheet_state
from .registry import RegistryError

log = logging.getLogger(__name__)

NOT_IN_GUILD = "You're not registered with this guild, so you have no seat on this roster."
NOT_ROSTERED = "You're not on this roster, so there is nothing to answer."
CLOSED = "This event is over."
REMIND_FAILED = "The bot couldn't post the reminder in {channel}, so nobody was pinged."
REMIND_SENT = "The reminder is posted in {channel} and pings {n} people."
REMIND_SENT_ONE = "The reminder is posted in {channel} and pings 1 person."


class TeamButton(discord.ui.DynamicItem[discord.ui.Button], template=r"team(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<key>[A-Za-z0-9_\-]+):(?P<answer>yes|no)"):
    """I'll be there / Can't make it on a Raid team event's roster post, for whoever is rostered (RaidMixin.team_press)."""

    def __init__(self, gk: str | None, key: str, answer: str):
        yes = answer == "yes"
        super().__init__(discord.ui.Button(label=teamrun.YES if yes else teamrun.NO, custom_id=f"team{f'.{gk}' if gk else ''}:{key}:{answer}",
                                           style=discord.ButtonStyle.success if yes else discord.ButtonStyle.secondary))
        self.gk, self.key, self.answer = gk, key, answer

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["key"], match["answer"])

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client
        reg, interaction = await resolve_button(interaction, self.gk, lambda r: self.key in bot.raids.store(r).events)
        if not reg:
            if not interaction.response.is_done():
                await interaction.response.send_message(CLOSED, ephemeral=True)
            return
        rs = bot.raids.store(reg)
        ev = rs.events.get(self.key)
        m = reg.members.get(interaction.user.id)
        if ev is None or sheet_state(ev) in ("done", "cancelled") or m is None:
            await interaction.response.send_message(NOT_IN_GUILD if m is None else CLOSED, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)  # the seat and the officers' cards can take longer than 3 s
        try:
            line = await bot.team_press(reg, rs, ev, m, self.answer == "yes", source="sheet", stamp=True)
        except (RegistryError, ValueError) as e:
            line = str(e)
        await interaction.followup.send(line, ephemeral=True)


def confirm_view(gk: str, key: str) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(TeamButton(gk, key, "yes"))
    v.add_item(TeamButton(gk, key, "no"))
    return v


class TeamMixin:
    async def team_lock(self, reg, rs, ev, *, channel, by: str, seen=None, fp=None):
        """Post roster, the first half: the event's board becomes its roster exactly as it stands (lock_run, fill False),
        once there is somewhere to post it — nothing is locked for a post that can't go up. An event already posted
        locks nothing. → the box check left for post_board (None once this press was checked and changed the event)."""
        from .board_post import BOARD_NOWHERE

        first = rc.first_part(rs, ev)
        if first.state != "open":
            return fp
        if fp is not None and seen is not None and fp(first) != seen:
            raise rc.BoardChanged()
        if channel:
            if why := await self.channel_setting_refusal(reg, {"board_channel": str(int(channel))}):
                raise RegistryError(why)
        elif self.board_channel(reg, first) is None:
            raise RegistryError(BOARD_NOWHERE)
        teamrun.sync(reg, rs, first)  # someone away since the last minute never goes up
        await self.lock_run(reg, rs, first, by=by, fill=False, by_person=True)
        if first.lock_error:
            raise RegistryError(first.lock_error)
        return None

    async def team_press(self, reg, rs, ev, m, yes: bool, *, source: str, stamp: bool = False) -> str:
        """A member's own I'll be there or Can't make it on a Raid team event (the roster post, the Me page). Before the
        roster is posted it sets whether they are available. After: I'll be there ticks their name, and after a Can't
        make it puts them back in their seat while it is open, else among the available for an officer to place; Can't
        make it opens their seat and the officers hear it (call_out). → the receipt."""
        first = rc.first_part(rs, ev)
        if first.state in ("done", "cancelled"):
            raise RegistryError(CLOSED)
        k = str(m.discord_id)
        if first.state == "open":
            await self.set_answer(reg, rs, first, m, "in" if yes else "out", None, m.display_name, by_id=m.discord_id, said_from=source)
            return rc.answer_receipt(reg, first, m, stamp=stamp)
        seated = m.discord_id in teamrun.seated_ids(rs, first)
        sg = first.signups.get(k)
        if yes and seated:
            teamrun.confirm(rs, first, m)
        elif yes:
            if sg is None or sg.status != "out":
                raise RegistryError(NOT_ROSTERED)
            back = teamrun.come_back(reg, rs, first, m)
            if back:
                teamrun.confirm(rs, first, m)
            await self.post_run_update(reg, first, f"↩️ {m.display_name} can make it after all" + (", back in their seat" if back else ", not rostered"))
            await self.refresh_cards(reg, first)
        elif sg is not None and sg.status == "out" and not seated:
            pass  # out already: the receipt says so
        else:
            if not seated and sg is None:
                raise RegistryError(NOT_ROSTERED)
            teamrun.note_given_up(rs, first, m)
            await self.call_out(reg, rs, first, m, None, m.display_name, by_id=m.discord_id, source=source)
            for p in rc.later_parts(rs, first):  # rostered on a later raid alone
                if p.state == "locked" and p.seat_of(m) is not None:
                    await self.drop_seated(reg, rs, p, rc.run_team(reg, p), m, "callout", None, notice=False)
        text = rc.answer_receipt(reg, first, m, stamp=stamp)
        if yes and not seated:
            text += "" if m.discord_id in teamrun.seated_ids(rs, first) else " An officer can roster you again."
        elif not yes and seated:
            text += " Your seat is open, and the officers are told."
        return text

    async def remind_unconfirmed(self, reg, rs, ev, *, by: str, by_id: int | None = None, via: str = "web") -> str:
        """Send confirmation reminder: one message in the roster post's channel, mentioning only the rostered who have
        not answered (teamrun.remind_refusal says when it can't go). → the answer."""
        from .board_post import _mention_chunks
        from .discord_pool import channel_name

        first = rs.events.get(rc.first_part(rs, ev).key) or rc.first_part(rs, ev)
        if why := teamrun.remind_refusal(reg, rs, first):
            raise RegistryError(why)
        _yes, waiting = teamrun.tally(rs, first)
        where = channel_name(self, first.board_channel_id)
        ch = await self._board_channel_obj(first.board_channel_id)
        chunks = _mention_chunks(waiting)
        allowed = discord.AllowedMentions(everyone=False, roles=False, users=[discord.Object(u) for u in waiting])
        head = f"**{run_title(reg, first)}**\n{teamrun.REMIND_LINE}"
        try:
            if ch is None:
                raise RuntimeError("no channel")
            for i, text in enumerate(chunks):
                await ch.send(f"{head}\n{text}" if i == 0 else text, allowed_mentions=allowed)
        except Exception as e:  # noqa: BLE001 — told as one sentence
            log.warning("confirmation reminder failed (%s): %s", first.key, e)
            raise RegistryError(REMIND_FAILED.format(channel=where)) from e
        first.confirm_reminded_at, first.confirm_reminded_by = rc.now(), by
        first.log.append(f"confirmation reminder to {len(waiting)} by {by}")
        rs.save(first, f"confirmation reminder by {by}")
        await ops_mod.audited(self.ops, reg, by, f"reminded {len(waiting)} on the roster of {run_title(reg, first)} in {where}", via=via, by_id=by_id)
        return REMIND_SENT_ONE.format(channel=where) if len(waiting) == 1 else REMIND_SENT.format(n=len(waiting), channel=where)

    async def team_minute(self, reg, rs, ev, now) -> None:
        """A Raid team event's minute: its expected raiders kept current until the roster is posted, then the one
        reminder by the clock. A reminder with nobody left to ask, or an officer's within the hour, counts as done; one
        the bot could not post is tried again at the next minute until the start."""
        if rc.is_follow(ev):
            return
        if ev.state == "open":
            teamrun.sync(reg, rs, ev)
            return
        if not teamrun.reminder_due(reg, ev, now):
            return
        if teamrun.remind_refusal(reg, rs, ev, now) is None:
            try:
                await self.remind_unconfirmed(reg, rs, ev, by=rc.CLOCK, via="scheduler")
            except RegistryError as e:
                log.warning("[%s] %s: %s", reg.key, ev.key, e)
                return
        ev.confirm_auto_done = True
        rs.save(ev, "confirmation reminder done")
