"""The Discord side of an event with a choice of times (design §5.71; timechoice.py is the record and the spread).

THE place for: the card in the signup channel (`card`, `post_card`, `refresh_card`, `cards_restore`), its two persistent buttons
(`TimesButton`: Pick my times, Can't make any), the member's private picker (`picker`, opening with `my_answer`: what they picked, the card being shared), the per-guild stores
(`store`) and `confirm`, which opens one ordinary one-off event per held time with its people joined.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone

import discord

from . import ops as ops_mod
from . import raidcycle as rc
from . import standing
from . import timechoice as tc
from .constants import LOCAL_NOTE, TEAL, YOUR_TIME
from .guild_routing import resolve_button
from .registry import ADHOC_SCHEDULE, Registry, RegistryError
from .wizard import fade

log = logging.getLogger(__name__)

NOT_REGISTERED = "You're not registered yet. Register a character first, then press Pick my times."
_CLOSED_DRAWN: set[tuple[str, str]] = set()  # (guild key, choice key): cards redrawn once after their answers closed
NO_CHANNEL = "No signup channel is set, so no card was posted. Members answer on their Me page."


def store(bot, reg: Registry) -> tc.ChoiceStore:
    """The guild's ChoiceStore, one per guild key for the process (kept on the bot beside its event stores)."""
    stores = bot.__dict__.setdefault("_time_choices", {})
    if reg.key not in stores:
        stores[reg.key] = tc.ChoiceStore(reg.store, reg.key)
    return stores[reg.key]


def _g(gk: str | None) -> str:
    return f".{gk}" if gk else ""


def role_icons(ico, roles: dict[str, int], sep: str = " ", gap: str = "  ") -> str:
    """Role icon + number per role, `gap` between roles. `sep` joins an icon to its number: a no-break space keeps
    them on one line when the row wraps."""
    dps = ico("role", "melee") + ico("role", "ranged")
    return gap.join(f"{icon}{sep}{roles.get(r, 0)}" for icon, r in ((ico("role", "tank"), "tank"), (ico("role", "healer"), "healer"), (dps, "dps")))


NBSP = "\u00a0"
EMSP = "\u2003"  # an em space: Discord keeps it where it may fold plain spaces


def time_row(reg: Registry, unix: int) -> str:
    """One offered time as the open card prints it: the day in bold ('Thu 10 Dec', the guild's day) and the native
    short time beside it; its counts go on the line under it."""
    from datetime import datetime, timezone

    day = reg.day_label(datetime.fromtimestamp(unix, timezone.utc).astimezone(reg.tz).date().isoformat())
    return f"**{day.replace(' ', NBSP)}**{NBSP}<t:{unix}:t>{NBSP}{YOUR_TIME}"


def zone_times(reg: Registry, unixes: list[int]) -> str:
    """The card's footer note: the local-timezone sentence, then each time as plain text in the guild's zone and
    Eastern, one per line ('Thu 10 Dec 6:30 PM PST / 9:30 PM EST')."""
    from datetime import datetime, timezone

    return "\n".join([LOCAL_NOTE.replace("Event time is", "Event times are"), *(reg.zone_clocks(datetime.fromtimestamp(u, timezone.utc), day=True) for u in unixes)])


