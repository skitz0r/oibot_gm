"""The assignments in the signup sheet's thread (the owner, 2026-12-08: "automatically, kept current"): as soon as any raid
of an event has an assignment, its assignments are posted in the event's public sheet thread (RaidMixin.sheet_thread),
one embed per message, in lineup order and roster order (raid_views.assignment_embeds — the board post's own tail), and
every later change edits those messages in place.

`JobsPostMixin` sits under RaidMixin beside BoardPostMixin and rides its listener: every run save schedules the event's
debounced redraw (BoardPostMixin._board_schedule → _board_redraw → refresh_jobs_post).

- Ids: RaidEvent.jobs_posts (the messages, in order) and jobs_thread_id (the thread they are in), on the FIRST raid only.
- A message unchanged is not edited (BoardPostMixin._sent fingerprints); one deleted by hand is posted again; surplus
  messages are deleted; nothing assigned any more deletes them all.
- The sheet moved (Move down, a channel move, a re-post): its thread is a new one, so the assignments are posted there
  afresh; the old thread is archived with the old sheet and its messages are left as they were.
- Once every raid has ended or is cancelled the messages stay as they last were.

Nobody is DMed, told or mentioned by any of it, and it writes no log or ops line."""
from __future__ import annotations

import asyncio
import contextlib
import logging

import discord

from . import raidcycle as rc
from .raid_views import assignment_embeds

log = logging.getLogger(__name__)


def _closed(p) -> bool:
    return p.state in ("done", "cancelled")


def has_jobs(rs, first) -> bool:
    """Whether `first`'s event has assignments to show or messages that show them (the redraw has work)."""
    return bool(first.jobs_posts) or any(p.assignments for p in rc.event_parts(rs, first))


class JobsPostMixin:
    def _jobs_lock(self, reg, key: str) -> asyncio.Lock:
        return self.__dict__.setdefault("_jobs_locks", {}).setdefault((reg.key, key), asyncio.Lock())

    async def refresh_jobs_post(self, reg, rs, key: str) -> int:
        """Bring the assignments in the sheet thread of the event `key` belongs to up to date, under the event's own
        jobs lock (one writer of its messages at a time) and each raid's board lock only around the render and the id
        write. → messages posted, edited or deleted."""
        from .board_post import _fp

        ev = rs.events.get(key)
        if ev is None:
            return 0
        first = rc.first_part(rs, ev)
        async with self._jobs_lock(reg, first.key):
            async with self._boards_held(reg, rs, first):
                first = rs.events.get(first.key) or first
                parts = rc.event_parts(rs, first)
                if all(_closed(p) for p in parts) or not has_jobs(rs, first):
                    return 0
                drawn = [e for p in parts if not _closed(p) or p.assignments for e in assignment_embeds(reg, p, self.ico)]
                old, old_thread = list(first.jobs_posts), first.jobs_thread_id
            if not drawn and not old:
                return 0
            thread = await self.sheet_thread(reg, first) if drawn else await self._channel(old_thread)
            if thread is None:
                return 0
            if old_thread and int(old_thread) != thread.id:  # the sheet moved: its old thread keeps what it showed
                old = []
            sent = self._sent()
            ids: list[int] = []
            n = 0
            for i, e in enumerate(drawn):
                mid, fp = (old[i] if i < len(old) else None), _fp(e)
                if mid and sent.get((reg.key, mid)) == fp:
                    ids.append(mid)
                    continue
                if mid:
                    try:
                        await thread.get_partial_message(int(mid)).edit(embed=e)
                        sent[(reg.key, mid)] = fp
                        ids.append(mid)
                        n += 1
                        continue
                    except discord.NotFound:
                        sent.pop((reg.key, mid), None)  # deleted by hand: posted again below
                    except Exception as ex:  # noqa: BLE001 — kept; the next change tries again
                        log.warning("assignments message %s not edited (%s): %s", mid, first.key, ex)
                        sent.pop((reg.key, mid), None)
                        ids.append(mid)
                        continue
                try:
                    if getattr(thread, "archived", False) and hasattr(thread, "edit"):
                        await thread.edit(archived=False)
                    m = await thread.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
                except Exception as ex:  # noqa: BLE001 — the next change tries again
                    log.warning("assignments not posted in the sheet thread (%s): %s", first.key, ex)
                    break
                sent[(reg.key, m.id)] = fp
                ids.append(m.id)
                n += 1
            for mid in old[len(drawn):]:
                with contextlib.suppress(Exception):
                    await thread.get_partial_message(int(mid)).delete()
                sent.pop((reg.key, mid), None)
                n += 1
            async with self._boards_held(reg, rs, first):
                first = rs.events.get(first.key) or first
                tid = thread.id if ids else None
                if first.jobs_posts != ids or first.jobs_thread_id != tid:
                    first.jobs_posts, first.jobs_thread_id = ids, tid
                    await asyncio.to_thread(rs.save, first, "assignments in the sheet thread kept current")
            return n
