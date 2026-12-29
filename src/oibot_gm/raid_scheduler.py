"""The scheduler loop: every minute, per guild — open sheets on cadence, post the health check + nudges, lock at the
hard cutoff (recovering a lock that never finished), expire confirmations and fill asks, run the fill engine, close.
`RaidSchedulerMixin` sits next to `RaidMixin` on the client (see `raid_views.BotProto` for what it expects) and calls
RaidMixin's methods (open_run_and_post, post_health, lock_run, run_fill, …)."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from . import raidcycle as rc
from .raid_views import ask_line, gaps_text, run_times, run_title, sheet_state
from .registry import RegistryError

log = logging.getLogger(__name__)


def expired_asks_line(expired) -> str:
    """The run thread's one line for asks that ran out without an answer (a locked event's fill asks, an Auto Lock off
    event's pre-lock asks at its start)."""
    return f"⌛ no answer from {', '.join(a.display_name for a in expired)}, counted as no"


class RaidSchedulerMixin:
    """The scheduler loop; mixed into OibotGM next to RaidMixin (the client starts `self.scheduler()` on ready)."""

    async def scheduler(self) -> None:
        """Every minute: open sheets on cadence, post health/nudges, lock, fill, expire confirmations, close — for every
        guild (scheduler_tick never raises: each guild runs in its own try)."""
        await self.wait_until_ready()
        while not self.is_closed():
            try:
                await self.scheduler_tick()
            except Exception:  # noqa: BLE001 — belt and braces: the loop itself never dies
                log.exception("scheduler tick failed outside the guild loop")
            await asyncio.sleep(60)

    def _tick_errors(self) -> dict[str, str]:
        """The last failure text per guild key ('' = process-wide): the same failure every minute is reported once."""
        return self.__dict__.setdefault("_tick_error_by_guild", {})

    async def _tick_failed(self, reg, e: BaseException) -> None:
        """A guild's tick failed: report it to THAT guild (ops line + its error targets' DM), once per distinct text. A
        failure outside the guild loop (reg None) goes to every guild's ops channel; each distinct error target (each
        guild's error_dm_ids, default its owner) is DMed once."""
        text = f"scheduler tick failed: {type(e).__name__}: {e}"
        log.exception("scheduler tick failed for %s", reg.key if reg is not None else "the process", exc_info=e)
        errors = self._tick_errors()
        slot = reg.key if reg is not None else ""
        if errors.get(slot) == text:
            return
        errors[slot] = text
        from .ops import error_targets

        targets = [reg] if reg is not None else self.registries.ordered()
        dmed: set[int] = set()
        for r in targets:  # each guild's OWN error targets (error_dm_ids), each person DMed once for one failure
            mine = set(error_targets(r.config))
            new = mine - dmed
            try:
                if not new:
                    await self.ops.emit(r.config, "error", text, e, dm=False)
                elif new == mine:
                    await self.ops.emit(r.config, "error", text, e)
                else:
                    await self.ops.emit(r.config, "error", text, e, dm_only=new)
                dmed |= new
            except Exception:  # noqa: BLE001
                log.warning("ops emit failed for the scheduler error (%s)", r.key)

    async def scheduler_tick(self) -> None:
        """One pass: the companion check, then each guild in its own try — one guild's exception never skips the next."""
        errors = self._tick_errors()
        try:
            await self.companion_check()
            setup = getattr(self, "setup_tick", None)  # SetupMixin: the hourly channel-permission check, the daily invite check
            if setup is not None:
                await setup()
            tick = getattr(self, "memory_tick", None)  # ListenMixin: chat memory's hourly vectors for rows kept while the model was away
            if tick is not None:
                await tick()
            errors.pop("", None)
        except Exception as e:  # noqa: BLE001
            await self._tick_failed(None, e)
        for reg in self.registries.ordered():  # a snapshot: a guild claimed mid-tick is picked up next minute
            try:
                await self.scheduler_tick_guild(reg)
                errors.pop(reg.key, None)
            except Exception as e:  # noqa: BLE001
                await self._tick_failed(reg, e)

    async def companion_check(self) -> None:
        """A companion silent for 5 minutes while its raid is live: warn that raid's guild once (per silence)."""
        feed = getattr(self, "feed", None)
        if not feed:
            return
        for c in list(feed.companions.values()):
            raid = self.active_raid(c)
            if raid is None:
                continue
            if c.silent_for > 300 and not getattr(c, "warned", False):
                c.warned = True
                cfg = self.registries.cfg_for(raid.guild)
                if cfg:
                    where = self.loot_where(self.loot_reg(raid), raid.id)
                    await self.ops.emit(cfg, "warn", f"companion {c.character} silent for {int(c.silent_for // 60)} min during {where}. Is /chatlog on?")
            elif c.silent_for <= 300:
                c.warned = False

    async def _warn_unopened(self, reg, sched: dict, start) -> None:
        """No signup channel for this schedule (its own sheet channel nor the guild's): the scheduler opens nothing
        (design B4 "scheduler visibility"). Each run that is due to open gets ONE ops warn ("Barrow Deeps Tue 7:30 PM did
        not open: no signup channel") — never repeated every minute, and no DM beyond the ops feed's own error path; the
        Events page's Signup sheet fact says what it waits for. Keyed by (guild, schedule id, occurrence): a run is
        found by its stamps, never by a key."""
        warned: set = self.__dict__.setdefault("_unopened_warned", set())
        key = (reg.key, sched["id"], rc.occurrence_stamp(reg, start))
        if key in warned:
            return
        warned.add(key)
        inst = sched["raid"]
        await self.ops.emit(reg.config, "warn", f"{reg.raid_def(inst).get('name', inst)} {reg.local12(start)} did not open: no signup channel is set")

    async def _warn_open_refused(self, reg, sched: dict, start, err: Exception) -> None:
        """A scheduled open the registry refused (a follow-on raid gone from the profile, a schedule that can't be read):
        ONE ops warn per (guild, schedule id, occurrence) with the refusal, and the minute goes on — the other runs'
        health, locks, expiry, fill and close never wait on it."""
        warned: set = self.__dict__.setdefault("_open_refused_warned", set())
        key = (reg.key, sched["id"], rc.occurrence_stamp(reg, start))
        if key in warned:
            return
        warned.add(key)
        inst = sched["raid"]
        await self.ops.emit(reg.config, "warn", f"{reg.raid_def(inst).get('name', inst)} {reg.local12(start)} did not open: {err}")

    async def _note_night_beside(self, reg, sched: dict, start, other) -> None:
        """A schedule's night whose minute a live ONE-OFF already holds opens anyway, beside it (the owner, 2026-12-08:
        warn, don't block): one info line on the ops feed names both, so an officer sees the two events of that minute."""
        from .registry import schedule_name

        await self.ops.emit(reg.config, "info", f"{schedule_name(sched)} opened its night of {reg.local12(start)} beside "
                            f"{run_title(reg, other)}, so the two events start side by side.")

    async def _warn_gone_raids(self, reg, now) -> None:
        """An active schedule whose lineup names a raid the game profile no longer has opens nothing (rc.gone_raids: the
        whole occurrence, never a chain without that raid). ONE ops warn per (guild, schedule id) per hour, naming the
        schedule by its name once, the raid that left the game and the fix (the Schedules page lists a schedule whatever
        its raids; the Raids page doesn't list one whose first raid is gone)."""
        from .registry import schedule_name

        warned: dict = self.__dict__.setdefault("_gone_raids_warned", {})
        for s in reg.all_schedules():
            if not s.get("active", True) or s["kind"] == "pickup":
                continue
            gone = rc.gone_raids(reg, s["raid"], s)
            key = (reg.key, s["id"])
            if not gone or (key in warned and now - warned[key] < timedelta(hours=1)):
                continue
            warned[key] = now
            await self.ops.emit(reg.config, "warn", f"{schedule_name(s)} opens no events: {rc.gone_sentence(reg, gone)} "
                                                    "Change its raids on the Schedules page, or remove it there.")

    async def _close_run(self, reg, rs, ev, now, exhausted_posted: set) -> None:
        """A locked run past its close: a loot council on it decides (LootMixin.loot_may_close — ended only idle 30 min
        with no pick or drop waiting, after one "closing in 15 min" notice; never with a pick pending), else done."""
        may = getattr(self, "loot_may_close", None)
        if may is not None and not await may(reg, rs, ev, now):
            return
        cards = [(a["dm"][0], a["dm"][1]) for _m, a in rc.open_placement_rows(reg, ev) if a.get("dm")]
        if rc.end_run(reg, rs, ev, rc.CLOCK) and cards:  # no Confirm ask outlives its raid: each card edited, never a DM
            await self.end_ask_cards(reg, ev, cards)
        exhausted_posted.discard((reg.key, ev.key))
        await self.refresh_sheet(reg, ev)
        await self.ops.emit(reg.config, "info", f"{rc.run_words(reg, ev)}: closed")

    async def scheduler_tick_guild(self, reg) -> None:
        """One guild's minute: the armory's check (a background task when due) → open on cadence → health → lock → expire →
        fill → close."""
        try:  # armory link §5.3: hourly character checks, the roster every three hours — never waits here for the armory
            from . import discord_armory

            await discord_armory.armory_tick(self, reg)
        except Exception:  # noqa: BLE001 — the armory never stops a guild's minute
            log.exception("armory tick failed for %s", reg.key)
        try:  # auction prices §4.2: the selected auction house read hourly in the background — never waits here either
            from . import discord_auctions

            await discord_auctions.auctions_tick(self, reg)
        except Exception:  # noqa: BLE001 — prices never stop a guild's minute
            log.exception("auctions tick failed for %s", reg.key)
        try:  # a choice of times whose answers closed: its card loses its buttons (design §5.71)
            from . import discord_times

            await discord_times.close_due(self, reg)
        except Exception:  # noqa: BLE001 — a card never stops a guild's minute
            log.exception("times cards failed for %s", reg.key)
        # (guild key, run key) whose "nobody left to ask" line went out: two guilds can hold runs with the same key
        exhausted_posted: set[tuple[str, str]] = self.__dict__.setdefault("_fill_exhausted_posted", set())
        cfg = reg.config
        rs = self.raids.store(reg)
        await self.cleanup_ephemeral(reg, rs)
        now = reg.now_local()
        # open sheets on cadence: every active schedule's runs within that schedule's signup lead (needs a signup
        # channel: the schedule's own sheet channel, else the guild's — rc.schedule_sheet_channel); a pickup template
        # never opens here. A run is found by its schedule and occurrence (live or closed: never a second sheet, a
        # cancelled occurrence never again)
        await self._warn_gone_raids(reg, now)
        for sched, start in rc.occurrences(reg, now, lead=True):
            if rc.event_of_occurrence(rs, sched["id"], rc.occurrence_stamp(reg, start), reg=reg) is not None:
                continue
            if not sched.get("raid_team") and self.sheet_channel_of(reg, sched["raid"], sched["id"]) is None:
                await self._warn_unopened(reg, sched, start)
                continue
            other = rc.one_off_at(rs, sched["raid"], start)  # every live run at that minute, not only the newest
            try:
                await self.open_run_and_post(reg, rs, sched["raid"], start, by="scheduler", schedule=sched["id"])
            except RegistryError as e:  # a refused open (a follow-on raid gone — design §5.62)
                await self._warn_open_refused(reg, sched, start, e)
                continue
            if other is not None:  # a ONE-OFF already held that minute: the night opened beside it, and ops hears so once
                await self._note_night_beside(reg, sched, start, other)
        try:  # the channels the bot made: moved to Archive, deleted from it (made_channels_tick)
            await self.made_channels_tick(reg, rs)
        except Exception:  # noqa: BLE001 — never stops the guild's minute
            log.exception("made channels not tidied for %s", reg.key)
        try:  # a channel move a restart cut off (or one that stopped part way) finishes before any lock this minute
            await self.finish_channel_moves(reg)
        except Exception:  # noqa: BLE001 — never stops the guild's minute
            log.exception("channel moves not finished for %s", reg.key)
        # every live run is processed even when its sheet channel can't be resolved: the steps that post to a
        # channel (refresh_sheet, post_run_update, cards) fail soft on their own
        for ev in rs.live():  # an open cut off between its raids (a restart) gets its missing later raids, once
            if not rc.is_follow(ev):
                try:
                    rc.sync_stands_for(reg, rs, ev)  # a schedule edit's decision onto the run file (once)
                    rc.complete_parts(reg, rs, ev)
                except Exception:  # noqa: BLE001 — never stops the guild's minute; tried again at the next
                    log.exception("later raids of %s not opened", ev.key)
        # DMs held for an officer's OK (dm_ok) that can no longer go out close, and their officers' cards say why
        for ev in [e for e in rs.events.values() if any(h.state == "waiting" for h in e.dm_holds)]:
            try:
                await self.lapse_holds(reg, rs, ev)
            except Exception:  # noqa: BLE001 — never stops the guild's minute
                log.exception("held DMs of %s not lapsed", ev.key)
        for ev in rs.live():
            if rc.is_follow(ev) and any(p.state == "open" for p in rc.event_parts(rs, ev) if rc.part_no(p) < rc.part_no(ev)):
                continue  # a later raid waits until every raid before it is locked (design §5.62): no health card, no lock of its own
            team = rc.run_team(reg, ev)
            officer_ch = self.officer_channel(reg, ev)
            soft, hard, confirm = run_times(reg, ev, team)
            state = sheet_state(ev)
            if state == "open" and not rc.is_follow(ev) and now >= rc.open_close_at(reg, rs, ev) and not ev.keep_after_close:
                # an event nobody locked (Auto Lock off, or a lock that kept failing) is over once its raids' close has
                # passed (the owner, 2026-12-13): ended quietly, its sheet edited to its final state, nothing posted
                try:
                    await self.close_open_run(reg, rs, ev, by=rc.CLOCK)
                    log.info("[%s] %s: ended, it was never locked", reg.key, rc.run_words(reg, ev))
                except RegistryError:
                    pass
                continue
            if rc.raid_team(reg, ev):  # no reminder, no health card, no lock by the clock: raiders kept current, one reminder
                await self.team_minute(reg, rs, ev, now)
                state = sheet_state(ev)
                if state == "open":
                    continue
            if state == "open" and not ev.health_posted and now >= soft:
                await self.post_health(reg, rs, ev, officer_ch, nudge=True)
                await self.ops.emit(cfg, "info", f"{rc.run_words(reg, ev)}: health check posted, nudged {len(ev.nudged)}")
            if state == "locked" and rc.lock_unfinished(ev):  # a lock that never wrote its roster (old code path / crash): back to open, retry below
                # (a raid a person locked EMPTY holds one empty roster the lock wrote: it is never this)
                ev.state, ev.locked_at, ev.confirm_by = "open", None, None
                rs.save(ev, "lock recovered")
                state = "open"
                await self.ops.emit(cfg, "warn", f"{rc.run_words(reg, ev)}: locked without a roster, so it was reopened and the lock is tried again")
            if state == "open" and now >= hard and not rc.is_follow(ev) and not rc.auto_lock(reg, ev):
                # Auto Lock off (issue 14): no lock by the clock and its pre-lock asks run on; an officer locks it. A later
                # raid reaches here only once every raid before it is locked: it follows its first raid's lock as ever.
                # An ask past its own deadline (the start: rc.prelock_deadline) counts as no, said in the run's thread and
                # its card edited as a locked event's are (never a new DM)
                expired, released = rc.expire_fill_asks(reg, rs, ev)
                if expired:
                    await self.post_run_update(reg, ev, expired_asks_line(expired))
                for a in expired:
                    await self.close_ask_card(reg, ev, a, f"it closed <t:{int(now.timestamp())}:t> without an answer")
                for a in released:
                    await self.withdraw_ask(reg, ev, a, "the other half of the question timed out")
                if expired:
                    await self.refresh_cards(reg, ev)
                continue
            if state == "open" and now >= hard:
                await self.close_prelock_asks(reg, rs, ev)  # pre-lock asks close at lock time ("released", as lock_run does)
                tried = datetime.fromisoformat(ev.lock_tried_at) if ev.lock_tried_at else None
                if ev.lock_error and tried and now - tried < timedelta(minutes=15):
                    continue  # failed recently; give the officers time to fix the board before trying again
                # Auto-fill on Auto Lock (issue 14): off, the clock's lock rosters the board as it stands. A later raid
                # (its retry after a failed solve) locks with its first raid's choice, as lock_parts does
                lead = rc.first_part(rs, ev) if rc.is_follow(ev) else ev
                fill = lead.lock_fill if rc.is_follow(ev) and lead.lock_fill is not None else rc.auto_lock_fill(reg, lead)
                try:
                    line = await self.lock_run(reg, rs, ev, fill=fill)
                except RegistryError:  # someone is locking it right now (rc.SolverBusy), or it stopped being open
                    continue
                if not ev.lock_error:
                    await self.ops.emit(cfg, "info", line)
                continue
            if state != "locked":
                continue  # the fill engine, confirmations and closing only apply to a locked roster
            if now >= rc.run_close_at(reg, ev):
                # past the close the raid is over: no confirmation expiry, no fill asks (a council kept open by a pick
                # still waiting must never send fill DMs after the raid) — only the close below, unless an officer
                # reopened it after the clock ended it (keep_after_close: they end it themselves)
                if not ev.keep_after_close:
                    await self._close_run(reg, rs, ev, now, exhausted_posted)
                continue
            # a lock interrupted after its flip (a crash, a Discord error mid fan-out): ask the rostered nobody asked and
            # re-post missing lock cards — BEFORE expiry, which only ever expires an ask that exists (design B6)
            await self.recover_lock(reg, rs, ev)
            async with self.board_lock(reg, ev.key):  # under the run's lock: a cancel mid-tick (during the awaits above) is seen
                if ev.state != "locked":
                    continue
                gone_ids = rc.expire_confirmation_asks(reg, rs, ev)
            gone = [name for _uid, name in gone_ids]
            if gone:
                if ev.fill_state == "exhausted":  # a freed seat is a new gap: the engine looks again
                    ev.fill_state = "idle"
                    rs.save(ev, "fill: seats freed")
                for uid, _name in gone_ids:  # their Confirm / Can't card says the seat was released (an edit — never a DM)
                    m = reg.members.get(uid)  # by id: a rename or two members with one name never edit the wrong card
                    if m:
                        await self.seat_released(reg, ev, m, "no-confirm")
                await self.post_run_update(reg, ev, f"⌛ no confirmation from {', '.join(gone)}, seats freed")
                await self.refresh_sheet(reg, ev)
                await self.refresh_cards(reg, ev)
                await self.ops.emit(cfg, "warn", f"{rc.run_words(reg, ev)}: confirmations expired for {len(gone)}")
            if ev.state != "locked":  # cancelled while the expired seats' cards were being edited: no fill step
                continue
            expired, released = rc.expire_fill_asks(reg, rs, ev)
            if expired:
                await self.post_run_update(reg, ev, expired_asks_line(expired))
                for a in expired:  # the expired ask's own card: its final state, no live Yes / No (never a new DM)
                    await self.close_ask_card(reg, ev, a, f"it closed <t:{int(now.timestamp())}:t> without an answer")
                for a in released:
                    await self.withdraw_ask(reg, ev, a, "the other half of the question timed out")
                await self.refresh_cards(reg, ev)
            # every state but "exhausted" (nobody left; a freed seat resets it): "suggested" (a role swap waits for an
            # officer, D3) and "filled" still get same-role asks for a seat freed later (an expired confirmation)
            if rc.team_setting(team, "autofill") and ev.fill_state != "exhausted":
                sent, nd = await self.run_fill(reg, rs, ev, team)
                if sent:
                    exhausted_posted.discard((reg.key, ev.key))
                    gaps = gaps_text(self.ico, nd)
                    await self.post_run_update(reg, ev, (f"🧩 short {gaps}:" if gaps else "🧩 asked:") + "\n🧩 " + "\n🧩 ".join(ask_line(reg, self.ico, a) for a in sent))
                elif ev.fill_state == "exhausted" and (reg.key, ev.key) not in exhausted_posted:  # just transitioned: say so once
                    exhausted_posted.add((reg.key, ev.key))
                    gaps = gaps_text(self.ico, nd)
                    await self.post_run_update(reg, ev, "🧩 nobody left to ask" + (f", short {gaps}" if gaps else ""))
            elif ev.fill_state != "exhausted":
                exhausted_posted.discard((reg.key, ev.key))
        # the loot council's minute (LootSurfaceMixin.loot_scheduler_step): companion drops arriving with no run live →
        # one "Start an ad hoc run for tonight?" line; in-game awards after a council ended → the officers' one DM
        step = getattr(self, "loot_scheduler_step", None)
        if step is not None:
            await step(reg)
