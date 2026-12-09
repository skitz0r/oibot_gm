"""`/raid assign` (plan 2026-12-02-board-assignments Task 9; spec §5 "Discord, officers"): the officers' Assignments
wizard. The event (flows_raid.with_run, officers only) → the roster, only when the event keeps several → the hub: the
roster's assignments as the board post prints them (assignments.post_sections) and Debuffs · each group of kits
(Totems, spec §9) · Blessings · Custom · Done, a part's button only when someone on the roster can do it
(assignments.view). Debuffs: a row → a multi-select of its candidates (the spell as each one's description; several may
keep one debuff up, none picked takes it off everyone shown) / an ungrouped kit's person → a choice or None. A group: a person → one of its kits (what they bring now as its description) → a choice or None, and
back to that person's kits. Blessings: a paladin → a blessing for every class,
or a class then a blessing. Custom: a label (or Add a label → a Form with one text field) → the roster's people, a
multi-select whose submit puts the newly picked on and takes the dropped off; Remove the label.

Every pick is one RaidMixin.assign(via="discord") at once (no Confirm: each press is one press to undo, as on the site)
and the hub is drawn again; a refusal is AssignError's one sentence with Back. No explanatory sentence on any screen
(the owner's rule for this feature). Words are PAGE_WORDS["assignments"], the site's."""
from __future__ import annotations

import discord

from . import assignments as asg
from .assignments import ENDED
from .constants import PAGE_WORDS
from .flows_armory import bounded
from .flows_event import adopt
from .flows_raid import officer_only, with_run
from .flows_roster import OfficerWizard
from .raid_views import raid_name
from .registry import Registry
from .wizard import Field, Form, Opt, Wizard, flow

W = PAGE_WORDS["assignments"]
NOTHING, ADD = "None", "+"
NO_EVENT = "No event is live, so there is nobody to assign."


