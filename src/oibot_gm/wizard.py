"""Wizards: the Discord flows that used to take typed arguments, as a few screens on ONE ephemeral message.

Every screen is pickers — selects, member pickers, buttons — and, only where a value has no option set (a name, a
reason), a modal. A date and time is never typed: it is three selects in one modal (day · hour · minutes), resolved
here DST-safely. Nothing is written before the final Confirm, so an abandoned wizard (timeout, bot restart) changes
nothing.

The rule this module serves (CLAUDE.md): an argument that needs a PARSER goes; an argument Discord already renders as
a widget (a member, a role, a channel, a fixed choice) stays. Registry validation (parse_slots, normalise_name,
set_raid_overrides' cross-field rules, the absence cap) is never re-implemented here — the wizard fronts it, and a
refusal comes back as a screen with the draft kept.

Discord facts the code depends on (verified against discord.py 2.7.1):
  · a StringSelect works inside a Modal when wrapped in `ui.Label`; the submit fills `select.values`
  · a modal's selects fire no callbacks, so two selects in ONE modal can never depend on each other
  · a modal submit cannot answer with another modal — a button always sits between two modals
  · a modal opened from a button on the wizard message can edit that message on submit
"""
from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import discord

from .constants import CONFIRM_WORDS, FIRST_START
from .registry import CLOCK12, MAX_ABSENCE_DAYS, Registry, RegistryError

log = logging.getLogger(__name__)

TIMED_OUT = "This screen closed because nobody pressed anything for ten minutes. Nothing was changed."


def fade(view, interaction):
    """A plain timed View under an interaction's reply: when its time runs out its buttons come off, so nobody presses
    a dead one (Discord's "This interaction failed"). Returns the view (None stays None)."""
    if view is None:
        return None

    async def on_timeout() -> None:
        try:
            await interaction.edit_original_response(view=None)
        except Exception as e:  # noqa: BLE001 — the reply is gone or its token died: nothing left to press either way
            log.debug("fade: buttons not removed (%s)", e)

    view.on_timeout = on_timeout
    return view

# Discord limits (the API refuses payloads past these; `lint` checks them offline)
MAX_OPTIONS, MAX_MODAL_ITEMS, MAX_LABEL, MAX_DESCRIPTION, MAX_TITLE, MAX_BUTTON = 25, 5, 45, 100, 45, 80
WIZARD_TIMEOUT_S = 600  # an interaction token lives 15 minutes; expiring first lets the wizard say it expired
ELLIPSES = ("…", "...")


def button_label(text: str) -> str:
    """A Discord button never ends in an ellipsis (§7b): drop ONE trailing "…" or "..." and the space before it. The
    site keeps its ellipses (its menu words, D1), so shared words pass through here where Discord renders a button."""
    for e in ELLIPSES:
        if text.endswith(e):
            return text[: -len(e)].rstrip()
    return text


def box_text(box: dict, *, changed: bool = False) -> str:
    """A server box (consequences.box) as a Discord screen: CONFIRM_WORDS["changed"] first when it changed while open,
    then the bold title, each diff line, each sentence on its own line. Nothing is added or reworded."""
    lines = ([CONFIRM_WORDS["changed"]] if changed else []) + [f"**{box['title']}**"]
    return linked("\n".join(lines + [str(x) for x in box.get("diff") or ()] + [str(x) for x in box.get("sentences") or ()]),
                  box.get("links") or ())


def linked(text: str, links=None) -> str:
    """`text` with each name of another event (rc.Linked, a box's `links`) as a masked link to its Discord card; a
    name whose card isn't posted stays plain."""
    for x in (links if links is not None else [{"text": w, "card": c} for (w, _, c) in getattr(text, "links", ())]):
        if x.get("card") and x["text"] in text:
            text = text.replace(x["text"], f"[{x['text']}]({x['card']})", 1)
    return str(text)


