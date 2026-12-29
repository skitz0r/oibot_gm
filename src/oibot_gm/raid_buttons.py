"""Persistent buttons for the cycle (DynamicItems with a `custom_id` template, so they survive restarts):
SignupButton (Join / Bench / No thanks, Can't make it once locked, with the character picker for members with several
characters), FillButton (Confirm / Can't make it on a fill DM, same pair as the confirmation DM), PlaceButton (Confirm / Can't make it on a confirmation DM),
RunButton (officer Fill seats / Lock now / Cancel run on the health and lock cards), and the plain-View factories
the DMs use (`place_view`, `fill_view`, `sheet_view`). Callbacks call the `RaidMixin` methods on `interaction.client`.

Every id carries its guild (`raid.<gk>:…`, design §5.32): a press resolves to that guild without asking, wherever it is
pressed (a DM included), and is refused in any other server. Old ids (`raid:…`) still match — `g` is None — and resolve
as before (guild_routing.resolve_button), with each button's own matcher deciding between several guilds in a DM.

Import cycle: see `raid_views` — the helpers this module formats replies with are imported at the bottom."""
from __future__ import annotations

import asyncio
import logging
import re

import discord

from . import raidcycle as rc
from . import wizard_opts as opts
from .wizard import Wizard, button_label, fade
from .consequences import ended_line
from .guild_routing import resolve_button
from .registry import RegistryError

log = logging.getLogger(__name__)


# THE label of every run verb (design §5.56 phase 2): the Discord cards' buttons (RunButton.LABELS below) and the site's
# buttons alike — /api/meta.run_labels carries this map, the web keeps no copy. The keys past the RunButton actions are the
# render-time variants (Locked, Resume…) and the verbs only the site's board and lock screen have (Place the rest, Preview lock).
RUN_WORDS = {"fill": "Fill seats…", "lock": "Lock now", "locked": "Locked", "preview_lock": "Preview lock", "cancel": "Cancel event…",
             "loot": "Loot", "ask": "Ask", "suggest": "Suggest…", "remind": "Remind the unanswered", "pause": "Pause the bot's fill requests",
             "resume": "Resume the bot's fill requests", "end": "End the event", "reopen": "Reopen", "place_rest": "Place the rest",
             # the Discord lock screen's two verbs when the box offers the fill choice (issue 14; the site's checkbox)
             "lock_as_is": "Lock as it stands", "lock_fill": "Lock and auto-fill",
             # issue 14: a locked event back to open signup, its rosters on the board (consequences.unlock_box's verb too)
             "unlock": "Unlock",
             # issue 14: a locked event starts this minute (consequences.start_now_box's verb too)
             "start": "Start now"}


class RunButton(discord.ui.DynamicItem[discord.ui.Button], template=r"runact(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<key>[A-Za-z0-9_\-]+):(?P<action>fill|lock|cancel|suggest|ask|loot|remind|pause|unlock|start|end|reopen)(?::(?P<rev>[0-9a-f]{6,16}))?"):
    """Officer buttons on the health and lock cards: Fill seats (the suggestions screen: the batch, then Send), Lock now, Cancel run, and
    the Suggested block's Ask (sends what the card shows; the plan fingerprint it was drawn with rides in the id, so a
    stale card is refused and redrawn) and Suggest… (every seat with its alternates: pick, then send). The lock card's
    raid-night row (dual interfaces phase 2): Remind the unanswered (once an hour), Pause / Resume automatic asks, End the
    run now (after the start; the decide screen), Unlock (before the start: back to open signup, the decide screen), Start
    now (before the start: the start becomes this minute, the decide screen); the closed card's Reopen (an end by
    mistake, within the hour)."""
    LABELS = {k: (RUN_WORDS[k], style) for k, style in (
        ("fill", discord.ButtonStyle.secondary), ("lock", discord.ButtonStyle.secondary), ("cancel", discord.ButtonStyle.danger),
        ("loot", discord.ButtonStyle.secondary), ("ask", discord.ButtonStyle.success), ("suggest", discord.ButtonStyle.secondary),
        ("remind", discord.ButtonStyle.secondary), ("pause", discord.ButtonStyle.secondary), ("unlock", discord.ButtonStyle.secondary),
        ("start", discord.ButtonStyle.secondary), ("end", discord.ButtonStyle.danger),
        ("reopen", discord.ButtonStyle.secondary))}

    def __init__(self, gk: str | None, key: str, action: str, disabled: bool = False, label: str | None = None, rev: str | None = None):
        """`gk`: the guild key the id carries (None = the old format, from a match only). `disabled`/`label` are
        render-time only (the card is re-rendered on every state change): a button that does not apply yet stays in its
        place, greyed, instead of disappearing. `rev`: Ask's plan fingerprint."""
        text, style = self.LABELS[action]
        super().__init__(discord.ui.Button(label=button_label(label or text), style=style, custom_id=f"runact{_g(gk)}:{key}:{action}" + (f":{rev}" if rev else ""), disabled=disabled))
        self.gk, self.key, self.action, self.rev = gk, key, action, rev

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["key"], match["action"], rev=match["rev"])

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client

        async def legacy(r):
            return _live(bot, r, self.key) and await bot.is_officer_anywhere(r, interaction.user.id)
        reg, interaction = await resolve_button(interaction, self.gk, legacy)
        if not reg or not await bot.is_officer_anywhere(reg, interaction.user.id):
            if not interaction.response.is_done():
                await interaction.response.send_message("Officers only.", ephemeral=True)
            return
        rs = bot.raids.store(reg)
        ev = rs.events.get(self.key)
        if self.action == "reopen":  # the one press a closed run's card keeps
            await reopen_press(interaction, bot, reg, rs, ev)
            return
        if self.action == "cancel" and ev is not None:  # a raid that ended while its event plays on: the raids still to play
            ev = rc.cancel_target(rs, ev)
        if not ev or ev.state in ("done", "cancelled"):
            await interaction.response.send_message("That event is closed.", ephemeral=True)
            return
        team = rc.run_team(reg, ev)
        by = interaction.user.display_name
        if self.action == "ask":  # the card's suggestions as drawn — refused (and the card redrawn) when the plan moved
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                # only the seats the card draws (SUGGEST_LINES) — never one it left under "+N more"
                sent, plan = await bot.send_plan(reg, rs, ev, rev=self.rev or "", by=by, limit=SUGGEST_LINES)
            except rc.PlanChanged as e:
                await bot.refresh_cards(reg, ev)
                lock_cards = {mid for k, mid in ev.cards.items() if k.startswith("lock:")}
                if ev.state != "open" and getattr(interaction.message, "id", None) not in lock_cards:  # the open sheet's health card, pressed after lock
                    await interaction.followup.send("This event is locked. Use Ask on the lock card.", ephemeral=True)
                    return
                await interaction.followup.send(f"{e} The card shows them as they are now.", ephemeral=True)
                return
            except RegistryError as e:
                await interaction.followup.send(str(e), ephemeral=True)
                return
            await interaction.followup.send(sent_words(sent) + rc.held_back_words(plan), ephemeral=True)
            return
        if self.action == "suggest":
            from .wizard import FLOWS

            await FLOWS["raid_suggest"](interaction, reg, key=ev.key)
            return
        if self.action == "loot":  # the lock card is the raid-night hub: the same flow as /raid loot, this run
            if ev.state != "locked":
                await interaction.response.send_message("The loot council opens once the roster is locked.", ephemeral=True)
                return
            from .wizard import FLOWS

            await FLOWS["raid_loot"](interaction, reg, key=ev.key)
            return
        if self.action == "fill":
            if sheet_state(ev) != "locked" or not ev.all_rosters:
                await interaction.response.send_message("The sheet is still open. Fill works after the lock.", ephemeral=True)
                return
            nd = rc.needs(reg, ev, team)
            if not nd["headcount"] and not nd["roles"]:
                await interaction.response.send_message("Every seat is taken.", ephemeral=True)
                return
            from .wizard import FLOWS

            # the suggestions screen: the exact batch Send DMs (send_plan with the plan's rev — a stale one is refused
            # and re-shown), nothing sent before Send
            await FLOWS["raid_suggest"](interaction, reg, key=ev.key)
            return
        if self.action == "lock":
            if ev.state != "open":
                await interaction.response.send_message("Already locked.", ephemeral=True)
                return
            await lock_decide(interaction, bot, reg, rs, ev)
            return
        if self.action == "cancel":
            await cancel_decide(interaction, bot, reg, rs, ev)
            return
        if self.action == "remind":  # a DM to everyone unanswered: the decide screen first, the site's confirm's words
            await remind_decide(interaction, bot, reg, rs, ev)
            return
        if self.action == "pause":
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                line = await bot.set_autofill_paused(reg, rs, ev, not ev.autofill_paused, by=by, by_id=interaction.user.id)
            except RegistryError as e:
                line = str(e)
            await interaction.followup.send(line, ephemeral=True)
            return
        if self.action == "unlock":
            await unlock_decide(interaction, bot, reg, rs, ev)
            return
        if self.action == "start":
            await start_decide(interaction, bot, reg, rs, ev)
            return
        if self.action == "end":
            await end_decide(interaction, bot, reg, rs, ev)


