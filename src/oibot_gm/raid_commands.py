"""The /raid slash commands (open, sheet, move, message, health, lock, unlock, start, board, assign, loot, distribute, end, set, cancel, reschedule, edit, lineup, list, out, fill): thin handlers that
resolve the guild + run and call the `RaidMixin` methods on the bot. `register_raid_commands` adds the group to the tree."""
from __future__ import annotations

import discord
from discord import app_commands

from . import guild_routing
from .discord_registry import Guilds, is_officer
from .ops import Ops
from .raid_views import run_label, sheet_state
from .registry import Registry
from .flows_roster import SET_WHAT
from .wizard_flows import FLOWS


def register_raid_commands(tree: app_commands.CommandTree, guilds: Guilds, ops: Ops, bot) -> None:
    async def need(interaction: discord.Interaction) -> tuple[Registry | None, discord.Interaction]:
        return await guild_routing.need(interaction, guilds=guilds)

    async def officer(interaction: discord.Interaction) -> tuple[Registry | None, discord.Interaction]:
        reg, interaction = await need(interaction)
        if reg and not is_officer(interaction, reg):
            await interaction.response.send_message("Officers only.", ephemeral=True)
            return None, interaction
        return reg, interaction

    raid = app_commands.Group(name="raid", description="Raid sheets and rosters")

    @raid.command(name="open", description="Officer: open a sheet — the raid's next event, another coming one, or a day and time you pick")
    async def raid_open(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_open"](interaction, reg)

    @raid.command(name="times", description="Officer: offer a choice of times for a raid, then pick the times to hold and confirm the plan")
    async def raid_times(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_times"](interaction, reg)

    @raid.command(name="sheet", description="Officers move the live sheet here (or to a channel); anyone else posts a read-only copy here")
    @app_commands.describe(channel="officers: move the live sheet to this channel instead of this one")
    async def raid_sheet(interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        reg, interaction = await need(interaction)
        if reg:
            await FLOWS["raid_sheet"](interaction, reg, channel=channel)

    @raid.command(name="move", description="Officers: post an event's signup sheet or roster again at the bottom of the channel, or in another")
    @app_commands.describe(what="the signup sheet or the roster", channel="post it in this channel instead, from now on")
    @app_commands.choices(what=[app_commands.Choice(name="Signup sheet", value="sheet"), app_commands.Choice(name="Roster", value="roster")])
    async def raid_move(interaction: discord.Interaction, what: app_commands.Choice[str], channel: discord.TextChannel | None = None):
        reg, interaction = await need(interaction)
        if reg:
            await FLOWS["raid_move"](interaction, reg, what=what.value, channel=channel)

    @raid.command(name="message", description="Officers: send a message to an event's roster thread that pings everyone on the roster")
    async def raid_message(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_message"](interaction, reg)

    @raid.command(name="health", description="Roster health for an open sheet")
    async def raid_health(interaction: discord.Interaction):
        reg, interaction = await need(interaction)
        if reg:
            await FLOWS["raid_health"](interaction, reg)

    @raid.command(name="lock", description="Officer: lock an event now — the board as it stands, or auto-fill the empty slots (you choose)")
    async def raid_lock(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_lock"](interaction, reg)

    @raid.command(name="unlock", description="Officer: put a locked event back to open signup, its rosters still on the board")
    async def raid_unlock(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_unlock"](interaction, reg)

    @raid.command(name="start", description="Officer: start a locked event now, before its scheduled start, so it can end when you are done")
    async def raid_start(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_start"](interaction, reg)

    @raid.command(name="board", description="Officer: post an event's board to a channel and keep it current, or update or remove that post")
    async def raid_board(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_board"](interaction, reg)

    @raid.command(name="assign", description="Officer: give the people on an event's roster their debuffs, blessings and labels")
    async def raid_assign(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_assign"](interaction, reg)

    @raid.command(name="loot", description="Officer: open the loot council thread for the locked roster")
    async def raid_loot(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_loot"](interaction, reg)

    @raid.command(name="distribute", description="Officer: judge the ticked drops nobody has proposed yet (the loot council's Distribute)")
    async def raid_distribute(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["loot_distribute"](interaction, reg)

    @raid.command(name="end", description="Officer: end a locked event and its loot council (the summary posts in the thread)")
    async def raid_end(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["loot_end"](interaction, reg)

    @raid.command(name="set", description="Officer: record anything a member can do on an event, for them — only what applies is offered")
    @app_commands.describe(member="who you're recording it for", what="skip the list: the one thing to record (only if it applies)")
    @app_commands.choices(what=[app_commands.Choice(name=label, value=key) for key, label in SET_WHAT.items()])
    async def raid_set(interaction: discord.Interaction, member: discord.User, what: app_commands.Choice[str] | None = None):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_set"](interaction, reg, member=member, what=what.value if what else None)

    @raid.command(name="cancel", description="Officer: cancel an event (an optional reason goes in a box)")
    async def raid_cancel(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_cancel"](interaction, reg)

    @raid.command(name="reschedule", description="Officer: move an open event to another day or time")
    async def raid_reschedule(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_reschedule"](interaction, reg)

    @raid.command(name="edit", description="Officer: change one event's own settings — when it locks, reminders, confirmation, priority")
    async def raid_edit(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_edit"](interaction, reg)

    @raid.command(name="lineup", description="Officer: change the raids of an open event before it locks")
    async def raid_lineup(interaction: discord.Interaction):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_lineup"](interaction, reg)

    @raid.command(name="list", description="Live events")
    async def raid_list(interaction: discord.Interaction):
        reg, interaction = await need(interaction)
        if not reg:
            return
        rs = bot.raids.store(reg)
        live = rs.live()
        await interaction.response.send_message("\n".join(f"• {run_label(reg, e)} · {sheet_state(e)} · {len(e.seated()) if sheet_state(e) == 'locked' else len(e.by_status('in'))} {'rostered' if sheet_state(e) == 'locked' else 'joined'}" for e in live) or "No event is live. An officer opens one on the Events page.", ephemeral=True)

    @raid.command(name="out", description="Can't make an event you joined (frees your seat if the roster is locked)")
    async def callout_cmd(interaction: discord.Interaction):
        reg, interaction = await need(interaction)
        if reg:
            await FLOWS["raid_out"](interaction, reg)

    @raid.command(name="fill", description="Officer: who could cover an event's gaps — shows the asks, Send DMs exactly those")
    @app_commands.describe(preview="only show who would be asked (no Send button)")
    async def raid_fill(interaction: discord.Interaction, preview: bool = False):
        reg, interaction = await officer(interaction)
        if reg:
            await FLOWS["raid_fill"](interaction, reg, preview=preview)

    tree.add_command(raid)
