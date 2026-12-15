"""/me professions · /roster professions (design §5.60): a hub per character — its professions, skills and notable
recipes — with Add profession… · Change skill… · Add recipe… · Remove…, each ending on THE decide screen with
consequences.profession_consequence's sentences, written as a one-row table through MemberWizard.save_rows (THE
character verb). Profession and skill are selects (the Wizard rule: a number is a preset select). With the game's
recipe list (armory link §4.4) Add recipe… is a search: part of the name (prose, validated against the list, never
parsed) → a select of that profession's recipes → the decide screen; without a list a recipe's name is one prose field,
validated by Registry.check_professions. A linked character whose professions follow the armory shows its list and
why it is not edited here (Keep professions by hand in the character wizard), with no edit buttons. Never a DM."""
from __future__ import annotations

import discord

from . import consequences as cq
from . import professions as pr
from .flows_armory import synced, synced_sentence
from .flows_roster import MemberWizard, _ico, _stop_at_entry
from .professions import SKILL_UNSAID
from .registry import RECIPE_NAME_MAX, RegisteredCharacter, Registry, RegistryError
from .wizard import MAX_OPTIONS, Field, Form, Opt, flow

NUMBER_WORDS = {1: "One", 2: "Two", 3: "Three", 4: "Four"}
PICK_MAX = MAX_OPTIONS  # one select's worth of recipes
NOT_SAID = "unsaid"  # the skill select's first option: the skill is not said yet (recorded as None)


def skill_hint(skill: int | None) -> str:
    return f"skill {skill}" if skill is not None else SKILL_UNSAID


def skill_steps(cap: int) -> list[int]:
    """The skill a person picks: 1 (just learned), every 25 up to 25 below the cap, then every 5 to the cap — the last
    stretch is where the notable recipes sit (285, 290, 300)."""
    top = list(range(max(cap - 20, 25), cap + 1, 5))
    return [1] + [s for s in range(25, cap - 20, 25) if s < top[0]] + top


HUB_RECIPES = 8  # the hub names a profession's recipes up to here; a longer book (the armory's) is a count


