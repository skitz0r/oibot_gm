"""The officer's OK before any event DM, on the bot's side (dm_ok.py holds the record; Jon, 2026-12-14).

`DmOkMixin` sits under RaidMixin. The send paths that DM on their own — dm_on_open, post_health's reminder, run_fill
without an officer, send_confirmations — call `hold_dms` instead of sending while `DM_OK` is on (always, in the bot):
the batch is kept on the event (RaidEvent.dm_holds), one line goes to the event's log, and a card goes to the officers'
channel with Send to N / Choose who / Don't send / the event's link. `send_hold` is THE press of Send (the card's button,
Choose who's Send, the site's POST /api/event/{key}/dms/{id}): it runs the same send path with `only` = the people the
officer kept, re-checked as the path always checks (someone who answered meanwhile gets no reminder). `drop_hold` is
Don't send. `lapse_holds` closes what can no longer be sent (the scheduler's minute). Every outcome edits the officers'
card to its final words; nobody else is told.

`DM_OK` off is for the test suite alone (tests/conftest.py turns it off unless a test is marked `dm_ok`): the send paths
then send at once, as before the OK existed."""
from __future__ import annotations

import logging

import discord

from . import dm_ok
from . import raidcycle as rc

log = logging.getLogger(__name__)


class DmOkMixin:
    DM_OK = True  # every DM the bot would send on its own waits for an officer (tests switch it off, see the docstring)

    def _holds_label(self, reg, ev) -> str:
        from .raid_views import run_label

        return run_label(reg, rc.first_part(self.raids.store(reg), ev))

    async def hold_dms(self, reg, rs, ev, kind: str, uids, *, lapse_at: str | None = None, need: str | None = None) -> "rc.DmHold | None":
        """Keep a batch of `kind` for `uids` on `ev` instead of sending it, and show it to the officers. A waiting batch
        of the same kind grows instead (its card is edited). Returns the hold (None: nobody to send to)."""
        h, new = dm_ok.hold(ev, kind, uids, lapse_at=lapse_at, need=need)
        if h is None:
            return None
        ev.log.append(f"{dm_ok.KIND_WORDS[kind]} for {len(h.uids)} waits for an officer's OK")
        rs.save(ev, f"DMs held: {kind} {len(h.uids)}")
        await self._post_hold_card(reg, rs, ev, h)
        return h

    async def _post_hold_card(self, reg, rs, ev, h) -> None:
        """The officers' card for `h`: posted once in the officers' channel, edited after."""
        text = dm_ok.card_text(reg, ev, h, self._holds_label(reg, ev))
        view = hold_view(reg, ev, h)
        if h.card:
            try:
                ch = self.get_channel(int(h.card[0]))
                if ch is None and hasattr(self, "fetch_channel"):
                    ch = await self.fetch_channel(int(h.card[0]))
                msg = await ch.fetch_message(int(h.card[1]))
                await msg.edit(content=text, view=view, allowed_mentions=discord.AllowedMentions.none())
                return
            except Exception as e:  # noqa: BLE001 — the card was deleted by hand: post a fresh one while it still waits
                log.debug("DM hold card edit failed (%s): %s", h.id, e)
                if h.state != "waiting":
                    return
        if h.state != "waiting":
            return
        ch = self.officer_channel(reg, ev)
        if ch is None:
            return
        try:
            msg = await ch.send(text, view=view, allowed_mentions=discord.AllowedMentions.none())
            cid, mid = self.card_ids(msg)
            if cid and mid:
                h.card = [cid, mid]
                rs.save(ev, "DM hold card posted")
        except Exception as e:  # noqa: BLE001 — the site still shows it
            log.warning("DM hold card failed (%s %s): %s", reg.key, ev.key, e)

    async def send_hold(self, reg, rs, ev, hold_id: str, *, by: str, ids=None) -> str:
        """An officer's Send: the held batch goes out to the people kept (`ids`, None = all), through its own send path.
        Returns the sentence for the officer. RegistryError when it can no longer be sent."""
        h, keep = dm_ok.check(ev, hold_id, ids)
        team = rc.run_team(reg, ev)
        sent: list[int] = []
        if keep:
            if h.kind == "open":
                sent = await self.dm_on_open(reg, rs, ev, team, only=keep)
            elif h.kind == "reminder":
                sent = await self.send_reminders(reg, rs, ev, team, only=keep)
            elif h.kind == "fill":
                asks, _nd = await self.run_fill(reg, rs, ev, team, by=f"sent by {by}", ok_ids=keep)
                sent = [a.discord_id for a in asks]
            elif h.kind == "confirm":
                sent = await self.send_confirmations(reg, rs, ev, team, by, only=keep)
        dm_ok.mark_sent(h, by, sent)
        ev.log.append(f"{dm_ok.KIND_WORDS[h.kind]}: {by} sent it to {len(sent)}")
        rs.save(ev, f"DMs sent by {by}: {h.kind} {len(sent)}")
        await self._post_hold_card(reg, rs, ev, h)
        return dm_ok.done_line(h)

    async def drop_hold(self, reg, rs, ev, hold_id: str, *, by: str) -> str:
        """An officer's Don't send: the batch closes and nobody is DMed."""
        h, _keep = dm_ok.check(ev, hold_id)
        dm_ok.mark_dropped(h, by)
        ev.log.append(f"{dm_ok.KIND_WORDS[h.kind]}: {by} chose not to send it")
        rs.save(ev, f"DMs dropped by {by}: {h.kind}")
        await self._post_hold_card(reg, rs, ev, h)
        return dm_ok.done_line(h)

    async def lapse_holds(self, reg, rs, ev) -> int:
        """Close the batches that can no longer be sent and give their cards their last words."""
        gone = dm_ok.lapse(ev)
        if not gone:
            return 0
        rs.save(ev, f"DMs lapsed {len(gone)}")
        for h in gone:
            await self._post_hold_card(reg, rs, ev, h)
        return len(gone)


