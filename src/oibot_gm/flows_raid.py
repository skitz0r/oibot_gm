"""The /raid wizards: `/raid open` (a shortlist of the raid's next runs, or a day · hour · minutes picker — never a typed
time), `/raid set` (the character is picked, not spelled), and the run-scoped commands (sheet, health, lock, loot,
cancel, out, fill), which keep working with no arguments: the run picker appears only when more than one run is live.
`/raid out` and `/raid cancel` take their note / reason in a small modal instead of a one-line slash option.

Every body here is the old slash-command body (raid_commands.py) with the same bot calls, replies and officer checks;
only the way it answers changed, so it works from the slash command and from a select on the wizard message alike."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta

import discord

from . import configops, event_view
from . import consequences as cq
from . import raidcycle as rc
from .wizard import linked
from . import wizard_opts as wo
from .consequences import before_first_open_sentence, later_places_sentence
from .constants import FIRST_START, PAGE_WORDS, switch_words
from .guild_routing import in_server_channel
from .flows_lineup import LineupBlock
from .raid_buttons import RUN_WORDS
from .raid_views import health_layout, health_locked_brief, raid_name, run_label, run_title, sheet_state
from .registry import ADHOC_SCHEDULE, ADHOC_SCHEDULE_NAME, MAX_SCHEDULE_ROSTERS, Registry, RegistryError, schedule_class
from .wizard import (
    MAX_OPTIONS,
    Field,
    Form,
    Opt,
    Wizard,
    both_clocks,
    combine_when,
    flow,
    week_opts,
    when_fields,
    when_note,
)

LIVE = ("open", "locked")
ADD_SCHEDULE = "Add a schedule"  # /raid open with no night to open: the schedule wizard on that raid
WHAT_THIS_MAKES = PAGE_WORDS["what_this_makes"]  # the one-off's confirmation heading: the New event page's section title
POSTED_HERE = "No signup channel is set, so the sheet was posted in this channel."
OTHER_STARTS = 22  # the shortlist's select: the other upcoming runs (the first one is the primary button)


# ---------------------------------------------------------------- shared

def officer_guard(reg: Registry) -> Callable[[discord.Interaction], Awaitable[str | None]]:
    async def still_officer(i: discord.Interaction) -> str | None:
        from .discord_registry import is_officer

        return None if is_officer(i, reg) else "Officers only."
    return still_officer


async def officer_only(interaction: discord.Interaction, reg: Registry) -> bool:
    """The entry check every officer flow makes before it shows anything (the guard re-checks at every press)."""
    from .discord_registry import is_officer

    if is_officer(interaction, reg):
        return True
    await interaction.response.send_message("Officers only.", ephemeral=True)
    return False


def run_team(reg: Registry, ev: rc.RaidEvent) -> dict:
    """What the old `current_event` handed the bodies: the run's roster dict, or a bare stand-in."""
    return reg.config.roster(ev.team) or {"key": ev.team, "size": 20}


def is_command(i: discord.Interaction) -> bool:
    """The slash command itself, not yet answered — the bodies that used to answer with a public or layout message
    keep doing exactly that there."""
    return i.type == discord.InteractionType.application_command and not i.response.is_done()


def when_relative(reg: Registry, dt: datetime) -> str:
    days = (dt.astimezone(reg.tz).date() - reg.now_local().date()).days
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


Body = Callable[[discord.Interaction, Wizard, rc.RaidStore, "rc.RaidEvent | None"], Awaitable[None]]


async def with_run(interaction: discord.Interaction, reg: Registry, *, title: str, then: Body, states: tuple[str, ...] = LIVE,
                   officer: bool = False, prefer: Callable[[rc.RaidEvent], bool] | None = None) -> None:
    """Resolve the run a run-scoped command is about, then call `then(interaction, wizard, rs, ev)`.

    One candidate (live, in `states`, narrowed by `prefer` when that leaves any) → straight to the body: the command
    stays zero-argument on a one-run night. Several → one select of them. None in `states` → the body gets the first
    live run (or None) so it says what the old command said ("No open sheet to lock.", "Lock the roster first")."""
    rs = interaction.client.raids.store(reg)
    wiz = Wizard(reg, interaction.user.id, title=title, guard=officer_guard(reg) if officer else None)
    live = rs.live()
    cands = [ev for ev in live if sheet_state(ev) in states]
    if prefer:
        cands = [ev for ev in cands if prefer(ev)] or cands
    if len(cands) <= 1:
        await then(interaction, wiz, rs, cands[0] if cands else (live[0] if live else None))
        return
    teams = {ev.team for ev in cands}
    opts = [o for o in wo.live_runs(reg, rs, states=states) if o.value in teams]

    async def picked(i: discord.Interaction, values: list[str]) -> None:
        await then(i, wiz, rs, rs.for_team(values[0]))  # re-read: the run may have closed since the list was drawn

    await wiz.show(interaction, "Which event?", wiz.select("Pick the event", opts, picked), wiz.button("Cancel", wiz.cancel))


# ---------------------------------------------------------------- /raid open

# a one-off's Auto Lock pick (issue 14): value → (auto_lock, auto_lock_fill); Off keeps the auto-fill as it was asked (On)
AUTO_LOCK_PICKS = {"fill": (True, True), "board": (True, False), "off": (False, True)}


def auto_lock_pick(auto: bool, fill: bool) -> list:
    """The one-off screen's Auto Lock select, in the editors' words: 'Auto Lock: On · Auto-fill on Auto Lock: On' …"""
    F, w = PAGE_WORDS["schedule_fields"], switch_words
    now = "fill" if auto and fill else "board" if auto else "off"
    return [Opt(k, f"{F['auto_lock']}: {w('auto_lock', a)}" + (f" · {F['auto_lock_fill']}: {w('auto_lock_fill', f)}" if a else ""),
                default=k == now) for k, (a, f) in AUTO_LOCK_PICKS.items()]