@dataclass
class Opt:
    """One choice in a select. `value` is a machine key a person never reads; `label` is what they read."""

    value: str
    label: str
    description: str | None = None
    emoji: str | None = None
    default: bool = False

    def option(self) -> discord.SelectOption:
        emoji = None
        if self.emoji:
            try:
                emoji = discord.PartialEmoji.from_str(self.emoji)
            except Exception:  # noqa: BLE001 — a missing app emoji degrades to none
                emoji = None
        return discord.SelectOption(label=self.label[:100], value=self.value[:100], description=(self.description or None) and self.description[:100], emoji=emoji, default=self.default)


@dataclass
class Field:
    """One question in a Form. `options` set → a select; `options` None → a text box (for values with no option set)."""

    key: str
    label: str
    options: Sequence[Opt] | None = None
    description: str | None = None
    required: bool = True
    paragraph: bool = False
    default: str | None = None
    placeholder: str | None = None
    min_length: int | None = None
    max_length: int | None = None


class Form(discord.ui.Modal):
    """A modal built from Fields; `on_submit(interaction, values)` gets {key: str} (a select's value, or the text)."""

    def __init__(self, title: str, fields: Sequence[Field], on_submit: Callable[[discord.Interaction, dict[str, str]], Awaitable[None]]):
        super().__init__(title=title[:MAX_TITLE], timeout=WIZARD_TIMEOUT_S)
        self._fields, self._done, self._items = list(fields), on_submit, {}
        for f in self._fields[:MAX_MODAL_ITEMS]:
            if f.options is not None:
                item = discord.ui.Select(custom_id=f"f_{f.key}", placeholder=(f.placeholder or f.label)[:150],
                                         options=[o.option() for o in list(f.options)[:MAX_OPTIONS]], required=f.required,
                                         min_values=1 if f.required else 0, max_values=1)
            else:
                item = discord.ui.TextInput(custom_id=f"f_{f.key}", style=discord.TextStyle.paragraph if f.paragraph else discord.TextStyle.short,
                                            required=f.required, default=f.default, placeholder=(f.placeholder or None) and f.placeholder[:100],
                                            min_length=f.min_length, max_length=f.max_length)
            self._items[f.key] = item
            self.add_item(discord.ui.Label(text=f.label[:MAX_LABEL], description=(f.description or None) and f.description[:MAX_DESCRIPTION], component=item))

    def values(self) -> dict[str, str]:
        out = {}
        for key, item in self._items.items():
            if isinstance(item, discord.ui.Select):
                out[key] = item.values[0] if item.values else ""
            else:
                out[key] = str(item.value or "").strip()
        return out

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self._done(interaction, self.values())

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        log.exception("wizard form failed", exc_info=error)
        from .configops import user_error

        text = f"❌ {user_error(error)}"
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)