def card(reg: Registry, c: tc.TimeChoice, ico) -> tuple[discord.Embed, discord.ui.View | None]:
    """The card as an embed and its buttons: one line per time with who could play it (role icon + number) while
    answers are open; once confirmed, one line per event held and who has no seat; cancelled, the one word."""
    v = tc.view(reg, c)
    e = discord.Embed(colour=TEAL if c.state == "open" else 0x98A3B5)
    if c.state == "cancelled":
        e.title = v["label"]
        e.description = "Cancelled"
        return e, None
    if c.state == "confirmed":
        e.title = v["label"]
        lines = []
        for row in v["times"]:
            if row["event"]:
                lines.append(f"<t:{row['unix']}:F> {YOUR_TIME} · {len(row['placed'])} of {row['size']}")
                lines.extend(f"{ico('spec', p['cls'] + ':' + p['spec'])} {p['character']}" for p in row["placed"])
                lines.append("")
        if v["left_out"]:
            lines.append("No seat: " + " · ".join(v["left_out"]))
        e.description = "\n".join(lines).strip()[:4000]
        held = [row["unix"] for row in v["times"] if row["event"]]
        if held:
            e.set_footer(text=zone_times(reg, held))
        return e, None
    e.title = v["label"]
    lines = [*([v["raid_name"]] if c.name else []), "Pick every time you can make", ""]
    for row in v["times"]:
        if row["posted"]:  # posted early from the plan: struck, with where it went
            day = reg.day_label(datetime.fromtimestamp(row["unix"], timezone.utc).astimezone(reg.tz).date().isoformat())
            cid = c.posted_in.get(row["id"])
            lines += [f"~~{day}~~ {POSTED_WORDS}" + (f" in <#{cid}>" if cid else ""), ""]
            continue
        ticked = [p for p in v["people"] if row["id"] in p["times"]]
        roles = {r: sum(1 for p in ticked if tc.kind(p["role"]) == r) for r in tc.ROLES}
        lines += [time_row(reg, row["unix"]), role_icons(ico, roles, NBSP, EMSP), ""]
    e.description = "\n".join(lines).strip()
    answered, waiting = roll(reg, c)
    who = "raider not answered" if len(waiting) == 1 else "raiders not answered"
    if not standing.guild_ranks_in_use(reg):  # nobody can tell who is a raider: everyone registered is listed
        who = "not answered"
    for name, people in ((f"{len(answered)} answered", answered), (f"{len(waiting)} {who}", waiting)):
        if people:
            e.add_field(name=name, value=_names(ico, people), inline=True)
    e.set_footer(text=v["state_words"] + ("\n" + zone_times(reg, [row["unix"] for row in v["times"]]) if v["times"] else ""))
    if v["closed"] or not any(not row["posted"] for row in v["times"]):
        return e, None
    view = discord.ui.View(timeout=None)
    view.add_item(TimesButton(reg.key, c.key, "pick"))
    view.add_item(TimesButton(reg.key, c.key, "none"))
    return e, view


def roll(reg: Registry, c: tc.TimeChoice) -> tuple[list[dict], list[dict]]:
    """Who answered (everyone, by character) and which raiders haven't (Jon 2026-12-19: the card is shared, so a member
    finds their own name there): each {character, cls, spec}, by name. Not answered = every registered member with a raid
    character who is a raider (standing.is_raider: the in-game rank Config's Raiders names or above, Jon 2026-12-28), not
    a test puppet and still in the server; everyone of them while no guild roster is read (nobody can tell)."""
    answered = sorted(({"character": a.character, "cls": a.cls, "spec": a.spec} for a in c.answers.values()), key=lambda p: p["character"].lower())
    waiting = []
    for m in reg.members.values():
        if str(m.discord_id) in c.answers or m.test or m.left_at:
            continue
        chars = tc.characters(reg, m)
        if not chars or standing.is_raider(reg, m) is False:
            continue
        waiting.append({"character": chars[0]["label"], "cls": chars[0]["cls"], "spec": chars[0]["spec"]})
    waiting.sort(key=lambda p: p["character"].lower())
    return answered, waiting


FIELD_MAX = 1024  # Discord's limit on one embed field's value
MORE = "and {n} more"


def _names(ico, people: list[dict]) -> str:
    """One person per line, spec icon then character; past the field's limit the rest is counted ('and 4 more')."""
    lines = [f"{ico('spec', p['cls'] + ':' + p['spec'])} {p['character']}" if p.get("spec") else p["character"] for p in people]
    out: list[str] = []
    for i, line in enumerate(lines):
        rest = len(lines) - i - 1
        tail = len("\n" + MORE.format(n=rest + 1)) if rest else 0
        if len("\n".join([*out, line])) + tail > FIELD_MAX:
            out.append(MORE.format(n=len(lines) - i))
            break
        out.append(line)
    return "\n".join(out)


POSTED_WORDS = "posted"  # a time posted early, struck on the card ('~~Sat 19 Dec~~ posted in #barrow-deeps-sat-19-dec')
ROSTER_NOT_LOCKED = "The {when} event is open as a signup sheet because it could not lock: {why}."
ROSTER_NOT_POSTED = "The {when} roster is locked but its post failed: {why}."
ROSTER_NOT_POSTED_OPEN = "The {when} event is open, but its roster post failed: {why}."
NOT_OUR_CHANNEL = "That channel isn't in this guild's Discord server. Pick one of its channels."


def card_channel(bot, reg: Registry, channel_id: int | None):
    """The channel a card goes to: `channel_id` when given (refused unless it is in this guild's server), else the
    signup channel; None when there is none."""
    if channel_id:
        ch = bot.get_channel(int(channel_id))
        if ch is None or getattr(getattr(ch, "guild", None), "id", None) != reg.config.discord_guild_id:
            raise RegistryError(NOT_OUR_CHANNEL)
        return ch
    cid = reg.config.signup_channel_id
    return bot.get_channel(int(cid)) if cid else None