def sent_words(sent: list) -> str:
    """What an officer's Ask did, from the asks themselves: by DM, or waiting on the site (DMs off / the DM failed)."""
    if not sent:
        return "Nobody could be asked (nobody left)."
    dm = [a.display_name for a in sent if getattr(a, "channel", "dm") != "web"]
    site = [a.display_name for a in sent if getattr(a, "channel", "dm") == "web"]
    return (("Asked " + ", ".join(dm) + " by DM. " if dm else "")
            + (", ".join(site) + " will see the ask on the site, because a DM could not reach them. " if site else "")
            + "Their answers post in the event's thread.")


# ---------------------------------------------------------------- the ONE confirm screen for lock, cancel and end (§2.3)

def officer_wizard(bot, reg, interaction: discord.Interaction, title: str):
    """A Wizard for an officer's card press: the guard re-checks officer standing (is_officer_anywhere) at every press."""
    from .wizard import Wizard

    async def guard(i: discord.Interaction) -> str | None:
        return None if await bot.is_officer_anywhere(reg, i.user.id) else "Officers only."

    return Wizard(reg, interaction.user.id, title=title, guard=guard)


async def lock_decide(interaction: discord.Interaction, bot, reg, rs, ev, wiz=None, fill: bool | None = None) -> None:
    """Lock — the card's Lock and /raid lock alike: the server's box (consequences.lock_box, boxes 1–2 — the site's
    Lock now prints the same) through Wizard.decide_box. A complete board (no choice in the box): Lock · Preview lock ·
    Back, and the lock fills as it always did. A board with the fill choice (issue 14; a decide screen has no checkbox,
    so the choice is two verbs): the as-it-stands box with **Lock as it stands** · **Lock and auto-fill** · Preview
    lock · Back; Lock and auto-fill opens its own screen with the fill box (`fill=True`: Lock and auto-fill · Preview
    lock · Back, Back returning here). An as-it-stands box that refuses (nobody on the board) is its sentence with Lock
    and auto-fill and Back, so the empty board never reaches the lock. Preview lock draws the roster the shown choice
    would build (RaidMixin.lock_preview with that `fill`; nothing saved but `ev.last_proposal`), one member per line
    with the spec icon, under the box built again (decide_box's `embed`). Each verb compares its box's fp at the press:
    a box that changed since is shown fresh, without the roster, instead of locking. The lock itself is
    RaidMixin.lock_run with the screen's `fill`, after the screen has acknowledged the press."""
    from .configops import report_error
    from .consequences import lock_box, lock_fill

    wiz = wiz or officer_wizard(bot, reg, interaction, f"Lock {raid_name(reg, ev)}")
    key = ev.key
    asked = bool(fill)

    def box() -> dict:
        b = lock_box(reg, rs.events.get(key) or ev, rs, fill=asked)
        if b.get("choice") and b["verb"] is not None:  # the screen's own verb: which of the two locks this press is
            b = {**b, "verb": RUN_WORDS["lock_fill" if asked else "lock_as_is"]}
        return b

    async def do(i: discord.Interaction, _values: dict) -> None:
        cur = rs.events.get(key)  # re-read: the scheduler or another officer may have locked it meanwhile
        if not cur or cur.state in ("done", "cancelled"):
            await wiz.finish(i, f"{rc.run_words(reg, cur or ev)} closed before your press, so nothing was changed.")
            return
        if cur.state != "open":
            await wiz.finish(i, f"{rc.run_words(reg, cur)} was already locked, so nothing was changed.")
            return
        by, f = i.user.display_name, lock_fill(reg, cur, rs, asked)  # an empty board locks empty: the box said so (F3)
        try:
            line = await bot.lock_run(reg, rs, cur, by=by, fill=f, by_person=True)
        except RegistryError as e:  # someone else is locking it (rc.SolverBusy), or it stopped being open: nothing happened
            await wiz.finish(i, str(e))
            return
        except Exception as e:  # noqa: BLE001 — lock_run reports solver failures itself; this is anything else
            await wiz.finish(i, await report_error(bot.ops, reg.config, e, f"{key}: lock by {by}"))
            return
        await wiz.finish(i, line)
        if not cur.lock_error:
            await bot.ops.emit(reg.config, "info", line)

    def again(i: discord.Interaction):
        return lock_decide(i, bot, reg, rs, rs.events.get(key) or ev, wiz=wiz, fill=fill)

    def first(i: discord.Interaction):  # the Lock and auto-fill screen's Back: the as-it-stands screen
        return lock_decide(i, bot, reg, rs, rs.events.get(key) or ev, wiz=wiz)

    async def with_fill(i: discord.Interaction) -> None:
        await lock_decide(i, bot, reg, rs, rs.events.get(key) or ev, wiz=wiz, fill=True)

    async def preview(i: discord.Interaction) -> None:
        cur = rs.events.get(key)
        if not cur or cur.state != "open":
            await wiz.decide_box(i, box(), do=do, refresh=box)  # the refusal box: Back alone
            return
        await wiz.working(i, "Building the preview. It can take up to half a minute…")
        try:
            rosters = await bot.lock_preview(reg, rs, cur, by=i.user.display_name, by_id=i.user.id, fill=lock_fill(reg, cur, rs, asked))
        except RegistryError as e:  # the solver is busy on this run, or no roster satisfies the rules
            await wiz.refuse(i, str(e), retry=again, retry_label="Back")
            return
        # the same screen with the roster under a box built again now: Preview lock again draws a fresh roster; the verb
        # compares this box's fp at the press, and a change since shows the fresh box, without the (now old) roster
        await wiz.decide_box(i, box(), do=do, refresh=box, back=again, extra=extras(), embed=lock_preview_embed(reg, cur, rosters, bot.ico))

    b = box()
    two = bool(b.get("choice")) and not asked  # the as-it-stands screen of a board with the choice

    def extras() -> list:
        return ([wiz.button(RUN_WORDS["lock_fill"], with_fill)] if two else []) + [wiz.button(RUN_WORDS["preview_lock"], preview)]

    # nobody on the board: the refusal keeps Lock and auto-fill, so the lock that fills is still there to press
    refused = [wiz.button(RUN_WORDS["lock_fill"], with_fill, discord.ButtonStyle.success)] if two else []
    await wiz.decide_box(interaction, b, do=do, refresh=box, back=first if asked else None, extra=extras(), refused=refused)


