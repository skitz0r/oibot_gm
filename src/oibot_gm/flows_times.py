"""The officers' wizard for an event with a choice of times (design §5.71): `/raid times`.

Offer new times (a raid, then each time from the day · hour · minutes selects, then when answers close) and the plan
of an open one: tick the times to hold, Auto-fill, Add or Remove a time, Confirm plan (first each held time's Channels,
as the site's Confirm asks, then consequences.times_confirm_box), Cancel these times and Answer for someone (a member, then
their character, spec and times — the site's Answer for someone; nothing written before Save). Hand placements are the
site's. Every write goes through timechoice / discord_times.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import discord

from . import consequences as cq
from . import discord_times as dt
from . import timechoice as tc
from . import wizard_opts as wo
from .constants import PAGE_WORDS
from .flows_raid import officer_guard, officer_only
from .registry import Registry, RegistryError
from .wizard import Field, Form, Opt, Wizard, combine_when, flow, when_fields

CLOSE_CHOICES = (("", "Open until the plan is confirmed"), ("12", "12 hours before the first time"), ("24", "24 hours before the first time"),
                 ("48", "48 hours before the first time"))
NO_OPEN = "No choice of times is open. Press Offer new times to post one."
NOBODY_TO_ANSWER = "Nobody has registered a character yet, so there is nobody to answer for."
NOT_ANSWERABLE = "That member has no registered character any more, so nothing was answered."


def plan_text(reg: Registry, c: tc.TimeChoice, ico) -> str:
    """The plan as the wizard prints it: one line per time (held: how many of the raid's size play and what is
    missing; else how many of the people still free could play), then who has no seat."""
    v = tc.view(reg, c)
    lines = [v["state_words"], f"{v['answered']} answered", ""]
    for row in v["times"]:
        if row["posted"]:
            lines.append(f"~~<t:{row['unix']}:F>~~ · {dt.POSTED_WORDS} · {len(row['placed'])} of {row['size']}")
            continue
        if row["held"]:
            got = {r: sum(1 for p in row["placed"] if tc.kind(p["role"]) == r) for r in tc.ROLES}
            line = f"☑ <t:{row['unix']}:F> · {len(row['placed'])} of {row['size']} · {dt.role_icons(ico, got)}"
            if row["short"]:
                line += f" · needs {row['short']}"
        else:
            line = f"☐ <t:{row['unix']}:F> · {row['could']} could play · {dt.role_icons(ico, row['roles'])}"
        lines.append(line)
    if v["left_out"]:
        lines += ["", "Not placed: " + " · ".join(v["left_out"])]
    return "\n".join(lines)


class TimesWizard(Wizard):
    def __init__(self, reg: Registry, owner_id: int):
        super().__init__(reg, owner_id, title="Choice of times", guard=officer_guard(reg))
        self.draft = {"raid": None, "starts": [], "close": ""}
        self.key: str | None = None
        self.page = 0
        self.answer_draft: dict = {}

    def cs(self, interaction: discord.Interaction) -> tc.ChoiceStore:
        return dt.store(interaction.client, self.reg)

    # ---- the list
    async def start(self, interaction: discord.Interaction) -> None:
        live = self.cs(interaction).live()
        opts = [Opt(c.key, f"{tc.label(self.reg, c)} · {self.reg.local12(tc.first_start(c))}"[:100], f"{len(c.times)} times · {len(c.answers)} answered") for c in live]
        items = [self.select("Open a plan", opts, self.picked)] if opts else []
        await self.show(interaction, "" if opts else NO_OPEN, *items, self.button("Offer new times", self.new_raid, discord.ButtonStyle.primary), self.button("Close", self.close))

    async def close(self, interaction: discord.Interaction) -> None:
        await self.finish(interaction, "Closed. Nothing was changed.")

    async def picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.key = values[0]
        await self.plan(interaction)

    # ---- offer new times
    async def new_raid(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, "Which raid?", self.select("Raid", wo.raids(self.reg), self.raid_picked), self.button("Back", self.start))

    async def raid_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft.update(raid=values[0], starts=[], close="")
        await self.new_hub(interaction)

    async def new_hub(self, interaction: discord.Interaction, note: str = "") -> None:
        d = self.draft
        starts: list[datetime] = d["starts"]
        name = self.reg.raid_def(d["raid"]).get("name", d["raid"])
        lines = [name, *(f"<t:{int(s.timestamp())}:F>" for s in starts)]
        if not starts:
            lines.append("No time is added. Press Add a time.")
        lines.append("Answers: " + dict(CLOSE_CHOICES)[d["close"]].lower())
        if note:
            lines.append(note)
        items = [self.select("Answers close", [Opt(v, label, default=v == d["close"]) for v, label in CLOSE_CHOICES], self.close_picked)]
        if starts:
            items.append(self.select("Remove a time", [Opt(str(i), self.reg.local12(s)) for i, s in enumerate(starts)], self.start_removed))
        items += [self.button("Add a time", self.add_start, discord.ButtonStyle.primary, disabled=len(starts) >= tc.MAX_TIMES),
                  self.button("Post", self.post, discord.ButtonStyle.success, disabled=len(starts) < 2), self.button("Back", self.start)]
        await self.show(interaction, "\n".join(lines), *items)

    async def close_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["close"] = values[0]
        await self.new_hub(interaction)

    async def start_removed(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["starts"].pop(int(values[0]))
        await self.new_hub(interaction)

    def when_form(self, on_submit) -> Form:
        starts = self.draft["starts"]
        usual = (starts[-1] + timedelta(days=1)) if starts else None
        return Form("Add a time", when_fields(self.reg, day0=self.reg.now_local().date(), default=usual, later=False, step=15), on_submit)

    async def add_start(self, interaction: discord.Interaction) -> None:
        await self.open_form(interaction, self.when_form(self.start_added))

    async def start_added(self, interaction: discord.Interaction, v: dict[str, str]) -> None:
        start, _note = combine_when(self.reg, v)
        note = ""
        if start <= self.reg.now_local():
            note = f"❌ {self.reg.local12(start)} has already passed. Pick a later time."
        elif start in self.draft["starts"]:
            note = f"❌ {tc.SAME_TIME}"
        else:
            self.draft["starts"] = sorted([*self.draft["starts"], start])
        await self.new_hub(interaction, note)

    async def post(self, interaction: discord.Interaction) -> None:
        d = self.draft
        await self.working(interaction, "Posting…")
        closes = min(d["starts"]) - timedelta(hours=int(d["close"])) if d["close"] else None
        try:
            c, posted = await dt.post(interaction.client, self.reg, d["raid"], d["starts"], closes, interaction.user.display_name, interaction.user.id)
        except RegistryError as e:
            await self.finish(interaction, f"❌ {e}")
            return
        where = f"The card is in <#{c.channel_id}>." if posted else dt.NO_CHANNEL
        await self.finish(interaction, f"✅ {tc.raid_name(self.reg, c)}: {len(c.times)} times are offered. {where}")

    # ---- the plan of an open one
    def choice(self, interaction: discord.Interaction) -> tc.TimeChoice | None:
        c = self.cs(interaction).choices.get(self.key or "")
        return c if c is not None and c.state == "open" else None

    async def plan(self, interaction: discord.Interaction, note: str = "") -> None:
        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        held = set(c.held)
        text = f"**{tc.label(self.reg, c)}**\n" + plan_text(self.reg, c, interaction.client.ico) + (f"\n\n{note}" if note else "")
        items = [self.select("Times to hold", [Opt(t.id, self.reg.local12(t.starts_at), default=t.id in held) for t in c.times], self.held_picked, min_values=0, max_values=len(c.times))]
        if len(c.times) > 2:
            items.append(self.select("Remove a time", [Opt(t.id, self.reg.local12(t.starts_at)) for t in c.times], self.time_removed))
        items += [self.button("Auto-fill", self.fill, disabled=not held),
                  self.button("Add a time", self.add_time, disabled=len(c.times) >= tc.MAX_TIMES),
                  self.button("Edit plan", self.edit_plan),
                  self.button("Answer for someone", self.answer_who),
                  self.button("Post one time now", self.post_one, disabled=not tc.to_open(c)),
                  self.button("Confirm plan", self.confirm, discord.ButtonStyle.success, disabled=not held),
                  self.button("Cancel these times", self.cancel_times, discord.ButtonStyle.danger),
                  self.button("Close", self.close)]
        await self.show(interaction, text, *items)

    async def _write(self, interaction: discord.Interaction, fn, *args) -> str:
        """One timechoice write in a thread, the card redrawn; the refusal as a note, else ''."""
        c = self.choice(interaction)
        if c is None:
            return tc.GONE
        await self.working(interaction)
        try:
            await asyncio.to_thread(fn, self.reg, self.cs(interaction), c, *args, interaction.user.display_name)
        except RegistryError as e:
            return f"❌ {e}"
        await dt.refresh_card(interaction.client, self.reg, c)
        return ""

    async def held_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        await self.plan(interaction, await self._write(interaction, tc.set_held, values))

    async def time_removed(self, interaction: discord.Interaction, values: list[str]) -> None:
        await self.plan(interaction, await self._write(interaction, tc.remove_time, values[0]))

    async def fill(self, interaction: discord.Interaction) -> None:
        await self.plan(interaction, await self._write(interaction, tc.auto_fill))

    # ---- Edit plan (the site's dialog): the name, the card's channel, the channels of every event the plan opens
    async def edit_plan(self, interaction: discord.Interaction, note: str = "") -> None:
        from .flows_event import CHANNELS, channel_mention_words

        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        F = PAGE_WORDS["schedule_fields"]
        card = f"<#{c.channel_id}>" if c.message_id else PAGE_WORDS["times_card_none"]
        lines = [f"**{tc.label(self.reg, c)}** · Edit plan", f"{PAGE_WORDS['times_card']}: {card}", "", f"**{PAGE_WORDS['plan_channels']}**",
                 *(f"{F[f]}: {channel_mention_words(self.reg, f, c.event_channels.get(f))}" for f in CHANNELS), *(["", note] if note else [])]

        async def place_picked(i: discord.Interaction, values: list[str]) -> None:
            await self.plan_channel(i, values[0])
        await self.show(interaction, "\n".join(lines),
                        self.select(PAGE_WORDS["channels"], [Opt("card", PAGE_WORDS["times_card"]), *(Opt(f, F[f]) for f in CHANNELS)], place_picked),
                        self.button("Name", self.name_plan), self.button("Back", self.plan))

    async def plan_channel(self, interaction: discord.Interaction, f: str) -> None:
        """One channel of the plan (`f`: "card" or a place of its events): Discord's own channel picker."""
        from .flows_config import _text_channel_select
        from .flows_event import channel_mention_words

        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        card = f == "card"
        name = PAGE_WORDS["times_card"] if card else PAGE_WORDS["schedule_fields"][f]
        cur = c.event_channels.get(f)
        now = (f"<#{c.channel_id}>" if c.message_id else PAGE_WORDS["times_card_none"]) if card else channel_mention_words(self.reg, f, cur)

        async def put(i: discord.Interaction, cid: str) -> None:
            c2 = self.choice(i)
            if c2 is None:
                await self.finish(i, tc.GONE)
                return
            await self.working(i)
            try:
                await dt.edit_plan(i.client, self.reg, c2, i.user.display_name, **({"card": cid} if card else {"channels": {**c2.event_channels, f: cid}}))
            except RegistryError as e:
                await self.edit_plan(i, f"❌ {e}")
                return
            await self.edit_plan(i)

        async def picked(i: discord.Interaction, chans: list) -> None:
            if chans:
                await put(i, str(chans[0].id))
            else:
                await self.edit_plan(i)

        async def cleared(i: discord.Interaction) -> None:
            await put(i, "")
        items = [_text_channel_select("Pick the channel", picked)] + ([] if card else [self.button("Use the guild's channel", cleared, disabled=not cur)])
        await self.show(interaction, f"**{tc.label(self.reg, c)}**\n{name}: {now}", *items, self.button("Back", self.edit_plan))

    async def name_plan(self, interaction: discord.Interaction) -> None:
        c = self.choice(interaction)
        fields = [Field("name", "Name", required=False, default=(c.name if c else None), max_length=tc.MAX_NAME)]
        await self.open_form(interaction, Form("Edit plan", fields, self.plan_named))

    async def plan_named(self, interaction: discord.Interaction, v: dict[str, str]) -> None:
        await self.edit_plan(interaction, await self._write(interaction, tc.rename, v.get("name") or ""))

    async def add_time(self, interaction: discord.Interaction) -> None:
        await self.open_form(interaction, self.when_form(self.time_added))

    async def time_added(self, interaction: discord.Interaction, v: dict[str, str]) -> None:
        start, _note = combine_when(self.reg, v)
        await self.plan(interaction, await self._write(interaction, tc.add_time, start))

    # ---- Answer for someone (the site's button of that name): a member, then what they answer
    async def answer_who(self, interaction: discord.Interaction) -> None:
        from .flows_roster import OfficerWizard

        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        rows = tc.answerable(self.reg, c)
        if not rows:
            await self.plan(interaction, f"❌ {NOBODY_TO_ANSWER}")
            return
        ico = getattr(interaction.client, "ico", None)
        n = len(c.times)

        def opt(r: dict) -> Opt:
            a, main = r["answer"], r["chars"][0]
            said = (f"{len(a['times'])} of {n} times as {a['character']}" if a["times"] else f"none of the times as {a['character']}") if a else "no answer yet"
            return Opt(r["uid"], r["display_name"][:100], said[:100], emoji=ico("class", main["cls"]) if ico else None)

        def to_page(page: int):
            async def go(i: discord.Interaction) -> None:
                self.page = page
                await self.answer_who(i)
            return go
        items = OfficerWizard.paged(self, "Pick the member", [opt(r) for r in rows], self.page, self.answer_member, to_page)  # type: ignore[arg-type]
        await self.show(interaction, f"**{tc.label(self.reg, c)}** · Answer for someone", *items, self.button("Back", self.plan))

    async def answer_member(self, interaction: discord.Interaction, values: list[str]) -> None:
        c = self.choice(interaction)
        m = self.reg.members.get(int(values[0]))
        if c is None or m is None or not m.active():
            await self.plan(interaction, f"❌ {tc.GONE}" if c is None else f"❌ {NOT_ANSWERABLE}")
            return
        old = c.answers.get(str(m.discord_id))
        chars = tc.characters(self.reg, m)
        ch = old.character if old and any(x["label"] == old.character for x in chars) else chars[0]["label"]
        self.answer_draft = {"uid": m.discord_id, "character": ch, "spec": old.spec if old else None, "times": list(old.times) if old else []}
        await self.answer_screen(interaction)

    async def answer_screen(self, interaction: discord.Interaction, note: str = "") -> None:
        """What the member answers: the character (when they have several), its spec (when it plays several), the
        times; Save or Can't make any writes it."""
        c = self.choice(interaction)
        d = self.answer_draft
        m = self.reg.members.get(d.get("uid") or 0)
        if c is None or m is None or not m.active():
            await self.plan(interaction, f"❌ {tc.GONE}" if c is None else f"❌ {NOT_ANSWERABLE}")
            return
        chars = tc.characters(self.reg, m)
        cur = next((x for x in chars if x["label"] == d["character"]), chars[0])
        d["character"] = cur["label"]
        if d["spec"] not in cur["specs"]:
            d["spec"] = cur["spec"]
        d["times"] = [t for t in d["times"] if c.time(t) is not None]
        lines = [f"**{tc.label(self.reg, c)}** · Answer for {m.display_name}", f"{cur['label']} · {d['spec']}"]
        lines += [f"<t:{int(tc.start_of(t).timestamp())}:F>" for t in c.times if t.id in d["times"]] or ["No time is ticked. Pick the times they can make."]
        if note:
            lines += ["", note]
        items: list[discord.ui.Item] = []
        if len(chars) > 1:
            async def char_picked(i: discord.Interaction, values: list[str]) -> None:
                d["character"], d["spec"] = values[0], None
                await self.answer_screen(i)
            items.append(self.select("Character", [Opt(x["label"][:100], f"{x['label']} · {x['cls']}"[:100], default=x["label"] == cur["label"]) for x in chars], char_picked))
        if len(cur["specs"]) > 1:
            async def spec_picked(i: discord.Interaction, values: list[str]) -> None:
                d["spec"] = values[0]
                await self.answer_screen(i)
            items.append(self.select("Spec", [Opt(sp[:100], sp[:100], default=sp == d["spec"]) for sp in cur["specs"]], spec_picked))

        async def times_picked(i: discord.Interaction, values: list[str]) -> None:
            d["times"] = list(values)
            await self.answer_screen(i)
        items.append(self.select("Times they can make", [Opt(t.id, self.reg.local12(t.starts_at), default=t.id in d["times"]) for t in c.times],
                                 times_picked, min_values=0, max_values=len(c.times)))

        async def save(i: discord.Interaction) -> None:
            await self.answer_save(i, d["times"])

        async def none(i: discord.Interaction) -> None:
            await self.answer_save(i, [])

        async def back(i: discord.Interaction) -> None:
            await self.answer_who(i)
        items += [self.button("Save", save, discord.ButtonStyle.success, disabled=not d["times"]), self.button("Can't make any", none),
                  self.button("Back", back)]
        await self.show(interaction, "\n".join(lines), *items)

    async def answer_save(self, interaction: discord.Interaction, times: list[str]) -> None:
        c = self.choice(interaction)
        d = self.answer_draft
        m = self.reg.members.get(d.get("uid") or 0)
        if c is None or m is None:
            await self.plan(interaction, f"❌ {tc.GONE}" if c is None else f"❌ {NOT_ANSWERABLE}")
            return
        await self.working(interaction)
        try:
            a = await dt.answer(interaction.client, self.reg, c, m, d["character"], times, spec=d["spec"], by=interaction.user.display_name, officer=True)
        except RegistryError as e:
            await self.answer_screen(interaction, f"❌ {e}")
            return
        self.answer_draft = {}
        n = len(a.times)
        who = f"{m.display_name} as {a.character}" if m.display_name != a.character else a.character
        await self.plan(interaction, f"✅ {who}: " + (f"{n} of {len(c.times)} times." if n else "none of the times."))

    async def confirm(self, interaction: discord.Interaction) -> None:
        """Confirm plan: each held time's Channels first (the site's Confirm asks the same), then the box."""
        self.now = False
        await self.channels(interaction)

    async def post_one(self, interaction: discord.Interaction) -> None:
        """Post one time now: the same screen for one held time, then its box; the plan stays open."""
        self.now = True
        await self.channels(interaction)

    def held_times(self, c: tc.TimeChoice) -> list:
        return tc.to_open(c)

    async def channels(self, interaction: discord.Interaction, tid: str | None = None, note: str = "") -> None:
        """Per held time: what Confirm posts (Post as: Signup sheet or Roster) and the Channels of its event, the four a
        one-off has, its post's own channel first (tc.lead_channel; an empty one is the plan's, else the guild's). Each pick is written at once, as on the site; Continue
        shows the confirm box."""
        from .flows_event import CHANNELS, channel_mention_words

        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        held = self.held_times(c)
        if not held:
            await self.plan(interaction, f"❌ {tc.NONE_HELD}")
            return
        if tid not in {t.id for t in held}:
            tid = held[0].id if len(held) == 1 else None
        F = PAGE_WORDS["schedule_fields"]
        lines = [f"**{tc.label(self.reg, c)}** · {PAGE_WORDS['channels']}"] + ([note] if note else [])
        if len(held) > 1:
            for t in held:
                own = c.channels.get(t.id) or {}
                mine = [f"{F[f]} <#{own[f]}>" for f in CHANNELS if own.get(f)]
                lines.append(f"<t:{int(tc.start_of(t).timestamp())}:F> · {tc.POSTS[tc.post_of(c, t.id)]} · " + (" · ".join(mine) if mine else "the plan's channels" if c.event_channels else "the guild's channels"))
        items: list[discord.ui.Item] = []
        if len(held) > 1:
            async def time_picked(i: discord.Interaction, values: list[str]) -> None:
                await self.channels(i, values[0])
            items.append(self.select("Pick a time", [Opt(t.id, self.reg.local12(t.starts_at), default=t.id == tid) for t in held], time_picked))
        if tid is not None:
            own = c.channels.get(tid) or {}
            if len(held) > 1:
                lines += ["", f"**{self.reg.local12(c.time(tid).starts_at)}**"]
            post = tc.post_of(c, tid)
            lead = tc.lead_channel(post)
            order = [*([lead] if lead else []), *(x for x in CHANNELS if x != lead)]
            ping = post == "roster" and tid in c.pings
            keep = post == "roster" and tid in c.keep_open
            lines += [f"Post as: {tc.POSTS[post]}" + (f" · {tc.KEEP_OPEN_LABEL}" if keep else "") + (f" · {tc.PING_LABEL}" if ping else "")] + [f"{F[f]}: {channel_mention_words(self.reg, f, own.get(f), c.event_channels, 'channel_plans')}" for f in order]

            async def post_picked(i: discord.Interaction, values: list[str]) -> None:
                await self.channels(i, tid, await self._write(i, tc.set_post, tid, values[0]))
            items.append(self.select("Post as", [Opt(k, w, default=k == post) for k, w in tc.POSTS.items()], post_picked))
            if post == "roster":  # one select for both ticks: a screen holds five rows
                async def roster_picked(i: discord.Interaction, values: list[str]) -> None:
                    note = await self._write(i, tc.set_keep_open, tid, "keep" in values)
                    note = note or await self._write(i, tc.set_ping, tid, "ping" in values)
                    await self.channels(i, tid, note)
                items.append(self.select("Roster", [Opt("keep", tc.KEEP_OPEN_LABEL, default=keep), Opt("ping", tc.PING_LABEL, default=ping)],
                                         roster_picked, min_values=0, max_values=2))

            async def field_picked(i: discord.Interaction, values: list[str]) -> None:
                await self.channel_screen(i, tid, values[0])
            items.append(self.select(PAGE_WORDS["channels"], [Opt(f, F[f]) for f in order], field_picked))
        if getattr(self, "now", False):
            async def go(i: discord.Interaction) -> None:
                await self.post_now_box(i, tid)
            items += [self.button("Continue", go, discord.ButtonStyle.success, disabled=tid is None), self.button("Back", self.plan)]
        else:
            items += [self.button("Continue", self.confirm_box, discord.ButtonStyle.success), self.button("Back", self.plan)]
        await self.show(interaction, "\n".join(lines), *items)

    async def channel_screen(self, interaction: discord.Interaction, tid: str, f: str) -> None:
        """One channel of a held time's event: Discord's own channel picker (a widget, never typed), or the plan's, else the guild's."""
        from .flows_config import _text_channel_select
        from .flows_event import channel_mention_words, channel_pick_note

        c = self.choice(interaction)
        if c is None or c.time(tid) is None:
            await self.channels(interaction)
            return
        F = PAGE_WORDS["schedule_fields"]
        cur = (c.channels.get(tid) or {}).get(f)

        async def put(i: discord.Interaction, cid: str) -> None:
            c2 = self.choice(i)
            own = {**((c2.channels.get(tid) if c2 else None) or {}), f: cid}
            own = {k: v for k, v in own.items() if v}
            check = getattr(i.client, "channel_setting_refusal", None)
            if own and check is not None and (why := await check(self.reg, own)):
                await self.channels(i, tid, f"❌ {why}")
                return
            note = await self._write(i, tc.set_channels, tid, own)
            await self.channels(i, tid, note or channel_pick_note(i.client, f, cid))

        async def picked(i: discord.Interaction, chans: list) -> None:
            await put(i, str(chans[0].id) if chans else "")

        async def cleared(i: discord.Interaction) -> None:
            await put(i, "")

        async def back(i: discord.Interaction) -> None:
            await self.channels(i, tid)
        await self.show(interaction, f"**{self.reg.local12(c.time(tid).starts_at)}**\n{F[f]}: {channel_mention_words(self.reg, f, cur, c.event_channels, 'channel_plans')}\n"
                                     f"-# {PAGE_WORDS['schedule_field_help'][f]}",
                        _text_channel_select("Pick the channel", picked), self.button("Use the plan's channel" if c.event_channels.get(f) else "Use the guild's channel", cleared, disabled=not cur),
                        self.button("Back", back))

    async def confirm_box(self, interaction: discord.Interaction) -> None:
        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        def box() -> dict:
            _warnings, beside = dt.clash(interaction.client, self.reg, c)
            return cq.times_confirm_box(self.reg, c, lambda cid: f"<#{cid}>", beside=beside)

        await self.decide_box(interaction, box(), do=self.do_confirm, refresh=box, back=self.channels)

    async def post_now_box(self, interaction: discord.Interaction, tid: str | None) -> None:
        c = self.choice(interaction)
        if c is None or tid is None:
            await self.finish(interaction, tc.GONE)
            return

        def box() -> dict:
            beside = dt.clash(interaction.client, self.reg, c)[1]
            return cq.times_post_now_box(self.reg, c, tid, lambda cid: f"<#{cid}>", beside={k: v for k, v in beside.items() if k == tid})

        async def do(i: discord.Interaction, _values: dict[str, str]) -> None:
            c2 = self.choice(i)
            try:
                if c2 is None:
                    raise RegistryError(tc.GONE)
                line = await dt.post_now(i.client, self.reg, c2, tid, i.user.display_name, i.user.id)
            except RegistryError as e:
                await self.plan(i, f"❌ {e}")
                return
            await self.plan(i, f"✅ {line}.")

        async def back(i: discord.Interaction) -> None:
            await self.channels(i, tid)
        await self.decide_box(interaction, box(), do=do, refresh=box, back=back)

    async def do_confirm(self, interaction: discord.Interaction, _values: dict[str, str]) -> None:
        c = self.choice(interaction)
        try:
            if c is None:
                raise RegistryError(tc.GONE)
            line = await dt.confirm(interaction.client, self.reg, c, interaction.user.display_name, interaction.user.id)
        except RegistryError as e:
            await self.finish(interaction, f"❌ {e}")
            return
        await self.finish(interaction, f"✅ {line}.")

    async def cancel_times(self, interaction: discord.Interaction) -> None:
        c = self.choice(interaction)
        if c is None:
            await self.finish(interaction, tc.GONE)
            return
        await self.decide_box(interaction, cq.times_cancel_box(self.reg, c), do=self.do_cancel, refresh=lambda: cq.times_cancel_box(self.reg, c), back=self.plan)

    async def do_cancel(self, interaction: discord.Interaction, _values: dict[str, str]) -> None:
        c = self.choice(interaction)
        try:
            if c is None:
                raise RegistryError(tc.GONE)
            line = await dt.cancel(interaction.client, self.reg, c, interaction.user.display_name, interaction.user.id)
        except RegistryError as e:
            await self.finish(interaction, f"❌ {e}")
            return
        await self.finish(interaction, f"✅ {line}.")


@flow("raid_times")
async def open_raid_times(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    if not await officer_only(interaction, reg):
        return
    await TimesWizard(reg, interaction.user.id).start(interaction)