async def post_card(bot, reg: Registry, c: tc.TimeChoice, channel_id: int | None = None) -> bool:
    """Post the card in `channel_id`, else the guild's signup channel; False when none is set (the times stay on the site)."""
    channel = card_channel(bot, reg, channel_id)
    if channel is None:
        return False
    embed, view = card(reg, c, bot.ico)
    msg = await channel.send(embed=embed, view=view)
    c.channel_id, c.message_id = channel.id, msg.id
    _drawn(bot)[reg.key, c.key] = _sig(c, embed, view)
    store(bot, reg).save(c, "card posted")
    return True


CARD_NOT_SENT = "The bot couldn't post the times in #{channel}, so {now}. Pick another channel."
CARD_KEPT = "Your other changes are saved."  # beside CARD_NOT_SENT when Edit plan saved a name or channels first
CARD_NOT_DELETED = "{name}: the post with the times moved to <#{new}>, but the bot couldn't delete the old post in <#{old}>. Delete the old post in Discord."
_MOVING: dict[tuple[str, str], asyncio.Lock] = {}  # (guild key, choice key) → one card move at a time


async def card_refusal(bot, reg: Registry, channel_id: str) -> str | None:
    """Why the card can't go in this channel, or None: the check a signup sheet's channel gets."""
    check = getattr(bot, "channel_setting_refusal", None)
    return await check(reg, {"sheet_channel": channel_id}) if check is not None else None


async def edit_plan(bot, reg: Registry, c: tc.TimeChoice, by: str, *, name: str | None = None, channels: dict | None = None,
                    card: str | None = None, closes: datetime | str | None = None) -> None:
    """THE write of Edit plan (the site, /raid times, MCP): when answers close (tc.edit's `closes`), the name, the channels of every event the plan opens and
    the channel of its card (`card`, an id). None = that part stays. Every refusal comes before the first write."""
    if card is not None:
        if not card.isdigit():
            raise RegistryError(NOT_OUR_CHANNEL)
        card_channel(bot, reg, int(card))
        if int(card) != c.channel_id and (why := await card_refusal(bot, reg, card)):
            raise RegistryError(why)
    if channels is not None:
        check = getattr(bot, "channel_setting_refusal", None)
        new = {k: v for k, v in channels.items() if v and str(v) != c.event_channels.get(k)}
        if new and check is not None and (why := await check(reg, new)):
            raise RegistryError(why)
    lines = len(c.history)
    await asyncio.to_thread(tc.edit, reg, store(bot, reg), c, by, name=name, channels=channels, closes=closes)
    if not tc.closed(c):  # answers open again: close_due draws the card once more when they close
        _CLOSED_DRAWN.discard((reg.key, c.key))
    kept = len(c.history) > lines
    if card is not None:
        try:
            await move_card(bot, reg, c, int(card), by)
        except RegistryError as e:
            raise RegistryError(f"{e} {CARD_KEPT}" if kept else str(e)) from None


async def move_card(bot, reg: Registry, c: tc.TimeChoice, channel_id: int, by: str) -> None:
    """The open choice's card into another channel: posted there FIRST, then the old card is deleted (its buttons would
    keep working beside the new one). A choice with no card gets one. Nothing to do when the card is there already."""
    async with _MOVING.setdefault((reg.key, c.key), asyncio.Lock()):
        if c.state != "open":
            raise RegistryError(tc.GONE)
        new = card_channel(bot, reg, channel_id)
        old_channel, old_message = c.channel_id, c.message_id
        if old_message and int(old_channel or 0) == new.id:
            return
        try:
            await post_card(bot, reg, c, new.id)
        except discord.HTTPException as e:
            log.info("times card not moved (%s)", type(e).__name__)
            raise RegistryError(CARD_NOT_SENT.format(channel=getattr(new, "name", new.id), now="the post stays where it was" if old_message else "members still can't answer in Discord")) from None
        tc.note(c, by, f"{'Moved the post with the times to' if old_message else 'Posted the times in'} #{getattr(new, 'name', new.id)}")
        await asyncio.to_thread(store(bot, reg).save, c, "card moved")
        if not old_message:
            return
        try:
            channel = bot.get_channel(int(old_channel))
            if channel is not None:
                await (await channel.fetch_message(int(old_message))).delete()
        except discord.NotFound:
            pass  # deleted by hand already
        except Exception as e:  # noqa: BLE001 — the card moved; the officers are told the old one is still there
            log.info("old times card not deleted (%s)", type(e).__name__)
            await bot.ops.emit(reg.config, "warn", CARD_NOT_DELETED.format(name=tc.label(reg, c), new=new.id, old=old_channel))


def _drawn(bot) -> dict:
    """(guild key, choice key) → the card as this process last sent it, so a write that changes nothing on the card
    (a held time, a hand move, Auto-fill) makes no Discord call."""
    if getattr(bot, "_times_drawn", None) is None:
        bot._times_drawn = {}
    return bot._times_drawn