async def cancel_decide(interaction: discord.Interaction, bot, reg, rs, ev, wiz=None) -> None:
    """Cancel — ONE screen on every Discord path (the card's Cancel run, /raid cancel): the server's box
    (consequences.cancel_box, box 5, red) through Wizard.decide_box, then Cancel event · Cancel event with a note · Back.
    A plain press cancels with no reason and posts the channel line (D3). The note opens one Form: the optional reason
    (officers only: the run's thread and the ops feed — never the public channel) and, when rc.cancel_tells_channel,
    "Tell the members?" (a line in the thread on the sheet). Nobody is DMed (the DM rule). The write is RaidMixin.cancel_run. A closed run is the refusal box."""
    from .consequences import cancel_box
    from .wizard import Field, Opt

    wiz = wiz or officer_wizard(bot, reg, interaction, f"Cancel {raid_name(reg, ev)}")
    key = ev.key

    def box() -> dict:
        return cancel_box(reg, rs.events.get(key) or ev, rs)

    async def do(i: discord.Interaction, v: dict) -> None:
        cur = rs.events.get(key)  # re-read: it may have closed while the box was open
        cur = rc.cancel_target(rs, cur) if cur is not None else None  # its event's raids still to play, if any
        if not cur or cur.state in ("done", "cancelled"):
            await wiz.finish(i, f"{rc.run_words(reg, cur or ev)} closed before your press, so nothing was changed.")
            return
        try:
            line = await bot.cancel_run(reg, rs, cur, by=i.user.display_name, reason=(v.get("reason") or "").strip() or None,
                                        notify=v.get("notify", "post") != "quiet", by_id=i.user.id)
        except RegistryError as e:
            line = str(e)
        await wiz.finish(i, line)

    note = [Field("reason", "Why? (optional)", required=False, paragraph=True, max_length=300,
                  description="Officers only: the event's thread and the ops feed.", placeholder="never posted where members read")]
    if rc.cancel_tells_channel(rs, rs.events.get(key) or ev):  # a later raid once its first has finished: no sheet, no channel line
        note.append(Field("notify", "Tell the members?", [Opt("post", "Post a line in the thread on the sheet", "fixed text, no reason", default=True),
                                                          Opt("quiet", "Post no line")]))
    await wiz.decide_box(interaction, box(), do=do, refresh=box, note=note)


async def end_decide(interaction: discord.Interaction, bot, reg, rs, ev, wiz=None) -> None:
    """THE End screen — the lock card's End, the council card's End council and /raid end alike: the server's box
    (LootMixin.end_box over end_sentences — the site's End the run and Loot › Tonight's End print the same) through
    Wizard.decide_box, then LootMixin.end_run — the verb the site, MCP and the scheduler share (every council of the run
    is archived with its summary). Before the start (rc.end_refusal) the refusal box, unless a loot council is open on
    the run (LootMixin.end_box decides then, as the site's Loot › Tonight); that refusal keeps a **Start now** button
    beside Back when the event can start now (it opens start_decide). The line after names the run and
    how long Reopen works, then each council's summary. `wiz`: the caller's wizard (the loot flows' guard)."""
    from .consequences import refusal_box_for

    wiz = wiz or officer_wizard(bot, reg, interaction, f"End {raid_name(reg, ev)}")
    key = ev.key

    def council() -> bool:
        return any(s.guild == reg.key and s.run_key == key for s in getattr(bot, "events", {}).values())

    def box() -> dict:
        cur = rs.events.get(key) or ev
        why = None if council() else rc.end_refusal(cur)
        if why:
            return refusal_box_for(why)
        return bot.end_box(reg, rs, cur)

    async def do(i: discord.Interaction, _values: dict) -> None:
        cur = rs.events.get(key)
        if not cur or cur.state in ("done", "cancelled"):
            await wiz.finish(i, f"{rc.run_words(reg, cur or ev)} closed before your press, so nothing was changed.")
            return
        had = council()
        try:
            text = await bot.end_run(reg, rs, cur, by=i.user.display_name, by_id=i.user.id, via="discord")
        except RegistryError as e:
            await wiz.finish(i, str(e))
            return
        line = ended_line(reg, cur)
        await wiz.finish(i, (f"{line}\n\n{text}" if had and text else line)[:1800])

    async def start(i: discord.Interaction) -> None:  # the "hasn't started" refusal's way on: THE Start now screen
        wiz.title = f"Start {raid_name(reg, ev)} now"
        await start_decide(i, bot, reg, rs, rs.events.get(key) or ev, wiz=wiz)

    b = box()
    can_start = b["verb"] is None and b["sentences"] == [rc.END_NOT_STARTED] and rc.start_now_refusal(reg, rs, rs.events.get(key) or ev) is None
    refused = [wiz.button(RUN_WORDS["start"], start, discord.ButtonStyle.success)] if can_start else []
    await wiz.decide_box(interaction, b, do=do, refresh=box, refused=refused)


async def start_decide(interaction: discord.Interaction, bot, reg, rs, ev, wiz=None) -> None:
    """THE Start now screen — the lock card's Start now, End's "hasn't started" refusal and /raid start alike (issue
    14): the server's box (consequences.start_now_box — the site's Start now prints the same) through Wizard.decide_box,
    then RaidMixin.start_now, the verb the site, plain text and MCP share. A refusal (rc.start_now_refusal: still open,
    started, ended, cancelled) is the refusal box, Back alone. Nobody is DMed."""
    from .consequences import start_now_box

    wiz = wiz or officer_wizard(bot, reg, interaction, f"Start {raid_name(reg, ev)} now")
    key = ev.key

    def box() -> dict:
        return start_now_box(reg, rs.events.get(key) or ev, rs)

    async def do(i: discord.Interaction, _values: dict) -> None:
        cur = rs.events.get(key) or ev
        try:
            line = await bot.start_now(reg, rs, cur, by=i.user.display_name, by_id=i.user.id, via="discord")
        except RegistryError as e:
            line = str(e)
        await wiz.finish(i, line)

    await wiz.decide_box(interaction, box(), do=do, refresh=box)