class OpenWizard(Wizard, LineupBlock):
    """Raid → Next run · Another upcoming run (a select of the other upcoming runs of every recurring schedule) ·
    Ad hoc run (a pickup template, or a one-off — then day · hour · minute selects; roster redesign §5).
    A schedule's night (Next, another upcoming one, or a one-off minute rc.which_run calls scheduled) prints the
    server's box 11 (consequences.open_box_for — the site's open routes print the same). A one-off (ADHOC_SCHEDULE)
    builds its lineup on flows_lineup.LineupBlock, then Locks and Rosters beside "What this makes"
    (event_view.new_event_view), which is its confirmation, as on the site. A pickup template keeps its own confirm.
    With no signup channel, asked in a server channel (`draft["here"]`), every path says the sheet posts here and
    posts it there once opened."""

    def __init__(self, reg: Registry, rs, owner_id: int):
        super().__init__(reg, owner_id, title="Open an event", guard=officer_guard(reg))
        self.rs = rs
        self.draft = {"raid": None, "start": None, "note": "", "day0": reg.now_local().date(), "schedule": None,
                      "lock": event_view.NEW_EVENT_LOCKS[0], "here": False, "auto_lock": True, "auto_lock_fill": False,
                      "channels": {}}  # a one-off's own channels (the Channels step, skippable): {field: id as text}
        self.lineup: list[dict] = []
        self.lineup_page = 0

    @property
    def rid(self) -> str:
        return self.draft["raid"]

    def name(self) -> str:
        return self.reg.raid_def(self.rid).get("name", self.rid)

    def upcoming(self) -> list[tuple[dict, datetime]]:
        """(schedule, start) for every active schedule, soonest first: the next OPEN_HORIZON_DAYS, and each schedule's next
        UPCOMING_PER_SCHEDULE nights however far ahead (the Events page's Coming up), since any of them opens now."""
        now = self.reg.now_local()
        out = list(rc.upcoming(self.reg, self.rid, now, 24 * rc.OPEN_HORIZON_DAYS))
        have = {(s["id"], t) for s, t in out}
        for s in self.reg.schedules(self.rid):
            if s.get("kind") == "pickup" or not s.get("active", True):
                continue
            out += [(s, t) for t in rc.next_runs_of(self.reg, self.rid, s, rc.UPCOMING_PER_SCHEDULE, now) if (s["id"], t) not in have]
        return sorted(out, key=lambda x: (x[1], x[0]["id"]))

    def starts(self) -> list[datetime]:
        return [t for _s, t in self.upcoming()]

    def templates(self) -> list[dict]:
        return [s for s in self.reg.schedules(self.rid) if s["kind"] == "pickup" and s.get("active", True)]

    def many(self) -> bool:
        """More than one schedule to tell apart: runs are then labelled with their schedule's name."""
        return len([s for s in self.reg.schedules(self.rid) if s["kind"] != "pickup"]) > 1

    def sched_name(self, sid: str | None) -> str:
        if sid == ADHOC_SCHEDULE:
            return ADHOC_SCHEDULE_NAME
        s = next((x for x in self.reg.schedules(self.rid) if x["id"] == sid), None)
        return (s or {}).get("name") or ""

    def template_buttons(self) -> list[discord.ui.Item]:
        """Up to three pickup templates as buttons; more than three become ONE select (design B4: a screen holds five
        rows, and a button per template would push One-off / Back off it)."""
        tpls = self.templates()
        if len(tpls) > 3:
            async def picked(interaction: discord.Interaction, values: list[str]) -> None:
                await self._template(values[0])(interaction)
            return [self.select("Pick the schedule", [Opt(s["id"], s["name"], "pick a day and time next") for s in tpls], picked)]
        return [self.button(f"Pick a time for {s['name']}", self._template(s["id"])) for s in tpls]

    def is_adhoc(self, sid: str | None) -> bool:
        if sid == ADHOC_SCHEDULE:
            return True
        s = next((x for x in self.reg.schedules(self.rid) if x["id"] == sid), None)
        return bool(s) and schedule_class(s["kind"]) == "adhoc"

    def _template(self, sid: str):
        async def go(interaction: discord.Interaction) -> None:
            self.draft["schedule"] = sid
            await self.open_form(interaction, self.when_form())
        return go

    async def start(self, interaction: discord.Interaction) -> None:
        self.draft["here"] = in_server_channel(interaction.channel)
        opts = wo.raids(self.reg)
        if len(opts) == 1:
            self.draft["raid"] = opts[0].value
            await self.shortlist(interaction)
            return
        await self.show(interaction, "Which raid?", self.select("Pick the raid", opts, self.raid_picked), self.button("Cancel", self.cancel))

    async def raid_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["raid"] = values[0]
        await self.shortlist(interaction)

    # ---- layer 1: Next run · Another upcoming run · Ad hoc run
    async def shortlist(self, interaction: discord.Interaction) -> None:
        ups = self.upcoming()
        self.draft["day0"] = self.reg.now_local().date()
        self.draft["schedule"], self.draft["matched"] = None, None
        many = self.many()
        if not ups:
            await self.show(interaction, f"**{self.name()}** {self.no_slot_reason()}\n"
                            "-# Add a schedule for it, or open a one-off event at a day and time you pick.",
                            self.button(ADD_SCHEDULE, self.to_schedules, discord.ButtonStyle.primary),
                            self.button("One-off event", self.adhoc),
                            self.button("Cancel", self.cancel))
            return
        s0, t0 = ups[0]
        items: list[discord.ui.Item] = [self.button(f"Next event: {self.reg.local12(t0)}" + (f" · {s0['name']}" if many else ""), self.next_picked, discord.ButtonStyle.primary)]
        if len(ups) > 1:
            items.append(self.button("Another upcoming event", self.another))
        items += [self.button("One-off event", self.adhoc), self.button("Cancel", self.cancel)]
        await self.show(interaction, f"**{self.name()}**, which event?", *items)

    async def another(self, interaction: discord.Interaction) -> None:
        """The other upcoming runs of every recurring schedule (the value names the schedule).
        More than OTHER_STARTS of them page BY WEEK (design B4): one week per screen with ← Earlier week / Later week →,
        so a busy raid's runs past the first 22 are reachable without typing a date."""
        ups = self.upcoming()
        others = ups[1:]
        if not others:
            await self.shortlist(interaction)
            return
        many = self.many()
        page_btns: list[discord.ui.Item] = []
        head = f"**{self.name()}**, which upcoming event?"
        if len(others) > OTHER_STARTS:
            tz = self.reg.tz
            weeks = sorted({(t.astimezone(tz).date() - timedelta(days=t.astimezone(tz).weekday())) for _s, t in others})
            page = max(0, min(int(self.draft.get("week_page") or 0), len(weeks) - 1))
            self.draft["week_page"] = page
            monday = weeks[page]
            others = [(s, t) for s, t in others if monday <= t.astimezone(tz).date() < monday + timedelta(days=7)][:OTHER_STARTS]
            head += f"\n-# Week of {monday.strftime('%a %d %b')} ({page + 1} of {len(weeks)})"
            page_btns = [self.button("← Earlier week", self._week_page(page - 1), disabled=page == 0),
                         self.button("Later week →", self._week_page(page + 1), disabled=page >= len(weeks) - 1)]
        else:
            others = others[:OTHER_STARTS]
        opts = [Opt(f"{t.isoformat()}|{s['id']}", self.reg.pick12(t), (f"{s['name']} · " if many else "") + when_relative(self.reg, t)) for s, t in others]
        await self.show(interaction, head, self.select("Pick the event", opts, self.start_picked), *page_btns,
                        self.button("Back", self.shortlist), self.button("Cancel", self.cancel))

    def _week_page(self, page: int):
        async def go(interaction: discord.Interaction) -> None:
            self.draft["week_page"] = page
            await self.another(interaction)
        return go

    async def adhoc(self, interaction: discord.Interaction) -> None:
        """An ad hoc run: one of the raid's pickup templates (its own settings) or a one-off; both then pick a day and time."""
        if not self.templates():
            await self.open_when(interaction)
            return
        await self.show(interaction, f"**{self.name()}** · a one-off event: {rc.FIRST_COME}, nobody expected, no reminder. From a schedule an officer opens, or its own settings?",
                        *self.template_buttons(), self.button("Pick my own day and time", self.open_when),
                        self.button("Back", self.shortlist), self.button("Cancel", self.cancel))

    def no_slot_reason(self) -> str:
        """Why the raid offers no night to open, after its name: no schedule yet, else its first opening (no horizon)."""
        if not [s for s in self.reg.schedules(self.rid) if s["kind"] != "pickup" and s.get("active", True)]:
            return "has no schedule yet." + (" Its on-demand schedules open at a time you pick." if self.templates() else "")
        fo = self.reg.first_open(self.rid)
        if fo is not None:
            return f"first opens {self.reg.local12(fo)}, and no schedule of it has a night after that yet."
        return "has no coming night on its schedules."

    async def to_schedules(self, interaction: discord.Interaction) -> None:
        """No night to open: the schedule wizard (flow `schedule`) on this raid takes over the screen; its Back comes back
        here, to this raid's choices (a schedule added meanwhile shows its nights)."""
        from .wizard import FLOWS

        reg, rs, draft = self.reg, self.rs, dict(self.draft)

        async def back(it: discord.Interaction, message_id: int | None) -> None:
            w = OpenWizard(reg, rs, it.user.id)
            w.draft.update(draft)
            w.message_id = message_id
            await w.shortlist(it)
        self._closed = True
        self.stop()
        await FLOWS["schedule"](interaction, self.reg, raid=self.rid, message_id=self.message_id, back=back)

    async def next_picked(self, interaction: discord.Interaction) -> None:
        ups = self.upcoming()
        if not ups:
            await self.shortlist(interaction)
            return
        self.draft["start"], self.draft["note"], self.draft["schedule"] = ups[0][1], "", ups[0][0]["id"]
        await self.night(interaction)

    async def start_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        iso, _, sid = values[0].partition("|")
        self.draft["start"], self.draft["note"], self.draft["schedule"] = datetime.fromisoformat(iso), "", sid or None
        await self.night(interaction)

    # ---- layer 2: day · hour · minutes
    def when_form(self) -> Form:
        starts = self.starts()
        usual = starts[0] if starts else None
        tpl = self.draft.get("schedule")
        if usual and tpl == ADHOC_SCHEDULE:  # a one-off starts at its own time, never at a schedule's
            h, m = (int(x) for x in FIRST_START.split(":"))
            usual = usual.astimezone(self.reg.tz).replace(hour=h, minute=m)
        title = f"Open {self.sched_name(tpl) or self.name()}" if tpl and tpl != ADHOC_SCHEDULE else f"Open {self.name()}"
        return Form(title, when_fields(self.reg, day0=self.draft["day0"], default=usual, day_note=self._day_note, step=15), self.when_submitted)

    def _day_note(self, day: date) -> str | None:
        hits = [t for t in self.starts() if t.astimezone(self.reg.tz).date() == day]
        return f"{self.name()} event time {self.reg.local12(hits[0], '%I:%M %p')}" if hits else None

    async def open_when(self, interaction: discord.Interaction) -> None:
        self.draft["schedule"] = ADHOC_SCHEDULE  # a one-off at a picked time: ad hoc (its own defaults, never the raid's run times)
        await self.open_form(interaction, self.when_form())

    async def when_submitted(self, interaction: discord.Interaction, v: dict[str, str]) -> None:
        if v.get("day") == "later":
            await self.show(interaction, "Which week?",
                            self.select("Pick the week", week_opts(self.reg, self.draft["day0"] + timedelta(days=MAX_OPTIONS - 1)), self.week_picked),
                            self.button("Cancel", self.cancel))
            return
        start, note = combine_when(self.reg, v)
        if start <= self.reg.now_local():
            await self.refuse(interaction, f"{self.reg.local12(start)} has already passed. Pick a later time.", self.open_when, "Pick again")
            return
        self.draft["start"], self.draft["note"], self.draft["matched"] = start, note, None
        if self.draft.get("schedule") == ADHOC_SCHEDULE:
            # a one-off at exactly an upcoming recurring run's minute IS that run (rc.which_run — the site's preview says
            # the same): opened as scheduled, with the raiders expected and its confirmations; once that night is open, a one-off
            # opens beside it instead (rc.open_beside's warning on its screen)
            w = rc.which_run(self.reg, self.rid, start, None)
            have = rc.find_run(self.reg, self.rs, self.rid, start, w["schedule"]) if w["kind"] == "scheduled" else None
            if w["kind"] == "scheduled" and (have is None or have.state in ("done", "cancelled")):
                self.draft["schedule"], self.draft["matched"] = w["schedule"], w["schedule_name"]
                await self.night(interaction)
                return
            self.lineup, self.lineup_page = [{"raid": self.rid, "rosters": 1}], 0
            await self.lineup_hub(interaction)
            return
        await self.confirm(interaction)  # a pickup template: its own settings, its own confirm

    async def week_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["day0"] = date.fromisoformat(values[0])
        await self.open_form(interaction, self.when_form())

    # ---- a schedule's night: box 11
    def night_box(self) -> dict:
        """Box 11 for the drafted night, built again at the press (rc.open_preview: no solve): a closed night, an event
        already open then or a past time is its refusal; a lead or lock that can't be read is OPEN_UNREAD."""
        p = rc.open_preview(self.reg, self.rs, self.rid, self.draft["start"].isoformat(), self.draft.get("schedule"))
        start = datetime.fromisoformat(p["start"])
        if p.get("refusal"):
            return cq.refusal_box_for(p["refusal"])
        if p.get("exists"):
            return cq.refusal_box_for(cq.already_open_sentence(self.reg, rc.find_run(self.reg, self.rs, self.rid, start, p.get("schedule"))))
        if p.get("past"):
            return cq.refusal_box_for(cq.new_event_past_sentence(self.reg, start))
        try:
            return cq.open_box_for(self.reg, self.rid, p, here=self.draft["here"])
        except (KeyError, TypeError, ValueError):
            return cq.refusal_box_for(cq.OPEN_UNREAD)

    async def night(self, interaction: discord.Interaction) -> None:
        try:
            box = self.night_box()
        except RegistryError as e:
            box = cq.refusal_box_for(str(e))
        matched = self.draft.get("matched")  # a one-off's minute that is this schedule's night: say it became that event
        await self.decide_box(interaction, box, do=self.open_night, refresh=self.night_box, back=self.shortlist,
                              hint=event_view.SCHEDULED_NIGHT.format(name=matched) if matched else None)

    async def open_night(self, interaction: discord.Interaction, _values: dict) -> None:
        try:
            ev = await interaction.client.open_run_and_post(self.reg, self.rs, self.rid, self.draft["start"], by=interaction.user.display_name,
                                                            schedule=self.draft.get("schedule") or None)
        except RegistryError as e:
            await self.finish(interaction, str(e))
            return
        await self.opened(interaction, ev)

    # ---- a one-off: its lineup (LineupBlock), then Locks and Rosters beside "What this makes"
    def lineup_start(self):
        return self.draft["start"]

    async def lineup_done(self, interaction: discord.Interaction) -> None:
        await self.one_off(interaction)

    def one_off_view(self) -> dict:
        """event_view.new_event_view over rc.open_preview for the drafted one-off (nothing written, no solve)."""
        later = [dict(e) for e in self.lineup[1:]]
        n = int(self.lineup[0].get("rosters") or 1)
        p = rc.open_preview(self.reg, self.rs, self.rid, self.draft["start"].isoformat(), ADHOC_SCHEDULE, lineup=later, first_rosters=n,
                            beside=True)  # a one-off built here is always a new event: beside one already there, with a warning
        if self.draft["channels"].get("sheet_channel"):  # its own sheet channel: it posts there
            p["channel"] = int(self.draft["channels"]["sheet_channel"])
        p["posts"] = "" if p.get("channel") else cq.no_channel_sentence(self.draft["here"])
        p["when_note"] = p.get("when_note") or rc.dst_words(self.reg, self.draft.get("note") or "", self.draft["start"])  # the picked wall time's
        return event_view.new_event_view(self.reg, self.rs, self.rid, p, n)

    async def one_off(self, interaction: discord.Interaction) -> None:
        try:
            view = self.one_off_view()
        except RegistryError as e:
            await self.decide_box(interaction, cq.refusal_box_for(str(e)), do=self.open_one_off, back=self.shortlist)
            return
        if view["refusal_box"] is not None:
            await self.decide_box(interaction, view["refusal_box"], do=self.open_one_off, back=self.shortlist)
            return
        lines = [f"**{WHAT_THIS_MAKES}**"] + [f"{f['label']}: {f['value']}" for f in view["facts"]] + [f"-# {n}" for n in view["notes"]]
        self.draft["warned"] = list(view.get("warnings") or [])  # what this screen said (press_open_one_off compares)
        lines += [f"⚠️ {linked(w)}" for w in self.draft["warned"]]  # a second event at that minute: the open goes ahead
        lines += [f"{i}. {e['name']} · {e['rosters']} roster{'s' if e['rosters'] != 1 else ''} · {e['time_words']}"
                  for i, e in enumerate(view["lineup"], 1)]
        from .flows_event import CHANNELS, channel_mention_words

        F = PAGE_WORDS["schedule_fields"]
        lines += [f"{F[f]}: {channel_mention_words(self.reg, f, self.draft['channels'][f])}" for f in CHANNELS if self.draft["channels"].get(f)]
        lock, k = self.draft["lock"], int(self.lineup[0].get("rosters") or 1)
        locks = [Opt(str(c["hours"]), c["words"], default=c["hours"] == lock) for c in event_view.lock_choices()]
        rosters = [Opt(str(r), f"{r} roster{'s' if r != 1 else ''}", default=r == k) for r in range(1, MAX_SCHEDULE_ROSTERS + 1)]

        async def set_lock(i: discord.Interaction, values: list[str]) -> None:
            self.draft["lock"] = int(values[0])
            await self.one_off(i)

        async def set_rosters(i: discord.Interaction, values: list[str]) -> None:
            self.lineup[0]["rosters"] = int(values[0])
            await self.one_off(i)

        # Auto Lock and its auto-fill (issue 14) as one pick: the auto-fill means nothing while Auto Lock is off
        auto = auto_lock_pick(self.draft["auto_lock"], self.draft["auto_lock_fill"])

        async def set_auto(i: discord.Interaction, values: list[str]) -> None:
            self.draft["auto_lock"], self.draft["auto_lock_fill"] = AUTO_LOCK_PICKS[values[0]]
            await self.one_off(i)

        await self.show(interaction, "\n".join(lines), self.select("Locks", locks, set_lock), self.select("Rosters", rosters, set_rosters),
                        self.select(PAGE_WORDS["schedule_fields"]["auto_lock"], auto, set_auto),
                        self.button("Open the sheet", self.press_open_one_off, discord.ButtonStyle.success),
                        self.button("Change", self.lineup_hub), self.button(PAGE_WORDS["channels"], self.one_off_channels),
                        self.button("Back", self.shortlist))

    async def one_off_channels(self, interaction: discord.Interaction, note: str = "") -> None:
        """The one-off's Channels step (skippable): pick the place, then Discord's own channel picker or the guild's."""
        from .flows_event import CHANNELS, channel_mention_words

        F = PAGE_WORDS["schedule_fields"]
        text = [f"**{PAGE_WORDS['channels']}**"] + ([note] if note else []) + [
            f"{F[f]}: {channel_mention_words(self.reg, f, self.draft['channels'].get(f))}" for f in CHANNELS]

        async def picked(i: discord.Interaction, values: list[str]) -> None:
            await self.one_off_channel(i, values[0])
        await self.show(interaction, "\n".join(text), self.select(PAGE_WORDS["channels"], [Opt(f, F[f]) for f in CHANNELS], picked),
                        self.button("Back", self.one_off))

    async def one_off_channel(self, interaction: discord.Interaction, f: str) -> None:
        from .flows_config import _text_channel_select
        from .flows_event import channel_mention_words, channel_pick_note

        F = PAGE_WORDS["schedule_fields"]
        cur = self.draft["channels"].get(f)

        async def picked(i: discord.Interaction, chans: list) -> None:
            cid = str(chans[0].id) if chans else None
            self.draft["channels"][f] = cid
            await self.one_off_channels(i, channel_pick_note(i.client, f, cid))

        async def cleared(i: discord.Interaction) -> None:
            self.draft["channels"].pop(f, None)
            await self.one_off_channels(i)
        await self.show(interaction, f"{F[f]}: {channel_mention_words(self.reg, f, cur)}\n-# {PAGE_WORDS['schedule_field_help'][f]}",
                        _text_channel_select("Pick the channel", picked), self.button("Use the guild's channel", cleared, disabled=not cur),
                        self.button("Back", self.one_off_channels))

    async def press_open_one_off(self, interaction: discord.Interaction) -> None:
        try:
            view = self.one_off_view()
        except RegistryError as e:
            view = {"refusal_box": cq.refusal_box_for(str(e))}
        if view["refusal_box"] is not None:  # something changed since the screen: its refusal, nothing written
            await self.decide_box(interaction, view["refusal_box"], do=self.open_one_off, back=self.shortlist)
            return
        if list(view.get("warnings") or []) != self.draft.get("warned", []):  # an event opened at that minute meanwhile:
            await self.one_off(interaction)  # the screen again with its warning, and Open waits for a second press
            return
        await self.working(interaction, "Opening…")
        await self.open_one_off(interaction, {})

    async def open_one_off(self, interaction: discord.Interaction, _values: dict) -> None:
        later = [dict(e) for e in self.lineup[1:]]
        try:
            ev = await interaction.client.open_run_and_post(self.reg, self.rs, self.rid, self.draft["start"], by=interaction.user.display_name,
                                                            schedule=ADHOC_SCHEDULE, lineup=later or None, lock_hours=float(self.draft["lock"]),
                                                            first_rosters=int(self.lineup[0].get("rosters") or 1),
                                                            auto_lock=self.draft["auto_lock"], auto_lock_fill=self.draft["auto_lock_fill"],
                                                            channels={k: v for k, v in self.draft["channels"].items() if v} or None, beside=True)
        except RegistryError as e:
            await self.finish(interaction, str(e))
            return
        await self.opened(interaction, ev)

    async def opened(self, interaction: discord.Interaction, ev: rc.RaidEvent) -> None:
        """The outcome of every open (box 11, a one-off, a pickup template): with no signup channel the sheet is posted
        where the command was asked, as the screen before said; from a DM it waits, as the box said."""
        extra = ""
        if not ev.message_id and self.draft["here"]:
            await interaction.client.post_sheet(self.reg, self.rs, ev, interaction.channel)
            extra = f"\n-# {POSTED_HERE}"
        where = f" in <#{ev.channel_id}>" if ev.channel_id else ""
        await self.finish(interaction, f"✅ Opened {run_label(self.reg, ev)}{where}{extra}")

    # ---- a pickup template: confirm and save
    def existing(self, start: datetime) -> rc.RaidEvent | None:
        """The run open_run would hand back for this start (rc.find_run: a schedule's occurrence, else a live one-off
        at that minute), if it is still live."""
        ev = rc.find_run(self.reg, self.rs, self.rid, start, self.draft.get("schedule"))
        return ev if ev and ev.state not in ("done", "cancelled") else None

    async def confirm(self, interaction: discord.Interaction) -> None:
        start = self.draft["start"]
        sid = self.draft.get("schedule")
        label = f"**{self.name()}**" + (f" · {self.sched_name(sid)}" if sid and (sid == ADHOC_SCHEDULE or self.many()) else "")
        lines = [f"Open {label} at {both_clocks(self.reg, start)}?"]
        if self.draft.get("matched"):
            lines.append(f"-# That time is the {self.draft['matched']} event. " + " ".join(rc.open_rules(self.reg, self.rid, sid, "scheduled")))
        if self.is_adhoc(sid):
            lines.append("-# " + " ".join(rc.open_rules(self.reg, self.rid, sid, "adhoc")))
        if sid:
            sd = self.reg.schedule_def(self.rid, sid)
            n = int(sd["schedule"].get("rosters") or 1)
            if n > 1:
                lines.append(f"-# It has {n} rosters of {sd.get('size', '?')}, so the sheet offers {n * int(sd.get('size') or 0)} seats.")
        lineup = (rc.schedule_lineup(self.rid, self.reg.schedule_def(self.rid, sid)["schedule"]) if sid and sid != rc.ADHOC_SCHEDULE
                  else [{"raid": self.rid, "rosters": 1}])
        if len(lineup) > 1:  # D2: the wizard shows a schedule's later raids; it sets none
            offsets = self.reg.lineup_offsets(lineup)
            lines.append("-# Then " + ", then ".join(f"{self.reg.follow_words(e)} at {self.reg.local12(rc.after_minutes(start, at), '%I:%M %p')}"
                                                     for e, at in zip(lineup[1:], offsets[1:])) + ", from the same signup.")
        if self.draft["note"]:
            lines.append(when_note(self.draft["note"], start))
        ev = self.existing(start)
        if ev:
            lines.append(f"-# An event for that time already exists and is {sheet_state(ev)}. Open points you at it instead of making a second.")
        closed = (rc.closed_run_refusal(self.rs, rc.find_run(self.reg, self.rs, self.rid, start, self.draft.get("schedule")))
                  or rc.open_refusal(self.reg, self.rs, self.rid, start, sid))  # a closed night of that schedule
        if closed:  # open_run_and_post refuses it: the screen says so instead of offering an Open that would fail
            lines.append(f"-# {closed}")
            await self.show(interaction, "\n".join(lines), self.button("Change", self.shortlist), self.button("Cancel", self.cancel))
            return
        if not ev and (warn := rc.open_beside(self.reg, self.rs, self.rid, start, sid)):  # a second event at that minute
            lines.append(f"⚠️ {linked(warn)}")
        fo = self.reg.first_open(self.rid)
        if fo is not None and start < fo:
            lines.append(f"-# This is before the raid's first lockout opens ({self.reg.local12(fo)}).")
        elif not ev and (before := before_first_open_sentence(self.reg, lineup, start)):  # C9: a later raid opens after its start
            lines.append(f"-# {before}")
        if not rc.schedule_sheet_channel(self.reg, self.rid, self.draft.get("schedule")):  # the schedule's own sheet channel counts
            lines.append(f"-# {cq.no_channel_sentence(self.draft['here'])}")
        await self.show(interaction, "\n".join(lines),
                        self.button("Open", self.save, discord.ButtonStyle.success),
                        self.button("Change", self.shortlist),
                        self.button("Cancel", self.cancel))

    async def save(self, interaction: discord.Interaction) -> None:
        start = self.draft["start"]
        if start <= self.reg.now_local():
            await self.refuse(interaction, f"{self.reg.local12(start)} has passed while this was open. Pick another time.", self.shortlist, "Pick again")
            return
        await self.working(interaction, "Opening…")
        ev = await interaction.client.open_run_and_post(self.reg, self.rs, self.rid, start, by=interaction.user.display_name,
                                                        schedule=self.draft.get("schedule") or None)
        await self.opened(interaction, ev)