class Wizard(discord.ui.View):
    """One ephemeral message that advances in place. A flow subclasses this and writes its screens as methods that end
    in `show(...)`; the last one calls `finish(...)`. Only the person who started it can press anything, and the
    `guard` (officer/owner status, test-bench rules) is checked again at every press, not only at the start."""

    heading = True  # False: a screen is its text alone, no bold title line (a one-answer screen such as /price)
    mentions: discord.AllowedMentions | None = None  # set: every screen is sent and edited with it

    def __init__(self, reg: Registry, owner_id: int, *, title: str, guard: Callable[[discord.Interaction], Awaitable[str | None]] | None = None):
        super().__init__(timeout=WIZARD_TIMEOUT_S)
        self.reg, self.owner_id, self.title = reg, owner_id, title
        self.draft: dict = {}
        self.guard = guard
        self.message_id: int | None = None
        self._last: discord.Interaction | None = None  # the newest interaction, so an expired wizard can say so
        self._closed = False
        self._saved = False

    def _body(self, text: str) -> str:
        return (f"**{self.title}**\n{text}" if self.heading else text)[:2000]

    def _kw(self) -> dict:
        return {"allowed_mentions": self.mentions} if self.mentions is not None else {}

    # ---- permissions
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This belongs to someone else's wizard.", ephemeral=True)
            return False
        if self.guard:
            why = await self.guard(interaction)
            if why:
                await interaction.response.send_message(why, ephemeral=True)
                return False
        return True

    # ---- rendering
    async def show(self, interaction: discord.Interaction, text: str, *items: discord.ui.Item, embed: discord.Embed | None = None) -> None:
        """Replace the screen: the text, then `items` (selects take a whole row, buttons pack five to a row)."""
        self.clear_items()
        for it in items:
            self.add_item(it)
        body = self._body(text)
        self._last = interaction
        if text.lstrip().startswith("✅"):  # a write landed and the wizard stays open (a draft hub): a restart says it stays
            self.mark_saved()
        if interaction.response.is_done():
            await interaction.edit_original_response(content=body, embed=embed, view=self, **self._kw())
            return
        on_ours = interaction.message is not None and self.message_id is not None and interaction.message.id == self.message_id
        if on_ours and interaction.type in (discord.InteractionType.component, discord.InteractionType.modal_submit):
            await interaction.response.edit_message(content=body, embed=embed, view=self, **self._kw())
            return
        await interaction.response.send_message(body, embed=embed, view=self, ephemeral=True, **self._kw())
        try:
            self.message_id = (await interaction.original_response()).id
        except discord.HTTPException:
            self.message_id = None
        from .pending_views import track_interaction

        track_interaction(f"wiz:{id(self)}", interaction, self.title)  # a restart edits it to "The bot restarted …" (§2.9)
        if self._saved:
            self.mark_saved()

    def mark_saved(self) -> None:
        """Something this wizard wrote has landed: if the bot restarts while the screen is still open, it reads "what
        you saved stays", never "nothing was changed" (pending_views.mark_saved)."""
        from . import pending_views

        self._saved = True
        pending_views.mark_saved(f"wiz:{id(self)}")

    def stop(self) -> None:
        """Every way a wizard ends goes through here (finish, a hand-off to another wizard, discord.py itself): the
        screen stops counting as open, so GET /api/agents/quiet can read quiet again."""
        from .pending_views import untrack

        untrack(f"wiz:{id(self)}")
        super().stop()

    async def working(self, interaction: discord.Interaction, text: str = "Working…") -> None:
        """Acknowledge within Discord's 3 seconds before something slow (a solver, a DM fan-out, a git commit)."""
        self.clear_items()
        self._last = interaction
        on_ours = interaction.message is not None and interaction.message.id == self.message_id
        if on_ours:
            await interaction.response.edit_message(content=self._body(text), embed=None, view=None, **self._kw())
        else:
            await interaction.response.send_message(self._body(text), ephemeral=True, **self._kw())
            try:
                self.message_id = (await interaction.original_response()).id
            except discord.HTTPException:
                pass

    async def finish(self, interaction: discord.Interaction, text: str) -> None:
        """The last screen: the outcome, no buttons. Safe after `working` (edits the original response)."""
        self._closed = True
        self.stop()
        from .pending_views import untrack

        untrack(f"wiz:{id(self)}")
        body = self._body(text)
        if interaction.response.is_done():
            await interaction.edit_original_response(content=body, embed=None, view=None, **self._kw())
        elif interaction.message is not None and interaction.message.id == self.message_id:
            await interaction.response.edit_message(content=body, embed=None, view=None, **self._kw())
        else:
            await interaction.response.send_message(body, ephemeral=True, **self._kw())

    async def refuse(self, interaction: discord.Interaction, error: str, retry: Callable[[discord.Interaction], Awaitable[None]] | None = None, retry_label: str = "Fix this") -> None:
        """A validation refusal: say what is wrong, keep the draft, and offer to go back to the step that caused it."""
        items = [self.button(retry_label, retry, discord.ButtonStyle.primary)] if retry else []
        items.append(self.button("Cancel", self.cancel, discord.ButtonStyle.secondary))
        await self.show(interaction, f"❌ {error}", *items)

    async def cancel(self, interaction: discord.Interaction) -> None:
        await self.finish(interaction, "Cancelled — nothing was changed.")

    async def on_timeout(self) -> None:
        from .pending_views import untrack

        untrack(f"wiz:{id(self)}")
        if self._closed or not self._last:
            return
        try:  # nobody pressed in time: the screen goes (it was private); words only when Discord won't delete it
            await self._last.delete_original_response()
        except Exception:  # noqa: BLE001
            try:
                await self._last.edit_original_response(content=self._body(TIMED_OUT), embed=None, view=None)
            except discord.HTTPException:
                pass

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item) -> None:
        log.exception("wizard %s failed", self.title, exc_info=error)
        from .configops import user_error

        text = f"❌ {user_error(error)}"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except discord.HTTPException:
            pass

    # ---- building blocks (callbacks are bound here, so a screen is a short list of these)
    def button(self, label: str, on_press: Callable[[discord.Interaction], Awaitable[None]], style: discord.ButtonStyle = discord.ButtonStyle.secondary,
               *, disabled: bool = False, emoji: str | None = None) -> discord.ui.Button:
        b = discord.ui.Button(label=button_label(label)[:MAX_BUTTON], style=style, disabled=disabled, emoji=emoji)
        b.callback = on_press  # type: ignore[method-assign]
        return b

    def select(self, placeholder: str, opts: Sequence[Opt], on_pick: Callable[[discord.Interaction, list[str]], Awaitable[None]],
               *, min_values: int = 1, max_values: int = 1) -> discord.ui.Select:
        opts = list(opts)[:MAX_OPTIONS]
        s = discord.ui.Select(placeholder=placeholder[:150], options=[o.option() for o in opts] or [discord.SelectOption(label="Nothing to pick", value="-")],
                              min_values=min(min_values, len(opts) or 1), max_values=min(max_values, len(opts) or 1), disabled=not opts)

        async def cb(interaction: discord.Interaction) -> None:
            await on_pick(interaction, list(s.values))
        s.callback = cb  # type: ignore[method-assign]
        return s

    def members(self, placeholder: str, on_pick: Callable[[discord.Interaction, list[discord.abc.User]], Awaitable[None]], *, max_values: int = 1) -> discord.ui.UserSelect:
        """Discord's own member picker: searchable over the whole server, no 25-option ceiling, no names to spell."""
        s = discord.ui.UserSelect(placeholder=placeholder[:150], min_values=1, max_values=max_values)

        async def cb(interaction: discord.Interaction) -> None:
            await on_pick(interaction, list(s.values))
        s.callback = cb  # type: ignore[method-assign]
        return s

    async def open_form(self, interaction: discord.Interaction, form: Form) -> None:
        """Open a modal. Only from a button, a select or a command — never as the answer to another modal."""
        self._last = interaction
        await interaction.response.send_modal(form)

    # ---- the ONE confirm screen (dual interfaces §2.3)
    async def decide(self, interaction: discord.Interaction, text: str, *, do: Callable[[discord.Interaction, str | None], Awaitable[None]],
                     do_label: str, note: Field | dict | None = None, danger: bool = False, back_label: str = "Back",
                     extra: Sequence[discord.ui.Item] = (), hint: str | None = None) -> None:
        """The consequence, then `[<verb>]` `[<verb> with a note]` `[Back]` — `do_label` is the action's verb, required. `text` is the consequence sentence(s) from
        code (consequences.consequence, news.consequence) — never composed here. `do(interaction, note)` is the write:
        this screen has already acknowledged the press (`working`) before calling it, so `do` may run a solver or a DM
        fan-out and ends with `finish` (or `refuse`). `note`: a Field (prose only — a TextInput never parses) or
        {label, max_length, description}: the note button opens a one-field Form whose Submit IS the write (a modal is
        the only place a text box lives). Owner-only presses and the guard are re-checked on every press (the View's
        interaction_check) and again on the note's submit (a Modal has no interaction_check). `extra`: buttons that read
        more before deciding (the lock's Preview lock) — they sit between the write and Back and never write. `hint`: one
        small line under the consequence (what the thing is for), never part of the confirm sentences. A verb ending in
        "…" is taken once without it, so the note button never reads "Move… with a note"."""
        do_label = button_label(do_label)
        field = note if isinstance(note, Field) else (Field("note", str(note.get("label") or "Note"), required=False, paragraph=True,
                                                            max_length=int(note.get("max_length") or 400), description=note.get("description"),
                                                            placeholder=note.get("placeholder")) if note else None)
        style = discord.ButtonStyle.danger if danger else discord.ButtonStyle.success

        async def run(i: discord.Interaction, value: str | None) -> None:
            await self.working(i)
            await do(i, (value or "").strip() or None)

        async def plain(i: discord.Interaction) -> None:
            await run(i, None)

        async def submitted(si: discord.Interaction, values: dict[str, str]) -> None:
            if si.user.id != self.owner_id:
                await si.response.send_message("This belongs to someone else's wizard.", ephemeral=True)
                return
            why = await self.guard(si) if self.guard else None
            if why:
                await self.finish(si, why)
                return
            await run(si, values.get(field.key) if field else None)

        async def with_note(i: discord.Interaction) -> None:
            await self.open_form(i, Form(f"{do_label} with a note"[:MAX_TITLE], [field], submitted))

        async def back(i: discord.Interaction) -> None:
            await self.finish(i, "Nothing was changed.")

        items = [self.button(do_label, plain, style)]
        if field is not None:
            items.append(self.button(f"{do_label} with a note", with_note, discord.ButtonStyle.secondary))
        items += list(extra)
        items.append(self.button(back_label, back, discord.ButtonStyle.secondary))
        await self.show(interaction, f"{text}\n-# {hint}" if hint else text, *items)

    async def decide_box(self, interaction: discord.Interaction, box: dict, *,
                         do: Callable[[discord.Interaction, dict[str, str]], Awaitable[None]],
                         refresh: Callable[[], dict | Awaitable[dict]] | None = None, note: Sequence[Field] = (),
                         extra: Sequence[discord.ui.Item] = (), back: Callable[[discord.Interaction], Awaitable[None]] | None = None,
                         hint: str | None = None, changed: bool = False, embed: discord.Embed | None = None,
                         refused: Sequence[discord.ui.Item] = (), above: Sequence[discord.ui.Item] = (),
                         redraw: Callable[[discord.Interaction, dict], Awaitable[None]] | None = None) -> None:
        """The server's box (consequences.box) on one screen — the same box the site prints (§7b). The text is
        `box_text(box)` in place of the wizard's own title. Buttons: the box's verb (red iff `danger`), `<verb> with a
        note` when `note` (a Form of those Fields whose Submit is the write), `extra` (reads only), then Back (`back`, or
        "Nothing was changed."). A refusal box (verb None) is its sentence and Back alone. At the verb's press and at the
        note's submit `refresh()` builds the box again: another `fp` is shown again under CONFIRM_WORDS["changed"] and
        nothing is written; a refusal is shown as one, and a `refresh()` that raises RegistryError is shown as its refusal
        box (consequences.refusal_box_for: its sentence, Back alone, nothing written). Otherwise `working`, then
        `do(interaction, values)` (`{}` for a plain press). `refresh` must not solve; a sync one runs inside Discord's 3
        seconds, an awaitable one (a thread) after `working` has answered the press. A verb ending in "…" is taken once without it.
        `embed`: shown under the box on this screen only (the lock's preview roster); a box shown again goes without it.
        `refused`: buttons a refusal box keeps before Back (the lock's empty board keeps Lock and auto-fill). `above`: the
        box's own field, drawn above its buttons and only when it has a verb (Post board's channel select: a pick shows
        the screen again, nothing written). `redraw(interaction, fresh)`: a box that changed is drawn by the caller, so a
        screen whose fields come from the box (Post board's picker and Remove) is rebuilt from what is true now."""
        verb = box.get("verb")
        if verb is not None and verb != button_label(verb):
            box = {**box, "verb": button_label(verb)}
            verb = box["verb"]
        note = list(note)
        again = dict(do=do, refresh=refresh, note=note, extra=extra, back=back, hint=hint, refused=refused, above=above, redraw=redraw)

        async def go(i: discord.Interaction, values: dict[str, str]) -> None:
            worked = False
            if refresh is not None:
                try:
                    fresh = refresh()
                    if inspect.isawaitable(fresh):  # a slow check (a thread): the press is answered first
                        await self.working(i)
                        worked = True
                        fresh = await fresh
                except RegistryError as e:
                    from .consequences import refusal_box_for  # consequences → raidcycle; imported where it is needed
                    fresh = refusal_box_for(str(e))
                if fresh.get("fp") != box.get("fp"):
                    if redraw is not None:
                        await redraw(i, fresh)
                        return
                    await self.decide_box(i, fresh, changed=fresh.get("verb") is not None, **again)
                    return
            if not worked:
                await self.working(i)
            await do(i, values)

        async def plain(i: discord.Interaction) -> None:
            await go(i, {})

        async def submitted(si: discord.Interaction, values: dict[str, str]) -> None:
            if si.user.id != self.owner_id:
                await si.response.send_message("This belongs to someone else's wizard.", ephemeral=True)
                return
            why = await self.guard(si) if self.guard else None
            if why:
                await self.finish(si, why)
                return
            await go(si, values)

        async def with_note(i: discord.Interaction) -> None:
            await self.open_form(i, Form(f"{verb} with a note"[:MAX_TITLE], note, submitted))

        async def nothing(i: discord.Interaction) -> None:
            await self.finish(i, "Nothing was changed.")

        items: list[discord.ui.Item] = list(above) if verb is not None else []
        if verb is not None:
            style = discord.ButtonStyle.danger if box.get("danger") else discord.ButtonStyle.success
            items.append(self.button(verb, plain, style))
            if note:
                items.append(self.button(f"{verb} with a note", with_note, discord.ButtonStyle.secondary))
            items += list(extra)
        else:
            items += list(refused)
        items.append(self.button(CONFIRM_WORDS["back"], back or nothing, discord.ButtonStyle.secondary))
        text = box_text(box, changed=changed)
        heading, self.heading = self.heading, False  # one heading: the box's title, never the wizard's too
        try:
            await self.show(interaction, f"{text}\n-# {hint}" if hint else text, *items, embed=embed)
        finally:
            self.heading = heading