def _sig(c: tc.TimeChoice, embed, view) -> tuple:
    return (c.message_id, repr(embed.to_dict()), view is not None)


def _reads_the_same(msg, embed, view) -> bool:
    """The card on Discord already shows this embed and has buttons exactly when `view` does."""
    shown = getattr(msg, "embeds", None) or []
    if len(shown) != 1 or bool(getattr(msg, "components", None)) != (view is not None):
        return False
    a, b = shown[0].to_dict(), embed.to_dict()
    return all(a.get(k) == b.get(k) for k in ("title", "description", "footer", "color", "fields"))


async def refresh_card(bot, reg: Registry, c: tc.TimeChoice) -> None:
    """Edit the card to what is true now, only when it reads differently from the one last sent (after a restart,
    from the one on Discord). An edit pings nobody. A card that is gone is left alone."""
    if not (c.channel_id and c.message_id):
        return
    try:
        channel = bot.get_channel(int(c.channel_id))
        if channel is None:
            return
        embed, view = card(reg, c, bot.ico)
        sig = _sig(c, embed, view)
        if _drawn(bot).get((reg.key, c.key)) == sig:
            return
        msg = await channel.fetch_message(int(c.message_id))
        if not _reads_the_same(msg, embed, view):  # after a restart the card on Discord may already be this one
            await msg.edit(embed=embed, view=view)
        _drawn(bot)[reg.key, c.key] = sig
    except Exception as e:  # noqa: BLE001 — a deleted card just stops following
        log.info("times card not refreshed (%s)", type(e).__name__)


async def close_due(bot, reg: Registry) -> None:
    """The scheduler's pass: a card whose answers closed since it was last drawn loses its buttons."""
    for c in store(bot, reg).live():
        if c.closes_at and tc.closed(c) and c.message_id and (reg.key, c.key) not in _CLOSED_DRAWN:
            _CLOSED_DRAWN.add((reg.key, c.key))
            await refresh_card(bot, reg, c)


async def cards_restore(bot) -> None:
    """Every open choice's card redrawn once after a start, so its look is this version's from the first minute (as
    sheets_restore does for signup sheets): refresh_card edits only a card that reads differently."""
    for reg in bot.registries.ordered():
        for c in store(bot, reg).live():
            try:
                await refresh_card(bot, reg, c)
            except Exception:  # noqa: BLE001 — one card never stops the start
                log.exception("times card not redrawn for %s/%s", reg.key, c.key)


def receipt(reg: Registry, c: tc.TimeChoice, a: tc.Answer) -> str:
    if not a.times:
        return f"✅ {a.character}: none of the times."
    whens = [f"<t:{int(tc.start_of(t).timestamp())}:F>" for t in c.times if t.id in a.times]
    return f"✅ {a.character} · {a.spec}\n" + "\n".join(whens)


NOT_PICKED = "You haven't picked any times yet."
PICKED_NONE = "You said you can't make any of these times."


def my_answer(c: tc.TimeChoice, m) -> str:
    """What the member answered, for the top of their private picker: each picked time as a native stamp (their own
    clock), that they can't make any, or that they haven't picked yet. The card is shared, so this is where they see it."""
    a = c.answers.get(str(m.discord_id))
    if a is None:
        return NOT_PICKED
    whens = [f"<t:{int(tc.start_of(t).timestamp())}:F>" for t in c.times if t.id in a.times]
    if not whens:
        return PICKED_NONE
    return "\n".join([f"You picked, as {a.character} · {a.spec}:", *whens])


def picker_text(reg: Registry, c: tc.TimeChoice, m) -> str:
    return f"**{tc.label(reg, c)}**\n{my_answer(c, m)}"


async def answer(bot, reg: Registry, c: tc.TimeChoice, m, character: str | None, times: list[str], *, spec: str | None = None,
                 by: str | None = None, officer: bool = False) -> tc.Answer:
    """One answer written (in a thread: the spread runs) and the card redrawn."""
    a = await asyncio.to_thread(tc.set_answer, reg, store(bot, reg), c, m, character, times, spec=spec, by=by, officer=officer)
    await refresh_card(bot, reg, c)
    return a


def _redraw_later(bot, reg: Registry, c: tc.TimeChoice) -> None:
    """The card redrawn after the member already has their receipt: the Discord fetch + edit is the slow part of a
    Save, and a member who sees nothing happen presses again."""
    task = asyncio.get_running_loop().create_task(refresh_card(bot, reg, c))
    _REDRAWS.add(task)
    task.add_done_callback(_REDRAWS.discard)


_REDRAWS: set = set()  # card redraws in flight (kept so the loop doesn't drop them)


