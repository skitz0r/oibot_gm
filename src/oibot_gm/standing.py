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


def raider_rank_words(n: int) -> str:
    """Config's "Raiders" setting in words (GuildConfig.raider_rank, 1 = Guild Master): "Rank 3 and above"."""
    from . import discord_armory
    words = discord_armory.rank_words(int(n) - 1)
    return words if int(n) == 1 else f"{words} and above"


def parse_raider_rank(value) -> int:
    """'3', 3 or 'Rank 3' → 3; ValueError with the sentence a reader gets for anything outside the game's ranks."""
    s = str(value if value is not None else "").strip().lower().removeprefix("rank").removesuffix("and above").strip()
    if not s.isdecimal() or not 1 <= int(s) <= RANKS_MAX:
        raise ValueError(f"Raiders is a rank from 1 (Guild Master) to {RANKS_MAX}.")
    return int(s)


def is_raider(reg, m) -> bool | None:
    """Whether a member is a raider on the officers' No answer yet tab (Jon, 2026-12-23): a linked character of theirs is
    in the guild at GuildConfig.raider_rank or above. A guest is not; None = nobody can tell (no guild linked, its roster
    not read, or a puppet). A guild member whose rank the roster read doesn't give counts as a raider."""
    if m is None or m.test:
        return None
    from . import discord_armory
    standing, idx = discord_armory.guild_standing(reg, m)
    if standing is None:
        return None
    return standing == "member" and (idx is None or idx < reg.config.raider_rank)


def character_rank(reg, m, c) -> str:
    """The rank a character plays at: an alt reads 'alt', the main its member's seat_rank."""
    if c is None:
        return "unknown"
    if m is None or c.rank == ALT or not c.is_main:
        return c.rank if c.rank in (ALT, PUG) else ALT
    return seat_rank(reg, m)


def rank_label(rank: str) -> str:
    """A priority rank in words for a reader: 'Guild Master', 'Rank 3', 'member', 'guest', or the officer's rank."""
    if rank and rank[0] == "g" and rank[1:].isdigit():
        from . import discord_armory
        return discord_armory.rank_words(int(rank[1:])) or rank
    return rank


def shown_rank(reg, m, c) -> str:
    """The rank a person reads beside a character (Discord lines, the help prompt): the priority rank in words."""
    return rank_label(character_rank(reg, m, c)) if reg is not None else c.rank
