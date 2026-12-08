"""The assignments in a thread on the roster post (the owner, 2026-12-08: "automatically, kept current", then "a thread
on the roster, not the signup"): while an event has a board post up and any raid of it has an assignment, its
assignments are posted in a thread started from the board post's FIRST message, one embed per message, in lineup order
and roster order (raid_views.assignment_embeds), and every later change edits those messages in place. The board post
itself shows the groups only.

`JobsPostMixin` sits under RaidMixin beside BoardPostMixin and rides its listener: every run save schedules the event's
debounced redraw (BoardPostMixin._board_schedule → _board_redraw → refresh_jobs_post), and boards_restore runs it for
every live event at startup (so events from before a deploy catch up without a change).

- Ids: RaidEvent.jobs_posts (the messages, in order) and jobs_thread_id (the thread they are in), on the FIRST raid only.
- A message unchanged is not edited (BoardPostMixin._sent fingerprints); one deleted by hand is posted again; surplus
  messages are deleted; nothing assigned any more deletes them all.
- The thread is not the roster post's any more (the post moved with /raid move, was posted again, or the messages were
  in a signup sheet's thread before 2026-12-08): the old messages are deleted and the assignments posted afresh in the
  roster post's thread. No board post up: the old messages are deleted and nothing is posted.
- Once every raid has ended or is cancelled the messages stay as they last were.

Nobody is DMed, told or mentioned by any of it, and it writes no log or ops line."""
from __future__ import annotations

import asyncio
import logging

import discord

from . import raidcycle as rc
from .constants import PAGE_WORDS
from .raid_views import assignment_embeds, run_title

log = logging.getLogger(__name__)


def _closed(p) -> bool:
    return p.state in ("done", "cancelled")


def has_jobs(rs, first) -> bool:
    """Whether `first`'s event has assignments to show or messages that show them (the redraw has work)."""
    return bool(first.jobs_posts) or any(p.assignments for p in rc.event_parts(rs, first))


class JobsPostMixin:
    def _jobs_lock(self, reg, key: str) -> asyncio.Lock:
        return self.__dict__.setdefault("_jobs_locks", {}).setdefault((reg.key, key), asyncio.Lock())

    async def roster_thread(self, reg, first):
        """THE thread on the event's board post: started from the first raid's first board message (a thread started
        from a message has the message's id, so one already there is found again). None — logged — with no board post
        up, or when it can't be had."""
        if not first.board_channel_id or not first.board_posts:
            return None
        mid = int(first.board_posts[0])
        th = await self._channel(mid)
        if th is not None and getattr(th, "parent_id", None) == int(first.board_channel_id):
            return th
        ch = await self._board_channel_obj(first.board_channel_id)
        if ch is None:
            return None
        try:
            return await ch.get_partial_message(mid).create_thread(name=f"{run_title(reg, first)} · {PAGE_WORDS['assignments']['title']}"[:100])
        except Exception as e:  # noqa: BLE001 — already made (lost id), else nothing this time
            th = await self._channel(mid)
            if th is None:
                log.warning("roster thread not made (%s, message %s): %s", first.key, mid, e)
            return th

    async def refresh_jobs_post(self, reg, rs, key: str) -> int:
        """Bring the assignments in the roster post's thread of the event `key` belongs to up to date, under the event's
        own jobs lock (one writer of its messages at a time) and each raid's board lock only around the render and the
        id write. → messages posted, edited or deleted."""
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
                drawn = [e for p in parts for e in assignment_embeds(reg, p, self.ico)]
                old, old_thread = list(first.jobs_posts), first.jobs_thread_id
            thread = await self.roster_thread(reg, first) if drawn else None
            n = 0
            if old and (thread is None or not old_thread or int(old_thread) != thread.id):
                for mid in old:  # in a thread that is not the roster post's (a signup sheet's, a moved post's): taken down
                    await self._delete_message(old_thread, mid, key=first.key)
                    self._sent().pop((reg.key, mid), None)
                    n += 1
                old = []
            ids: list[int] = []
            if thread is not None:
                sent = self._sent()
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
                        log.warning("assignments not posted in the roster thread (%s): %s", first.key, ex)
                        break
                    sent[(reg.key, m.id)] = fp
                    ids.append(m.id)
                    n += 1
                for mid in old[len(drawn):]:
                    await self._delete_message(thread.id, mid, key=first.key)
                    sent.pop((reg.key, mid), None)
                    n += 1
            async with self._boards_held(reg, rs, first):
                first = rs.events.get(first.key) or first
                tid = thread.id if ids else None
                if first.jobs_posts != ids or first.jobs_thread_id != tid:
                    first.jobs_posts, first.jobs_thread_id = ids, tid
                    await asyncio.to_thread(rs.save, first, "assignments in the roster thread kept current")
            return n