def picker(bot, reg: Registry, c: tc.TimeChoice, m, interaction: discord.Interaction) -> discord.ui.View:
    """The member's private picker: their character (when they have several), the spec it plays and every time they
    can make. Closing the Times dropdown saves the answer, and so does a new character or spec once times are ticked:
    a multi-select only reports its picks when it closes, and that closing click is spent, so a Save button pressed
    with the dropdown open never fired (the 'I signed up but it shows I didn't' reports, 2026-12-19/20). The header
    above the controls (my_answer) shows what is saved now."""
    chars = tc.characters(reg, m)
    old = c.answers.get(str(m.discord_id))
    state = {"character": old.character if old and any(x["label"] == old.character for x in chars) else chars[0]["label"],
             "spec": old.spec if old else None, "times": list(old.times) if old else []}
    view = discord.ui.View(timeout=300)
    lock = asyncio.Lock()  # one write at a time when the member changes two things quickly

    async def save(i: discord.Interaction) -> None:
        """The view redrawn at once (the click shows), then the answer written and the header redrawn to it."""
        build()
        await i.response.edit_message(view=view)
        if not state["times"]:
            return
        async with lock:
            try:
                a = await asyncio.to_thread(tc.set_answer, reg, store(bot, reg), c, m, state["character"], state["times"], spec=state["spec"])
                state["spec"] = a.spec
                text = picker_text(reg, c, m)
            except RegistryError as e:
                a, text = None, f"**{tc.label(reg, c)}**\n❌ {e}"
            build()
            await i.edit_original_response(content=text, view=view)
        if a is not None:
            _redraw_later(bot, reg, c)

    def build() -> None:
        view.clear_items()
        cur = next(x for x in chars if x["label"] == state["character"])
        if state["spec"] not in cur["specs"]:
            state["spec"] = cur["spec"]
        if len(chars) > 1:
            sel = discord.ui.Select(placeholder="Character", options=[
                discord.SelectOption(label=f"{x['label']} · {x['cls']}"[:100], value=x["label"][:100], default=x["label"] == state["character"]) for x in chars[:25]])

            async def on_char(i: discord.Interaction) -> None:
                state["character"], state["spec"] = sel.values[0], None
                await save(i)
            sel.callback = on_char
            view.add_item(sel)
        if len(cur["specs"]) > 1:
            sp = discord.ui.Select(placeholder="Spec", options=[discord.SelectOption(label=s[:100], value=s[:100], default=s == state["spec"]) for s in cur["specs"][:25]])

            async def on_spec(i: discord.Interaction) -> None:
                state["spec"] = sp.values[0]
                await save(i)
            sp.callback = on_spec
            view.add_item(sp)
        free = [t for t in c.times if t.id not in tc.posted(c)]  # a time posted early takes no more answers
        ts = discord.ui.Select(placeholder="Times", min_values=1, max_values=len(free), options=[
            discord.SelectOption(label=reg.local12(t.starts_at)[:100], value=t.id, default=t.id in state["times"]) for t in free])

        async def on_times(i: discord.Interaction) -> None:
            state["times"] = [*(x for x in state["times"] if x in tc.posted(c)), *ts.values]
            await save(i)
        ts.callback = on_times
        view.add_item(ts)

    build()
    return fade(view, interaction)


class TimesButton(discord.ui.DynamicItem[discord.ui.Button], template=r"times(?:\.(?P<g>[a-z0-9_-]{1,16}))?:(?P<key>[A-Za-z0-9_\-]+):(?P<what>pick|none)"):
    """The card's member buttons: Pick my times (the private picker) and Can't make any (an answer with no time)."""

    def __init__(self, gk: str | None, key: str, what: str):
        super().__init__(discord.ui.Button(label="Pick my times" if what == "pick" else "Can't make any",
                                           style=discord.ButtonStyle.success if what == "pick" else discord.ButtonStyle.secondary, custom_id=f"times{_g(gk)}:{key}:{what}"))
        self.gk, self.key, self.what = gk, key, what

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str], /):
        return cls(match["g"], match["key"], match["what"])

    async def callback(self, interaction: discord.Interaction):
        bot = interaction.client
        reg, interaction = await resolve_button(interaction, self.gk)
        if reg is None:
            if not interaction.response.is_done():
                await interaction.response.send_message("This server isn't set up with the bot, so this button does nothing here.", ephemeral=True)
            return
        c = store(bot, reg).choices.get(self.key)
        if c is None or c.state != "open":
            await interaction.response.send_message(tc.GONE, ephemeral=True)
            return
        if tc.closed(c):
            await interaction.response.send_message(tc.CLOSED, ephemeral=True)
            await refresh_card(bot, reg, c)
            return
        m = reg.members.get(interaction.user.id)
        if not m or not m.active():
            await interaction.response.send_message(NOT_REGISTERED, ephemeral=True)
            return
        if self.what == "none":
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                a = await asyncio.to_thread(tc.set_answer, reg, store(bot, reg), c, m, None, [])
                text = receipt(reg, c, a)
            except RegistryError as e:
                a, text = None, f"❌ {e}"
            await interaction.followup.send(text, ephemeral=True)
            if a is not None:
                _redraw_later(bot, reg, c)
            return
        await interaction.response.send_message(picker_text(reg, c, m), view=picker(bot, reg, c, m, interaction), ephemeral=True)


