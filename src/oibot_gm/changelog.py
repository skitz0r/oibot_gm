"""What's new, posted once after a restart (the owner, 2026-12-29).

THE place for the changelog: one file per change in `docs/changelog/` (`<date>-<slug>.md`, one line a member reads), so
two pull requests never touch the same file and a reverted one takes its line back with it. At a start each guild gets
the lines it hasn't had, in the channel its owner picked (`GuildConfig.changelog_channel_id`; none = nothing is posted).

Which lines a guild has had is `<guild>/changelog.json` in the data repo (file names). It is kept for a guild with no
channel too, so picking one later starts from the next update and never posts the history. A restart with nothing new
posts nothing and writes nothing."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path

import discord

from . import perms

log = logging.getLogger(__name__)
ENTRIES = Path(__file__).resolve().parents[2] / "docs" / "changelog"
NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md$")
SHOWN = 5  # bullets in one post; the rest are a count
TITLE = "**What's new**"


def entries(folder: Path | None = None) -> dict[str, str]:
    """Every change by file name, newest first: {'2026-12-29-changelog-channel.md': 'The bot can …'}."""
    folder = folder or ENTRIES
    if not folder.is_dir():
        return {}
    out = {p.name: " ".join(p.read_text(encoding="utf-8").split()) for p in folder.iterdir() if NAME.match(p.name)}
    return {k: out[k] for k in sorted(out, reverse=True) if out[k]}


def text(lines: list[str]) -> str:
    """The post: a title, at most SHOWN bullets, then how many more there are."""
    more = len(lines) - SHOWN
    tail = [f"And {more} more change{'s' if more > 1 else ''}."] if more > 0 else []
    return "\n".join([TITLE, *(f"- {x}" for x in lines[:SHOWN]), *tail])


def _rel(reg) -> str:
    return f"{reg.key}/changelog.json"


def seen(reg) -> set[str] | None:
    """The file names this guild has had; None = never recorded (its first start with a changelog)."""
    p = reg.store.root / _rel(reg)
    if not p.exists():
        return None
    try:
        return set(json.loads(p.read_text(encoding="utf-8"))["seen"])
    except (ValueError, KeyError, TypeError):
        log.warning("changelog: %s is unreadable, so this start counts as the first", _rel(reg))
        return None


def mark(reg, names) -> None:
    reg.store.write_text(_rel(reg), json.dumps({"seen": sorted(names)}, indent=1) + "\n")
    reg.store.commit(f"{reg.key}: changelog up to date")


class ChangelogMixin:
    async def changelog_post(self, reg) -> bool:
        """One guild's post for this start; True when one went out. A post that fails leaves the lines for the next start,
        with one line on the ops feed."""
        now = await asyncio.to_thread(entries)
        had = await asyncio.to_thread(seen, reg)
        new = [k for k in now if had is not None and k not in had]
        cid = reg.config.changelog_channel_id
        posted = False
        if new and cid:
            ch = self.get_channel(cid)
            missing = perms.missing_for(ch, "changelog") if ch is not None else []
            why = "The changelog channel is gone, so what's new wasn't posted." if ch is None else perms.cant_post(ch.name, missing) if missing else None
            if why is None:
                try:
                    await ch.send(text([now[k] for k in new]), allowed_mentions=discord.AllowedMentions.none())
                    posted = True
                except discord.HTTPException as e:
                    why = f"Discord refused the changelog post in #{ch.name}: {e.text or e.status}"
            if why:
                await self.ops.emit(reg.config, "warn", why)
                return False
        if had is None or new:
            await asyncio.to_thread(mark, reg, (had or set()) | set(now))
        return posted

    async def changelog_start(self) -> None:
        """Once per process, from on_ready: every guild's post. One guild's failure never stops the others."""
        if self.__dict__.get("_changelog_booted"):
            return
        self.__dict__["_changelog_booted"] = True
        for reg in self.registries.ordered():
            try:
                await self.changelog_post(reg)
            except Exception:  # noqa: BLE001
                log.exception("changelog: %s not posted", reg.key)