async def unlock_decide(interaction: discord.Interaction, bot, reg, rs, ev, wiz=None) -> None:
    """THE Unlock screen — the lock card's Unlock and /raid unlock alike (issue 14): the server's box
    (consequences.unlock_box — the site's Unlock prints the same) through Wizard.decide_box, then RaidMixin.unlock_run,
    the verb the site, plain text and MCP share. A refusal (rc.unlock_refusal: started, a loot council open, still open,
    ended, cancelled) is the refusal box, Back alone. Nobody is DMed."""
    from .consequences import unlock_box

    wiz = wiz or officer_wizard(bot, reg, interaction, f"Unlock {raid_name(reg, ev)}")
    key = ev.key

    def box() -> dict:
        return unlock_box(reg, rs.events.get(key) or ev, rs)

    async def do(i: discord.Interaction, _values: dict) -> None:
        cur = rs.events.get(key) or ev
        try:
            line = await bot.unlock_run(reg, rs, cur, by=i.user.display_name, by_id=i.user.id, via="discord")
        except RegistryError as e:
            line = str(e)
        await wiz.finish(i, line)

    await wiz.decide_box(interaction, box(), do=do, refresh=box)


async def board_post_decide(interaction: discord.Interaction, bot, reg, rs, ev, wiz=None) -> None:
    """THE Post board screen in Discord — /raid board (issue 16; design 2026-11-27-post-board): the site's box
    (consequences.board_post_box — its title, Post · Post and ping · Back, no sentences: the owner's exception) through
    Wizard.decide_box, with Discord's own channel select above it, open on where the post is or would go
    (BoardPostMixin.board_where). A pick shows the screen again and writes nothing; Post presses
    BoardPostMixin.post_board — the site's press — with the channel the picker SHOWS and the fp of the box on screen as
    `seen`: a first post, an update in place, or a move. **Post and ping** is the box's `ping` tick as a second verb (a
    decide screen has no checkbox, as Lock's fill): the same press with ping=True. The box's `ping_jobs`
    tick is a Yes / No button that flips and goes with either verb; a Raid team event's `confirm` tick is another. While a post is up Remove board post presses remove_board_post
    with that fp too. A refusal is the box's one sentence, Back alone. A box that changed meanwhile (decide_box's check,
    or the engine's under its lock) is drawn again from what is true now — the picker on where the post is now, Remove
    only while one is up — under the changed line. Nobody is DMed."""
    from .board_post import BOARD_POST, BOARD_REMOVE
    from .consequences import BOARD_CONFIRM, BOARD_JOBS_PING, BOARD_PING_VERB, BOARD_POST_TO, board_post_box
    from .flows_config import _text_channel_select

    key = rc.first_part(rs, ev).key
    wiz = wiz or officer_wizard(bot, reg, interaction, BOARD_POST)
    pick: dict[str, int] = {}  # channel, and `jobs`: the assignments tick as pressed
    shown: dict = {}  # the box on screen and the channel its picker shows

    def first() -> rc.RaidEvent:
        return rs.events.get(key) or ev

    def box_of(f) -> dict:
        return board_post_box(reg, rs, f, [], bot.board_where(reg, f))

    def box() -> dict:
        return box_of(first())

    async def show(i: discord.Interaction, *, changed: bool = False) -> None:
        if changed:
            pick.clear()  # a changed box opens on what is true now, never on a pick made against the old one
        b, f = box(), first()
        where = pick.get("channel") or bot.board_where(reg, f)
        shown.update(box=b, where=where)
        above = [_text_channel_select(BOARD_POST_TO, picked, current=where)]
        if b["verb"]:
            shown["jobs"] = pick.get("jobs", b["ping_jobs"]["value"])
            shown["confirm"] = pick.get("confirm", b["confirm"]["value"]) if b.get("confirm") else None
        asks = [wiz.button(f"{BOARD_CONFIRM}: {'Yes' if shown['confirm'] else 'No'}", confirm_flip)] if b["verb"] and b.get("confirm") else []
        extra = ([wiz.button(BOARD_PING_VERB, post_ping), *asks, wiz.button(f"{BOARD_JOBS_PING}: {'Yes' if shown['jobs'] else 'No'}", jobs_flip)]
                 if b["verb"] else []) + ([wiz.button(BOARD_REMOVE, remove)] if f.board_channel_id else [])
        await wiz.decide_box(i, b, do=post, refresh=box, above=above, extra=extra, changed=changed, redraw=redraw)

    async def redraw(i: discord.Interaction, _fresh: dict) -> None:
        await show(i, changed=True)

    async def picked(i: discord.Interaction, chans: list) -> None:
        if chans:
            pick["channel"] = int(chans[0].id)
        await show(i)

    async def jobs_flip(i: discord.Interaction) -> None:  # the box's `ping_jobs` tick
        pick["jobs"] = not shown["jobs"]
        await show(i)

    async def confirm_flip(i: discord.Interaction) -> None:  # a Raid team event's `confirm` tick
        pick["confirm"] = not shown["confirm"]
        await show(i)

    def fp(f) -> str:
        return box_of(f)["fp"]

    async def post(i: discord.Interaction, _values: dict, *, ping: bool = False) -> None:
        try:
            line = await bot.post_board(reg, rs, first(), channel=shown["where"], by=i.user.display_name, by_id=i.user.id,
                                        via="discord", seen=shown["box"]["fp"], fp=fp, ping=ping, ping_jobs=shown["jobs"], confirm=shown["confirm"])
        except rc.BoardChanged:
            await show(i, changed=True)
            return
        except RegistryError as e:
            line = str(e)
        await wiz.finish(i, line)

    async def post_ping(i: discord.Interaction) -> None:  # the box's tick as a second verb (a decide screen has no checkbox)
        if box()["fp"] != shown["box"]["fp"]:  # changed before the press: drawn again, nothing posted
            await show(i, changed=True)
            return
        await wiz.working(i)
        await post(i, {}, ping=True)

    async def remove(i: discord.Interaction) -> None:
        seen = shown["box"]["fp"]
        if box()["fp"] != seen:  # changed before the press: drawn again, nothing removed
            await show(i, changed=True)
            return
        await wiz.working(i)
        try:
            line = await bot.remove_board_post(reg, rs, first(), by=i.user.display_name, by_id=i.user.id, via="discord",
                                               seen=seen, fp=fp)
        except rc.BoardChanged:
            await show(i, changed=True)
            return
        except RegistryError as e:
            line = str(e)
        await wiz.finish(i, line)

    await show(interaction)