@flow("raid_open")
async def open_raid_open(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    if not await officer_only(interaction, reg):
        return
    await OpenWizard(reg, interaction.client.raids.store(reg), interaction.user.id).start(interaction)


# ---------------------------------------------------------------- run-scoped commands

@flow("raid_sheet")
async def open_raid_sheet(interaction: discord.Interaction, reg: Registry, *, channel=None, **_seed) -> None:
    """/raid sheet [channel] (D21): an officer MOVES the live sheet (here, or to `channel`); anyone else posts a labelled
    read-only copy here — "copy — the live sheet is in #signups" — that never moves the live one. A member's `channel:`
    is not followed (only officers pick where a sheet goes), and the reply says so instead of ignoring it silently."""
    from .discord_registry import is_officer

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No live sheet.")
            return
        officer = is_officer(i, reg)
        target = channel if (channel is not None and officer) else i.channel
        if target is None:
            await wiz.finish(i, "I can't post the sheet here. Ask in a server channel.")
            return
        try:
            line = await i.client.repost_sheet(reg, rs, ev, target, copy=not officer)  # the verb the site, MCP and plain text use
        except RegistryError as e:  # a channel of another server
            line = str(e)
        if channel is not None and not officer and getattr(channel, "id", None) != getattr(i.channel, "id", None):
            line += f"\n-# Only officers choose where a sheet goes. Your copy is here, not in #{getattr(channel, 'name', 'that channel')}."
        await wiz.finish(i, line)
    await with_run(interaction, reg, title="Re-post a sheet", then=body)


@flow("raid_move")
async def open_raid_move(interaction: discord.Interaction, reg: Registry, *, what: str = "sheet", channel=None, **_seed) -> None:
    """/raid move what [channel] (officers; the owner, 2026-12-08 — Raid Helper's /move): the event picked, its signup
    sheet or its roster (the board post) goes up again as the newest message in its channel and the old one is
    deleted; with `channel` it moves there instead (RaidMixin.move_event)."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No live sheet.")
            return
        await wiz.working(i, "Moving the signup sheet…" if what == "sheet" else "Moving the roster…")
        try:
            lines = await i.client.move_event(reg, rs, ev, what, channel, by=i.user.display_name, by_id=i.user.id)
        except RegistryError as e:
            lines = [str(e)]
        await wiz.finish(i, "\n".join(lines))
    await with_run(interaction, reg, title="Move an event's posts", then=body)


@flow("raid_health")
async def open_raid_health(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    from .discord_registry import is_officer

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No live sheet.")
            return
        # any time (design B4: the officer's "where are we"): an open sheet's health card, or a locked run's brief —
        # an officer gets the full card (Suggested block / who hasn't answered or confirmed, the buttons), shown to
        # everyone only in the run's officer channel; a member gets the redacted card, always just to them
        officer = is_officer(i, reg)
        oc = i.client.officer_channel(reg, ev) if officer else None
        eph = not (officer and oc is not None and i.channel is not None and i.channel.id == oc.id)
        if sheet_state(ev) == "open":
            layout = health_layout(reg, rs, ev, run_team(reg, ev), i.client.ico, officer=officer)
        else:
            layout = health_locked_brief(reg, ev, i.client.ico, officer=officer, rs=rs)
        if is_command(i):
            await i.response.send_message(view=layout, ephemeral=eph)
            return
        await wiz.finish(i, f"Health check for {run_label(reg, ev)} below.")
        await i.followup.send(view=layout, ephemeral=eph)
    await with_run(interaction, reg, title="Roster health", then=body)


@flow("raid_lock")
async def open_raid_lock(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid lock — the run picker when several are open, then THE lock confirm screen (raid_buttons.lock_decide: the
    consequence from code, Lock now · Preview lock · Back) — the card's Lock now shows the same screen."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev or ev.state != "open":
            await wiz.finish(i, "No open sheet to lock.")
            return
        from .raid_buttons import lock_decide

        wiz.title = f"Lock {raid_name(reg, ev)}"
        await lock_decide(i, i.client, reg, rs, ev, wiz=wiz)
    await with_run(interaction, reg, title="Lock a sheet", then=body, states=("open",), officer=True)


@flow("raid_unlock")
async def open_raid_unlock(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid unlock (issue 14) — the event picker when several are locked (an event once: its first raid), then THE
    Unlock screen (raid_buttons.unlock_decide: consequences.unlock_box, Unlock · Back) — the lock card's Unlock shows the
    same screen. Nothing is asked that a parser must read."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev or ev.state != "locked":
            await wiz.finish(i, "No event is locked, so there is nothing to unlock.")
            return
        from .raid_buttons import unlock_decide

        wiz.title = f"Unlock {raid_name(reg, ev)}"
        await unlock_decide(i, i.client, reg, rs, rc.first_part(rs, ev), wiz=wiz)
    await with_run(interaction, reg, title="Unlock an event", then=body, states=("locked",), officer=True,
                   prefer=lambda e: not rc.is_follow(e))


@flow("raid_start")
async def open_raid_start(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid start (issue 14) — the event picker when several are locked (an event once: its first raid), then THE
    Start now screen (raid_buttons.start_decide: consequences.start_now_box, Start now · Back) — the lock card's Start
    now and End's "hasn't started" refusal show the same screen. Nothing is asked that a parser must read."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev or ev.state != "locked":
            await wiz.finish(i, "No event is locked, so there is nothing to start now.")
            return
        from .raid_buttons import start_decide

        wiz.title = f"Start {raid_name(reg, ev)} now"
        await start_decide(i, i.client, reg, rs, rc.first_part(rs, ev), wiz=wiz)
    await with_run(interaction, reg, title="Start an event now", then=body, states=("locked",), officer=True,
                   prefer=lambda e: not rc.is_follow(e))


@flow("raid_board")
async def open_raid_board(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid board (issue 16) — the event picker when several are live (an event once: its first raid), then THE Post
    board screen (raid_buttons.board_post_decide: the site's box, a channel select, Post · Back, Remove board post while
    a post is up). Nothing is asked that a parser must read: the channel is Discord's own picker."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No event is live, so there is no board to post.")
            return
        from .board_post import BOARD_POST
        from .raid_buttons import board_post_decide

        wiz.title = BOARD_POST
        await board_post_decide(i, i.client, reg, rs, rc.first_part(rs, ev), wiz=wiz)
    await with_run(interaction, reg, title="Post an event's board", then=body, officer=True, prefer=lambda e: not rc.is_follow(e))


@flow("raid_message")
async def open_raid_message(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid message (officers; Jon, 2026-12-13) — the event picker when several are live (an event once: its first
    raid), then a form with one text box (prose: validated, never parsed), then THE Message the roster box
    (consequences.roster_message_box — where the words go, who is pinged) with the words under it, Send · Back. Send
    presses BoardPostMixin.message_roster, the site's press. A refusal (no board post, nobody rostered, over) is its one
    sentence before any form opens."""
    if not await officer_only(interaction, reg):
        return
    from .board_post import ROSTER_MESSAGE, ROSTER_MESSAGE_EMPTY
    from .discord_pool import channel_name

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No event is live, so there is no roster to message.")
            return
        key = rc.first_part(rs, ev).key
        wiz.title = ROSTER_MESSAGE

        def box() -> dict:
            return cq.roster_message_box(reg, rs, rs.events.get(key) or ev, lambda cid: channel_name(i.client, cid))

        first_box = box()
        if first_box["verb"] is None:
            await wiz.decide_box(i, first_box, do=_nothing)
            return
        field = Field("text", first_box["text"]["label"], paragraph=True, max_length=int(first_box["text"]["max"]))

        async def submitted(si: discord.Interaction, values: dict[str, str]) -> None:
            if si.user.id != wiz.owner_id:
                await si.response.send_message("This belongs to someone else's wizard.", ephemeral=True)
                return
            why = await wiz.guard(si) if wiz.guard else None
            if why:
                await wiz.finish(si, why)
                return
            text = values.get("text", "").strip()
            if not text:
                await wiz.finish(si, ROSTER_MESSAGE_EMPTY)
                return

            async def send(di: discord.Interaction, _values: dict) -> None:
                try:
                    line = await di.client.message_roster(reg, rs, rs.events.get(key) or ev, text, by=di.user.display_name,
                                                          by_id=di.user.id, via="discord")
                except RegistryError as e:
                    line = str(e)
                await wiz.finish(di, line)
            await wiz.decide_box(si, box(), do=send, refresh=box, embed=discord.Embed(description=text))
        await wiz.open_form(i, Form(ROSTER_MESSAGE, [field], submitted))
    await with_run(interaction, reg, title="Message an event's roster", then=body, officer=True, prefer=lambda e: not rc.is_follow(e))


async def _nothing(_i: discord.Interaction, _values: dict) -> None:
    """A refusal box's `do`: never pressed (a refusal has Back alone)."""


@flow("raid_loot")
async def open_raid_loot(interaction: discord.Interaction, reg: Registry, *, key: str | None = None, **_seed) -> None:
    """/raid loot (the run picker when several are locked) or the lock card's Loot button (`key`: that card's run,
    never a picker — two locked runs each open their own council from their own card)."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev or not ev.roster or ev.state == "open":
            await wiz.finish(i, "Lock the roster first.")
            return
        bot = i.client
        await wiz.working(i, "Opening the loot council…")
        # LootMixin.open_council: one session per roster of a split run ("loot · Roster 2"), else one for the run —
        # keyed (guild, session), its thread in the officer channel; idempotent (two officers at once get the same
        # council). An open council: its pending thread is tried again and what still waits is re-posted with buttons.
        had_thread = {s.id for s in bot.events.values() if s.guild == reg.key and s.run_key == ev.key and s.raid_thread_id}
        try:
            opened = await bot.open_council(reg, rs, ev, by=i.user.display_name, by_id=i.user.id)
        except RegistryError as e:
            await wiz.finish(i, configops.user_error(e))
            return
        lines = []
        for session, created in opened:
            label = f"{session.label}: " if session.roster_index is not None and session.label else ""
            if not session.raid_thread_id:
                lines.append(f"{label}the council is open, but I couldn't reach the officer channel, so its thread waits. I try again on reconnect.")
                continue
            lines.append(f"{label}" + ("Loot thread open: " if created else "Loot council is open. Card re-posted in ") + f"<#{session.raid_thread_id}>")
        await wiz.finish(i, "\n".join(lines))
        # a new council's session card is its thread's first message (LootSurfaceMixin.loot_open_thread: Tick drops… is
        # the one tick path); an open one gets a fresh card and its pending picks at the bottom of the thread
        for session, created in opened:
            if not created and session.id in had_thread:  # a thread made just now (it was pending) got its re-post from loot_ensure_thread
                await bot.loot_repost(reg, session)
    if key:
        rs = interaction.client.raids.store(reg)
        wiz = Wizard(reg, interaction.user.id, title="Loot council", guard=officer_guard(reg))
        await body(interaction, wiz, rs, rs.events.get(key))
        return
    await with_run(interaction, reg, title="Loot council", then=body, states=("locked",), officer=True)


@flow("raid_cancel")
async def open_raid_cancel(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid cancel — the run picker when several are live, then THE cancel screen (raid_buttons.cancel_decide: the
    consequence, then one Form with the optional reason and "Tell the members?" (a line in the thread on the sheet); nobody is DMed). The card's Cancel run
    shows the same screen."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No live sheet.")
            return
        from .raid_buttons import cancel_decide

        wiz.title = f"Cancel {raid_name(reg, ev)}"
        await cancel_decide(i, i.client, reg, rs, ev, wiz=wiz)
    await with_run(interaction, reg, title="Cancel an event", then=body, officer=True)


@flow("raid_out")
async def open_raid_out(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    uid = interaction.user.id
    if not reg.members.get(uid):  # before any run picker: nothing to pick for someone who isn't registered
        await interaction.response.send_message("No event is live, or you're not registered.", ephemeral=True)
        return

    def mine(ev: rc.RaidEvent) -> bool:  # the runs they answered Join/Bench on, or hold a seat in
        m = reg.members.get(uid)
        s = ev.signups.get(str(uid))
        return bool((s and s.status in ("in", "sub")) or (m and ev.seat_of(m)))

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev or not reg.members.get(uid):
            await wiz.finish(i, "No event is live, or you're not registered.")
            return
        key = ev.key

        async def submitted(si: discord.Interaction, v: dict[str, str]) -> None:
            cur, m = rs.events.get(key), reg.members.get(uid)  # re-read
            if not cur or cur.state in ("done", "cancelled") or not m:
                await wiz.finish(si, "That event has closed, so there is nothing to call out of.")
                return
            await wiz.working(si, "Noting it…")
            # the shared verb (the site, MCP and plain text call it too): callout, seat freed after lock, the note for
            # the officers only (the run's updates thread and the ops feed, never the public signup channel)
            try:
                line = await si.client.call_out(reg, rs, cur, m, v.get("note") or None, by=m.display_name, by_id=m.discord_id, source="raid_out")
            except ValueError as e:
                line = f"❌ {e}"
            await wiz.finish(si, line)

        held = rc.held_later(rs, ev, uid)  # a first raid's Can't is the whole night (design §5.62): every later seat goes too
        desc = out_form_hint(reg, held)
        form = Form(f"Out · {raid_name(reg, ev)} {reg.local12(ev.start, '%a %d %b')}", [
            Field("note", "Note for the officers (optional)", required=False, paragraph=True, max_length=300,
                  description=desc, placeholder="only officers see this"),
        ], submitted)
        await wiz.open_form(i, form)
    await with_run(interaction, reg, title="Can't make it", then=body, prefer=mine)


FORM_HINT_MAX = 100  # Discord's limit on a form field's description


def out_form_hint(reg: Registry, held: list) -> str:
    """The Can't make it form's hint: what Submit does, in whole sentences that fit Discord's 100 characters — never a
    sentence cut mid-word. With later places it frees: the full form, else the places sentence alone (it names every
    raid), else a short form that names none."""
    if not held:
        return "Submitting marks you out (and frees your seat if you're rostered)."
    places = later_places_sentence(reg, held)
    for text in (f"Submitting marks you out of the night. {places}", places):
        if len(text) <= FORM_HINT_MAX:
            return text
    return "Submitting marks you out of every raid of the night."  # 54 characters: always fits


# ---------------------------------------------------------------- suggestions: the card's Suggest…, /raid fill on an open run

MAX_PICK_SELECTS = 4  # a screen holds five rows: up to four seats get an alternates select, the buttons take the last


def _opt_label(opt: list) -> str:
    return " + ".join(rc._ask_words(a) for a in opt)[:100]


async def show_suggestions(i: discord.Interaction, wiz: Wizard, rs, key: str, note: str = "", show_only: bool = False) -> None:
    """The planner's suggestions for one run on the wizard's screen — before lock (the cards' Suggest…, /raid fill on
    an open run) and after it (/raid fill, the lock card's Fill seats): each seat's suggestion with the code-written
    reason, a select per seat that has alternates (pick someone else — no names typed), then the exact batch Send DMs
    (rc.batch_preview: one ask per line — who, as which character and spec, for which short role, SWAP marked, the tied
    backfill named — what waits under the cap and what stays short), then Send (RaidMixin.send_plan with the plan
    fingerprint this screen was drawn with: when the plan changed meanwhile — board or answers — nothing is sent and
    the screen is redrawn) and Cancel. Nothing is sent before Send. `show_only`: the same screen without Send."""
    reg = wiz.reg
    ev = rs.events.get(key)
    if not ev or ev.state not in LIVE:
        await wiz.finish(i, "That event is closed.")
        return
    plan = rc.role_plan(reg, rs, ev)
    if wiz.draft.get("rev") != plan.rev:
        wiz.draft["picks"] = {}  # a new plan: earlier picks pointed at its predecessor's seats
    wiz.draft["rev"], wiz.draft["key"] = plan.rev, key
    picks = wiz.draft.setdefault("picks", {})
    when = "before lock: a yes changes their signup, and nobody is rostered until the lock" if plan.phase == "prelock" else "after lock: a yes takes the seat, and role swaps need your Ask"
    lines = ([note] if note else []) + [f"{run_title(reg, ev)} · {when}"]
    withdraw = withdraw_select(wiz, rs, key, ev)  # an ask already out can be closed early from here (D15)
    if not plan.seats:
        tail = (". The minimums are covered by who joined and the raiders yet to answer." if plan.phase == "prelock"
                else f" beyond the asks still out (waiting on {', '.join(plan.waiting)})." if plan.waiting else ".")
        if withdraw is None or show_only:
            await wiz.finish(i, "\n".join(lines + ["Nothing is short" + tail]))
            return
        await wiz.show(i, "\n".join(lines + ["Nothing is short" + tail]), withdraw, wiz.button("Close", wiz.cancel))
        return
    if plan.phase == "prelock":
        lines.append("Expected: " + " · ".join(f"{r} {plan.have.get(r, 0)}/{plan.need[r]}" for r in ("tank", "healer") if plan.need.get(r))
                     + (f" (joined + {plan.expected} raiders yet to answer)" if plan.expected else "") + (" · every seat taken, so swaps first" if plan.full else ""))
    try:
        chosen = rc.pick_asks(plan, picks) if plan.asks else []
    except RegistryError as e:  # one person picked for two seats: say so, Send stays off until a pick changes
        chosen = []
        lines.append(f"⚠️ {e}")
    if plan.waiting:
        lines.append(f"Asked, waiting on {', '.join(plan.waiting)}.")
    seats = []  # (the seat's line, the code-written reason)
    for n, st in enumerate(plan.seats):
        what = st.role or "seat"
        if not st.options:
            seats.append((f"{n + 1}. {what}: nobody can cover it → recruit", ""))
            continue
        k = int(picks.get(n, 0))
        opt = st.options[k] if k < len(st.options) else st.options[0]
        seats.append((f"{n + 1}. {what}: " + " + ".join(rc._ask_words(a) for a in opt) + (" (alternate)" if k else ""), opt[0].why or ""))
    batch = ["", "**A Send would DM:**" if show_only else "**Send DMs exactly these:**"] + (rc.batch_preview(plan, picks) if chosen else [f"Still short if everyone says yes: {rc.still_short_words(plan)}"])
    batch += rc.tentative_cover_lines(plan)  # read-only: Send never reaches them (an officer places them by hand)
    text, whole = fit_suggestions(lines, seats, batch)
    limit = None  # Send's seat limit: None = the whole batch shown
    if not whole and chosen:
        # the whole batch doesn't fit a screen: send what fits — the first seats whose asks the screen lists — and say the
        # rest are on the site (design B7: "Send these N (the rest on the site)" instead of a disabled Send)
        limit, text = fit_partial(lines, plan, picks)
    if show_only:
        await wiz.finish(i, text)
        return
    items = []
    selects = MAX_PICK_SELECTS - (1 if withdraw is not None else 0)
    for n, st in enumerate(plan.seats):
        if len(st.options) > 1 and len(items) < selects:
            async def picked(si: discord.Interaction, values: list[str], n=n) -> None:
                wiz.draft["picks"][n] = int(values[0])
                await show_suggestions(si, wiz, rs, key)
            opts = [Opt(str(k), _opt_label(opt), "the suggestion" if k == 0 else f"alternate {k}", default=int(picks.get(n, 0)) == k) for k, opt in enumerate(st.options)]
            items.append(wiz.select(f"Seat {n + 1} ({st.role or 'seat'}): who to ask", opts, picked))
    if withdraw is not None:
        items.append(withdraw)

    async def send(si: discord.Interaction) -> None:
        cur = rs.events.get(key)
        if not cur or cur.state not in LIVE:
            await wiz.finish(si, "That event closed before anything was sent.")
            return
        await wiz.working(si, "Sending…")
        try:
            extra = {"limit": limit} if limit else {}
            sent, sent_plan = await si.client.send_plan(reg, rs, cur, rev=wiz.draft["rev"], by=si.user.display_name, picks=dict(wiz.draft["picks"]), **extra)
        except rc.PlanChanged as e:
            await show_suggestions(si, wiz, rs, key, note=f"⚠️ {e}")
            return
        except RegistryError as e:
            await wiz.refuse(si, str(e), retry=lambda ri: show_suggestions(ri, wiz, rs, key))
            return
        from .raid_buttons import sent_words

        await wiz.finish(si, sent_words(sent) + (" A yes changes their signup; the lock still builds the roster." if plan.phase == "prelock" and sent else "")
                         + rc.held_back_words(sent_plan) + (" The rest of the plan is on the site's Events page (More › Fill seats…)." if limit else ""))

    try:
        n_send = len(rc.send_batch(plan, picks, limit)[0]) if chosen else 0
    except RegistryError:  # the cap is full: Send stays off (the batch block says why)
        n_send = 0
    if not whole and not limit:  # not even one seat's asks fit on the screen: Send never DMs anyone the screen didn't show
        n_send = 0
    label = f"Send these {n_send} (the rest on the site)" if limit else f"Send {n_send} ask{'s' if n_send != 1 else ''}"
    items.append(wiz.button(label, send, discord.ButtonStyle.success, disabled=not n_send))
    items.append(wiz.button("Cancel", wiz.cancel))
    await wiz.show(i, text, *items)


def withdraw_select(wiz: Wizard, rs, key: str, ev: rc.RaidEvent):
    """'Withdraw an ask…' — one option per ask still out on the run (who, before or after lock, as what): the pick calls
    RaidMixin.withdraw_sent_ask (their DM card is edited to "Never mind", the tied half released) and redraws the
    screen. None when nothing is out."""
    out = [a for a in ev.fill_asks if a.pending]
    if not out:
        return None
    opts = [Opt(str(a.discord_id), rc._ask_words(a)[:100], ("before lock" if a.phase == "prelock" else "after lock") + (" · waits on the site" if a.channel == "web" else ""))
            for a in out][:MAX_OPTIONS]

    async def picked(si: discord.Interaction, values: list[str]) -> None:
        cur = rs.events.get(key)
        if not cur or cur.state not in LIVE:
            await wiz.finish(si, "That event closed before anything was changed.")
            return
        try:
            line = await si.client.withdraw_sent_ask(wiz.reg, rs, cur, int(values[0]), by=si.user.display_name, by_id=si.user.id)
        except RegistryError as e:
            line = f"⚠️ {e}"
        await show_suggestions(si, wiz, rs, key, note=line)
    return wiz.select("Withdraw an ask…", opts, picked)


def fit_partial(lines: list[str], plan: rc.Plan, picks: dict, limit: int | None = None) -> tuple[int | None, str]:
    """The most seats whose asks fit on one screen, and that screen's text: the batch of the first k seats
    (rc.send_batch with limit=k — exactly what Send then DMs) one ask per line, then "the rest on the site"."""
    limit = limit or SUGGEST_TEXT_MAX
    n_seats = sum(1 for st in plan.seats if st.options)
    for k in range(n_seats, 0, -1):
        try:
            asks, held = rc.send_batch(plan, picks, k)
        except RegistryError:
            continue
        if not asks:
            continue
        body = [f"{n + 1}. {ln}" for n, ln in enumerate(rc.batch_lines(asks))]
        rest = n_seats - k
        text = "\n".join(lines + ["", f"**Send DMs exactly these {len(asks)}:**"] + body
                         + ([f"-# {rest} more seat{'s' if rest != 1 else ''} wait. The site's Events page (More › Fill seats…) lists them all"] if rest else [])
                         + ([f"-# {held} more wait, at most {rc.FILL_MAX_OPEN} asks out at once"] if held else []))
        if len(text) <= limit:
            return k, text
    return None, "\n".join(lines) + "\n⚠️ Too many asks to show here, so Send stays off. Send them from the site's Events page (More › Fill seats…)."


SUGGEST_TEXT_MAX = 1900  # what a wizard screen holds (Discord's 2000 less room for the wizard's own lines)


def fit_suggestions(lines: list[str], seats: list[tuple[str, str]], batch: list[str], limit: int = SUGGEST_TEXT_MAX) -> tuple[str, bool]:
    """The suggestions screen's text within `limit`, the batch Send DMs kept whole: first the seats' reasons go, then
    seat lines from the end ("+N more seats"). Returns (text, whole): `whole` False = even the batch alone doesn't fit,
    so the screen says so and Send stays off — a Send never DMs anyone the screen didn't show."""
    full = "\n".join(lines + [ln + (f"\n   -# {why}" if why else "") for ln, why in seats] + batch)
    if len(full) <= limit:
        return full, True
    bare = [ln for ln, _why in seats]
    for keep in range(len(bare), -1, -1):
        more = [f"-# +{len(bare) - keep} more seat{'s' if len(bare) - keep != 1 else ''}. The selects below and the site list them all"] if keep < len(bare) else []
        text = "\n".join(lines + bare[:keep] + more + batch)
        if len(text) <= limit:
            return text, True
    warn = "⚠️ Too many asks to show here, so Send stays off. Send them from the site's Raids page (Suggest)."
    out = "\n".join(lines)
    for ln in batch:
        if len(out) + len(ln) + len(warn) + 2 > limit:
            break
        out += "\n" + ln
    return (out + "\n" + warn)[:limit], False


@flow("raid_suggest")
async def open_raid_suggest(interaction: discord.Interaction, reg: Registry, *, key: str | None = None, **_seed) -> None:
    """The card's Suggest… (and any caller with a run key): the suggestions screen for that run; without a key, the run
    picker first."""
    if not await officer_only(interaction, reg):
        return
    rs = interaction.client.raids.store(reg)
    if key:
        ev0 = rs.events.get(key)  # the screen is named as the button that opened it: Suggest… before the lock, Fill seats… after
        title = RUN_WORDS["fill" if ev0 is not None and ev0.state != "open" else "suggest"].rstrip("…")
        wiz = Wizard(reg, interaction.user.id, title=title, guard=officer_guard(reg))
        await show_suggestions(interaction, wiz, rs, key)
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No event is live.")
            return
        await show_suggestions(i, wiz, rs, ev.key)
    await with_run(interaction, reg, title=RUN_WORDS["suggest"].rstrip("…"), then=body, officer=True)


@flow("raid_fill")
async def open_raid_fill(interaction: discord.Interaction, reg: Registry, *, preview: bool = False, **_seed) -> None:
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, "No event is live.")
            return
        if sheet_state(ev) != "open" and not ev.all_rosters:
            await wiz.finish(i, "The roster is still being built. Try again in a moment.")
            return
        # before and after lock: the plan, the exact batch Send DMs, then Send / Cancel (RaidMixin.send_plan with the
        # rev this screen was drawn with — a stale plan is refused and re-shown); nothing goes out before Send.
        # `preview`: the same screen without Send.
        await show_suggestions(i, wiz, rs, ev.key, show_only=preview)
    await with_run(interaction, reg, title=RUN_WORDS["fill"].rstrip("…"), then=body, officer=True)


__all__ = ["with_run", "OpenWizard", "officer_guard", "officer_only", "run_team"]