def hold_view(reg, ev, h) -> discord.ui.View | None:
    """The officers' card's buttons while it waits (persistent, DmOkButton), the event's link always."""
    from .raid_views import event_url

    v = discord.ui.View(timeout=None)
    if h.state == "waiting":
        v.add_item(DmOkButton(reg.key, ev.key, h.id, "send", n=len(h.uids)))
        v.add_item(DmOkButton(reg.key, ev.key, h.id, "pick"))
        v.add_item(DmOkButton(reg.key, ev.key, h.id, "drop"))
    url = event_url(reg, ev)
    if url:
        v.add_item(discord.ui.Button(label="Open the event", url=url + "#bot-activity", style=discord.ButtonStyle.link))
    return v if v.children else None


class DmOkButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"dmok(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<key>[A-Za-z0-9_\-]+):(?P<hid>[0-9a-f]{8}):(?P<action>send|pick|drop)"):
    """The officers' card's Send to N, Choose who and Don't send. Officers only."""
    LABELS = {"send": ("Send to {n}", discord.ButtonStyle.success), "pick": ("Choose who", discord.ButtonStyle.secondary),
              "drop": ("Don't send", discord.ButtonStyle.secondary)}

    def __init__(self, gk: str | None, key: str, hid: str, action: str, n: int | None = None):
        text, style = self.LABELS[action]
        label = text.format(n=n) if n is not None else text.replace(" to {n}", "")
        super().__init__(discord.ui.Button(label=label, style=style, custom_id=f"dmok{'.' + gk if gk else ''}:{key}:{hid}:{action}"))
        self.gk, self.key, self.hid, self.action = gk, key, hid, action

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(match["g"], match["key"], match["hid"], match["action"])

    async def callback(self, interaction: discord.Interaction):
        from .guild_routing import resolve_button
        from .registry import RegistryError

        bot = interaction.client

        async def legacy(r):
            return self.key in bot.raids.store(r).events and await bot.is_officer_anywhere(r, interaction.user.id)
        reg, interaction = await resolve_button(interaction, self.gk, legacy)
        if not reg or not await bot.is_officer_anywhere(reg, interaction.user.id):
            if not interaction.response.is_done():
                await interaction.response.send_message("Officers only.", ephemeral=True)
            return
        rs = bot.raids.store(reg)
        ev = rs.events.get(self.key)
        h = dm_ok.find(ev, self.hid) if ev is not None else None
        if ev is None or h is None:
            await interaction.response.send_message("Those DMs are no longer on this event.", ephemeral=True)
            return
        by = interaction.user.display_name
        if self.action == "pick":
            if h.state != "waiting":
                await interaction.response.send_message(dm_ok.done_line(h), ephemeral=True)
                return
            view = PickView(bot, reg, ev.key, h)
            from .wizard import fade

            await interaction.response.send_message(dm_ok.WORDS["choose_title"], view=fade(view, interaction), ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if self.action == "send":
                line = await bot.send_hold(reg, rs, ev, self.hid, by=by)
            else:
                line = await bot.drop_hold(reg, rs, ev, self.hid, by=by)
        except RegistryError as e:
            await bot._post_hold_card(reg, rs, ev, h)
            await interaction.followup.send(str(e), ephemeral=True)
            return
        await interaction.followup.send(line, ephemeral=True)


class PickView(discord.ui.View):
    """Choose who: the people on the batch, everyone ticked (25 to a menu, up to 4 menus), then Send to N."""

    def __init__(self, bot, reg, key: str, h):
        super().__init__(timeout=600)
        self.bot, self.reg, self.key, self.hid = bot, reg, key, h.id
        self.kept: dict[int, set[int]] = {}
        uids = list(h.uids)[:100]
        for i in range(0, len(uids), 25):
            chunk = uids[i:i + 25]
            sel = discord.ui.Select(min_values=0, max_values=len(chunk), row=i // 25,
                                    options=[discord.SelectOption(label=(reg.members[u].display_name if u in reg.members else str(u))[:100],
                                                                  value=str(u), default=True) for u in chunk])
            self.kept[i // 25] = set(chunk)
            sel.callback = self._picked(i // 25, sel)
            self.add_item(sel)
        self.go = discord.ui.Button(label=dm_ok.WORDS["send_to"].format(n=len(uids)), style=discord.ButtonStyle.success, row=4)
        self.go.callback = self._send
        self.add_item(self.go)

    def _ids(self) -> list[int]:
        return [u for s in self.kept.values() for u in s]

    def _picked(self, row: int, sel):
        async def cb(interaction: discord.Interaction):
            self.kept[row] = {int(v) for v in sel.values}
            for o in sel.options:
                o.default = o.value in sel.values
            n = len(self._ids())
            self.go.label, self.go.disabled = dm_ok.WORDS["send_to"].format(n=n), n == 0
            await interaction.response.edit_message(view=self)
        return cb

    async def _send(self, interaction: discord.Interaction):
        from .registry import RegistryError

        rs = self.bot.raids.store(self.reg)
        ev = rs.events.get(self.key)
        await interaction.response.edit_message(view=None)
        try:
            line = await self.bot.send_hold(self.reg, rs, ev, self.hid, by=interaction.user.display_name, ids=self._ids())
        except RegistryError as e:
            line = str(e)
        await interaction.followup.send(line, ephemeral=True)
        self.stop()