async def remind_decide(interaction: discord.Interaction, bot, reg, rs, ev) -> None:
    """Remind the unanswered (the lock card's button): the server's box (consequences.remind_box — how many get their
    Confirm / Can't DM again, how many wait on the site; the site's More › Remind prints the same) through
    Wizard.decide_box, then RaidMixin.remind. It DMs people, so it asks first on both surfaces (design §5.56 phase 3).
    A refusal (rc.remind_refusal: within the hour, nobody to remind, an ad hoc run) is the refusal box, Back alone."""
    from .consequences import remind_box

    wiz = officer_wizard(bot, reg, interaction, f"Remind · {raid_name(reg, ev)}")
    key = ev.key

    def box() -> dict:
        return remind_box(reg, rs.events.get(key) or ev, rs)

    async def do(i: discord.Interaction, _values: dict) -> None:
        cur = rs.events.get(key)
        if not cur or cur.state != "locked":
            await wiz.finish(i, f"{rc.run_words(reg, cur or ev)} is no longer locked, so no reminder was sent.")
            return
        try:
            line = await bot.remind(reg, rs, cur, by=i.user.display_name, by_id=i.user.id)
        except RegistryError as e:
            line = str(e)
        await wiz.finish(i, line)

    await wiz.decide_box(interaction, box(), do=do, refresh=box)


async def reopen_press(interaction: discord.Interaction, bot, reg, rs, ev) -> None:
    """The closed card's Reopen (a run ended by mistake, within the hour; never a cancelled run — D19)."""
    if ev is None:
        await interaction.response.send_message("This event was removed, so it can't be reopened.", ephemeral=True)
        return
    why = rc.reopen_refusal(reg, ev)
    if why:
        await interaction.response.send_message(why, ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        line = await bot.reopen_run(reg, rs, ev, by=interaction.user.display_name, by_id=interaction.user.id)
    except RegistryError as e:
        line = str(e)
    await interaction.followup.send(line, ephemeral=True)

# ---------------------------------------------------------------- persistent buttons

class SignupButton(discord.ui.DynamicItem[discord.ui.Button], template=r"raid(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<key>[A-Za-z0-9_\-]+):(?P<status>in|tentative|maybe|out|sub|cant)"):
    """The sheet's member buttons: Join / Tentative / Bench / No thanks while open; a single Can't make it once locked,
    which releases a rostered member's seat (anyone else: nothing to do). The old id `…:tentative` (an answer from
    before 2026-09) still means Join; Tentative's own id is `…:maybe`."""
    STYLES = {"in": discord.ButtonStyle.success, "maybe": discord.ButtonStyle.secondary, "sub": discord.ButtonStyle.primary, "out": discord.ButtonStyle.secondary, "cant": discord.ButtonStyle.secondary}  # grey like the same choice in a DM; red is for destructive officer actions

    def __init__(self, gk: str | None, key: str, status: str):
        status = "in" if status == "tentative" else status
        super().__init__(discord.ui.Button(label="Can't make it" if status == "cant" else rc.LABELS[status], style=self.STYLES[status], custom_id=f"raid{_g(gk)}:{key}:{status}"))
        self.gk, self.key, self.status = gk, key, status

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["key"], match["status"])

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client
        reg, interaction = await resolve_button(interaction, self.gk, lambda r: _live(bot, r, self.key))
        if not reg:
            if not interaction.response.is_done():
                await interaction.response.send_message("This sheet is closed." if not interaction.guild_id else "This server isn't set up with the bot, so this button does nothing here.", ephemeral=True)
            return
        rs = bot.raids.store(reg)
        ev = rs.events.get(self.key)
        if not ev or sheet_state(ev) in ("done", "cancelled"):
            await interaction.response.send_message("This sheet is closed.", ephemeral=True)
            return
        team = rc.run_team(reg, ev)
        m = reg.members.get(interaction.user.id)
        if team.get("test") and not (m and getattr(m, "test", False)) and str(interaction.user.id) != str(team.get("test_by") or ""):
            await interaction.response.send_message("This is a rehearsal sheet.", ephemeral=True)
            return
        if not m and pug_may_join(interaction, reg):  # someone from outside the guild (Jon, 2026-12-08): no record, no member role
            if self.status == "out":
                await interaction.response.send_message("You haven't answered this sheet, so there is nothing to change.", ephemeral=True)
                return
            if self.status == "cant" or sheet_state(ev) != "open":
                await interaction.response.send_message(rc.LOCKED_JOIN, ephemeral=True)
                return
            await PugWizard(bot, reg, rs, ev, interaction.user.id, self.status).start(interaction)
            return
        if not m or not m.active():
            where = f"in <#{reg.config.registration_channel_id}>" if reg.config.registration_channel_id else "on the Me page"
            await interaction.response.send_message(f"Register a character {where} first.", ephemeral=True)
            return
        if self.status == "cant":
            if sheet_state(ev) == "open":
                await interaction.response.send_message("The sheet is still open, so press **No thanks** instead.", ephemeral=True)
                return
            if not ev.seat_of(m):
                await interaction.response.send_message("You're not rostered for this event, so there is no seat to give up.", ephemeral=True)
                return
            await bot.apply_signup(interaction, reg, rs, ev, m, None, "out")
            return
        if sheet_state(ev) != "open":
            await interaction.response.send_message(rc.LOCKED_JOIN, ephemeral=True)
            return
        chars = m.active() if self.status == "out" else reg.raid_characters(m)  # a Join never offers one below the raid level
        if len(chars) > 1:  # Join, Tentative, Bench and No thanks all take the character (a Bench on an alt is a different fill candidate)
            await interaction.response.send_message(f"**{rc.LABELS[self.status]}** as which character?", view=fade(character_picker(bot, reg, rs, ev, m, self.status), interaction), ephemeral=True)
            return
        await bot.apply_signup(interaction, reg, rs, ev, m, None, self.status)


def pug_may_join(interaction: discord.Interaction, reg) -> bool:
    """A press on a sheet from someone with no record who is no officer and holds no member role: they answer as a pug."""
    from .discord_registry import is_officer

    role_ids = [r.id for r in (getattr(interaction.user, "roles", None) or []) if getattr(r, "id", None) is not None]
    return reg.may_join_as_pug(interaction.user.id, officer=is_officer(interaction, reg), role_ids=role_ids)