# ---------------------------------------------------------------- dates and times (never typed)

def resolve_local(naive: datetime, tz: ZoneInfo) -> tuple[datetime, str]:
    """A wall-clock time in the guild's zone → the real instant. `datetime(..., tzinfo=tz)` is wrong twice a year:
    on the spring-forward night 2:30 AM does not exist (it silently becomes 3:30), and on the fall-back night 1:30 AM
    happens twice. Returns the instant and a note ("", "gap", "ambiguous") the confirm screen explains."""
    naive = naive.replace(tzinfo=None)
    a, b = naive.replace(tzinfo=tz, fold=0), naive.replace(tzinfo=tz, fold=1)
    if a.utcoffset() != b.utcoffset():
        if a.timestamp() > b.timestamp():  # the gap: this wall time never happens; move past it
            return (naive + timedelta(hours=1)).replace(tzinfo=tz), "gap"
        return a, "ambiguous"  # the overlap: take the first pass
    return a, ""


def when_note(note: str, dt: datetime) -> str:
    if note == "gap":
        return f"-# That time doesn't exist that night because the clocks go forward. Using {clock12(dt)}."
    if note == "ambiguous":
        return f"-# {clock12(dt)} happens twice that night because the clocks go back. Using the first."
    return ""


def clock12(dt: datetime) -> str:
    """The time of day alone ('7:30 PM'), for a line that already names the day."""
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def fmt12(dt: datetime, fmt: str = CLOCK12) -> str:
    """THE 12-hour formatter for a datetime in its OWN zone ('Tue 22 Sep 7:30 PM', leading zero stripped) — the one
    implementation behind every place that is not `Registry.local12` (which converts to the guild zone first):
    raid_views.clock12, flows_config.fmt12, agents.clock12. Never `%H:%M` where a person reads."""
    from .constants import fmt12 as _fmt12

    return _fmt12(dt, fmt)