async def post(bot, reg: Registry, instance: str, starts: list, closes, by: str, by_id: int | None = None, via: str = "discord",
               channel_id: int | None = None) -> tuple[tc.TimeChoice, bool]:
    """Create the choice of times and post its card (in `channel_id` when given, else the signup channel): (the
    choice, whether a card went up). A channel outside the guild's server is refused before anything is written."""
    card_channel(bot, reg, channel_id)
    c = await asyncio.to_thread(tc.create, reg, store(bot, reg), instance, starts, closes, by)
    posted = await post_card(bot, reg, c, channel_id)
    await ops_mod.audited(bot.ops, reg, by, f"offered {len(c.times)} times for {tc.raid_name(reg, c)}" + ("" if posted else " (no signup channel: not posted)"), via=via, by_id=by_id)
    return c, posted


ANSWERED = ("in", "sub", "maybe")  # a Join, Bench or Tentative answer on an event


def answered_at(bot, reg: Registry, c: tc.TimeChoice, t) -> set[str]:
    """str(uid) of everyone with a Join, Bench or Tentative answer on a live event of the raid at time `t`'s minute."""
    rs = bot.raids.store(reg)
    return {u for e in rc.lives_at(rs, c.instance, tc.start_of(t)) for u, sg in e.signups.items() if sg.status in ANSWERED}


def clash(bot, reg: Registry, c: tc.TimeChoice) -> tuple[list[str], dict[str, int]]:
    """A held time that already has a live event of the raid (the owner, 2026-12-07): Confirm never joins a plan's
    people to that event — it opens a SECOND event beside it. People the plan places on that time who already answered
    the event are a WARNING, never a refusal (the owner: explain the concern and allow it): they end up on both.
    → (one tc.ON_BOTH sentence per such time; held time id → how many of its people are on the event beside it, for
    every held time that opens beside one)."""
    rs = bot.raids.store(reg)
    warnings: list[str] = []
    beside: dict[str, int] = {}
    for t in c.times:
        if t.id not in c.held or not rc.lives_at(rs, c.instance, tc.start_of(t)):
            continue
        both = sorted(c.answers[u].display_name for u in answered_at(bot, reg, c, t) if c.plan.get(u) == t.id and u in c.answers)
        beside[t.id] = len(both)
        if both:
            who = ", ".join(both[:2]) + (f" and {len(both) - 2} more" if len(both) > 2 else "")
            warnings.append(tc.ON_BOTH.format(who=who, name=tc.raid_name(reg, c), when=reg.local12(t.starts_at)))
    return warnings, beside


def _refuse_open(reg: Registry, rs, c: tc.TimeChoice, t) -> None:
    rc.refuse_past_start(reg, tc.start_of(t))
    if (why := rc.open_refusal(reg, rs, c.instance, tc.start_of(t), ADHOC_SCHEDULE)) is not None:
        raise RegistryError(why)


async def _refuse(bot, reg: Registry, rs, c: tc.TimeChoice, t) -> None:
    """Every refusal of opening held time `t`, before anything is written."""
    _refuse_open(reg, rs, c, t)
    check = getattr(bot, "channel_setting_refusal", None)
    chans = tc.channels_for(c, t.id)
    if chans and check is not None and (why := await check(reg, chans)):
        raise RegistryError(why)