class PugWizard(Wizard):
    """A pug's first answer on a sheet (Jon, 2026-12-08): class · spec · optional offspec on one screen, then the confirm
    (consequences.pug_join_consequence), then Registry.add_pug and the answer itself. Nothing is written before Confirm."""

    def __init__(self, bot, reg, rs, ev: rc.RaidEvent, owner_id: int, status: str):
        self.pick_title = f"{rc.LABELS[status]} · {run_title(reg, ev)}"
        super().__init__(reg, owner_id, title=self.pick_title)
        self.bot, self.rs, self.ev, self.status = bot, rs, ev, status
        self.draft = {"cls": None, "spec": None, "offspec": None}

    def _ico(self, interaction: discord.Interaction):
        return getattr(interaction.client, "ico", None)

    def picks(self, interaction: discord.Interaction) -> list[discord.ui.Item]:
        d, ico = self.draft, self._ico(interaction)
        specs = opts.specs_of(self.reg, d["cls"], ico, current=d["spec"]) if d["cls"] else []
        offs = [o for o in opts.specs_of(self.reg, d["cls"], ico, current=d["offspec"], none_label="none") if o.value != d["spec"]] if d["cls"] else []
        items: list[discord.ui.Item] = [self.select("Class", opts.classes(self.reg, ico, current=d["cls"]), self.on_class)]
        if specs:
            items.append(self.select("Spec", specs, self.on_spec))
        if offs and d["spec"]:
            items.append(self.select("Offspec (optional)", offs, self.on_offspec))
        items += [self.button("Continue", self.review, discord.ButtonStyle.primary, disabled=not d["spec"]),
                  self.button("Cancel", self.cancel)]
        return items

    async def start(self, interaction: discord.Interaction) -> None:
        self.title = self.pick_title
        await self.show(interaction, "Pick the class and spec you'd bring.", *self.picks(interaction))

    async def on_class(self, interaction: discord.Interaction, values: list[str]) -> None:
        if values[0] != self.draft["cls"]:
            self.draft.update(cls=values[0], spec=None, offspec=None)
        await self.start(interaction)

    async def on_spec(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["spec"] = values[0]
        if self.draft["offspec"] == values[0]:
            self.draft["offspec"] = None
        await self.start(interaction)

    async def on_offspec(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["offspec"] = None if values[0] == "-" else values[0]
        await self.start(interaction)

    async def review(self, interaction: discord.Interaction) -> None:
        from .consequences import pug_join_consequence

        d = self.draft
        self.title = "Confirm"
        text = "\n".join(pug_join_consequence(self.reg, self.ev, d["cls"], d["spec"], self.status))
        await self.show(interaction, text, self.button(rc.LABELS[self.status], self.save, discord.ButtonStyle.success),
                        self.button("Back", lambda i: self.start(i)))

    async def save(self, interaction: discord.Interaction) -> None:
        d, user = self.draft, interaction.user
        if sheet_state(self.ev) != "open":
            await self.finish(interaction, rc.LOCKED_JOIN)
            return
        await self.working(interaction, "Saving…")
        try:
            m, _c = self.reg.add_pug(user.id, user.display_name, d["cls"], d["spec"], d["offspec"])
        except RegistryError as e:
            await self.refuse(interaction, str(e), self.start, "Change")
            return
        self.mark_saved()
        try:
            line = await self.bot.set_answer(self.reg, self.rs, self.ev, m, self.status, None, by=m.display_name, by_id=m.discord_id, said_from="sheet")
            line = "✅ " + rc.answer_receipt(self.reg, self.ev, m, stamp=True) if sheet_state(self.ev) == "open" else line
        except (RegistryError, ValueError) as e:
            line = f"❌ {e}"
        await self.finish(interaction, line)


PICKER_BUTTONS = 4  # up to this many characters are one button each; more become one select (design B1)


def character_picker(bot, reg, rs, ev, m, status: str) -> discord.ui.View:
    """The sheet's character picker (design B1): ≤ PICKER_BUTTONS characters → one button each, main first (one press);
    more → one select of every character with the main preselected, plus "<label> as <main>" so the main is still one
    press (picking another option in the select answers at once). Nothing is dropped (the old picker cut at five)."""
    chars = sorted(m.active() if status == "out" else reg.raid_characters(m), key=lambda c: (not c.is_main, c.label.lower()))
    label = rc.LABELS[status]
    view = discord.ui.View(timeout=120)

    async def apply(i: discord.Interaction, character: str) -> None:
        await bot.apply_signup(i, reg, rs, ev, m, character, status)

    if status != "out" and (other := spec_select(bot, reg, rs, ev, m, status, chars)) is not None:
        other.row = 1  # under the characters: one press stays one press, another spec is the second choice
        view.add_item(other)
    if len(chars) <= PICKER_BUTTONS:
        for c in chars:
            btn = discord.ui.Button(label=f"{c.label} · {c.cls} {c.spec}"[:80], style=discord.ButtonStyle.success if c.is_main else discord.ButtonStyle.secondary, emoji=bot.ico("class", c.cls) or None)

            async def pick(i: discord.Interaction, character=c.label):
                await apply(i, character)

            btn.callback = pick
            view.add_item(btn)
        return view
    main = chars[0]
    sel = discord.ui.Select(placeholder=f"{label} as…", min_values=1, max_values=1,
                            options=[discord.SelectOption(label=f"{c.label} · {c.cls} {c.spec}"[:100], value=c.label[:100], default=c.label == main.label,
                                                          emoji=bot.ico("class", c.cls) or None) for c in chars[:25]])

    async def picked(i: discord.Interaction) -> None:
        await apply(i, sel.values[0])

    sel.callback = picked
    view.add_item(sel)
    btn = discord.ui.Button(label=f"{label} as {main.label}"[:80], style=discord.ButtonStyle.success)

    async def as_main(i: discord.Interaction) -> None:
        await apply(i, main.label)

    btn.callback = as_main
    view.add_item(btn)
    return view


def spec_select(bot, reg, rs, ev, m, status: str, chars: list) -> discord.ui.Select | None:
    """"Play another spec" (the owner, 2026-11-28): a member may answer as ANY spec of their character's class for this
    event, registered or not. One option per character and spec that is not the character's own (rc.other_specs),
    `chars` in the order given, up to Discord's 25; picking one answers at once. None when there is nothing to offer."""
    pairs = [(c, sp) for c in chars for sp in rc.other_specs(reg, c)][:25]
    if not pairs:
        return None
    sel = discord.ui.Select(placeholder=f"{rc.LABELS[status]} as another spec", min_values=1, max_values=1,
                            options=[discord.SelectOption(label=f"{c.label} · {c.cls} {sp}"[:100], value=str(i), emoji=bot.ico("class", c.cls) or None)
                                     for i, (c, sp) in enumerate(pairs)])

    async def picked(i: discord.Interaction) -> None:
        c, sp = pairs[int(sel.values[0])]
        await bot.apply_signup(i, reg, rs, ev, m, c.label, status, spec=sp)

    sel.callback = picked
    return sel


def spec_button(bot, reg, rs, ev, m, status: str) -> discord.ui.Button | None:
    """The receipt's Play another spec button after a Join, Tentative or Bench on an open sheet: opens spec_select for
    the character they answered with. None when the sheet is not open, the answer is No thanks or the class has one spec."""
    s = ev.signups.get(str(m.discord_id))
    c = next((c for c in m.active() if s is not None and c.label == s.character), None)
    if status not in ("in", "maybe", "sub") or sheet_state(ev) != "open" or c is None or not rc.other_specs(reg, c):
        return None
    btn = discord.ui.Button(label="Play another spec", style=discord.ButtonStyle.secondary)

    async def press(i: discord.Interaction) -> None:
        now = rs.events.get(ev.key)
        if now is None or sheet_state(now) != "open":
            await i.response.send_message(rc.LOCKED_JOIN, ephemeral=True)
            return
        view = discord.ui.View(timeout=120)
        view.add_item(spec_select(bot, reg, rs, now, m, status, [c]))
        await i.response.send_message(f"**{rc.LABELS[status]}** as which spec?", view=fade(view, i), ephemeral=True)

    btn.callback = press
    return btn


async def show_answer(card: discord.Interaction, press: discord.Interaction, line: str) -> None:
    """The answer goes on the DM card and its buttons go. `press` is `card` itself, or — an old id with several guilds —
    the DM server picker's press: then the picker message shows the line and the card is edited directly (the bot's
    own DM message), so its Yes/No never stay behind as if unanswered."""
    try:
        if press is card:
            await press.response.edit_message(content=press.message.content + f"\n\n**→ {line}**", view=None)
            return
        await press.response.edit_message(content=f"**→ {line}**", view=None)
    except Exception:  # noqa: BLE001
        if not press.response.is_done():
            await press.response.send_message(line, ephemeral=True)
    msg = getattr(card, "message", None)
    if press is not card and msg is not None:
        try:
            await msg.edit(content=(msg.content or "") + f"\n\n**→ {line}**", view=None)
        except Exception as e:  # noqa: BLE001 — the answer is saved; only the old card keeps its buttons
            log.debug("card edit after the server picker failed: %s", e)


class FillButton(discord.ui.DynamicItem[discord.ui.Button], template=r"fill(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<key>[A-Za-z0-9_\-]+):(?P<uid>\d+):(?P<answer>yes|no)"):
    """Yes/No on a fill DM. Survives restarts; only the person asked can answer."""

    def __init__(self, gk: str | None, key: str, uid: int, answer: str, label: str | None = None):
        """`label` is render-time only (a pre-lock ask reads "Yes, as Holy" / "No")."""
        super().__init__(discord.ui.Button(label=label or ("Confirm" if answer == "yes" else "Can't make it"), style=discord.ButtonStyle.success if answer == "yes" else discord.ButtonStyle.secondary, custom_id=f"fill{_g(gk)}:{key}:{uid}:{answer}"))
        self.gk, self.key, self.uid, self.answer = gk, key, uid, answer

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["key"], int(match["uid"]), match["answer"])

    def _asked(self, bot, r) -> bool:
        """An old id with several guilds: does this guild's run `key` hold an ask (open or last) for `uid`?"""
        ev = bot.raids.store(r).events.get(self.key)
        return bool(ev and any(a.discord_id == self.uid for a in ev.fill_asks))

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client
        card = interaction  # the DM card's press; after the server picker (an old id, several guilds) `interaction` is the picker's
        reg, interaction = await resolve_button(interaction, self.gk, lambda r: self._asked(bot, r))
        if reg is None and interaction.response.is_done():
            return
        if not await bot.may_answer_for(interaction, reg, self.uid):
            await interaction.response.send_message("That question was for someone else.", ephemeral=True)
            return
        rs = bot.raids.store(reg) if reg else None
        ev = rs.events.get(self.key) if rs else None
        if not ev or ev.state in ("done", "cancelled"):
            await interaction.response.send_message("This event has ended or was cancelled, so there is no seat to answer for.", ephemeral=True)
            return
        ask = next((a for a in ev.fill_asks if a.discord_id == self.uid and a.open), None)
        if not ask:
            last = next((a for a in reversed(ev.fill_asks) if a.discord_id == self.uid), None)
            closed = last is not None and last.phase == "prelock" and last.answer in ("released", "expired")
            await interaction.response.send_message("This question closed when the roster locked, so your press changed nothing." if closed else "This seat question was already answered or the seat was filled. Your press changed nothing.", ephemeral=True)
            return
        line = rc.apply_fill_answer(reg, rs, ev, ask, self.answer == "yes")
        await show_answer(card, interaction, line)
        await bot.after_fill_answer(reg, rs, ev, ask, line)


class PlaceButton(discord.ui.DynamicItem[discord.ui.Button], template=r"place(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<roster>[A-Za-z0-9_\-]+):(?P<uid>\d+):(?P<answer>yes|no)"):
    """Confirm / can't make it on a locked roster (DM after lock). Persistent; only the person asked can answer."""

    def __init__(self, gk: str | None, roster: str, uid: int, answer: str):
        super().__init__(discord.ui.Button(label="Confirm" if answer == "yes" else "Can't make it", style=discord.ButtonStyle.success if answer == "yes" else discord.ButtonStyle.secondary, custom_id=f"place{_g(gk)}:{roster}:{uid}:{answer}"))
        self.gk, self.roster, self.uid, self.answer = gk, roster, uid, answer

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["roster"], int(match["uid"]), match["answer"])

    def _asked(self, r) -> bool:
        """An old id with several guilds: does member `uid` hold an unanswered placement ask for `roster` here?"""
        return any(a["roster"] == self.roster for a in r.open_placement_asks(self.uid))

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client
        card = interaction  # see FillButton.callback
        reg, interaction = await resolve_button(interaction, self.gk, self._asked)
        if not reg:
            if not interaction.response.is_done():
                await interaction.response.send_message("This question is already closed, so your press changed nothing." if not interaction.guild_id else "This server isn't set up with the bot, so this button does nothing here.", ephemeral=True)
            return
        if not await bot.may_answer_for(interaction, reg, self.uid):
            await interaction.response.send_message("That question was for someone else.", ephemeral=True)
            return
        try:  # the check-and-set runs on the loop (claim), only the git commit in a thread — never two "first" answers
            m, _ask, line = reg.claim_placement(self.uid, self.roster, self.answer == "yes", interaction.user.display_name)
        except RegistryError as e:
            await interaction.response.send_message(f"{e}", ephemeral=True)
            return
        await show_answer(card, interaction, line)
        await asyncio.to_thread(reg.save, m, line)
        await bot.after_placement_answer(reg, self.uid, self.roster, self.answer == "yes", line)