def recipes_words(recipes) -> str:
    """A profession's recipes on the hub's line: their names while they are few, else how many (the Professions page
    has them all); nothing for none."""
    if not recipes:
        return ""
    if len(recipes) <= HUB_RECIPES:
        return " · " + ", ".join(r.name for r in recipes)
    return f" · {len(recipes)} recipes"


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class ProfessionsWizard(MemberWizard):
    """One member's characters' professions: `/me professions` (self mode) and `/roster professions member:` (an officer)."""

    def __init__(self, reg: Registry, owner_id: int, member: discord.abc.User, *, self_mode: bool):
        super().__init__(reg, owner_id, member, title="Your professions" if self_mode else "Professions", self_mode=self_mode)

    # ---- entry and the character
    async def start(self, interaction: discord.Interaction) -> None:
        m = self.member()
        chars = self.indexed()
        if not m or not chars:
            await self.finish(interaction, "You have no characters yet. Register your main on the registration card or the Me page, then add its professions." if self.self_mode
                              else f"{self.member_name} has no registered characters, so there is nothing to record professions on.")
            return
        keep = self.draft.get("label")
        self.draft = {"rev": self.reg.characters_rev(m)}
        hit = next(((i, c) for i, c in chars if c.label == keep), None) or (chars[0] if len(chars) == 1 else None)
        if hit:
            self.draft.update(idx=hit[0], label=hit[1].label)
            await self.hub(interaction)
            return
        await self.pick_char(interaction)

    async def pick_char(self, interaction: discord.Interaction) -> None:
        await self.show(interaction, "Whose professions?", self.select("Pick the character", self.char_opts(self.indexed(), _ico(interaction), self.draft.get("idx")), self.char_picked),
                        self.button("Cancel", self.cancel))

    async def char_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        idx = int(values[0])
        self.draft.update(idx=idx, label=self.member().characters[idx].label)
        await self.hub(interaction)

    def char(self) -> RegisteredCharacter:
        return self.reread()[1]

    def entries(self, c: RegisteredCharacter) -> list[dict]:
        return self.reg.professions_entries(c)

    def name(self, pid: str) -> str:
        return self.reg.profile.profession(pid).name

    def trades_full(self, c: RegisteredCharacter) -> bool:
        prof = self.reg.profile
        return sum(1 for p in c.professions if prof.profession(p.id).group != "secondary") >= prof.profession_rules["trade_slots"]

    def open_professions(self, c: RegisteredCharacter):
        have, full = {p.id for p in c.professions}, self.trades_full(c)
        return [d for d in self.reg.profile.professions.values() if d.id not in have and not (full and d.group != "secondary")]

    def makers(self, c: RegisteredCharacter):
        return [p for p in c.professions if pr.has_recipes(self.reg, p.id)]

    # ---- the hub
    async def hub(self, interaction: discord.Interaction) -> None:
        try:
            c = self.char()
        except RegistryError as e:
            await self.refuse(interaction, str(e), self.start, "Start over")
            return
        self.draft.pop("pid", None)
        prof = self.reg.profile
        if c.professions:
            lines = [f"**{c.label}**"] + [(f"• **{self.name(p.id)} {p.skill}**" if p.skill is not None else f"• **{self.name(p.id)}** · {SKILL_UNSAID}")
                                          + (f" · {spec}" if (spec := pr.specialization_of(self.reg, p)) else "")
                                          + recipes_words(p.recipes) for p in c.professions]
        else:
            lines = [f"**{c.label}** · {self.reg.professions_summary(c)}. Press Add profession to record the first one."]
        if synced(c):  # the armory keeps them (armory link §5.4): shown, never edited here, with why and what to do
            lines.append(synced_sentence(c, self_mode=self.self_mode))
            items = [self.button("Other character", self.pick_char)] if len(self.indexed()) > 1 else []
            await self.show(interaction, "\n".join(lines)[:1800], *items, self.button("Done", self.cancel))
            return
        if self.trades_full(c):
            slots = prof.profession_rules["trade_slots"]
            free = [d.name for d in self.open_professions(c)]
            lines.append(f"{NUMBER_WORDS.get(slots, str(slots))} trades are taken." + (f" {_join(free)} {'is' if len(free) == 1 else 'are'} open." if free else ""))
        items = []
        if self.open_professions(c):
            items.append(self.button("Add profession", self.add_profession, discord.ButtonStyle.primary))
        if c.professions:
            items.append(self.button("Change skill", self.change_skill))
        if self.makers(c):
            items.append(self.button("Add recipe", self.add_recipe))
        if c.professions:
            items.append(self.button("Remove", self.remove))
        if len(self.indexed()) > 1:
            items.append(self.button("Other character", self.pick_char))
        items.append(self.button("Cancel", self.cancel))
        await self.show(interaction, "\n".join(lines)[:1800], *items)

    # ---- add a profession / change a skill: profession select → skill select → decide
    async def add_profession(self, interaction: discord.Interaction) -> None:
        c = self.char()
        opts = [Opt(d.id, d.name, d.group) for d in self.open_professions(c)]
        if not opts:
            await self.refuse(interaction, f"{c.label} already has every profession it can take.", self.hub, "Back")
            return
        await self.show(interaction, f"Which profession does **{c.label}** have?", self.select("Pick the profession", opts, self.profession_picked),
                        self.button("Back", self.hub), self.button("Cancel", self.cancel))

    async def change_skill(self, interaction: discord.Interaction) -> None:
        c = self.char()
        opts = [Opt(p.id, self.name(p.id), skill_hint(p.skill)) for p in c.professions]
        await self.show(interaction, f"Which of **{c.label}**'s professions changed?", self.select("Pick the profession", opts, self.profession_picked),
                        self.button("Back", self.hub), self.button("Cancel", self.cancel))

    async def profession_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["pid"] = values[0]
        c = self.char()
        now = next((p.skill for p in c.professions if p.id == values[0]), None)
        steps = skill_steps(self.reg.profile.profession_rules["skill_cap"])
        if now is not None and now not in steps:
            steps = sorted({*steps, now})
        unsaid_now = now is None and values[0] in {p.id for p in c.professions}
        opts = [Opt(NOT_SAID, "Not said yet", "now" if unsaid_now else "say it later", default=unsaid_now)]
        opts += [Opt(str(s), str(s), "now" if s == now else None, default=s == now) for s in steps]
        await self.show(interaction, f"How far along is **{c.label}**'s {self.name(values[0])}?", self.select("Pick the skill", opts, self.skill_picked),
                        self.button("Back", self.hub), self.button("Cancel", self.cancel))

    async def skill_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        c, pid = self.char(), self.draft["pid"]
        entries = self.entries(c)
        skill = None if values[0] == NOT_SAID else int(values[0])
        hit = next((e for e in entries if e["id"] == pid), None)
        if hit is None:
            entries.append({"id": pid, "skill": skill, "recipes": []})
        else:
            hit["skill"] = skill
        await self.review(interaction, entries)

    # ---- add a recipe: (which profession makes it) → one prose field → decide
    async def add_recipe(self, interaction: discord.Interaction) -> None:
        c = self.char()
        makers = self.makers(c)
        if not makers:
            await self.refuse(interaction, f"None of {c.label}'s professions makes things, so it has no recipes to add.", self.hub, "Back")
            return
        if len(makers) == 1:
            self.draft["pid"] = makers[0].id
            await self.recipe_form(interaction)
            return
        await self.show(interaction, "Which of the professions makes the recipe?",
                        self.select("Which profession makes it?", [Opt(p.id, self.name(p.id), skill_hint(p.skill)) for p in makers], self.recipe_profession),
                        self.button("Back", self.hub), self.button("Cancel", self.cancel))

    async def recipe_profession(self, interaction: discord.Interaction, values: list[str]) -> None:
        self.draft["pid"] = values[0]
        await self.recipe_form(interaction)

    async def recipe_form(self, interaction: discord.Interaction) -> None:
        if self.reg.profile.has_recipe_list:  # a search over the game's list: prose validated against it, never parsed
            field = Field("recipe", "Part of the recipe's name", description="Like devilsaur or ironfeather sh. You pick the recipe next.", max_length=RECIPE_NAME_MAX)
        else:
            field = Field("recipe", "The recipe's name", description="Kept as you write it, like Devilsaur Gauntlets.", max_length=RECIPE_NAME_MAX)
        await self.open_form(interaction, Form(f"{self.name(self.draft['pid'])}: add a recipe", [field], self.recipe_typed))

    async def recipe_typed(self, interaction: discord.Interaction, values: dict[str, str]) -> None:
        if interaction.user.id != self.owner_id:  # a Modal has no interaction_check
            await interaction.response.send_message("This belongs to someone else's wizard.", ephemeral=True)
            return
        why = await self.guard(interaction) if self.guard else None
        if why:
            await self.finish(interaction, why)
            return
        c = self.char()
        entries = self.entries(c)
        hit = next((e for e in entries if e["id"] == self.draft["pid"]), None)
        if hit is None:
            await self.refuse(interaction, f"{self.name(self.draft['pid'])} is no longer on {c.label}'s record.", self.hub, "Back")
            return
        if self.reg.profile.has_recipe_list:
            await self.recipe_hits(interaction, values.get("recipe", ""))
            return
        hit["recipes"].append({"name": values.get("recipe", ""), "id": None})
        await self.review(interaction, entries)

    async def recipe_hits(self, interaction: discord.Interaction, text: str) -> None:
        """The search's answer: up to PICK_MAX recipes of THIS profession from the game's list (the value is the recipe
        id; the category tells same-name recipes apart — R6), or NOT_A_RECIPE on the same screen with Search again…."""
        pid = self.draft["pid"]
        found = pr.list_hits(self.reg, text, profession=pid)
        c = self.char()
        held = {r.id for p in c.professions if p.id == pid for r in p.recipes if r.id is not None}
        hits = [r for r in found if r.id not in held]  # what the character already has is not offered again
        again = self.button("Search again", self.recipe_form, discord.ButtonStyle.primary)
        if not hits:
            said = (f"{c.label} already has every {self.name(pid)} recipe that matches. Search again for another one." if found
                    else pr.NOT_A_RECIPE + f" Search {self.name(pid)}'s recipes again, by part of the name.")
            await self.show(interaction, said, again, self.button("Back", self.hub), self.button("Cancel", self.cancel))
            return
        text = f"Which {self.name(pid)} recipe?"
        if len(hits) > PICK_MAX:
            text += f" {len(hits)} recipes match. The first {PICK_MAX} are listed. Search again to narrow it down."
        opts = [Opt(str(r.id), r.name, r.category or None) for r in hits[:PICK_MAX]]
        await self.show(interaction, text, self.select("Pick the recipe", opts, self.recipe_picked), again,
                        self.button("Back", self.hub), self.button("Cancel", self.cancel))

    async def recipe_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        c = self.char()
        entries = self.entries(c)
        hit = next((e for e in entries if e["id"] == self.draft["pid"]), None)
        if hit is None:
            await self.refuse(interaction, f"{self.name(self.draft['pid'])} is no longer on {c.label}'s record.", self.hub, "Back")
            return
        hit["recipes"].append({"id": int(values[0])})
        await self.review(interaction, entries)

    # ---- remove a profession or one recipe
    async def remove(self, interaction: discord.Interaction, page: int = 0) -> None:
        c = self.char()
        opts = [Opt(f"p:{p.id}", self.name(p.id), "the profession and its recipes") for p in c.professions]
        opts += [Opt(f"r:{p.id}:{i}", r.name, f"{self.name(p.id)} recipe") for p in c.professions for i, r in enumerate(p.recipes)]
        await self.show(interaction, f"What comes off **{c.label}**'s record?", *self.paged("Pick what to remove", opts, page, self.remove_picked, self._remove_page),
                        self.button("Back", self.hub), self.button("Cancel", self.cancel))

    def _remove_page(self, page: int):
        async def go(interaction: discord.Interaction) -> None:
            await self.remove(interaction, page)
        return go

    async def remove_picked(self, interaction: discord.Interaction, values: list[str]) -> None:
        c = self.char()
        entries = self.entries(c)
        kind, _, rest = values[0].partition(":")
        if kind == "p":
            entries = [e for e in entries if e["id"] != rest]
        else:
            pid, _, idx = rest.partition(":")
            hit = next((e for e in entries if e["id"] == pid), None)
            if hit is not None:
                hit["recipes"] = [r for i, r in enumerate(hit["recipes"]) if i != int(idx)]
        await self.review(interaction, entries)

    # ---- THE confirm: profession_consequence's sentences, then one table save
    async def review(self, interaction: discord.Interaction, entries: list[dict]) -> None:
        try:
            c = self.char()
            said = cq.profession_consequence(self.reg, self.member(), c.label, entries, by_id=interaction.user.id)
            summary = self.reg.professions_summary(c.model_copy(update={"professions": self.reg.check_hand_professions(c, entries)}))
        except RegistryError as e:
            await self.refuse(interaction, str(e), self.hub, "Back")
            return
        self.draft["entries"] = entries
        label = c.label

        async def save(i: discord.Interaction, _note: str | None) -> None:
            await self.save_rows(i, [{"label": label, "professions": self.draft["entries"]}], f"{label}: {summary}.")

        await self.decide(interaction, "\n".join(said), do=save, do_label="Save")


@flow("me_professions")
async def open_me_professions(interaction: discord.Interaction, reg: Registry) -> None:
    """`/me professions`: your own characters' professions."""
    await ProfessionsWizard(reg, interaction.user.id, interaction.user, self_mode=True).start(interaction)


@flow("roster_professions")
async def open_roster_professions(interaction: discord.Interaction, reg: Registry, *, member: discord.abc.User) -> None:
    """`/roster professions member:`: an officer on someone's record (yourself → your own, self mode)."""
    if member.id == interaction.user.id:
        await ProfessionsWizard(reg, interaction.user.id, interaction.user, self_mode=True).start(interaction)
        return
    if await _stop_at_entry(interaction, reg):
        return
    await ProfessionsWizard(reg, interaction.user.id, member, self_mode=False).start(interaction)