def day_opts(reg: Registry, start: date, n: int = MAX_OPTIONS, *, default: date | None = None, note: Callable[[date], str | None] | None = None,
             later: bool = False) -> list[Opt]:
    """`n` days from `start` ('Today · Tue 22 Sep', 'Tomorrow · Wed 23 Sep', 'Thu 24 Sep'); with `later`, the last
    option is 'Later than this…' so a date past the window is reached by a narrowing step, never by typing."""
    today = reg.now_local().date()
    count = n - 1 if later else n
    out = []
    for i in range(count):
        d = start + timedelta(days=i)
        name = d.strftime("%a %d %b")
        if d == today:
            name = f"Today · {name}"
        elif d == today + timedelta(days=1):
            name = f"Tomorrow · {name}"
        out.append(Opt(d.isoformat(), name, note(d) if note else None, default=d == default))
    if later:
        out.append(Opt("later", "Later than this…", f"after {(start + timedelta(days=count - 1)).strftime('%a %d %b')}"))
    return out


def week_opts(reg: Registry, start: date, n: int = MAX_OPTIONS) -> list[Opt]:
    """Weeks from `start` (Monday-aligned) for picking a later window: 'Week of Mon 26 Oct'."""
    monday = start - timedelta(days=start.weekday())
    return [Opt((monday + timedelta(weeks=i)).isoformat(), f"Week of {(monday + timedelta(weeks=i)).strftime('%a %d %b')}") for i in range(n)]