def place_view(reg, roster: str, uid: int) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(PlaceButton(reg.key, roster, uid, "yes"))
    v.add_item(PlaceButton(reg.key, roster, uid, "no"))
    return v


def fill_view(reg, key: str, uid: int) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(FillButton(reg.key, key, uid, "yes"))
    v.add_item(FillButton(reg.key, key, uid, "no"))
    return v


def sheet_view(reg, key: str) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    for s in rc.STATUSES:
        v.add_item(SignupButton(reg.key, key, s))
    return v


def _g(gk: str | None) -> str:
    """The guild part of a custom id: `.<key>` (every id the bot emits now), or nothing (an old id re-created from its match)."""
    return f".{gk}" if gk else ""


def _live(bot, reg, key: str) -> bool:
    """An old id with several guilds: is run `key` live in this guild?"""
    ev = bot.raids.store(reg).events.get(key)
    return bool(ev and ev.state not in ("done", "cancelled"))


# ---------------------------------------------------------------- the loot council (dual interfaces phase 1, design §3.1)
# Every button on the council's cards and lines is a LootButton: `loot.<gk>:<session id>:<drop id | ->:<action>[:<arg>]`
# (the session id is the run key for a whole run's council, `<run>-r<N>` for one roster of a split run). A press after a
# restart reads the session from disk (bot.events is loaded at start), so nothing is lost. `arg`: the batch_rev the card
# was drawn with (Override…, Confirm the rest, Discard batch) or a hash of the recipient a Confirm showed (expect_to) — a
# stale press is refused and the card redrawn. The callbacks live in flows_loot (one implementation per action).