class AssignWizard(OfficerWizard):
    """One roster's assignments on one event (its key, re-read at every screen). `self.targets` maps the option values
    of the screen on show to what they stand for, so a value a person picks is never parsed."""

    def __init__(self, reg: Registry, rs, owner_id: int, key: str):
        super().__init__(reg, owner_id, title=W["title"])
        self.rs, self.key, self.r, self.page = rs, key, 0, 0
        self.targets: dict[str, tuple] = {}

    def ev(self):
        return self.rs.events.get(self.key)

    def view(self, ev) -> dict:
        return asg.view(self.reg, ev, self.r)

    def live_view(self) -> dict | None:
        """The roster's view now, or None when the event left the store (the caller goes to the hub, which ends with
        the sentence)."""
        ev = self.ev()
        return self.view(ev) if ev is not None else None

    def ico(self, i: discord.Interaction, cls: str) -> str | None:
        ico = getattr(i.client, "ico", None)
        return (ico("class", cls) or None) if ico and cls else None

    def back(self) -> discord.ui.Button:
        return self.button("Back", self.hub)

    def to_page(self, screen):
        def goto(page: int):
            async def go(i: discord.Interaction) -> None:
                self.page = page
                await screen(i)
            return go
        return goto

    async def paged_show(self, i: discord.Interaction, text: str, placeholder: str, opts: list[Opt], on_pick, screen, *extra) -> None:
        """A screen of one select (paged 25 at a time, OfficerWizard.paged), then `extra` buttons, then Back."""
        await self.show(i, text, *self.paged(placeholder, opts, self.page, on_pick, self.to_page(screen)), *extra, self.back())

    # ---- the roster, then the hub
    async def start(self, i: discord.Interaction) -> None:
        ev = self.ev()
        if ev is None:
            await self.finish(i, ENDED)
            return
        n = asg.roster_count(self.reg, ev)
        if n <= 1:
            await self.hub(i)
            return

        async def picked(it: discord.Interaction, values: list[str]) -> None:
            self.r = int(values[0])
            await self.hub(it)
        self.title = f"{raid_name(self.reg, ev)} · {W['title']}"
        await self.show(i, "", self.select("Pick the roster", [Opt(str(r), f"Roster {r + 1}") for r in range(n)], picked),
                        self.button("Cancel", self.cancel))

    def hub_text(self, ev) -> str:
        lines = []
        for heading, rows in asg.post_sections(self.reg, ev, self.r):
            lines += [f"**{heading}**", *rows]
        return "\n".join(bounded(lines, 1800))

    async def hub(self, i: discord.Interaction) -> None:
        ev = self.ev()
        if ev is None:
            await self.finish(i, ENDED)
            return
        several = asg.roster_count(self.reg, ev) > 1
        self.title = f"{raid_name(self.reg, ev)} · " + (f"Roster {self.r + 1} · " if several else "") + W["title"]
        self.page, self.targets = 0, {}
        v = self.view(ev)
        items = []
        if v["rows"] or v["kits"]:
            items.append(self.button(W["debuffs"], self.debuffs))
        for g in v["groups"]:
            items.append(self.button(g["name"], self.to_group(g["id"])))
        if v["blessings"]:
            items.append(self.button(W["blessings"], self.blessings))
        items += [self.button(W["custom"], self.custom), self.button("Done", self.done, discord.ButtonStyle.primary)]
        await self.show(i, self.hub_text(ev), *items)

    async def done(self, i: discord.Interaction) -> None:
        ev = self.ev()
        await self.finish(i, self.hub_text(ev) if ev else ENDED)

    # ---- the one write
    async def write(self, i: discord.Interaction, field: str, member: str = "", value: str = "", text: str = "", *, then=None) -> None:
        """RaidMixin.assign at once, then the hub (or `then`); a refusal is its one sentence with Back."""
        if not i.response.is_done():
            await i.response.defer()  # Discord's 3 seconds: the save is a git commit
        ev = self.ev()
        try:
            if ev is None:
                raise asg.AssignError(ENDED)
            await i.client.assign(self.reg, self.rs, ev, self.r, field, member, value, text,
                                  by=i.user.display_name, by_id=i.user.id, via="discord")
        except asg.AssignError as e:
            await self.show(i, f"❌ {e}", self.back())
            return
        self.mark_saved()
        await (then or self.hub)(i)

    # ---- Debuffs: a row or a kit's person → who / what
    async def debuffs(self, i: discord.Interaction) -> None:
        v = self.live_view()
        if v is None:
            await self.hub(i)
            return
        self.targets = {}
        opts = []
        for row in v["rows"]:
            key = f"r{len(self.targets)}"
            self.targets[key] = ("row", row["id"])
            opts.append(Opt(key, row["name"]))
        for kit in v["kits"]:
            for p in kit["who"]:
                key = f"k{len(self.targets)}"
                self.targets[key] = ("kit", kit["id"], p["name"])
                opts.append(Opt(key, f"{kit['name']} · {p['name']}", emoji=self.ico(i, p["cls"])))
        await self.paged_show(i, f"**{W['debuffs']}**", "Pick a debuff", opts, self.debuff_picked, self.debuffs)

    async def debuff_picked(self, i: discord.Interaction, values: list[str]) -> None:
        self.page, self.draft["debuff"] = 0, self.targets.get(values[0])
        await self.debuff(i)

    async def debuff(self, i: discord.Interaction) -> None:
        t = self.draft.get("debuff")
        v = self.live_view()
        if v is None:
            await self.hub(i)
            return
        if t and t[0] == "row":
            row = next((x for x in v["rows"] if x["id"] == t[1]), None)
            if row is None:
                await self.hub(i)
                return
            opts = [Opt(f"p{n}", p["name"], p["spell"], emoji=self.ico(i, p["cls"]), default=p["on"]) for n, p in enumerate(row["who"])]
            self.targets = {f"p{n}": p["name"] for n, p in enumerate(row["who"])}
            items = self.paged("Pick who keeps it up", opts, self.page, self.row_picked, self.to_page(self.debuff))
            items[0].min_values, items[0].max_values = 0, len(items[0].options)  # several people may keep one debuff up
            await self.show(i, f"**{discord.utils.escape_markdown(row['name'])}**", *items, self.back())
            return
        kit = next((x for x in v["kits"] if t and x["id"] == t[1]), None)
        who = next((p for p in (kit["who"] if kit else []) if p["name"] == t[2]), None)
        if who is None:
            await self.hub(i)
            return
        opts = [Opt("x", NOTHING, default=not who["choice"])] + [Opt(f"c{n}", c["name"], default=c["id"] == who["choice"]) for n, c in enumerate(kit["choices"])]
        self.targets = {f"c{n}": c["id"] for n, c in enumerate(kit["choices"])}
        title = f"**{discord.utils.escape_markdown(kit['name'])} · {discord.utils.escape_markdown(who['name'])}**"
        await self.paged_show(i, title, f"Pick what {who['name']} brings", opts, self.kit_picked, self.debuff)

    async def row_picked(self, i: discord.Interaction, values: list[str]) -> None:
        """The multi-select's submit: give the row to each newly picked person, take it off each one unpicked (ruling R7,
        never a toggle), of the people on this page only, as the screen drew them; back to the hub."""
        _, row_id = self.draft["debuff"]
        v = self.live_view()
        row = next((x for x in (v["rows"] if v else []) if x["id"] == row_id), None)
        now = {p["name"] for p in row["who"] if p["on"]} if row else set()  # already as the officer wants: nothing to write
        await self.apply_diff(i, values, lambda name, on: (f"row:{row_id}", name, "" if on else "off", ""), self.hub, now=now)

    async def kit_picked(self, i: discord.Interaction, values: list[str]) -> None:
        _, kit_id, name = self.draft["debuff"]
        choice = self.targets.get(values[0], "")
        v = self.live_view()
        kit = next((x for x in (v["kits"] if v else []) if x["id"] == kit_id), None)
        now = next((p["choice"] for p in (kit["who"] if kit else []) if p["name"] == name), None)
        if now is not None and now == choice:  # what is stored already (None on None): no write, no log line
            await self.hub(i)
            return
        await self.write(i, f"kit:{kit_id}", name, choice)

    # ---- a group of kits (Totems): a person → one of its kits → a choice
    def to_group(self, gid: str):
        async def go(i: discord.Interaction) -> None:
            self.page, self.draft["group"] = 0, gid
            await self.group(i)
        return go

    def group_view(self) -> tuple[dict | None, dict | None]:
        """(the group on show, the person picked in it) read now; either None when it is gone."""
        v = self.live_view()
        g = next((x for x in (v["groups"] if v else []) if x["id"] == self.draft.get("group")), None)
        who = next((p for p in (g["who"] if g else []) if p["name"] == self.draft.get("bringer")), None)
        return g, who

    async def group(self, i: discord.Interaction) -> None:
        g, _ = self.group_view()
        if g is None:
            await self.hub(i)
            return
        self.targets = {f"p{n}": p["name"] for n, p in enumerate(g["who"])}
        opts = [Opt(f"p{n}", p["name"], emoji=self.ico(i, p["cls"])) for n, p in enumerate(g["who"])]
        kits = self.reg.profile.assignments.grouped(g["id"])
        who = asg.giver(self.reg, sorted({x for k in kits for x in k.providers}))
        pick = f"Pick {'an' if who[:1] in 'aeiou' else 'a'} {who}" if who else f"Pick who brings {g['name']}"
        await self.paged_show(i, f"**{discord.utils.escape_markdown(g['name'])}**", pick, opts, self.bringer_picked, self.group)

    async def bringer_picked(self, i: discord.Interaction, values: list[str]) -> None:
        self.page, self.draft["bringer"] = 0, self.targets.get(values[0], "")
        await self.bringer(i)

    async def bringer(self, i: discord.Interaction) -> None:
        g, who = self.group_view()
        if who is None:
            await self.hub(i)
            return
        names = {c["id"]: {x["id"]: x["name"] for x in c["choices"]} for c in g["columns"]}
        opts = [Opt(f"k{n}", c["name"], names[c["id"]].get(who["picks"].get(c["id"], ""))) for n, c in enumerate(g["columns"])]
        self.targets = {f"k{n}": c["id"] for n, c in enumerate(g["columns"])}
        title = f"**{discord.utils.escape_markdown(g['name'])} · {discord.utils.escape_markdown(who['name'])}**"
        await self.show(i, title, self.select(f"Pick what {who['name']} brings", opts, self.column_picked),
                        self.button("Back", self.group))

    async def column_picked(self, i: discord.Interaction, values: list[str]) -> None:
        self.draft["column"] = self.targets.get(values[0], "")
        await self.column(i)

    async def column(self, i: discord.Interaction) -> None:
        g, who = self.group_view()
        col = next((c for c in (g["columns"] if g else []) if c["id"] == self.draft.get("column")), None)
        if who is None or col is None:
            await self.hub(i)
            return
        cur = who["picks"].get(col["id"], "")
        opts = [Opt("x", NOTHING, default=not cur)] + [Opt(f"c{n}", c["name"], default=c["id"] == cur) for n, c in enumerate(col["choices"])]
        self.targets = {f"c{n}": c["id"] for n, c in enumerate(col["choices"])}
        title = f"**{discord.utils.escape_markdown(col['name'])} · {discord.utils.escape_markdown(who['name'])}**"
        await self.show(i, title, self.select(f"Pick what {who['name']} brings", opts, self.group_choice_picked),
                        self.button("Back", self.bringer))

    async def group_choice_picked(self, i: discord.Interaction, values: list[str]) -> None:
        choice = self.targets.get(values[0], "")
        _, who = self.group_view()
        kit_id = self.draft["column"]
        if who is not None and who["picks"].get(kit_id, "") == choice:  # what is stored already: no write, no log line
            await self.bringer(i)
            return
        await self.write(i, f"kit:{kit_id}", self.draft["bringer"], choice, then=self.bringer)

    # ---- Blessings: a paladin → every class, or a class → a blessing
    def blessing_opts(self, bl: dict, cur: str, *, none: bool = True) -> list[Opt]:
        opts = [Opt(f"b{n}", c["name"], default=c["id"] == cur) for n, c in enumerate(bl["choices"])]
        self.targets.update({f"b{n}": c["id"] for n, c in enumerate(bl["choices"])})
        return ([Opt("x", NOTHING, default=not cur)] if none else []) + opts

    async def blessings(self, i: discord.Interaction) -> None:
        v = self.live_view()
        bl = v["blessings"] if v else None
        if not bl:
            await self.hub(i)
            return
        self.targets = {f"p{n}": row["name"] for n, row in enumerate(bl["rows"])}
        cls = {p["name"]: p["cls"] for p in v["people"]}
        opts = [Opt(f"p{n}", row["name"], emoji=self.ico(i, cls.get(row["name"], ""))) for n, row in enumerate(bl["rows"])]
        who = asg.giver(self.reg)  # the profile's word: no class name in Python
        pick = f"Pick {'an' if who[:1] in 'aeiou' else 'a'} {who}" if who else f"Pick who gives {W['blessings']}"
        await self.paged_show(i, f"**{W['blessings']}**", pick, opts, self.paladin_picked, self.blessings)

    async def paladin_picked(self, i: discord.Interaction, values: list[str]) -> None:
        self.page, self.draft["giver"] = 0, self.targets.get(values[0], "")
        await self.paladin(i)

    def paladin_row(self) -> tuple[dict | None, dict | None]:
        v = self.live_view()
        bl = v["blessings"] if v else None
        row = next((x for x in (bl["rows"] if bl else []) if x["name"] == self.draft.get("giver")), None)
        return bl, row

    async def paladin(self, i: discord.Interaction) -> None:
        bl, row = self.paladin_row()
        if row is None:
            await self.hub(i)
            return
        self.targets = {}
        every = self.select(W["all"], self.blessing_opts(bl, row["all"]), self.every_picked)
        names = {c["id"]: c["name"] for c in bl["choices"]}
        classes = [Opt(f"k{n}", c, names.get(row["cells"].get(c, "")), emoji=self.ico(i, c)) for n, c in enumerate(bl["classes"])]
        self.targets.update({f"k{n}": c for n, c in enumerate(bl["classes"])})
        await self.show(i, f"**{discord.utils.escape_markdown(row['name'])}**", every,
                        *self.paged("Pick a class", classes, self.page, self.class_picked, self.to_page(self.paladin)),
                        self.button("Back", self.blessings))

    async def every_picked(self, i: discord.Interaction, values: list[str]) -> None:
        choice = self.targets.get(values[0], "")
        _, row = self.paladin_row()
        if row is not None and not choice and not row["all"] and not any(row["cells"].values()):  # gives nothing already
            await self.paladin(i)
            return
        if row is not None and choice and row["all"] == choice and all(c == choice for c in row["cells"].values()):
            await self.paladin(i)
            return
        await self.write(i, "bless:*", self.draft["giver"], choice, then=self.paladin)

    async def class_picked(self, i: discord.Interaction, values: list[str]) -> None:
        self.draft["class"] = self.targets.get(values[0], "")
        await self.one_class(i)

    async def one_class(self, i: discord.Interaction) -> None:
        bl, row = self.paladin_row()
        cls = self.draft.get("class", "")
        if row is None or cls not in bl["classes"]:
            await self.hub(i)
            return
        self.targets = {}
        title = f"**{discord.utils.escape_markdown(row['name'])} · {cls}**"
        await self.show(i, title, self.select("Pick a blessing", self.blessing_opts(bl, row["cells"].get(cls, "")), self.cell_picked),
                        self.button("Back", self.paladin))

    async def cell_picked(self, i: discord.Interaction, values: list[str]) -> None:
        choice = self.targets.get(values[0], "")
        cls = self.draft["class"]
        ev = self.ev()
        ra = ev.assignments.get(str(self.r)) if ev is not None else None
        stored = (ra.blessings.get(self.draft["giver"]) or {}) if ra is not None else {}
        # the no-op is judged on the cell's OWN pick, never on what it gets from All: a class given All's blessing is
        # stored, so it keeps it when All changes. No cell and no All is "none" already.
        own = stored[cls] if cls in stored else (None if "*" in stored else "")
        if own == choice:
            await self.paladin(i)
            return
        await self.write(i, f"bless:{self.draft['class']}", self.draft["giver"], self.targets.get(values[0], ""), then=self.paladin)

    # ---- Custom: a label → its people; Add a label; Remove the label
    async def custom(self, i: discord.Interaction) -> None:
        v = self.live_view()
        if v is None:
            await self.hub(i)
            return
        self.targets = {f"l{n}": lb["text"] for n, lb in enumerate(v["labels"])}
        opts = [Opt(ADD, W["add_label"])] + [Opt(f"l{n}", lb["text"]) for n, lb in enumerate(v["labels"])]
        await self.paged_show(i, f"**{W['custom']}**", "Pick a label", opts, self.label_picked, self.custom)

    async def label_picked(self, i: discord.Interaction, values: list[str]) -> None:
        if values[0] == ADD:
            await self.open_form(i, Form(W["add_label"], [Field("text", W["label_field"], max_length=asg.LABEL_MAX)], self.label_added))
            return
        self.page, self.draft["label"] = 0, self.targets.get(values[0], "")
        await self.label(i)

    async def label_added(self, i: discord.Interaction, values: dict[str, str]) -> None:
        text = values.get("text", "")
        self.draft["label"] = text.strip()
        await self.write(i, "label", "", "add", text, then=self.label)

    async def label(self, i: discord.Interaction) -> None:
        v = self.live_view()
        lb = next((x for x in (v["labels"] if v else []) if x["text"] == self.draft.get("label")), None)
        if lb is None:
            await self.hub(i)
            return
        on = {p["name"] for p in lb["who"]}
        opts = [Opt(f"m{n}", p["name"], emoji=self.ico(i, p["cls"]), default=p["name"] in on) for n, p in enumerate(v["people"])]
        self.targets = {f"m{n}": p["name"] for n, p in enumerate(v["people"])}
        items = self.paged(W["add_person"].format(label=lb["text"]), opts, self.page, self.people_picked, self.to_page(self.label))
        if opts:
            items[0].min_values, items[0].max_values = 0, len(items[0].options)
        await self.show(i, f"**{discord.utils.escape_markdown(lb['text'])}**", *items,
                        self.button(W["remove_label"].format(label=lb["text"]), self.label_dropped, discord.ButtonStyle.danger),
                        self.button("Back", self.custom))

    async def people_picked(self, i: discord.Interaction, values: list[str]) -> None:
        label = self.draft["label"]
        await self.apply_diff(i, values, lambda name, on: ("label", name, "on" if on else "off", label), self.label)

    async def apply_diff(self, i: discord.Interaction, values: list[str], call, then, *, now: set[str] | None = None) -> None:
        """A people multi-select's submit (a label's people, a debuff's keepers): the officer's own differences from the
        screen they saw — on for each newly picked, off for each they unpicked — of the people on this page only, each
        one assign of `call(name, on)` → (field, member, value, text). Someone another officer put on or took off since
        the screen was drawn, and left alone here, stays as that officer left them; `now` (who is on as stored now) skips a
        change another officer already made."""
        sel = next(s for s in self.children if isinstance(s, discord.ui.Select))
        shown = [self.targets[o.value] for o in sel.options if o.value in self.targets]
        picked = {self.targets[x] for x in values if x in self.targets}
        on = {self.targets[o.value] for o in sel.options if o.default and o.value in self.targets}  # as drawn, not as stored now
        if self.ev() is None:
            await self.hub(i)
            return
        if not i.response.is_done():
            await i.response.defer()
        for name in shown:
            if (name in picked) != (name in on) and (now is None or (name in picked) != (name in now)):
                ev = self.ev()
                try:
                    if ev is None:
                        raise asg.AssignError(ENDED)
                    field, member, value, text = call(name, name in picked)
                    await i.client.assign(self.reg, self.rs, ev, self.r, field, member, value, text,
                                          by=i.user.display_name, by_id=i.user.id, via="discord")
                except asg.AssignError as e:
                    await self.show(i, f"❌ {e}", self.back())
                    return
                self.mark_saved()
        await then(i)

    async def label_dropped(self, i: discord.Interaction) -> None:
        await self.write(i, "label", "", "drop", self.draft.get("label", ""), then=self.custom)


@flow("raid_assign")
async def open_raid_assign(interaction: discord.Interaction, reg: Registry, **_seed) -> None:
    """/raid assign: the event picker when several are live (each raid of an event has its own rosters, so no first-raid
    preference), then AssignWizard on it."""
    if not await officer_only(interaction, reg):
        return

    async def body(i: discord.Interaction, wiz: Wizard, rs, ev) -> None:
        if not ev:
            await wiz.finish(i, NO_EVENT)
            return
        await adopt(wiz, AssignWizard(reg, rs, i.user.id, ev.key)).start(i)
    await with_run(interaction, reg, title=W["title"], then=body, officer=True)
