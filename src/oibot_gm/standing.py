"""THE rank that seats and weighs loot (Jon, 2026-12-14: "order by in-game rank"). Where the guild is linked to the
armory and its roster has been read, a member's priority rank is their in-game rank, not the officer's own ranks:
'g<index>' (index 0 = guild master) when a linked character is on the roster, 'member' when the index isn't known,
'guest' when none of their characters is on it. A pug stays 'pug' and an alt character stays 'alt' (their rules are
unchanged). A guild with no roster read, and the test bench's puppets, keep the officer's rank (core / raider / trial /
social) as before. constants.rank_order orders them; loot.scoring.rank_key weighs them."""
from __future__ import annotations

PUG, ALT = "pug", "alt"


def guild_ranks_in_use(reg) -> bool:
    """The guild's in-game ranks decide: a guild is linked and its roster has been read."""
    from . import discord_armory
    return bool(discord_armory.roster_snapshot(reg)[1])


def seat_rank(reg, m) -> str:
    """The member's priority rank (their main's); 'unknown' with no main."""
    main = m.main if m is not None else None
    if main is None:
        return "unknown"
    if main.rank == PUG or m.test:
        return main.rank
    from . import discord_armory
    standing, idx = discord_armory.guild_standing(reg, m)
    if standing is None:
        return main.rank
    if standing == "guest":
        return "guest"
    return f"g{idx}" if idx is not None else "member"


RANKS_MAX = 10  # the game's cap on a guild's ranks


def raider_rank_words(n: int, reg=None) -> str:
    """Config's "Raiders" setting in words (GuildConfig.raider_rank, 1 = Guild Master): "Rank 3 and above", by the rank's own name once it has one."""
    from . import discord_armory
    words = discord_armory.rank_words(int(n) - 1, reg)
    return words if int(n) == 1 else f"{words} and above"


def parse_raider_rank(value) -> int:
    """'3', 3 or 'Rank 3' → 3; ValueError with the sentence a reader gets for anything outside the game's ranks."""
    s = str(value if value is not None else "").strip().lower().removeprefix("rank").removesuffix("and above").strip()
    if not s.isdecimal() or not 1 <= int(s) <= RANKS_MAX:
        raise ValueError(f"Raiders is a rank from 1 (Guild Master) to {RANKS_MAX}.")
    return int(s)


RANK_NAME_MAX = 30


def parse_rank_names(value) -> dict[int, str]:
    """The names an owner gives in-game ranks, {place: name}, from the site's {"3": "Big Guy"} or chat's
    '3: Big Guy, 4: Member'; an empty name takes that rank's name away. ValueError with the sentence a reader gets."""
    pairs = value.items() if isinstance(value, dict) else (x.partition(":")[::2] for x in str(value or "").split(",") if x.strip())
    out: dict[int, str] = {}
    for place, name in pairs:
        try:
            n = parse_raider_rank(place)
        except ValueError:
            raise ValueError(f"A rank is named by its place, from 1 (Guild Master) to {RANKS_MAX}, like 3: Officer.") from None
        name = " ".join(str(name or "").split())
        if len(name) > RANK_NAME_MAX:
            raise ValueError(f"{name[:RANK_NAME_MAX]}… is too long for a rank name. Use {RANK_NAME_MAX} characters or fewer.")
        if "," in name or ":" in name:
            raise ValueError(f"{name} can't be a rank name. Leave out the comma or colon.")
        out[n] = name
    return out


def ranks_in_use(reg) -> int:
    """How many in-game ranks the guild has as far as the bot can tell: the lowest one on the roster read, or named."""
    from . import discord_armory
    ranks = [r.rank + 1 for r in discord_armory.roster_snapshot(reg)[0] if r.rank is not None]
    return min(RANKS_MAX, max([reg.config.raider_rank, *reg.config.rank_names, *ranks]))


def rank_names_words(names: dict[int, str]) -> str:
    """Named ranks in words: "Rank 3: Big Guy, Rank 4: Member"; a name taken away reads "Rank 3: no name"."""
    return ", ".join(f"Rank {n}: {names[n] or 'no name'}" for n in sorted(names)) or "no names"


def is_raider(reg, m) -> bool | None:
    """Whether a member is a raider on the officers' No answer yet tab and the choice-of-times card (Jon, 2026-12-23 and 12-28): a linked character of theirs is
    in the guild at GuildConfig.raider_rank or above. A guest is not; None = nobody can tell (no guild linked, its roster
    not read, or a puppet). A guild member whose rank the roster read doesn't give counts as a raider, and so does anyone
    an officer marked Always a raider (Jon, 2026-12-29), whatever the roster says."""
    if m is None or m.test:
        return None
    if m.always_raider:
        return True
    from . import discord_armory
    standing, idx = discord_armory.guild_standing(reg, m)
    if standing is None:
        return None
    return standing == "member" and (idx is None or idx < reg.config.raider_rank)


def raiders(reg) -> list[tuple]:
    """(member, the character they bring) for every raider, by name (Jon, 2026-12-29: raiders replaced a schedule's regulars). ONE
    answer to who a recurring event expects: is_raider members with a main, never a puppet or someone who left the
    server. The character is their main, or, below the raid level, their first that may raid; someone with none is left
    out. While nobody can tell who is a raider (no guild roster read), every member counts (`raiders_known`)."""
    out = []
    for m in reg.members.values():
        if not m.main or m.test or m.left_at or is_raider(reg, m) is False:
            continue
        c = m.main if reg.can_raid(m.main) else min(reg.raid_characters(m), key=lambda x: (not x.is_main, x.label.lower()), default=None)
        if c is not None:
            out.append((m, c))
    return sorted(out, key=lambda mc: mc[0].display_name.lower())


def raiders_known(reg) -> bool:
    """Can the bot tell raiders from everyone else (a guild roster read)?"""
    return guild_ranks_in_use(reg)


def character_rank(reg, m, c) -> str:
    """The rank a character plays at: an alt reads 'alt', the main its member's seat_rank."""
    if c is None:
        return "unknown"
    if m is None or c.rank == ALT or not c.is_main:
        return c.rank if c.rank in (ALT, PUG) else ALT
    return seat_rank(reg, m)


def rank_label(rank: str, reg=None) -> str:
    """A priority rank in words for a reader: the name the owner gave it, else 'Guild Master', 'Rank 3', 'member', 'guest', or the officer's rank."""
    if rank and rank[0] == "g" and rank[1:].isdigit():
        from . import discord_armory
        return discord_armory.rank_words(int(rank[1:]), reg) or rank
    return rank


def shown_rank(reg, m, c) -> str:
    """The rank a person reads beside a character (Discord lines, the help prompt): the priority rank in words."""
    return rank_label(character_rank(reg, m, c), reg) if reg is not None else c.rank