class LootButton(discord.ui.DynamicItem[discord.ui.Button], template=r"loot(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<sid>[A-Za-z0-9_\-]+):(?P<drop>d\d+|-):(?P<action>[a-z]{2,8})(?::(?P<arg>[A-Za-z0-9_\-]{1,24}))?"):
    """A council button. Actions — session: tick · dist · scores · end · all (Confirm the rest) · discard (Discard batch)
    · keep (Keep open); per drop: ok (Confirm) · ovr (Override…) · later (Decide later) · info (Details) · iok / iovr /
    ide (the ephemeral item card's Confirm / Override… / Disenchant, which edit that card) · why (Give the reason) ·
    whyr (replace a reason) · ovrr (replace another officer's override) · fix (Correct… / Mistake, correct it…) · rm (Remove a
    candidate who left, arg = their id) · guest (record a typed name nobody knows as a new guest)."""
    LABELS = {
        "tick": ("Tick drops…", discord.ButtonStyle.secondary), "dist": ("Distribute", discord.ButtonStyle.primary),
        "scores": ("Scores only", discord.ButtonStyle.secondary), "end": ("End council", discord.ButtonStyle.danger),
        "all": ("Confirm the rest", discord.ButtonStyle.success), "discard": ("Discard batch", discord.ButtonStyle.secondary),
        "keep": ("Keep open", discord.ButtonStyle.secondary),
        "ok": ("Confirm", discord.ButtonStyle.success), "ovr": ("Override…", discord.ButtonStyle.secondary),
        "later": ("Decide later", discord.ButtonStyle.secondary), "info": ("Details", discord.ButtonStyle.secondary),
        "iok": ("Confirm", discord.ButtonStyle.success), "iovr": ("Override…", discord.ButtonStyle.secondary),
        "ide": ("Disenchant", discord.ButtonStyle.danger),
        "why": ("Give the reason", discord.ButtonStyle.primary), "whyr": ("Replace with my reason…", discord.ButtonStyle.danger),
        "fix": ("Correct…", discord.ButtonStyle.secondary), "rm": ("Remove", discord.ButtonStyle.secondary),
        "ovrr": ("Replace their override…", discord.ButtonStyle.danger),
        "guest": ("Record as a guest", discord.ButtonStyle.secondary),
    }

    def __init__(self, gk: str | None, sid: str, drop: str, action: str, *, arg: str | None = None, label: str | None = None,
                 disabled: bool = False):
        """`label` / `disabled` are render-time only (the cards are redrawn on every change)."""
        text, style = self.LABELS[action]
        cid = loot_custom_id("loot", gk, sid, drop, action, arg)
        if arg and not cid.endswith(f":{arg}"):
            arg = None  # too long for Discord's 100: the press checks without it (a fresh read decides)
        super().__init__(discord.ui.Button(label=button_label(label or text)[:80], style=style, custom_id=cid, disabled=disabled))
        self.gk, self.sid, self.drop, self.action, self.arg = gk, sid, drop, action, arg

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["sid"], match["drop"], match["action"], arg=match["arg"])

    async def callback(self, interaction: discord.Interaction):
        from .flows_loot import loot_press

        await loot_press(interaction, self)


class LootPick(discord.ui.DynamicItem[discord.ui.Select], template=r"lootpick(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<sid>[A-Za-z0-9_\-]+):(?P<kind>[a-z]{2,8}(?:\.d\d+)?)"):
    """A council select: `owed` (the session card's Give a reason or correct… over every award still owed one —
    values `why.<drop>` / `fix.<drop>`), `remove` (Remove a candidate… who left the roster — values their id or name),
    `bind` (Bind companion… — values the companion's character),
    `whynot.<drop>` (the item card's Why not… — values candidate names)."""

    def __init__(self, gk: str | None, sid: str, kind: str, options: list[discord.SelectOption], placeholder: str = "Pick…"):
        opts = list(options)[:25] or [discord.SelectOption(label="Nothing left to pick", value="-")]
        super().__init__(discord.ui.Select(custom_id=loot_custom_id("lootpick", gk, sid, kind, None, None), placeholder=placeholder[:150],
                                           options=opts, min_values=1, max_values=1))
        self.gk, self.sid, self.kind = gk, sid, kind

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Select, match: re.Match[str], /):
        me = cls(match["g"], match["sid"], match["kind"], list(getattr(item, "options", None) or []), getattr(item, "placeholder", None) or "Pick…")
        me.item._values = list(getattr(item, "values", None) or [])
        return me

    async def callback(self, interaction: discord.Interaction):
        from .flows_loot import loot_pick

        await loot_pick(interaction, self, list(self.item.values))


class LootStartButton(discord.ui.DynamicItem[discord.ui.Button], template=r"lootstart(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<what>open)"):
    """'Drops arriving from Jon's log but no run is live — Start an ad hoc run for tonight?': opens /raid open's wizard
    (the officer picks the raid and Ad hoc run…; nothing opens before its Confirm)."""

    def __init__(self, gk: str | None, what: str = "open"):
        super().__init__(discord.ui.Button(label="Start a one-off event", style=discord.ButtonStyle.primary, custom_id=f"lootstart{_g(gk)}:{what}"))
        self.gk = gk

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["what"])

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client
        reg, interaction = await resolve_button(interaction, self.gk)
        if reg is None:
            if not interaction.response.is_done():
                await interaction.response.send_message("This server isn't set up with the bot, so this button does nothing here.", ephemeral=True)
            return
        from . import guild_routing

        if await bot.role_of(reg, interaction.user, max_age=guild_routing.PRIV_LIVE) not in ("owner", "officer"):
            await interaction.response.send_message("Officers only.", ephemeral=True)
            return
        from .wizard import FLOWS

        await FLOWS["raid_open"](interaction, reg)


def loot_custom_id(prefix: str, gk: str | None, sid: str, part: str, action: str | None, arg: str | None) -> str:
    """`<prefix>.<gk>:<sid>:<part>[:<action>][:<arg>]`, the optional arg dropped when the id would pass Discord's 100."""
    base = f"{prefix}{_g(gk)}:{sid}:{part}" + (f":{action}" if action else "")
    full = base + (f":{arg}" if arg else "")
    if len(full) <= 100:
        return full
    if len(base) > 100:
        log.warning("loot custom id over 100 characters: %s", base)
    return base[:100]


# text helpers the callbacks format with; imported last so `raid_views` (which places these buttons and imports them at
# its own bottom) always finds the classes above bound, whichever module is imported first
from .raid_views import SUGGEST_LINES, lock_preview_embed, raid_name, run_label, run_title, sheet_state  # noqa: E402