async def _open_time(bot, reg: Registry, rs, c: tc.TimeChoice, t, out: list, beside: dict, by: str, by_id: int | None, via: str) -> tuple:
    """Open held time `t` as its one-off event: the people the plan gives it joined, whoever ticked it and plays none
    on its bench, the plan's groups on its board, then what it posts (tc.post_kind): its signup sheet, nothing yet, a
    roster that locks now (post_roster), or a roster posted with its signups left open (the sheet and the board both
    go up, nothing locks). → (the event, the sentence why a roster did not lock or post, else None)."""
    kind = tc.post_kind(c, t.id)
    ev = await bot.open_run_and_post(reg, rs, c.instance, tc.start_of(t), by, schedule=ADHOC_SCHEDULE, channels=tc.channels_for(c, t.id) or None,
                                     beside=t.id in beside, sheet=kind in ("sheet", "open_roster"))
    placed = [a for u, a in c.answers.items() if c.plan.get(u) == t.id]
    there = answered_at(bot, reg, c, t) if t.id in beside else set()  # on the event beside it: not benched here too
    bench = [a for a in out if t.id in a.times and str(a.discord_id) not in there]

    def join() -> None:
        with rs.store.batch(f"{reg.key}: raid {ev.key}: joined from the choice of times"):
            for a, status in [*((a, "in") for a in sorted(placed, key=lambda a: a.answered_at)), *((a, "sub") for a in bench)]:
                m = reg.members.get(a.discord_id)
                if m is None:
                    continue
                try:
                    rc.set_signup(reg, rs, ev, m, a.character, status, source="officer", spec=a.spec, by=by)
                except (RegistryError, ValueError) as e:  # a character retired since they answered: the officers place them by hand
                    log.info("times %s: %s not joined (%s)", c.key, a.display_name, type(e).__name__)
    await asyncio.to_thread(join)
    try:  # the plan's groups become the event's board, by each person's signup name
        groups = [[ev.signups[u].display_name for u in g if u in ev.signups and ev.signups[u].status == "in"] for g in c.layout.get(t.id, [])]
        if any(groups):
            await bot.save_board(reg, rs, ev, groups, by=by, via=via, undo_id=by_id)
    except Exception as e:  # noqa: BLE001 — the event is open and joined; its board is the officers' to build
        log.info("times %s: groups not carried to %s (%s)", c.key, ev.key, type(e).__name__)
    await bot.refresh_sheet(reg, ev)
    why = None
    if kind == "roster":
        why = await post_roster(bot, reg, rs, ev, by, by_id, via, ping=t.id in c.pings)
    elif kind == "open_roster":
        try:
            await bot.post_board(reg, rs, rs.events.get(ev.key) or ev, by=by, by_id=by_id, via=via, ping=t.id in c.pings)
        except RegistryError as e:
            why = ROSTER_NOT_POSTED_OPEN.format(when=reg.local12(ev.start), why=str(e).rstrip("."))
    when = reg.local12(t.starts_at)
    for a in placed:
        reg.notify(a.discord_id, "times", f"{tc.raid_name(reg, c)}: you play {when}.", run=ev.team)
    return rs.events.get(ev.key) or ev, why


WORDS = {"roster": ("locked roster", "locked rosters"), "open_roster": ("roster with signups open", "rosters with signups open"),
         "sheet": ("signup sheet", "signup sheets"), "event": ("unposted event", "unposted events")}


async def confirm(bot, reg: Registry, c: tc.TimeChoice, by: str, by_id: int | None = None, via: str = "discord") -> str:
    """Confirm the plan: every held time not posted already (tc.to_open) opens as an ordinary one-off event
    (_open_time). A held time that already has a live event opens a second event beside it (`clash`). The card is
    edited to its final state and each person who answered gets one notice. Returns the line for the officer."""
    cs, rs = store(bot, reg), bot.raids.store(reg)
    if c.state != "open":
        raise RegistryError(tc.GONE)
    held = tc.to_open(c)
    if not held and not tc.posted(c):
        raise RegistryError(tc.NONE_HELD)
    _warnings, beside = clash(bot, reg, c)
    for t in held:  # every refusal before anything is written
        await _refuse(bot, reg, rs, c, t)
    out = tc.left_out(c)
    name = tc.raid_name(reg, c)
    trouble: list[str] = []  # a roster that could not lock or post: the event is open, the officer is told why
    for t in held:
        ev, why = await _open_time(bot, reg, rs, c, t, out, beside, by, by_id, via)
        c.events[t.id] = ev.key
        if why is not None:
            trouble.append(why)
    if held and out:
        whens = " and ".join(reg.local12(t.starts_at) for t in held)
        for a in out:
            reg.notify(a.discord_id, "times", f"{name} is held {whens}. You have no seat and are on the bench.")
    c.state = "confirmed"
    tc.note(c, by, "Confirmed " + ", ".join(reg.local12(t.starts_at) for t in held) if held else "Confirmed the plan")
    cs.save(c, "confirmed")
    await refresh_card(bot, reg, c)
    count = {p: sum(1 for t in held if tc.post_kind(c, t.id) == p) for p in WORDS}
    what = " and ".join(f"{k} {WORDS[p][k != 1]}" for p, k in count.items() if k)
    line = (f"{name}: {what} opened, {len(c.plan)} placed" + (f", {len(out)} on the bench" if out else "")) if held else f"{name}: the plan is closed"
    await ops_mod.audited(bot.ops, reg, by, line, via=via, by_id=by_id)
    return ". ".join([line, *(w.rstrip(".") for w in trouble)])