def hour_opts(default: int | None = None) -> list[Opt]:
    """All 24 hours as a person says them: 12 AM … 11 PM. Never 19:00."""
    return [Opt(str(h), f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}", default=h == default) for h in range(24)]


def minute_opts(step: int = 5, default: int | None = 0) -> list[Opt]:
    """Minutes at `step`, the quarter hours first (the ones people pick)."""
    quarters = [0, 15, 30, 45]
    rest = [m for m in range(0, 60, step) if m not in quarters]
    return [Opt(str(m), f":{m:02d}", default=m == default) for m in quarters + rest][:MAX_OPTIONS]


from .presets import DURATIONS  # noqa: E402 — one table for the wizard and the web's absence modals (/api/meta durations)


def duration_opts(upto: int = MAX_ABSENCE_DAYS, default: int = 1) -> list[Opt]:
    """How long, independent of the start (a second date select can't depend on the first inside one modal), so an end
    before the start or past the cap is impossible to pick. Days are counted inclusive of the first."""
    out = [(d, name) for d, name in DURATIONS if d <= upto + 1]
    return [Opt(str(d), name, "the most we take" if d == out[-1][0] else None, default=d == default) for d, name in out]


def span_end(start: date, days: int) -> date:
    return start + timedelta(days=max(1, days) - 1)


def when_fields(reg: Registry, *, day0: date, default: datetime | None = None, later: bool = True, day_note: Callable[[date], str | None] | None = None,
                step: int = 5, first: str = FIRST_START) -> list[Field]:
    """The three selects that pick a start: which day, the hour (its label names the guild's zone), the minutes. `default`
    preselects the usual time, else `first`."""
    tzname = reg.config.timezone
    hour, minute = (default.hour, default.minute) if default else (int(x) for x in first.split(":"))
    return [
        Field("day", "Which day?", day_opts(reg, day0, default=default.date() if default else None, note=day_note, later=later), description=f"days in {tzname}"),
        Field("hour", f"Start time: hour ({reg.zone_words})", hour_opts(hour), description="guild time, 12-hour clock"),
        Field("minute", "Minutes", minute_opts(step, minute)),
    ]


def combine_when(reg: Registry, values: dict[str, str]) -> tuple[datetime, str]:
    """The picked day + hour + minutes → an aware instant in the guild's zone, and the DST note for the confirm screen."""
    d = date.fromisoformat(values["day"])
    naive = datetime(d.year, d.month, d.day, int(values.get("hour") or 0), int(values.get("minute") or 0))
    return resolve_local(naive, reg.tz)


def both_clocks(reg: Registry, dt: datetime) -> str:
    """Guild time spelled out, plus a Discord stamp that renders in the reader's own zone — a wrong day, year or DST
    edge shows up here before anything is saved."""
    return f"**{reg.local12(dt)}** guild time · <t:{int(dt.timestamp())}:f> your time"


# ---------------------------------------------------------------- offline checks (scripts/check_commands.py)

def lint(obj: discord.ui.View | discord.ui.Modal) -> list[str]:
    """What the Discord API would refuse, checked without Discord: ≤5 modal items; nothing but Labels in a modal (a
    Button there builds fine locally and is rejected); no Label in a View; ≤25 options per select; Discord's text limits."""
    errs: list[str] = []
    is_modal = isinstance(obj, discord.ui.Modal)
    kids = list(obj.children)
    if is_modal:
        if len(obj.title or "") > MAX_TITLE:
            errs.append(f"modal title over {MAX_TITLE}: {obj.title!r}")
        if len(kids) > MAX_MODAL_ITEMS:
            errs.append(f"modal has {len(kids)} items (max {MAX_MODAL_ITEMS})")
    for it in obj.walk_children() if hasattr(obj, "walk_children") else kids:
        it = getattr(it, "item", it)  # a DynamicItem (a persistent card button) wraps the Button it renders
        if is_modal and isinstance(it, discord.ui.Button):
            errs.append("a Button inside a modal (the API rejects it)")
        if not is_modal and isinstance(it, discord.ui.Label):
            errs.append("a Label inside a view (labels are modal-only)")
        if isinstance(it, discord.ui.Label):
            if len(it.text) > MAX_LABEL:
                errs.append(f"label over {MAX_LABEL}: {it.text!r}")
            if it.description and len(it.description) > MAX_DESCRIPTION:
                errs.append(f"label description over {MAX_DESCRIPTION}: {it.description!r}")
        if isinstance(it, discord.ui.Select):
            if len(it.options) > MAX_OPTIONS:
                errs.append(f"select {it.placeholder!r} has {len(it.options)} options (max {MAX_OPTIONS})")
            for o in it.options:
                if len(o.label) > 100 or len(o.value) > 100 or (o.description and len(o.description) > 100):
                    errs.append(f"select option too long: {o.label!r}")
        if isinstance(it, discord.ui.Button) and it.label and len(it.label) > MAX_BUTTON:
            errs.append(f"button label over {MAX_BUTTON}: {it.label!r}")
        if isinstance(it, discord.ui.Button) and it.label and it.label.endswith(ELLIPSES):
            errs.append(f"button label ends in an ellipsis: {it.label!r}")
        cid = getattr(it, "custom_id", None)
        if isinstance(cid, str) and len(cid) > 100:
            errs.append(f"custom_id over 100: {cid!r}")
    if not is_modal:
        selects = sum(1 for it in kids if isinstance(it, discord.ui.Select | discord.ui.UserSelect | discord.ui.RoleSelect | discord.ui.ChannelSelect | discord.ui.MentionableSelect))
        buttons = sum(1 for it in kids if isinstance(it, discord.ui.Button))
        if selects + -(-buttons // 5) > 5:
            errs.append(f"view needs {selects + -(-buttons // 5)} rows (max 5)")
    return errs


# ---------------------------------------------------------------- flows registry
Flow = Callable[..., Awaitable[None]]
FLOWS: dict[str, Flow] = {}


def flow(name: str) -> Callable[[Flow], Flow]:
    """Register a flow's entry point: `async def open_x(interaction, reg, **seed)`. The slash command and any card
    button both call FLOWS[name], so there is exactly one implementation of each flow."""
    def deco(fn: Flow) -> Flow:
        FLOWS[name] = fn
        return fn
    return deco


__all__ = ["Opt", "Field", "Form", "Wizard", "FLOWS", "flow", "resolve_local", "when_note", "clock12", "fmt12", "day_opts", "week_opts", "hour_opts",
           "minute_opts", "duration_opts", "span_end", "when_fields", "combine_when", "both_clocks", "lint", "DURATIONS", "Flow"]