async def post_now(bot, reg: Registry, c: tc.TimeChoice, tid: str, by: str, by_id: int | None = None, via: str = "discord") -> str:
    """Post this roster now (the owner, 2026-12-15): held time `tid` opens as its event at once, as Confirm would open
    it, and the plan stays open for its other times. Its people are pinned there (tc.mark_posted), whoever ticked it and
    plays none goes on its bench, and the card strikes it with a link. Returns the line for the officer."""
    rs = bot.raids.store(reg)
    if c.state != "open":
        raise RegistryError(tc.GONE)
    t = c.time(tid)
    if t is None:
        raise RegistryError(tc.GONE)
    if tid in tc.posted(c):
        raise RegistryError(tc.POSTED.format(when=reg.local12(t.starts_at)))
    if tid not in c.held:
        raise RegistryError(tc.NOT_HELD.format(when=reg.local12(t.starts_at)))
    _warnings, beside = clash(bot, reg, c)
    beside = {k: v for k, v in beside.items() if k == tid}
    await _refuse(bot, reg, rs, c, t)
    out = [a for a in tc.left_out(c) if tid in a.times]
    ev, why = await _open_time(bot, reg, rs, c, t, out, beside, by, by_id, via)
    kind = tc.post_kind(c, tid)
    where = ev.board_channel_id if kind in ("roster", "open_roster") and getattr(ev, "board_channel_id", None) else ev.channel_id
    await asyncio.to_thread(tc.mark_posted, reg, store(bot, reg), c, tid, ev.key, where, by)
    await refresh_card(bot, reg, c)
    name, when = tc.raid_name(reg, c), reg.local12(t.starts_at)
    k = sum(1 for x in c.plan.values() if x == tid)
    line = f"{name} {when}: {WORDS[kind][0]} opened, {k} placed" + (f", {len(out)} on the bench" if out else "")
    await ops_mod.audited(bot.ops, reg, by, line, via=via, by_id=by_id)
    return ". ".join([line, *([why.rstrip(".")] if why else [])])


async def _sheet_after_all(bot, reg: Registry, rs, ev) -> None:
    """A Roster time that could not lock: its sheet posts where it would have, so people can answer it."""
    ev = rs.events.get(ev.key) or ev
    channel = bot.sheet_channel(reg, ev)
    if channel is not None and not ev.message_id and ev.state == "open":
        await bot.post_sheet(reg, rs, ev, channel)


async def post_roster(bot, reg: Registry, rs, ev, by: str, by_id: int | None, via: str, *, ping: bool = False) -> str | None:
    """Confirm plan's Roster (TimeChoice.post): the event locks now with the plan's groups as they stand (lock_run with
    fill=False: nobody added, the Bench decided by nobody), then its board is posted where Board posts go (post_board:
    the event's own channel, else the guild's, else its sheet's). A plan time with no groups lets the lock fill the
    seats. Its sheet was never posted (open_run_and_post sheet=False). A lock that fails posts the sheet after all, so the
    event is an ordinary open one; a post that fails leaves the locked event for Post board; the sentence why is returned."""
    when = reg.local12(ev.start)
    try:
        said = await bot.lock_run(reg, rs, ev, by=by, fill=not any(ev.layout or []), by_person=True)
    except RegistryError as e:  # rc.SolverBusy, rc.BoardChanged and every refusal of the lock
        log.info("times: %s not locked at confirm (%s)", ev.key, type(e).__name__)
        await _sheet_after_all(bot, reg, rs, ev)
        return ROSTER_NOT_LOCKED.format(when=when, why=str(e).rstrip(".") or "the board changed")
    if (rs.events.get(ev.key) or ev).state != "locked":
        await _sheet_after_all(bot, reg, rs, ev)
        return ROSTER_NOT_LOCKED.format(when=when, why=str(said).rstrip(".") or "the lock did not finish")
    try:
        await bot.post_board(reg, rs, rs.events.get(ev.key) or ev, by=by, by_id=by_id, via=via, ping=ping)
    except RegistryError as e:
        return ROSTER_NOT_POSTED.format(when=when, why=str(e).rstrip("."))
    return None


async def cancel(bot, reg: Registry, c: tc.TimeChoice, by: str, by_id: int | None = None, via: str = "discord") -> str:
    await asyncio.to_thread(tc.cancel, reg, store(bot, reg), c, by)
    await refresh_card(bot, reg, c)
    line = f"{tc.raid_name(reg, c)}: the choice of times is cancelled"
    await ops_mod.audited(bot.ops, reg, by, line, via=via, by_id=by_id)
    return line
