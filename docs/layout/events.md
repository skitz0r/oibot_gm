# Layout — raids, events, schedules: the solver, the signup cycle, lock / fill, the Events / Schedules / Raids read models and their routes, the Discord raid cards and buttons

One entry per module: what it is THE place for, the names other code relies on, and the decisions behind them.
Part of the agent guide (`CLAUDE.md` › Layout). Keep an entry true in the same commit that changes its module.

```
  roster/              solver.py — THE GROUP PLAN (the owner, 2026-12-12): comp_rules `group_plan` {one_each, groups [{name, fits}]} — _plan_terms
                       lets the solve choose which group is which entry (plan_of[g, j]; a hand-built board keeps its numbering) and rewards
                       PLAN_ONE_EACH per group holding its one_each (earlier entries more) and PLAN_FIT per seat that fits its entry (earlier
                       slots more): above party buffs and every seat weight, below minimums / EXTRA_ROLE_COST / Bench last / LEAD_SEAT_BONUS;
                       group_plan(rules, k) = the plan when k is a multiple of its length, else None (party buffs alone); plan_names(profile,
                       players, groups) = each group's entry name for a board as it stands (Auto-fill's preview); group_caps(rules) = THE
                       per-group healer / tank caps (none in Forever since 2026-12-12; the constraint, the GROUP_ROLES refusal and meta
                       group_caps read it).
                       solver.py (CP-SAT select+group, pins/forces, per-player bonus; SolveOptions.minimums = slot → per-roster minimum, NEVER a
                       constraint: _minimum_terms rewards each seat up to a minimum MINIMUM_REWARD = 2 × EXTRA_ROLE_COST, _extra_role_terms costs a
                       tank / healer past theirs EXTRA_ROLE_COST; no role maximum; SolveOptions.lead_rostered = a follow-on never charges the lead's
                       rostered as extra; scaled_role_minimums = the game's tank / healer minimums, rounded up — design §5.67 phase 2;
                       BENCH LAST (2026-11-25 Part B): _bench_terms (after _extra_role_terms) costs each seatable Bench answer (status "bench",
                       not in force_out) BENCH_SEAT_FACTOR 4 × EXTRA_ROLE_COST + 2 × EXTRA_ROLE_COST per further minimum one Bench seat counts
                       toward (sized from the model's bounds: no weight, minimum, synergy or extra-role cost out-bids it); a Bench seat counts
                       toward every minimum as a joiner's does (among Bench answers for an empty seat, a minimum chooses); the one exception = a
                       tank / healer minimum the JOINERS TOGETHER can't meet: bench_refund_room(profile, players, need, skip, allow_offspec) →
                       RefundRoom(total, roles) = THE shared rule (raidcycle.first_come_bench_out reads it too) — the joiners (main role or
                       switch_spec's) matched against the tank + healer minimum seats over every roster, a hybrid once, by role_cover(a, b, c,
                       t, h) (M = min(t + h, h + a + c, t + b + c, a + b + c); per role the most a largest matching leaves short); class, spec,
                       melee and ranged minimums never enter it; total 0 = no refund variable at all; else per roster refund ≤ the seats the
                       joiners rostered there leave short, Σ per role ≤ roles[role], Σ over all ≤ total, each refunded seat gets back all of
                       the cost but one EXTRA_ROLE_COST;
                       no seatable Bench answer = no new variable, constraint or term (the same proto); _build_model = THE model of one
                       solve_rosters call, every step and the objective (tests build it there);
                       REPEATABLE per budget: interleave_search with RANDOM_SEED 0 and a deterministic-time limit (time_limit_s × DTIME_PER_SECOND), so
                       Preview lock and Lock land on one roster; the wall clock only a HANG GUARD, WALL_CEILING 10 × the budget (2 × cut solves
                       short under load — the final fix wave) — re-check tests/test_solver_repeatable.py on every OR-tools upgrade); ONE ANSWER
                       PER MODEL: _answers (LRU ANSWERS_MAX 64, keyed by the model proto + the search parameters) — an identical model takes
                       the kept answer without searching, the lock included, so the board, Preview lock and the lock agree under load; never
                       kept for a Stopped / infeasible solve nor one the ceiling cut (logged, ceiling_hits); forget_answers() = tests only; §5.67 phase 4: seats counted from SEATABLE players (_Model.seatable =
                       the pool minus force_out — a kept-off name never makes an under-filled raid infeasible; with nobody kept off the model is
                       unchanged), _refuse_conflicts → Conflict(reason KEPT_ON | KEPT_BOTH | GROUP_FULL | GROUP_ROLES, names, group, roster, have,
                       seats) before searching (str() keeps "no roster found: <reason>"); Stop (CpSolver.stop_search on every attached solver) /
                       Stopped = THE way the Events board's pictures give way to a lock (only they pass one); SolveOptions.kept_off is informational
                       (explain's Closest to a seat skips it)), explain.py (advisories; "Closest to a seat" lists who joined before any Bench
                       answer and tries them first — never the what-if's numbers, which carry the bench's cost; "In from the bench" + its
                       details line: an officer placed or pinned them, a seat would otherwise stay empty, or a tank / healer minimum those who joined could not fill), coverage.py (slot-aware)
  raidcycle.py         signup-driven cycle (design.md §5.20): raid SCHEDULES (§5.27: Registry.schedules/schedule_def; weekly slots · day N of each
                       lockout · pickup templates; every schedule has a guild-unique id, there is no `default` one) + timing (schedule_def: slots, the
                       schedule's own SCHEDULE_TIMING, weights) → occurrences/upcoming/schedule_starts/open_run(schedule=) (ephemeral run dict per raid
                       of a run, keyed by new_run_key — the key says nothing; a run is found by its stamps, see Identity below);
                       run_rosters(ev) = the schedule's expected rosters N (health/needs/sheet measure against N × size, the lock aims for N), Join/Bench/No thanks (in/sub/out), propose() at lock (weights, pins,
                       the raid's minimums, splits into several rosters per slot), confirmations (placement asks on the run key),
                       THE QUIET PATH (2026-11-27, the lock closes the sheet to members, not to officers): apply_layout_locked(reg, rs, ev, layout,
                       by=, by_id=) = every officer edit of a locked roster (a move, swap, substitute, take-off, a Bench answer put on, Auto-fill
                       groups' open seats, an Undo, a whole-board write): exactly the seats asked change, the roster COUNT never changes (a split
                       council's roster index stays valid) — the one exception is remove_last_roster(reg, rs, ev, by=) (the owner, 2026-12-14; removable_roster = the last of 2+ on a locked raid, so no other index moves): the quiet path empties it, then it drops with its assignments, held seats and every board_undo, and the event's own rosters come down to match (_lower_expected_rosters, so a relock never rebuilds it); its pair add_roster(reg, rs, ev, by=) (addable_roster = a locked raid under MAX_ROSTERS_PER_SLOT) appends an empty roster, holds every seat (no fill ask reaches it) and raises the event's rosters (_set_expected_rosters, shared with the lower), RaidMixin.add_roster posts its lock card, route POST /api/run/{key}/add_roster, box consequences.add_roster_box; RaidMixin.remove_roster deletes its lock card, route POST /api/run/{key}/remove_roster, box consequences.remove_roster_box —, a newcomer keeps their answer and gets no Confirm ask, a removed person keeps their
                       answer (unseat: their OPEN Confirm ask closes `released`, a yes stays) — no notice, DM or fill ask; RaidEvent.held_seats
                       [{role, roster, uid}] (a SEAT IN A ROSTER an officer's edit opened, hold_seat; the quiet path holds each roster's rise
                       in open seats) read ONLY through held_seats(reg, ev) = what still holds now (per roster, the newest holds up to that
                       roster's open seats, whatever its role — `as` = the role only while it is short, so a held tank seat raises no tank
                       ask; held_in = per roster), pruned by every seat-filling write (prune_held: seat_player, the quiet path) so a seat a
                       member gives up later is asked for; seat_player(…, held_ok=) seats a yes only in a roster with an un-held open seat
                       (held_ok: a yes to an officer's Fill seats ask may take a held seat, ending it); role_plan(held=) / fill_batch(held=)
                       take held seats out and ask a role only into an un-held free seat (the person taken off is an ordinary
                       Join-not-rostered, eligible for a later member-caused seat); held_words(n) = the lock card's
                       sentence (fill_state_text: never "Nobody left to ask" for held seats); and board_undo {officer id →
                       {before, after}} (undo_record = their one-step Undo while the board is the one their edit left; both emptied by unlock
                       and the lock); board_line(added, removed) = the reply every surface shows; a member-caused opening (Can't make it, an
                       expired ask, an absence) keeps free_seat's fan-out; free_seat/seat_player/
                       expire_confirmations, fill engine (after lock only: benched joiners + Bench first → pool → offspec → alt swaps, paired with a backfill
                       when the vacated role would go short; asks expire after fill_ask_hours). `nudge`/`nudge_hours_before`/`autofill`/`open_dm`
                       are the run dict's, seeded from its schedule at open (a run's own via reschedule). No LLM. Run states open | locked | done | cancelled; the member-facing word is "rostered", never "seated".
                       THE run vocabulary (design §5.56 phase 2): RUN_STATE_WORDS, NO_CONFIRMATIONS, FIRST_COME (the open sheet has no legend footer: its buttons say it;
                       the owner, 2026-11-27), bench_promise(reg, signup) (the Bench receipt's tail: "you may be rostered"
                       — others on the bench may be ahead — if a seat would otherwise stay empty — or a tank / healer short, for one who plays it — and among the first asked when one
                       opens later; never "only if": an officer may place them), BANK_WORDS (Not placed / Not rostered / Bench / Tentative — the Events board's second and third bank sections),
                       STATUSES / LABELS = the answers in the sheet's order: in Join · maybe Tentative (2026-11-28) · sub Bench · out No thanks
                       (the legacy stored "tentative" reads as "in": RaidEvent._legacy, and the old sheet id raid…:tentative is Join;
                       Tentative's id is raid…:maybe). A Tentative answer is never rostered, asked, reminded or counted by the bot:
                       tentative_kept(ev, s) = placed by an officer's hand (on the open board, pinned in, or rostered) — only then is it a
                       players_for Player (as Bench; `tentative=True` = every one, for an officer's edit of a locked roster); an answer
                       on a character below the raid level (Registry.can_raid) is left out of players_for the same way unless tentative_kept;
                       answer_character(reg, m, character) = set_signup's character (the main, else their first one that can raid);
                       RAID_LEVEL_REFUSAL (a member's own Join, RaidMixin.set_answer) / RAID_LEVEL_WARNING (an officer's, appended) via raid_level_words;
                       TENTATIVE_OPEN / TENTATIVE_LOCKED = its receipt (answer_receipt); "potential swaps" are READ-ONLY:
                       Plan.tentative = tentative_cover(reg, ev, short) (not part of seats, asks or the rev, so pick_asks / send_plan /
                       fill_batch never reach it), tentative_cover_lines(plan) = the one line Suggest… / Fill seats…, the Suggested
                       block and event_switches' short entries (`tentative`) print; fill_batch takes each seat's first option involving
                       no `maybe` (a swap and its backfill together), so a seat whose cheapest move is a tentative's is asked of its next;
                       RaidMixin.set_answer(switch=True) = the Role switches press only (web/api_events): a rostered tentative's seat
                       stays and follows the spec — every other officer Tentative for someone rostered frees the seat, a spec or not;
                       answering Tentative releases open asks (CLOSE_WHY_OF "answered Tentative" → "tentative") and ask_live is
                       False for an unrostered `maybe`; RAID_SWITCH_TENTATIVE = the per-raid switch refusal;
                       LEFTOVERS, PIN_WORDS, NOT_ANSWERED_WORDS, ASK_HOW (how an ask reaches someone), ASK_ANSWER_WORDS, fill_state_text (sentences),
                       answer_word (the Me badge), balance_words (a split compared in words) — /api/meta carries them; the site keeps no copy
                       ONE planner (rc.role_plan; fill engine extended to before lock): ranked moves with alternates and a still-short line; nothing is
                       sent before an officer's Ask (RaidMixin.send_plan with the shown plan rev; rc.send_batch = exactly what a send DMs); after lock on a
                       run (recurring or ad hoc) same-role asks are automatic and ROLE SWAPS wait for an officer (D3, out/roster_decisions.md; D22). Series
                       coverage + 4-week forecast: Registry.series_coverage / rc.series_outlook (officer-only).
                       rosters_copy(reg, raid, sid, n) = the rosters-per-run sentence (the next run, never the open one — §5.44);
                       split_reason / split_reason_text: why the joiners make fewer runs than the headcount (what the next run is short, in code);
                       leftovers() = joiners the full roster(s) left out; another_run_hint = one line when leftovers + bench + pool could field another run.
                       People (§5.41): character_changes / character_effects / character_preview / after_character_change (a respec rewrites the
                       sheet answers; a retired / deleted / respecced seat is freed — a role flip on a locked RECURRING run keeps it); join_while_away;
                       relabel_runs(rs, uid, old, new) = a renamed character's label in every LIVE run (Registry.rename_character's batch);
                       move_on_runs(rs, uid, to, names, label, series_add=, series_drop=) = a moved character's signup, seats, callouts (+ pins, board,
                       lock seat, leave, nudge, regulars, assignments.rekey) to its new member on every LIVE run (Registry.move_character's batch); character_entries / on_run
                       Raid night (design §5.39): expire_confirmations expires only a held ask (locked runs only); unasked_seats (the lock's recovery: only
                       RaidEvent.lock_seats, the seats at the flip — never a fill-seated or later seat; legacy_lock_sent = a pre-field run is stamped); cancel_effects;
                       reset_lock_extras(reg, rs) = ONCE per guild (GuildConfig.lock_extras_reset; Jon 2026-12-14 "Turn off everywhere"):
                       LOCK_EXTRAS (auto_lock_fill, confirm, autofill) off on every schedule and live event (a locked one: autofill
                       only), its own commit only when something changed; discord_bot._schedules_migrate calls it at start;
                       reopen_refusal/reopen_run (an END by mistake, REOPEN_GRACE_HOURS, never a cancelled run; the CLOCK's close —
                       RaidEvent.closed_by == CLOCK, ended_by_clock — for REOPEN_AUTO_HOURS even past the close, reopen_hours /
                       reopen_window(ev); reopened past its close sets keep_after_close: the scheduler never closes it again); remind_refusal; end_refusal;
                       AN OPEN EVENT NOBODY LOCKED (the owner, 2026-12-13): close_open_refusal(rs, ev) (first raid open + started, else
                       END_NOT_STARTED / a state sentence) / open_close_at (the latest run_close_at of its raids: the scheduler's close
                       of it) / close_open_event (every open raid → end_run, its pending asks released "ended") = THE end of an open
                       event — RaidMixin.close_open_run is its only caller; never posts. ever_locked(ev) = THE "it ran" (locked, or done holding a roster): last_window (sat-out credit, rotation) and rc_loot.event_choices' tie-break read it, so an event ended open never makes its joiners "sat out". DELETE AN EVENT THAT IS OVER (cancelled; finished too, Jon 2026-12-13): delete_refusal
                       (DELETE_NOT_CANCELLED unless every raid is done or cancelled, DELETE_COUNCIL_OPEN while a council is still open on a
                       raid, DELETE_LOOT when a live ledger award names a raid key or its event_id (_awards_on; an archived council
                       alone never blocks, Jon 2026-12-13), DELETE_SCHEDULE_AGAIN while a schedule that still exists could reopen the night — event_of_occurrence
                       finds a cancelled night, so the file IS the tombstone until its start passes) / delete_event (the run files
                       unlinked, rs.events forgets them, every Me page notice with that run goes; one commit; RUN_LISTENERS told);
                       Unlock (issue 14): unlock_refusal(reg, rs, ev, at=None) (UNLOCK_OPEN/DONE/PART_ENDED/CANCELLED/STARTED/LOOT, the first raid decides — PART_ENDED when it is done and a later raid is live;
                       loot_open_on = a live council's file) and unlock(reg, rs, ev, by) → Unlocked (raids, asks_kept, fills + fills_withdrawn,
                       returned, notices): every locked raid back to open, layout = the locked rosters' groups, placed_by {name: 0} (nobody's
                       Undo), rosters cleared, Auto Lock off on every raid's dict, fill asks withdrawn (withdraw_fill_asks), seats freed after the
                       lock with a source in UNLOCK_RETURNS (no-confirm, moved to bench) and no callout back to Join (source "unlock"), the
                       Not rostered notices taken back (Registry.remove_notices); confirmation asks untouched. The relock's reconcile reads
                       standing_yes (latest ask on the event since created_at answered yes, not lapsed), lapse_yes (seat_gone stamps a yes whose
                       seat went), relock_drops; leftover_notices(…, also=) never writes a second Not rostered notice for a raid (has_notice).
                       lock_all_off = everyone who joined kept off (a person's lock refuses it).
                       Fix round 1: confirm_plan(reg, ev, rostered ids) → ConfirmPlan(asked, confirmed, waiting, closed, .earlier) = THE "who
                       this lock asks" — relock_drops, send_confirmations and the lock box (consequences) all read it. RaidEvent.played_as
                       (name → spec, written only by unlock for a seat on an offspec; players_for applies it while open, prune_board drops
                       it off the board, the lock clears it; board_as_it_stands marks it in spec_switches). unlock also sets
                       health_posted (no reminder DM after an unlock), clears reminded_at/by, takes back the returned people's `released`
                       notices; unlock(…, fills=False) leaves the fill asks to the caller's plan_lock. UNLOCK_SENDING (unlock_refusal's
                       `sending`). pause_scope(rs, ev, paused) → (parts, flip) = THE reach of pause / resume (set_autofill_paused and
                       plain text's run_pause review).
                       Fix round 2: open_ask(m, ev) = THE "holds an open Confirm ask on the event" (latest since it opened), read by
                       confirm_plan, unasked_seats and RaidMixin.confirm_one; prune_board keeps a played_as seat whose member signs up for
                       that very spec (same character) and drops the mark; recover_lock runs inside _lock_posting (an unlock is refused
                       during a recovery too); confirm_open_layout draws the played_as spec.
                       Start now (issue 14, Task 6): start_now_refusal(reg, rs, ev, at=None) (START_NOW_OPEN/DONE/CANCELLED/STARTED, START_NOW_PART_ENDED for a first raid ended while a later raid plays; another live event of the raid at that minute is start_now_beside's START_NOW_BESIDE warning, not a refusal; the first
                       raid decides; rs None = the card renderer, `ev` answers for itself) and start_now(reg, rs, ev, by, save=True) → Moved:
                       the start becomes this minute through reschedule(…, keep_confirm=True) — every confirm-by stays (the owner's ruling:
                       no unanswered confirmation expires, no seat is freed); END_NOT_STARTED = end_refusal's "hasn't started" sentence,
                       the one every surface puts Start now beside; end_refusal reads the FIRST raid's start (an event has started when
                       its first raid has: a later raid's start less ev.starts). NOT_STARTED_YET = Loot › Tonight's line. STARTED_NOTICE =
                       Start now's `moved` notice. end_run closes every Confirm ask still open on the raid (close_asks_at_end over rc.open_ask: `expired`,
                       no seat freed, no notice → the DM cards; callers edit them to ENDED_ASK via RaidMixin.end_ask_cards); Reopen
                       leaves them closed.
                       open_when/which_run/open_preview (THE open-time resolver, DST-safe); spec_switches / regulars_not_rostered / fill_state_text /
                       asks_on_site / log_rows (RaidEvent.log_at stamped by RaidStore.save) for ev_json; upcoming_rows (each active schedule's next three runs whatever the horizon, can_open + open_row_refusal's why) / short_why (a run card's short clause) — §5.56; FillAsk.channel dm|web (a failed DM = web)
                       record_dms(ev, kind, sent, failed, at=, by=) = THE writer of RaidEvent.dms (design 2026-11-28-event-activity-tab §4): the
                       DMs no other record holds — "open" (dm_on_open), "reminder" (post_health's nudge), "remind" (RaidMixin.remind); DMS_KEPT
                       60 (an entry dropped turns dms_whole off), nobody = nothing written; open_event sets dms_whole (an older file reads
                       False). An undeliverable ask / Confirm is marked on the ask (FillAsk.dm_failed; the placement ask's "dm_failed").
                       release_ask(a, why) = THE close of a fill ask as `released` with FillAsk.closed_why (lock, partner_* by the tied
                       half's answer — PARTNER_WHY —, callout / no_thanks / away / out from release_member_asks' why — CLOSE_WHY_OF —,
                       taken, changed; "held_" first for a held yes). Callout.source (callout(source=), leave_follow): where the member said
                       it — dm (the sheet's buttons on a DM card: RaidMixin.apply_signup's interaction has no guild), sheet, me_page,
                       raid_out, officer, plain_text, mcp, web; None before 2026-11-28. Read by event_activity.py.
                       Identity (§5.67 phase 3): a run's key is new_run_key(reg, rs, raid) = '<abbr>-<6 of KEY_ALPHABET>' (no 0/1/i/l/o/r), the run
                       dict's key and the run file's key the same string; NOTHING reads a raid, a date, a time or a schedule out of a key or builds one
                       from a time (run_key, event_key, schedule_kw, RunKeyClash and TEST_SCHEDULE are gone; tests/test_event_identity.py pins it).
                       Stamps on every run file and run dict: `schedule` (schedule_stamp: the id, None for a one-off, a rehearsal or a later raid),
                       `occurrence` (occurrence_stamp: the start the schedule gave it in guild WALL time 'YYYY-MM-DDTHH:MM', so a timezone change
                       never makes a second run), `event` (the first part's key), `part`, `starts` (minutes after part 0), `stands_for`, `dropped`.
                       occurrences(reg, now, horizon, lead=) = every active non-pickup schedule's starts guild-wide (upcoming = its filter by first
                       raid; a schedule whose lineup names a raid the profile lacks — gone_raids — gives none); event_of_occurrence(rs, sid, occ, reg=)
                       = THE finder of a schedule's run in any state (stamped `occurrence` or stands_for_of; with reg also an unstamped older file by
                       its start + run_schedule_id, and a live run of the schedule moved to exactly that start); live_at(rs, raid, start, test=) = a
                       one-off's / rehearsal's (a cancelled one-off never blocks its minute); find_run = what an open at a start meets (open_run,
                       open_preview, the wizard, the plain-text describe); which_run / open_preview / upcoming_rows carry `occurrence`, never a key.
                       run_schedule_id(reg, ev) = the run dict's schedule_id, else a stamped file's `schedule` as is, else an old stamp through the
                       aliases; run_series / run_kind read it. stamp_runs(reg, rs, commit=) stamps every LIVE unstamped run file (its own JSON, only the
                       new keys) and dict; stamp_weights(reg, rs) = every LIVE run dict without its own `weights` gets what it reads today
                       (live_weights; the owner's tweaks B); migrate_at_start = stamp_runs(commit=False), stamp_weights, then
                       migrate_schedules(stamped=, weighed=) in ONE store.batch (one commit
                       per guild with one message; a second start writes nothing); stamp_before_change(reg, rs, parts) = the same stamps in memory for
                       a live run the start missed, at reschedule_event / edit_lineup, written in their batch (never found by its new start). ensure_run always CREATES (stamps `created_at`; a first part's dict with no run file after
                       DICT_WITHOUT_RUN_HOURS is dropped by cleanup_ephemeral).
                       Lineups (§5.62, §5.67 phase 3): up to LINEUP_MAX 4 raids, one run file and one run dict per raid; part 0 owns the sheet, the
                       answers and the timing and its dict holds the whole `lineup`; every later part's `follows` = part 0's key, `followed_by` = the
                       next part's; event_parts / first_part / later_parts / same_event / part_no / event_id (a `dropped` raid answers as itself);
                       later_dicts / dict_start / parts_short (the health card's later-raid lines) / follow_words_of; after_minutes = every later
                       start in REAL time (UTC, a clocks-change night); complete_parts = an open cut off between parts finished once (open_run and
                       the scheduler's minute; never a sheet, never a dict); sync_parts (sync_follow its alias) = every later part's answers are part
                       0's; bench_again(ev, old, new) = a Join or Bench answer turning Tentative leaves the board at once (tentative_off: layout,
                       placed_by, auto_placed, placed_as, played_as and an "in" pin, one "off the board: X (Tentative)" log line per raid); a placed joiner
                       (or a placed Tentative answer) who answers Bench stays on the board but goes into auto_placed
                       (decided again at the lock; set_signup and sync_parts call it; Bench → Join takes an officer's own drag (placed_by) back out of auto_placed,
                       any other place stays as it is); board_write_auto(ev, groups) = a whole-board write's Bench names to record as
                       auto_placed (discord_raid.save_board and configops' run_board without the bot share it); leave_follow / stay_for_follow; `_solve_run` adds LEAD_SEAT_BONUS once per earlier raid a player was rostered on;
                       `conflicts` exempts same_event; free_seat on part 0 frees the seat on every locked later part; held_later(rs, ev, who) = the
                       later places a Can't frees; a cancel on any part takes every live raid (cancel_effects(…, rs) / cancel_tells_channel);
                       cancel_target(rs, ev) = THE raid a cancel pressed on `ev` acts as (live first raid › `ev` live › the event's first live raid › `ev` = refusal),
                       so a part-ended event (first raid done, a later one live) cancels from either key on every surface;
                       LATER_PART_LOCK. run_strategy(reg, ev) = THE split-strategy chain (run → roster → raid → balanced) the lock and Preview lock share.
                       Reschedule (§5.67 phase 3, C11): reschedule_refusal (MOVE_CLOSED, MOVE_STARTED, MOVE_PAST, MOVE_SAME / TIMING_SAME,
                       TIMING_LOCKED, TIMING_ORDER, TIMING_UNKNOWN; another live event at the new minute = move_beside's MOVE_BESIDE warning via
                       beside_at, the box's third sentence, never a refusal), reschedule(reg, rs, ev, start=, timing=, by, save=) →
                       Moved = every part keeps its offset (after_minutes), `occurrence` / `schedule` NEVER change, confirm_by moves by the delta (or
                       within MOVE_CONFIRM_GRACE when past — late_confirm_by(at, start, now, lock=), THE rule every lock shares — a lock at or after the start gets now + grace, Reschedule passes no `lock`), EVENT_TIMING = the settings an event takes as its own (the owner's tweaks B, 2026-11-24:
                       the sheet timing, confirm, first_come, weights, split_policy — named_split / split_changes, a raid's run FILE split_strategy;
                       issue 14: auto_lock, auto_lock_fill — stamped at open by ensure_run from the schedule or the one-off's open form, read
                       through auto_lock(reg, ev) / auto_lock_fill(reg, ev), a dict without them True; prelock_deadline(reg, ev, hard) = THE pre-lock
                       ask deadline (the lock, or the start with Auto Lock off — send_plan stamps it, the DM card reads it; restamp_prelock_asks(reg, ev) gives every open one it again — rc.reschedule runs it on each part, so a move,
                       a lock-time edit and Auto Lock On ↔ Off all move it, and reschedule_event re-renders the cards; PRELOCK_STARTED =
                       send_plan's refusal of a pre-lock ask once the start has passed); Moved.locks_now only with Auto Lock on);
                       AFTER_LOCK (fill_ask_hours, autofill) still change once locked, the rest is refused: TIMING_LOCKED, CONFIRM_LOCKED,
                       AUTO_LOCK_LOCKED, PRIORITY_LOCKED, consequences.STRATEGY_LOCKED; a lock-time change tells who answered (Moved.lock_moved, "<raid> now locks …");
                       run_weights = the run dict's own `weights` (stamped at open by ensure_run / _part_dict: fallback_weights; live_weights only
                       for a dict without them), run_first_come = the first raid's `first_come`, else its kind (a later raid never); first_come_shown = THE predicate
                       every first-come WORD reads (sheet footer, status line, Me queue note, help, priority_words); rotation_weight =
                       the run's `rotation_sat_out` (the raid's sat-out weight stamped at open / migration); place_run (shared with
                       move_runs_with_clock); timing_changes; answered_ids(first) = who a `moved` notice reaches (every row but away);
                       absorbed_schedule_run; move_start (an ISO instant, or guild wall time — MOVE_GAP / MOVE_TWICE / MOVE_WHEN); event_rev = the
                       fingerprint a preview hands out (RUN_CHANGED when stale). plan_stands_for(reg, raid, before, after) = THE decision, made once at
                       a schedule write (Registry._write_schedules, before the rows are installed, same commit): a live first part whose night the
                       new run times no longer give stands for the run time paired with its own (_slot_pairs by time; _anchor_window = the raid's
                       lockout window with a first opening, else the Monday week); an edit that gives its own night again clears it; the stamps are
                       written into the dicts BEFORE the rows (the scheduler's minute takes no config_lock); run_times_changed short-circuits a timing-only edit; a cancelled
                       run holds no stands_for, a done one keeps it; sync_stands_for copies the dict's onto the file (scheduler minute, cleanup).
                       Edit lineup (§5.67 phase 3): run_lineup (what a run plays now), lineup_refusal (LINEUP_CLOSED, LINEUP_LOCKED, parse_lineup's,
                       LINEUP_FIRST, LINEUP_GONE, LINEUP_ORDER, LINEUP_SAME), plan_lineup → LineupChange (kept / new / removed, moved, told,
                       dropped_*), apply_lineup = THE write (run keys never change; a removed raid's file cancelled with `dropped`, its dict dropped,
                       no notice, no card; one store.batch), _part_dict (shared with ensure_run)
                       Phase 4 (§5.67, the Events / Schedules / Raids pages): occurrence_index(reg, rs) = event_of_occurrence for many nights in ONE pass
                       (the finder answers through it); next_runs_of; pool_unanswered(reg, ev) = the pool minus everyone with a row and everyone with no character at the raid level (No answer yet,
                       Answer for someone, health's hint); rehearsal_run; run_timing(reg, first) (the inverse of the settings Reschedule takes);
                       lineup_fixed(rs, ev) = THE lineup lock rule (lineup_refusal and Edit event read it); parse_run_lineup; roster_trim = a lowered
                       roster count drops the board places and pins on the roster that goes (plan_lineup's trimmed_places / trimmed_pins, apply_lineup);
                       priority_words / confirmation_words / lineup_words / lineup_roster_words / event_lineup; gone_sentence; series_forecast(if_resumed=);
                       ensure_run / open_run(lock_hours=, first_rosters=) (the New event page's one-off choices, never a test run); site_words = a verb's
                       Discord line as the site prints it (no <t:…> stamp); open_seat_count / open_seats_words (a locked run's idle open seats said truly).
                       The lock's placement without a lock: event_board_preview(reg, rs, first, parts=, stop=, counts=) = every OPEN raid through
                       _solve_run with the lock's strategy and budget, `earlier` = the earlier raids' locked or previewed rosters (PURE; a raid nobody
                       joined drawn empty) — behind earlier_counts(reg, rs, ev, stop=) (Preview lock and Auto-fill on a later raid); autofill(reg, rs,
                       ev, earlier=, stop=, fresh=) → (layout, auto names) = Auto-fill groups' solve (autofill_locked(reg, rs, ev, stop=) = the same press on a
                       LOCKED raid: the solve on a copy whose board is the roster, only the names it ADDS kept, each into an open place — nobody
                       rostered moves, the roster count stands) (the lock's _solve_run, whatif off, on a copy whose board
                       keeps only the HAND placements: ev.auto_placed taken off first; the solve's names in board_names kept, a Bench answer it
                       rosters included — the board shows what the lock would roster; PURE); RaidEvent.placed_by {name: officer}, drag_pins {uid:
                       {by, was, now}} and auto_placed [names Auto-fill placed] (all cleared at the lock) via record_moves (a move from another surface
                       clears whose it was; only the DRAGGED name leaves auto_placed, never one a swap displaced), own_moves / own_pins / undo_rev; open_seat_roles (a locked roster's).
                       board_names(ev) = THE names a board may hold (task 5 of 2026-11-25): Join, Tentative (2026-11-28: by hand only) or Bench answers, plus every rostered name once
                       locked (2026-11-27: an officer may put a Bench answer on a locked roster too) — prune_board, apply_move, autofill,
                       RaidMixin._write_board and configops' run_move / run_board (configops._board_check, the one check) read it;
                       NOT_ON_SHEET / NOT_ON_SHEET_MANY = the refusal of any other name (whole sentences); configops.board_text lists the parser the
                       unplaced Join answers ('not placed' / 'not rostered') and, apart, the unplaced Bench answers. An older build prunes a placed
                       Bench name at that run's next save (nothing is rewritten at start).
                       prune_board(ev) = in EVERY RaidStore.save of an open run: a placed name neither Join nor Bench, pinned out, or whose
                       character|spec changed since placed (RaidEvent.placed_as) leaves the board in that save (Join ↔ Bench stays); unplace_member(rs, uid, why) (left the server);
                       then prune_switches, then assignments.prune(ev) in EVERY state (ruling R3: who left a roster's board loses their jobs there);
                       board_complete(reg, rs, p) → a later raid's Auto-fill counts that board (event_board_preview(complete_boards=)); False
                       while a Bench answer not kept off waits unplaced (or Auto-fill placed it) and the board holds fewer than run_size ×
                       run_rosters. The lock as it stands (issue 14, lock_run(fill=False)): board_as_it_stands(reg, rs, ev) = THE roster it
                       writes, built from the board (board_rosters on board_layout, trailing empty rosters dropped; explain.annotate, no what-if;
                       group reports), never a solve — exactly the placed names, an Auto-fill Bench place too; lock_open_slots(reg, rs, ev) → open
                       seats per roster it builds; lock_left_out(reg, rs, ev) → kept-on names (pin in, never_bench) not on the board; lock_empty_raids(reg, rs, ev)
                       → the raids a lock as it stands writes EMPTY, for the WHOLE event from ev on (Join/Bench answers and nobody
                       placed; nobody answered is not counted; since 2026-12-14 the clock's lock writes them empty too — Jon: the
                       lock only closes signups, so there is no clock refusal); lock_empty_warning → LOCK_EMPTY_WARN_ONE / LOCK_EMPTY_WARN /
                       LOCK_EMPTY_WARN_MANY (LOCK_EMPTY_WARN_COUNT when the names don't fit) = a PERSON's lock box saying a roster locks
                       empty (F3: the officer's choice, never refused); lock_unfinished(ev) = THE crash test (locked, no roster list
                       written — the lock writes one roster even when empty, so a deliberately empty raid is never reopened); LEFTOVER_PAUSED = the Not rostered
                       notice's second sentence while Automated Fill Requests are paused (no DM promised). RaidEvent.lock_fill (the choice, on
                       each part it locked) and lock_line ([channel, message] of the "is locked" line: the sheet's thread, or the signup channel
                       for a line from before). sheet_thread_id (first raid: the public thread on the sheet, RaidMixin.sheet_thread);
                       updates_thread_id read through updates_thread_of(rs, ev) = THE stored id of the event's ONE updates thread (the
                       first raid's, else a later raid's own from before; the loot log's fallback and the site's thread link). The lock: lock_forces(reg, rs, ev, players) → LockForces = THE builder of who is kept on and
                       off (_solve_run's force_in / force_out, the lock box's count, kept_off_ids — role_plan never asks a kept-off name);
                       a Bench answer AUTO-FILL placed (ev.auto_placed) is not on the lock's board — not kept on, no group pin, not
                       first_come_bench_out's `fixed`: the solve decides again, so a Join after the Auto-fill comes first; one an officer placed
                       by hand is kept (task 5 fix); _solve_run's groups used = lock_forces.placed's;
                       ALL_KEPT_OFF raised before solving when every joiner is kept off; Bench last (2026-11-25): _roster_count(reg, ev, players,
                       layout_groups_used) = _solve_run's roster count (how_many_rosters counts joiners only: Bench never adds a roster; never more than lock_rosters_want, 2026-12-14 — run_rosters, raised only by the event's own Extra Rosters switch (extra_rosters, EVENT_TIMING, off by default; a schedule's or a one-off's default comes from RAID_BOOL_FIELDS/SCHEDULE_CADENCE and ensure_run stamps it): extra_roster_count = full rosters from the Join answers not in saved_this_lockout, each meeting its tank/healer minimums; an officer's own place in a later roster's group or a raised Rosters adds one too), and on a
                       first-to-join event first_come_bench_out(profile, players, seats, role_min, fixed, late, kept_off) forces out the Bench
                       answers past the seats the joiners leave, in answer order (Player.pos — a Bench answer's place is when its Bench began:
                       Signup.benched_at, kept by carry_joined like joined_at, absent on older files = updated_at; Signup.order_at), keeping a
                       hand-placed one and one able to play a tank / healer seat the joiners together leave short (solver.bench_refund_room's
                       total and roles, in answer order); lock_seat_count(reg, ev, players=, forces=) = run size × _roster_count with the
                       board's highest kept place (the lock box's "is the board the whole roster"); bench_short_roles(reg, rs, ev) = the tank /
                       healer roles the Bench exception may bring a Bench answer in for (solver.bench_refund_room with _solve_run's need and
                       late joiners, and a Bench answer still decided on who plays it; [] when the names kept on already hold every seat) —
                       the lock box's rule sentence, never a count (the
                       Task 6 fix removed bench_prediction / bench_seats: the box no longer predicts); _solve_run's later-raid branch no longer reuses the groups per
                       roster as the part number (a hand place past a later raid's first groups reaches the solve); SOLVER_WORDS + conflict_sentence →
                       solver_error_text (a timeout checked before infeasible; never an exception's words; a stored sentence reads as itself).
                       Role switches: event_switches(reg, rs, first, viewer=) → {short [{raid, roles, why}], rows, revs} composed from each live raid's (a first raid that has ended leaves the later raids' rows)
                       role_plan (before the lock a row merges across raids — switch_raids —, after it is its raid's own, the officer's own row left
                       out); switch_box_for → (box, button Switch | Answer for them | Ask — after the lock Switch for a ROSTERED row: the seat
                       switches at once, nobody told; Ask only for someone not rostered, an offer of an open seat); _short_why; spec_role;
                       set_signup(spec=) never refuses a seated switch any more (2026-11-27: SPEC_SEATED / seated_switch_refusal are gone) —
                       after the lock RaidMixin.set_answer writes the seat through reseat_parts(reg, rs, first, m) (every locked raid where they
                       hold a seat plays their answer now); a per-raid switch on a LOCKED raid is allowed (RAID_SWITCH_LOCKED gone) and
                       set_raid_switch writes it onto that seat (_switch_seat; plays_now = the seat after the lock, else plays_in, for the
                       "already plays" check); drop_raid_switches / raid_switches_of cover open AND locked raids;
                       no spec on the seated character keeps the signup's switched spec; a row whose box refuses is left out (every surface); pick_asks / send_batch(seats=); member_state_rev
                       A switch for ONE raid (issue 15): RaidEvent.switched {board name → RaidSwitch(character, spec, base = the answer's
                       character when made, by, at)} on that raid's own run file (keyed as the board keys names: move_on_runs re-keys it,
                       relabel_runs renames its characters; sync_parts never touches it; kept through the lock). plays_in(reg, ev, signup) =
                       THE "what does this person play in THIS raid" (open raids only: the switch = a FIXED spec, offspec None; else played_as
                       = that spec with their own as offspec; locked = the seat is the truth) and playing(reg, ev, status) its list —
                       players_for (so the board, board_rosters, Preview lock, Auto-fill, both locks, lock_forces, health card players),
                       gaps / needs / would_short, health_data, role_plan's `cur` (a switched name is `fixed`: never suggested again there),
                       another_run_hint's Bench, parts_short(reg, ev, rs) (a later raid's own answers when open), raid_views.confirm_open_layout
                       and plays_words (the Me row) read it; solve_inputs covers it. The sheet keeps the answer. set_raid_switch(reg, rs, part,
                       m, character, spec, by) → "set" | "cleared" (the answer's own = the way back; pops a played_as mark: one truth) behind
                       raid_switch_refusal (RAID_SWITCH_ONE / LOCKED / NO_ANSWER, spec_role's) and RAID_SWITCH_SAME; raid_switch_options = the
                       board ⋮ items (PLAY_AS / PLAY_AS_AGAIN); prune_switches (every open save: answer gone, another character than `base`,
                       or the answer IS the switch → dropped, one log line); drop_raid_switches (set_signup with an officer's spec: the
                       whole-event switch replaces them) / raid_switches_of (its box says so); multi_raid; event_raid(reg, rs, ev, ref) =
                       a raid of the event by key, id or name (RAID_NOT_IN_EVENT); specs_of(reg, c) = THE specs a character may play for an
                       event: its spec, offspec, then the rest of its class (event_view.plays_of reads it); switch_scopes + switch_box_for(scope=) + SCOPE_LABEL / SCOPE_EVENT = the Role switches
                       box's choice (a row's `scope`: "raid" when it helps fewer raids than they play). member_actions offers a joined
                       member's join as "Play another spec (or character)" before the lock when their character plays another spec (respec True). Unlock
                       reconciles: a switch the locked seat agrees with stays (no played_as beside it); a seat changed after the lock wins
                       and the switch is dropped. Fix round: RaidSwitch.uid (a nick change re-keys it in prune_switches; each drop is one
                       log line with its reason); drop_stale_switches(reg, rs, m) = a switch to a character retired, deleted or moved
                       (Registry.move_character), or to a spec outside its class, is dropped (a respec keeps it) with a log line (after_character_change calls it);
                       raid_switch_refusal(status=) lets a press that records a Join / Bench first pass NO_ANSWER, RAID_SWITCH_CLOSED /
                       RAID_SWITCH_LEAVING; join_character = the character that Join answers with; event_raid resolves a size phrase
                       ("the 10-mans") when one raid has that size, its refusal names the event's raids; the Role switches choice
                       lists each raid a row helps (row `helps` = their keys; scope = a raid key | "event")
                       The final fix wave (§5.67 phase 4): earlier_counts(reg, rs, ev) = a later raid's `earlier` while a raid before it is OPEN
                       (Preview lock on a later raid solves the earlier raids through event_board_preview; BLOCKING); open_schedule matches a
                       schedule's night at ANY distance (never a one-off beside the run the schedule opens later); open_refusal(reg, rs, instance,
                       start, schedule) = THE on-demand open refusal (open_run_and_post, open_preview, plain text, /raid open): NO horizon (the
                       owner, 2026-11-24 — a night weeks ahead opens as its schedule's run; open_row_refusal = a closed night only), two events of a raid at one minute are open_beside's WARNINGS, never refusals — each an rc.Linked (a str with `links`: (words, site path, card_url) per name of the other event or schedule; event_link / card_url build them)
                       (NIGHT_BESIDE_ONE_OFF, NIGHT_BESIDE, OPEN_BESIDE; named by registry.schedule_name, never an id; one_off_on_night =
                       an ADHOC ask on a schedule's night, which open_run and open_preview make a new one-off beside it); one_off_at = a live one-off at the minute among EVERY live
                       first part (live_at answers only the newest); is_night_of(reg, instance, start, sid); board_move_kind (move | roster | swap |
                       substitute | release on the board as it stands); lock_failure_kind (a stored lock_error in old words = the same failure,
                       no second run-update line); open_run holds config_lock for the whole open (a token's apply re-describes under it)
  discord_raid.py      RaidMixin on the client: send_member_dm (test puppets → the tester; never a member with left_at — THE gate), set_answer / call_out (the one path for an answer; `by` = a
                       MADE CHANNELS (the owner, 2026-12-15; raidcycle: made_channel_ask / made_channel_name / made_channel_category / set_made_channel (the made channel becomes the event's own channel for each place registry.made_posts names: sheet and board posts by default, loot log when asked) / made_delete_days (the event's delete_days, else the guild's) / made_settings · made_changes = what Edit event changes on it (MADE_EDIT: topic, archive_days, delete_days; through reschedule like the channels, set_made_topic sends the topic to Discord first) / event_ended_at / made_channel_due; RaidEvent.made_channel_* on the first raid; event_view.made_channel_block / category_options draw it in every Channels section but Edit event's): make_event_channel(reg, rs, ev) = THE making of the channel an event asked for (rc.made_channel_ask: registry.NEW_CHANNEL_FIELDS stamped on the first raid's dict by ensure_run from the open form's `channels` or the schedule), called by open_run_and_post before the sheet posts (a choice of times' Confirm too), with the asked topic and, for new_channel_role, made_overwrites (hidden from @everyone, shown to that role, the officer roles and the bot); category_refusal / _category = THE check that the bot can make channels in a category (Manage Channels there; with a role, the role exists and Manage Permissions there; MADE_* sentences), read by channel_setting_refusal for a `new_channel` ask; a channel that can't be made leaves the event on the guild's channels with made_channel_gone + one ops line (never retried). made_channels_tick(reg, rs) (the scheduler's minute) = THE move to the guild's Archive category (rc.made_channel_due "archive": made_channel_archive_days after rc.event_ended_at; ch.edit(category=, sync_permissions=True)) and the delete from it ("delete": rc.made_delete_days — the event's own, 0 = never, else GuildConfig.archive_delete_days — after made_channel_archived_at, only while still in Archive); a full (50) or unset Archive → ONE officers' line per reason (made_channel_said). Nobody is DMed.
                       EVENT CHANNELS (design 2026-11-27-event-channels): sheet_channel(reg, ev) / sheet_channel_of(reg, raid, schedule) = THE channel a sheet posts in (the event's own, else the guild's signup channel; an own one deleted or closed to the bot → _usable None → the guild's + ONE ops line, _own_channel_gone keyed (guild, place, channel)); officer_channel reads the event's own officers_channel after a test run's and before roster/ops, _sheet_channels adds the event's own sheet channel; move_channels(reg, rs, first) = THE move of every place still pending (rc.pending_moves: `channels_pending` {field: own before} on the run dicts, written by rc.reschedule) after reschedule_event's write (start_move = one task per event, `_move_finishing`, MOVE_WAIT_S; _move_words = the truthful reply; under every raid's board lock; a lock waits for it — move_finishing / rc.LOCK_MOVING — and a lock still posting or an unlock still tidying → rc.CHANNELS_BUSY before the write); POST NEW, VERIFY, THEN DELETE OLD: a failed send touches nothing old and rc.finish_moves puts that place's own channel back + one ops line; finish_channel_moves heals a move a restart cut off (sheets_restore, the scheduler's minute; once per event, from a later raid when the first has ended; skipped while the event's lock is still posting); a channels-only edit whose every place was put back writes no thread or audit line; the fourth place board_channel → move_board (board_post.BoardPostMixin; RaidMixin inherits it); move_sheet (new message, then old DELETED, a later raid's legacy channel_id follows, the re-posted lock line in the words true now, sheet_thread_id / every lock_line reset, old line deleted, old thread archived, post_lock_line again on a locked raid; never-posted → post_sheet(dm=False)) and move_cards (every new card posted first — one failure takes them all down again — then old deleted, cards / cards_channel_id rewritten; updates_thread_id cleared, the old thread's last line 'Updates for this event continue in #x.' then archived, updates_thread starts the new one); post_lock_line = the lock line (lock_run, the move, repost_sheet share it); channel_setting_refusal = _channel_or_refuse per place (CHANNEL_KIND_OF); repost_sheet resets sheet_thread_id and moves the lock line, its plain-mode exemption covers the event's own sheet channel. _swap_sheet(reg, rs, first, ch, why) = THE swap of a posted sheet for a new message (post new, switch ids, delete old lines and the old message, archive the old thread, the lock line again) — move_sheet and move_sheet_down share it; move_sheet_down(reg, rs, ev) = _swap_sheet aimed at the channel the sheet is in, under every raid's board lock, refused (SHEET_DOWN_BUSY) while a lock posts, an unlock tidies or a move runs; move_event(reg, rs, ev, what, channel=None, by, by_id) = THE /raid move (flows_raid raid_move, officers; the owner 2026-12-08): what 'sheet' → move_sheet_down, or reschedule_event(sheet_channel) for another channel; 'roster' → BoardPostMixin.move_board_down, or post_board(channel) when none is up or another channel is named. Nobody is DMed by any of it.
                       display name to read, `by_id` = the actor's Discord id decides "their own" — never a name compare; seats found by id, ev.seat_of(member)), lock_run → roster
                       cards + Confirm/Can't DMs, run_fill DMs, drop_seated, open/cancel runs, after_absence ripple; re-exports the raid_* names below.
                       set_raid_switch(reg, rs, part, m, character, spec, by, by_id, *, via) = every surface's per-raid switch (issue 15):
                       rc.set_raid_switch, ONE notice to the member (on_behalf_notice; none on the officer's own line, never a DM), the
                       audited ops line ("back to their answer" for the way back), every raid's officer card of the event; `status`
                       (in | sub) records that answer first when theirs differs (the status is one per event, the spec per raid).
                       Phase 2 (§5.39): send_member_card + edit_ask_card (an outcome edits the ask's DM card — never an FYI DM; seat_released),
                       dm_on_open, the nudge and remind call rc.record_dms for the Bot activity tab; _send_asks / confirm_one mark a failed DM on
                       the ask; call_out(source=) and set_answer(said_from=) carry Callout.source; record_placement / Registry.claim_placement(
                       officer=) mark an officer's answer for them; withdraw_sent_ask(asked_at=) withdraws that ask (the pending one of a batch sharing the stamp),
                       record_placement (check-and-set on the loop), lock_run resumable (lock_seats + confirmations_sent_at; recover_lock in the scheduler),
                       lock_preview, cancel_run(notify) under board_lock (no DMs), close_open_run (End on an open event once started, and the scheduler's close of one: QUIET — sheet and ask cards edited, nothing posted, no ops line), delete_event (an event that is over removed for good, also from attendance and sat-out credit; Discord untouched), reopen_run, remind (the older card goes dead), set_autofill_paused, withdraw_sent_ask;
                       sheets_restore = on_ready's first boot redraws every live sheet in place (refresh_sheet), so a look change reaches posted sheets;
                       every writer of ev.fill_asks holds plan_lock (_send_asks is the one sender)
                       No event line is posted loose in a channel. officer_channel = THE officers' channel for new officer posts
                       (roster, else ops; never the signup channel or the sheet's channel — a test run's own channel aside, D20).
                       post_run_update → updates_thread (the event's one thread under the FIRST raid's officer card, fetched from
                       ev.cards_channel_id, an archived one fetched not re-made, never under a card in the sheet channel) → else
                       the ops feed (a test run: its test feed only), failures logged with the event key. sheet_thread = the
                       event's public thread on its sheet (sheet_thread_id on the first raid; a re-posted sheet starts a new one):
                       the lock line and the cancel line go there. _thread_on reuses a message's existing thread; _channel
                       fetches what the cache lacks.
                       lock_run(…, fill=True) / lock_parts(…, fill=) / lock_preview(…, fill=) (issue 14): fill=False = the board as it stands
                       (rc.board_as_it_stands; an empty raid locks empty, the clock's lock and a person's alike; lock_preview previews it); seats left open
                       with Automated Fill Requests on pause them on every raid of the event (autofill_paused, by = the locker, one log line
                       each); set_autofill_paused (every surface's pause / resume) acts on every live raid of the event too; every later raid locks
                       with the first's choice; confirm_by = rc.late_confirm_by. The scheduler passes fill = auto_lock_fill (a later raid's retry:
                       its first raid's lock_fill). Surfaces a person presses (POST /api/run/{key}/lock `fill`, lock_decide, configops
                       run_lock, MCP lock_run `autofill`) pass consequences.lock_fill(…, their choice) — default False — and
                       by_person=True, so lock_run re-checks under board_lock and RAISES lock_all_off's refusal instead of recording a
                       failed lock, and locks an empty board empty (F3). The scheduler's crash recovery and recover_lock read rc.lock_unfinished.
                       A relock (after an unlock) reconciles in reconcile_asks: left off → ask closed `unrostered` / yes lapsed, card edited,
                       Not rostered notice; kept open ask → card redrawn (edit_live_card); send_confirmations skips a standing yes.
                       unlock_run(reg, rs, ev, by, by_id=None, *, via, seen=None) = THE unlock verb (seen = a reviewed box's fp, re-checked under the locks → RUN_CHANGED): solving + every raid's board_lock, rc.unlock, late fill
                       asks closed under plan_lock, fill cards edited, lock cards and lock_line deleted (_delete_message, failure-quiet), a fresh
                       health card when the event had one, refresh_sheet / refresh_cards, one thread line, one audit line, no DM.
                       `answer_within` (the site's route, F5): the state, the cards' bookkeeping and the audit line first, then the
                       Discord edits run as finish_later(reg, ev, what, coro) = THE kept task for a verb's Discord edits after its
                       write (referenced until done; a failure a warning naming the event, never raised) and the call returns
                       after at most that many seconds; unlock_finishing(reg, first) = that task while it runs: a person's
                       lock_run waits for it (UNLOCK_WAIT_S), the clock's is refused (rc.LOCK_UNLOCKING), and each late step
                       re-checks the event is still open. finish_pending(timeout) = shutdown's bounded wait (OibotGM.close).
                       rename_threads(reg, rs, first) = the sheet and updates threads renamed after a move (_after_move);
                       no_officer_channel_why(reg, ev) = why officer_channel found none, naming the setting; post_run_update(…,
                       whole=False) names the raid in a lineup's one thread. Every surface calls it after the box (Task 5): POST /api/run/{key}/unlock, raid_buttons.unlock_decide (the lock
                       card's Unlock, /raid unlock), configops run_unlock, MCP unlock_run.
                       start_now(reg, rs, ev, by, by_id=None, *, via, seen=None) = THE Start now verb (seen as unlock_run's): every raid's board_lock, rc.start_now, then
                       _after_move (shared with reschedule_event: refresh_sheet, every live raid's cards, open Confirm / fill-ask cards via
                       edit_live_card, the `moved` notice to Moved.told — `notice` = rc.STARTED_NOTICE), one thread line, one audit line, no DM. Callers: POST
                       /api/run/{key}/start, raid_buttons.start_decide, configops run_start, MCP start_now.
                       after_placement_answer on an OPEN event (an ask kept by an unlock): a Can't sets the answer out (source declined), off the board.
                       unlock_run refuses while the lock still posts (_lock_posting: the flip's cards, asks, notices and lock line; or
                       lock_parts chaining), withdraws fill asks under plan_lock after the flip, and redraws every Confirm card kept open
                       with raid_views.confirm_open_layout (CONFIRM_OPEN: open again, the answer counts; no group, no deadline).
                       raid_views.locks_line / dm_locks_line: the sheet's, the officers' card's and the open / reminder DMs' lock words — with
                       Auto Lock off PAGE_WORDS officer_locks, the Details Locks row's sentence.
                       lock_preview solves with rc.run_strategy and the lock's own budget (rc.SOLVE_TIME_LIMIT_S), so it shows the roster Lock builds;
                       on a later raid whose first raid is open it solves the earlier raids too (rc.earlier_counts, about 25 s; the Discord
                       working line says up to half a minute).
                       Lineups (§5.62, §5.67 phase 3): lock_run on a later raid while an earlier one is open → LATER_PART_LOCK; lock_parts = part 0's
                       lock builds every later raid in order (a short role never stops one; it stops at the first part that stays open with its
                       lock_error, the scheduler retries in order; one ops warn per part that raises); after_lead_out, drop_seated cascade from part 0
                       only; stay_for_follow; cancel_run on ANY part cancels every live raid of the run (redirects to rc.cancel_target: part 0 while part 0
                       is live, the first live raid when the pressed raid is done / cancelled; one audit line naming every key); open_run_and_post(…, lineup=).
                       Reschedule / Edit lineup (§5.67 phase 3; officers, decided LIVE — resolve_role at PRIV_LIVE; by_id None = code for the guild;
                       preview → the consequence sentences; `rev` = rc.event_rev, else RUN_CHANGED): reschedule_event(reg, rs, ev, start=, timing=, …)
                       (MOVE_OFFICER_ONLY; under every part's board_lock, the refusal re-checked; the sheet edited in place under its message id,
                       refresh_cards per part, every open confirmation and fill-ask card re-rendered through edit_live_card, a `moved` notice per
                       answered_ids, one run-thread line naming the raid, one ops.audited line; NO DM) · edit_lineup(reg, rs, ev, lineup, …)
                       (LINEUP_OFFICER_ONLY; plan_lineup + apply_lineup under the board locks; a removed raid's pending asks closed under its plan_lock
                       and their cards edited "… was taken out of the … event, so this ask is closed."; the `moved` notice when a kept raid's start
                       changes; NO DM). cleanup_ephemeral drops a first part's dict with no run file after rc.DICT_WITHOUT_RUN_HOURS
                       Phase 4 (§5.67): solving(reg, key, lock=) = the solver's single flight per run AND the lock first: lock=True (lock_run) stops
                       every running Auto-fill (stop_all), a preview only its event's (stop_event) — wrapped so an auto-fill fault never touches the lock; board_move(…, by_id=) (a swap /
                       substitute calls assignments.hand_over from rc.board_move_kind; assign(…) = THE assignment write, see assignments.py; before the lock
                       rc.apply_move on the officers' layout (names from rc.board_names): a drop on Not placed only un-places — no pin —, a place in a group lifts a kept-off pin;
                       recorded per officer; before the lock it awaits only RaidStore.save — the file and the synchronous git commit, no
                       Discord edit —, after it _write_board's after_board_change (the quiet path's tail: a closed Confirm card edited, one thread
                       line, the sheet and cards, one audit line — no DM, notice or fill ask) awaits the sheet and card edits
                       before the route answers (measured in issue #12)); _write_board(…, auto=) (Auto-fill's write: ev.auto_placed; save_board records its Bench names in it — decided again at the lock — except a Bench name an officer dragged that the
                       write leaves in the same group, and its joiners as hand placements; keeps only rc.board_names); undo_moves(reg,
                       rs, ev, by_id, by, rev=) = Undo my moves (only that officer's placements and the pins their drags changed, rc.undo_rev checked;
                       on a LOCKED roster one step: rc.undo_record's board before their last edit, refused once the board changed since);
                       quiet_drop(reg, rs, ev, m, by) = an officer's No thanks for someone rostered after the lock (free_seat "officer", no
                       notice, the card edited, each opened seat held: rc.hold_seat, no fill ask); set_answer(…, as_officer=) refuses Join /
                       Bench after the lock from a MEMBER surface (the sheet, the Me page: rc.LOCKED_JOIN) and records quietly what an OFFICER
                       surface sends (as_officer — inbox.do_member_action, POST /set, the switch route, plain text's run_answer for someone
                       else or an officer's own: the officer themselves and someone who never answered included; no on_behalf notice);
                       run_fill's automatic asks pass held = rc.held_seats to rc.fill_batch and, with every open seat held, return before
                       the exhausted / suggested branch (fill_state back to idle when no ask is out); quiet_drop holds the seat in its roster; board_move(…, undo_id=) / save_board(…, undo_id=) = the acting officer's one-step
                       Undo after the lock from plain text, MCP and the site's whole-board write;
                       set_answer(…, spec=, via=) (a role switch: the spec on the answer for the whole evening, a notice, one audited line);
                       send_plan(…, seats=) (one ask: the Events page's Switch after the lock); open_run_and_post(…, lock_hours=, first_rosters=, sheet=False: no sheet posted — a choice of times' Roster / Don't post yet);
                       the lock's failure line names its conflict (escaped for Discord)
  event_view.py        the Events page's read model (§5.67 phase 4), PURE builders over the existing readers (nothing solves, writes or composes
                       nights_between(first, last) = the Absences calendar's raid nights (listed events not cancelled + each active schedule's nights with no event, ≤ NIGHTS_MAX_DAYS; {day, time, title, key | schedule + occurrence}).
                       NEVER LOCKED (Jon, 2026-12-13): a done / cancelled raid with no roster draws the officers' layout as it stood —
                       _part_view board_state "open", placed_words, no open seats (EventBoard: "Board, as it stood") — and Details says
                       Placed (names on its boards) instead of Rostered 0.
                       Post board (2026-11-27): event_json's `board_post` {button: Post board | Update board post, remove: Remove board post
                       while a post is up | null} on a live event, null once over (board_post's words).
                       Channels (2026-11-27): channel_section(reg, values, names, back=) = THE Channels section (labels, (?), the empty choice naming the fallback — the guild's, or the schedule's — and the server's text channels from web/api_setup.channel_names); channel_facts = Details rows only for a channel that differs from the guild's (the schedule's / this event's own); edit_options carries `channels` and `note` and, once started, empty `fields` (Edit event = the channels alone until the event ends); new_event_options carries a one-off's channels.
                       a fact of its own; words from PAGE_WORDS; a run key only as an id): event_list(reg, rs, now, offset) → {open (open AND locked,
                       soonest first), coming (coming_nights: each active schedule's next COMING_PER_SCHEDULE 3 nights with no event — subtitle 'Barrow Deeps · Raid nights', its raids then its name, as the members' list —, through
                       rc.next_runs_of), history (HISTORY_PAGE 20, newest first), history_more, tz_words}, a row {key, title, subtitle, state, chip}; test
                       runs (rc.rehearsal_run) and dropped parts never listed; one rc.occurrence_index per request. event_json(reg, rs, ev, viewer,
                       sheet=, autofill=) — any part's key answers as its event: details (Lineup, Schedule — N/A for a one-off —, Priority, Lock Confirmation, Sheet opened, Locks,
                       Signup sheet; locked: Confirmed, Open seats; _night_facts / _discord_links = the raid-night facts read from each raid's ev_json:
                       Reminder, Confirm by, Confirmations pending, Open seats per raid, Reminded, Automatic asks paused by, Also on another event, Away
                       that day, the officer card / updates thread / loot thread links), signups (counts + rows; none = rc.pool_unanswered), parts
                       (_part_view: label, rosters_of, placed_of (joiners on the officers' board; placed_of_bench adds the Bench names placed, when any), short (rc.needs), sheet = ev_json (open seats only
                       when locked), board_state open | locked, autofill {working, words, failed} | None, mine, undo_box, layout, strategy,
                       assignments = [assignments.view per roster] (this builder is the officers') — nothing solves), activity, boxes {lock, cancel}, actions (+ clear: More › Clear the board), switches (rc.event_switches), lineup,
                       timing (rc.run_timing), people, characters, strategies, test_chip, today, start_day / start_time, edit (edit_options: can_move, lineup_fixed + fixed_note, raids to add, lineup_max / lineup_full; Edit
                       event's fields NOW — every one before the lock, EDIT_AFTER_LOCK after —, values, splits per raid, hours, max_weight; Details
                       read the event's own: Priority, Lock Confirmation Yes/No, Automated Fill Requests On/Off, Reminder, Confirm by — the rows naming an
                       editor's switch carry its (?) `help`, constants.field_help; auto_lock_facts(auto, fill) = THE Auto Lock row and, while On,
                       its Auto-fill on Auto Lock row (event, coming-up night and schedule_view alike); locks_value = the Locks row's time, or
                       PAGE_WORDS officer_locks with Auto Lock off); coming_json (Details: Sheet
                       opens, Locks, Auto Lock — no horizon, so can_open unless the night closed —, why, open, box 11 (says the sheet stays up and the schedule won't open it again); ComingGone COMING_OPENED (with the key) |
                       COMING_GONE); new_event_options (raids, lineups to copy — no pickup templates —, NEW_EVENT_LOCKS (2, 24), lock_choices, the
                       guild's date), new_event_view (facts, plus the form's `steps` / `summary` = schedule_draft.event_view; SCHEDULED_NIGHT; `night` = schedule_night, the notice at a schedule's own time), seats_words, tz_words, character_rows. The routes run these in a thread
  event_edit.py        Edit event's one draft (Jon, 2026-12-29; design §5.76), PURE: read (the parts that change, or the verbs' own refusal), lines,
                       sentences (≤ 3; what a removed raid or roster loses is always said), edit_box (the Save box), draft_view (refusal, steps,
                       times, changes {label, old, new}, told, warnings, priority). The write = RaidMixin.edit_event (edit_lineup, then
                       reschedule_event, both previewed first; one notice each)
  dm_ok.py             THE officer's OK before any event DM (Jon, 2026-12-14): RaidEvent.dm_holds (rc.DmHold: id, kind open | reminder |
                       fill | confirm, uids, lapse_at, state waiting | sent | dropped | lapsed, by, sent, why, card) — hold(ev, kind, uids)
                       (one waiting batch per kind, it grows), waiting / find, check(ev, id, ids) (still sendable, the people kept;
                       RegistryError with the sentence), mark_sent / mark_dropped, lapse(ev) (state no longer the kind's LIVE_STATE, or
                       lapse_at passed; LAPSE_WORDS), done_line (the card's and the tab's last words), card_text, hold_json (the DMs
                       tab's row, with consequences.dm_hold_consequence's confirm words). Writes nothing else and sends nothing.
  dm_ok_post.py        DmOkMixin (RaidMixin's base): DM_OK (True in the bot; tests/conftest turns it off unless a test is marked dm_ok) —
                       dm_on_open, post_health's reminder (send_reminders), run_fill without approved_by and send_confirmations call
                       hold_dms instead of sending (send_confirmations stamps confirmations_sent_at so recover_lock sends nothing); hold_dms
                       = the batch + one log line + the officers' card (officer_channel; Send to N / Choose who / Don't send / Open the event,
                       DmOkButton `dmok.<gk>:<key>:<id>:<action>`, PickView: up to 4 menus of 25, faded on timeout); send_hold(ev, id, by,
                       ids) = THE Send (the card, Choose who, POST /api/event/{key}/dms/{id}): the kind's own send path with only= / ok_ids=
                       the kept people, re-checked as it always checks; drop_hold = Don't send; lapse_holds = the scheduler's minute. An
                       officer's own Ask (send_plan), run_fill(approved_by=…) and Remind send at once: the press is the OK.
  event_activity.py    the event page's DMs tab (was Bot activity; + holds / holds_bar / holds_line from dm_ok and `each` = _each_person: per person,
                       each DM on a line with how it ended) (design 2026-11-28-event-activity-tab): activity_json(reg, rs, ev) = THE one builder of
                       the tab — pending rows (Confirm: each member's placement_asks on a raid's `team`, deadline confirm_by; Open seat / Could you
                       come? / Role switch: ev.fill_asks by phase and swap kind, deadline expires_at; soonest first) and history (each closed ask
                       with its outcome in CONFIRM_OUTCOMES / FOR_THEM (an officer's answer: the placement ask's "officer") / ASK_OUTCOMES /
                       RELEASED (FillAsk.closed_why) words, RaidEvent.dms' opening DM / Signup reminder / Remind rows — one per send, people
                       unfolded — and the callouts with Callout.source "dm" only; newest first). Confirm asks: _occurrence_asks = rc._event_asks
                       and, once closed, nothing asked after closed_at. KIND_WORDS, WORDS (titles, the two empty states, the `unrecorded`
                       sentence while any part lacks dms_whole, "Not delivered…" from FillAsk.dm_failed / the placement ask's "dm_failed"),
                       filters (kinds and people present), paused lines, `where` (the raid on an event of several, the roster on a raid of
                       several), withdraw {path /api/run/{part}/withdraw, uid, asked_at (that ask: RaidMixin.withdraw_sent_ask(asked_at=)),
                       label} on a live pending ask only (never a Confirm); person.icon_title. Times =
                       Registry.local12 + relative(). Reads only: never sends, never saves (tests/test_event_activity.py pins it). Route: GET
                       /api/event/{key}/activity (web/api_events.py, officers).
  member_event_view.py the members' Events page read model (2026-11-25 §2), PURE: what the Discord signup sheet shows everyone and nothing
                       more, built from the sheet's own readers (by_status, raid_views.split_away / OUT_MARK / run_times, all_rosters' groups,
                       rc.confirmations marks on the first raid alone (the only one with a sheet), only while locked and rc.run_confirms, Not rostered = rosters[0].benched ∩ the joiners) — never
                       from event_json. visible(reg, e, viewer) (a first raid, not dropped, no rehearsal but the viewer's own: its run dict's
                       test_by); member_event_list(reg, rs, now, viewer) → {open [{key, title, subtitle (the raids), state, chip, answer
                       (rc.answer_word)}] (live only, soonest first; no History), coming [{title, subtitle ('Barrow Deeps · Raid nights': the schedule's raids, then its name)}] (event_view.coming_nights),
                       tz_words, empty}; member_event_json(reg, rs, ev, viewer) → {key (first raid's), title, subtitle, state, chip, test_chip,
                       details (Lineup, Priority, Locks, Confirm by when confirmations, Signup sheet), signups {counts, rows {in, sub, out, away:
                       [{display_name, character, cls, spec, callout}]}}, rosters [{key, raid_name, label, rosters [{n, groups [[{display_name,
                       character, cls, spec, role, answer (only when marks), jobs (assignments.mine_all of that roster)}]]}], not_rostered, marks}] (locked / done raids only; [] before the
                       lock), part_keys}; NotListed (LookupError) for what visible refuses, a finished or cancelled event. Never: who has not
                       answered, absence reasons, callout notes, pins, fill asks, the officers' board, role switches, the log, scores
  event_board.py       Auto-fill groups (§5.67, the owner's tweaks C): the Events board before the lock is the OFFICERS' layout and nothing
                       solves until the button. AutoFill (autofill_of(bot)), keyed (guild key, raid key): start(reg, rs, ev, by=, by_id=, via=) refuses
                       in one sentence (PAGE_WORDS autofill_nobody / autofill_busy while a lock-side solve runs; a LOCKED raid: autofill_full /
                       autofill_nobody_off — there it solves rc.autofill_locked, open seats only, written through the quiet path with the
                       officer's one-step Undo; autofill_none_fit when nobody fits) or starts ONE task
                       (a second press gets it) → result None (written) | the sentence; solves on a PREVIEW_WORKERS 1 executor over snapshot / frozen
                       views taken on the loop (rc.earlier_counts then rc.autofill); writes under the raid's board lock only on the board it solved
                       from (inputs(): every raid's rc.solve_inputs up to it + auto_placed; else autofill_changed), when no lock or preview
                       stopped it (autofill_stopped / autofill_stopped_preview) and when it differs from the board (else autofill_same); a
                       failure = rc.solver_error_text; state(reg, ev) = the page's {working, words, failed} (an outcome shown while the board is
                       unchanged); AUTOFILL_LISTENERS → publish('run:<raid key>') at start and end; one ops.audited line per write.
                       The site's button PREVIEWS first (the owner's pick C, 2026-12-12): start(preview=True, fresh=) runs the same solve,
                       writes nothing and keeps `previews[(gk, raid)]` = Preview(layout, auto, rev, fresh, token); apply(reg, rs, ev, token)
                       writes it through write() (inputs unchanged, else autofill_changed; a preview applies once). fresh = Start over
                       (rc.autofill fresh=True: hand placements taken off, every name the solve's own; open raids only). The route
                       (POST /api/run/{key}/autofill `preview` / `apply`) adds solver.plan_names and consequences.autofill_sentences
                       WATCHING THE SEARCH (2026-12-21, the owner's mockup): a preview keeps `steps[(gk, raid)]` = Steps(run, started, boards
                       [{layout, done, at}]) — each better board rc.autofill's on_step hands over (solver SolveOptions.on_step → _Steps, a
                       CpSolverSolutionCallback that only reads groups; never part of the model's key, the answer is the same), a board equal
                       to the one before skipped, STEPS_MAX, the answer last (done 1.0); STEP_LISTENERS → publish('autofill:<raid key>',
                       officers only) from the search's thread; GET /api/run/{key}/autofill/steps (run, since) hands the box the boards with
                       their plan names. rc.autofill_board(hand, solved, allowed) = THE board from a solve's groups (the answer and each step).
  schedule_draft.py    the schedule form's summary and dates (Jon, 2026-12-29, the timeline), PURE: draft_view(reg, rs, sid, fields, edit=, names=)
                       applies the draft's ops to Registry.shadow() and reads it with the page's own readers → {refusal, steps (opens,
                       reminder, locks, confirm, starts — the next event with no sheet yet, squeezed by rc.fit_cutoffs when it opens late), facts
                       (the summary), priority, channels (the folded lines)}. event_view = the same dates and summary for a one-off (New event). Words: PAGE_WORDS["form"]. Tests: tests/test_schedule_draft.py.
  schedule_view.py     the Schedules page's read model (§5.67 phase 4), PURE: schedule_list(reg) → {active, paused (each {id, name, repeats}),
                       STORED_FIELDS includes SCHEDULE_CHANNELS; editor_options(reg, names) carries the Channels section; schedule_json's details add channel_facts.
                       reserved_ids (RESERVED_SCHEDULE_IDS: the editor holds no copy), orphans (a removed schedule's leftover regulars with box 18),
                       editor (editor_options: the palette with lockout_days / made_names (Mon..Sun → the next such day's made channel name) / made_base, made_dates (what follows a made channel's name on the next three of each weekday), made_facts (a schedule's Details rows for its made channel) / weights / timing_suggestion, pickup defaults, lineups, hour choices in
                       words, presets, split_policies, MAX_WEIGHT 6)}; schedule_json(reg, rs, sid, now) → {id, name, active, chip, kind, gone
                       (rc.gone_sentence + GONE_TAIL when a lineup raid left the game), details (Repeats — repeats_words —, First event / Next event if
                       resumed, Priority, Lock Confirmation, Automated Fill Requests, Answers; those two and timing's Reminder carry `help`), lineup (seats None for a gone raid), timing, next
                       (NEXT_EVENTS 3: starts, opens, locks, occurrence, the event's key) + next_empty, regulars (_regulars: count vs seats, short,
                       rc.series_forecast — if_resumed on a paused one — as forecast rows with can_open / why for Open early, rows with box 18 + the
                       record's rev; None for a pickup), people, boxes {pause | resume, remove}, stored (stored_entry, the editor's machine form), rev
                       (config_rev schedule:<id>)}; RegistryError NO_SCHEDULE for an unknown id; schedule_sections(reg) (+ SCHEDULE_RUNS) = the
                       public /schedule page's rows, moved here from web/app.py (re-exported there) so the answer lookups' `schedule` reads it
  raid_page.py         the Raids page's read model (§5.67 phase 4), PURE: raid_row(reg, rs, rid) (/api/raids `page`) → details (Size — shown, never
                       (an own raid, §5.70: `own` true, Details without Lockout and First opens, boxes.reset = the Remove box — consequences.raid_remove_consequence);
                       edited —, Groups, Lockout, Length, First opens, Played in with each schedule's link), make_up (minimum_rows: Registry.minimums
                       ALONE, `own` = the guild set it), make_up_empty, priority bars, used_when / one_off_rule, open_events, boxes.reset;
                       readiness_view(reg, rid, r, players) (/api/readiness `view`) → who_could_play, the same make-up rows with have + level, level and
                       standing_why from standing() = exactly the printed rows (headcount, tank / healer, each minimum; the buff matrix's class wants
                       stay out)
  assignments.py       assignments on the raid board (design 2026-12-02-board-assignments §3–§4) = THE place for the stored model
                       (Holder, Label, RosterAssignments; RaidEvent.assignments = str(roster index) → RosterAssignments, RaidEvent.assign_groups
                       = groups per roster stamped at every write, ruling R4), who may hold what and THE one write: roster_names(ev, groups=None) (no
                       registry: locked = the rosters' seats, open = ev.layout cut by assign_groups, 0 = one roster) · groups_of(reg, ev) = a
                       reader's count (writes nothing: view / candidates / people / apply cut the board by it) · stamp_groups(reg, ev) = writers only ·
                       candidates(reg, ev, r, row_id) → {name, cls, spell, art, abbr, on} (profiles.option_for) · people(reg, ev, r, providers)
                       → {name, cls} (profiles.provides) (both take plays= when the caller read the roster) · post_sections(reg, ev, r) =
                       THE board post's lines (raid_views.assignment_embeds draws them for jobs_post, the roster post's thread) [(heading, lines)]: Debuffs (a held row by the SPELL its holders bring, a line per spell, then each ungrouped kit choice
                       with who brings it), each group of kits under its profile name (a line per person with a pick: "**Korr** — Stoneskin, Mana
                       Spring", choices' `short` in kit order), Blessings (a line per paladin giving any: classes grouped by blessing in classes.yaml order,
                       profile `plurals`, "everyone" / "everyone else" for the largest later group when every class is covered), Other (a
                       label with people); headings and those words PAGE_WORDS["assignments"]; names and labels escape_markdown; only
                       what is assigned, [] when nothing is (a paladin's line = "**name** — " + _blessing_text, the one blessing
                       formatter) · mine(reg, ev, name, roster=None) = THE member's own jobs, plain names with no sentence and no
                       markdown, every roster they are on (`roster` = one): their rows' SPELLS, kit choice names, _blessing_text, label
                       texts; [] at once for an event with no assignments (no roster worked out) — mine_all(reg, ev, r) = the same for
                       everyone on roster r (name → jobs), the roster read once, and mine reads it — read by api_me.me_sheet_row `jobs`,
                       /me view (discord_registry.my_jobs) and member_event_view's seat `jobs` (mine_all per roster); board_name(ev, uid) (the seat's name once locked, else the signup's) and jobs_of(reg, ev, uid) find the
                       reader · view(reg, ev, r) = THE site's read
                       model {rows (≥ 1 candidate), kits (ungrouped, ≥ 1 person; who: {name, cls, choice}), groups (spec §9: kits sharing a
                       profile `group` — Totems — as ONE entry {id, name, columns [{id = the kit's, name, short, choices}], who [{name, cls,
                       picks {kit id: choice}}]}, ≥ 1 provider on the roster; its kits are not in `kits`), blessings (null with no paladin; classes in
                       classes.yaml order, rows {name, all, cells = the EFFECTIVE pick per class}), labels, people} · blessing_of(ra, paladin, cls) (cell, else the row's "*", else "") · giver(reg, providers=None) (who gives the blessings — or brings a group's kits — in the profile's word, the providers' one class lower-cased, else "": the wizard's "Pick a …"; no class name in Python, test_assignment_defs pins it) · apply(reg, ev,
                       r, field, member, value, text) → the log line, AssignError = one sentence for the person; field grammar (R5): row:<id>
                       (RosterAssignments.rows = row id → a LIST of people, Jon 2026-12-09: several on one debuff; an old one-name
                       row reads as a list of one; ruling R7, explicit intent, never a toggle: member adds them beside the others —
                       refused when they already have it; member + value "off" takes it from them alone — refused when they don't
                       hold it; no member clears it from everyone — refused when nobody holds it; any other value
                       refused; the page sends "off" for its lit holder) · resolve_words (plain text's words → ids; a row's remove/clear = "off";
                       a kit named by its group or by a choice only one kit holds: "kit:totems" + "stoneskin" → kit:totem_earth, an ambiguous
                       word stays on the group and apply refuses it in one sentence)
                       and roster_count (configops' run_assign) · kit:<id> · bless:* (clears the row's cells; "" clears the row) · bless:<Class> · label
                       (value add/drop with `text`, 1–40 chars, one line, unique per roster ignoring case; on/off with a member). People are
                       keyed by the board's name; `holders` names exactly the people with a job, each with the member id, class and spec they
                       had at their FIRST job there. Life (§4, Task 3): prune(ev) → log lines = RaidStore.save's hook in every state, no
                       registry: applies the pending hand-over, re-keys a nick through Holder.uid (only when the board carries the new name: a
                       relabelled locked seat; before the lock prune_board drops the old name, and the jobs go), then drops every job of a person off
                       roster_names(ev)[r] or whose character / class / spec there (the seat's own once locked, else answer + ev.switched /
                       ev.played_as) differs from their holder record (Holder.character "" = recorded before it was kept: class and spec decide) — one ev.log line per person; hand_over(reg, ev, [(incoming, leaving)]) = RaidMixin.board_move
                       on a swap / substitute: what the incoming person CAN take (rows with a spell, a kit / blessing row they provide and
                       have none of, every label) resolved now into RaidEvent._handover (a PrivateAttr, never saved), moved by the same save's
                       prune only if the leaver left that roster and the newcomer is on it; a fill never hands over (R2); rekey(ev, old, new,
                       uid=) (move_on_runs). Writers with `reg` stamp assign_groups before saving: RaidMixin._write_board (so save_board,
                       board_move, undo_moves, Auto-fill), lock_run, rc.unlock, rc.apply_lineup. THE write every surface calls is
                       RaidMixin.assign(reg, rs, ev, r, field, member, value, text, by=, by_id=, via=) (discord_raid.py): under board_lock,
                       refuses a finished / cancelled event (assignments.ENDED, the wizard's last screen too), apply, its line on ev.log "(by <officer>)", one RaidStore.save (publishes
                       run:<key>); no DM, notice or ops line; AssignError propagates. Imports raidcycle lazily (raidcycle imports
                       the module and RosterAssignments from here). The game's lists: profiles/<version>/assignments.yaml (GameProfile.assignments)
  jobs_post.py         JobsPostMixin (the owner, 2026-12-08; RaidMixin's base beside BoardPostMixin) = THE assignments in a thread on the
                       ROSTER (board) post: roster_thread(reg, first) = the thread started from the first raid's first board message
                       (PartialMessage.create_thread; found again by its id), None with no post up; refresh_jobs_post(reg, rs, key)
                       posts raid_views.assignment_embeds of every raid (lineup order) there, edits in place (BoardPostMixin._sent
                       fingerprints), posts a hand-deleted one again, deletes surplus / all once nothing is assigned; ids
                       RaidEvent.jobs_posts + jobs_thread_id on the first raid — messages in any other thread (a moved post's, a
                       signup sheet's from the first version) are deleted and posted afresh; no post up → deleted, nothing posted;
                       an ended or cancelled event is left as it was. Rides the board post's listener (_board_schedule fires when
                       has_jobs, _board_redraw calls it after refresh_board_post) and boards_restore (every live event at startup).
                       board_post_embeds draws the groups only. THE PING (Jon, 2026-12-21): the Post board box's
                       second tick (cq.BOARD_JOBS_PING, box `ping_jobs`: ticked on a first post; Discord a Yes / No button; MCP
                       ping_assigned) → post_board(ping_jobs=) → RaidEvent.jobs_ping, then ping_jobs(everyone=True): the cards
                       posted again with the mentions of assignments.assigned_ids above the first (an edit never notifies), the old
                       ones deleted. Later first-timers: ping_jobs JOBS_PING_S quiet seconds after the last redraw
                       (_jobs_ping_later), only they are notified (RaidEvent.jobs_pinged). A press without the box (a held time's
                       roster, plain text) never ticks it; never for a test run. Nobody DMed; no log or ops line.
                       MESSAGE THE ROSTER (Jon, 2026-12-13) lives in board_post.py: BoardPostMixin.message_roster posts an officer's
                       words in roster_thread (the same thread), mentioning roster_ids only (AllowedMentions users = them).
  teamrun.py           RAID TEAM events (Jon, 2026-12-28), the second kind of schedule and one-off (registry.TEAM_FIELDS: raid_team ·
                       confirm_buttons · confirm_remind_hours · roster_ping; rc.raid_team(reg, ev) = THE test). THE rules, no Discord:
                       expected_raiders (the schedule's regulars, else standing.is_raider is not False), fill_in / sync = the expected
                       as signup rows of source rc.TEAM_AUTO (assumed = in; elsewhere, absence = out), worked out again at open and
                       every scheduler minute before the post, never over a row somebody gave; seated_ids, tally / tally_words (who
                       said they'll be there), confirm / note_given_up / come_back (RaidEvent.confirms and gave_up on the first raid),
                       remind_refusal, reminder_due (once, start − N h, not when posted later). YES / NO / REMIND = the button words
  discord_team.py      TeamMixin (under RaidMixin) + TeamButton (DynamicItem, id carries the guild key): team_lock (Post roster = the lock
                       with fill=False, then board_post.post_board), team_press (THE verb of I'll be there / Can't make it, from the
                       roster post and POST /api/me/run/{key}/team), remind_unconfirmed (one channel message, mentions only the
                       rostered unanswered; RaidMixin.remind routes here), team_minute (the clock). Nobody is DMed
  board_post.py        BoardPostMixin (design 2026-11-27-post-board; RaidMixin's base, so every client and test bot has it) = THE event's board post:
                       MESSAGE THE ROSTER (Jon, 2026-12-13): message_roster(reg, rs, ev, text, by, by_id, via) = THE officer's
                       words in the roster thread (jobs_post.roster_thread) followed by the mentions of roster_ids and nobody
                       else (typed mentions stay text), roster_message_texts splits words and mentions past 2000 characters;
                       message_refusal (ROSTER_MESSAGE_OVER / _NO_POST / _NOBODY) is read by consequences.roster_message_box
                       (POST /api/event/{key}/board/message, flow raid_message = /raid message, MCP message_roster); one ops
                       line, nothing stored, no DM.
                       post_board(reg, rs, ev, channel=, by, by_id, via) = the box's Post (first post: every raid's board_post_embeds sent, a picked channel
                       that is not the resolved one written as the event's own by rc.set_own_channel once posted; a post up there → redrawn now; up
                       elsewhere → RaidMixin.reschedule_event(timing={"board_channel"}) = the move); remove_board_post; move_board (move_channels' fourth
                       place, under every raid's board lock: post new, verify, delete old — never the post lock); refresh_board_post (the live
                       redraw: edit in place only what changed — `_board_sent` fingerprints —, a hand-deleted message posted again, a raid added gets
                       one, a dropped raid's deleted, a closed event's last edit sets `board_done`; a raid that GAINS a message while a later
                       raid has messages — its first assignments, an overflow — re-posts every later raid's messages below it: post new,
                       verify, then delete old after the ids are saved; a send failing takes the new ones down, the old post and ids stay); board_channel(reg, first) = THE resolver of where
                       a post goes (own → guild's board_channel_id → sheet_channel); install_board_posts(loop) hooks rc.RUN_LISTENERS (setup_hook):
                       every run save → board_saved → ONE debounced redraw per event (BOARD_DEBOUNCE_S, `_board_timers`, tasks kept in `_finishing`);
                       board_settle (tests), boards_restore (sheets_restore's first ready). Fix round 1: every edit and delete goes through
                       get_partial_message (_board_edit / _board_delete — no history read, so the "board" kind stays View · Send · Embed); ONLY
                       discord.NotFound is "deleted by hand" (posted again), any other error keeps the id and posts nothing (tried at the next
                       change); post_board holds the post lock throughout and checks the route's REQUIRED `seen` against `fp(first)` under it
                       (rc.BoardChanged → 409); Update on the same channel = _refresh_locked(verify=True), every message edited whatever its
                       fingerprint, the answer from its {edited, reposted, failed}; a post whose channel is gone is posted again where Board posts
                       resolve (board_channel quiet=True) with ONE ops line BOARD_GONE, never once the event is over (board_done set instead);
                       a fallback that refuses every send too saves and says nothing (the next change tries again);
                       move_channels moves a post that inherits the sheet's channel AND sits in the sheet's old channel with the sheet
                       (move_board after move_sheet); remove is
                       refused once the event is over (BOARD_STAYS); refresh's Discord deletes run with no board lock held. Locks: the event's own post lock, then each raid's board
                       lock only around a render and the id write (never across Discord calls); a redraw that finds the post moved or removed takes
                       back what it posted. Ids: RaidEvent.board_posts per raid, board_channel_id / board_done on the first raid. Words: BOARD_POST /
                       BOARD_UPDATE / BOARD_REMOVE (the site's buttons), BOARD_OVER / BOARD_NONE / BOARD_NOWHERE (refusals), BOARD_POSTED / _CURRENT /
                       _REMOVED (answers). Nobody DMed or told; post / move / remove = one log + ops line, a redraw none.
                       Issue 16 (the other surfaces, the SAME verbs): module board_where(reg, first) (the method calls it) = where the box opens;
                       remove_refusal(rs, first) = Remove's one sentence (BOARD_NONE / BOARD_STAYS) — remove_board_post and plain text's review
                       read it. remove_board_post(seen=, fp=) checks the box under the post lock as post_board does (rc.BoardChanged).
                       BOARD_MOVE "Move board post" = plain text's review of a press that moves a post up elsewhere. /raid move's roster (the owner, 2026-12-08): move_board_down(reg, rs, ev) = under the post lock and every board lock, _repost_board (THE re-post of the whole post: move_board shares it) aimed at the channel the post is in → BOARD_MOVED_DOWN; refused BOARD_NONE / BOARD_OVER. Callers: POST /api/event/{key}/board[/remove], raid_buttons.board_post_decide (/raid board), configops
                       run_board_post / run_board_remove, MCP post_board / remove_board_post (through the routes).
                       PING (2026-12-08): post_board(ping=True) = the box's `ping` tick (cq.BOARD_PING, unticked; Discord's second verb
                       cq.BOARD_PING_VERB "Post and ping"; MCP post_board(ping=)) → after the post / update / move, ping_roster(reg, rs, first,
                       cid) sends ONE plain message of user mentions (roster_ids: the placed people before the lock, the locked roster after,
                       once each, a cancelled raid none; chunked under 2000 characters; never @everyone or a role) + one ops line; the answer
                       gains BOARD_PINGED / _ONE / BOARD_PING_NOBODY / BOARD_PING_FAILED. The ping message is NOT in board_posts: redraws, moves
                       and Remove board post leave it, and nothing else in this module ever mentions anyone. Plain text's run_board_post has no ping.
  raid_views.py        pure rendering: sheet_message (the signup sheet is an EMBED: inline fields are the only columns Discord has — a class per column open, a group per column locked, one member per line) / health_layout / lock_layout / confirm_layout / fill_layout / closed_layout (Discord layout components:
                       container/section/thumbnail/text/separators/buttons, real icons as app emojis via discord_bot.ensure_icon_emojis → ico()),
                       event_url(reg, ev) = THE address of an event on the site ({web}/app/events/<first raid's key>?g=<guild>, None off http(s)):
                       the sheet's title in every state, Open the board on the health / lock cards, Open the event on the closed card, the test bench's
                       sandbox line — no Discord module builds an event address by hand (tests/test_event_links.py);
                       run_times, run_label/run_title/clock12, when_line/zone_note/zone_foot (THE event-card time line and its local-timezone footer, Registry.zone_clocks), gaps_text/ask_line, leftover_block, split_away (the sheet's Away row); BotProto = what the mixins expect from the client;
                       roster_fields(e, ico, rosters, line) = THE roster columns (Roster N head with role counts when several, a column per group
                       holding anyone, one member per line) — the locked sheet and the board post share it; board_post_embeds(reg, ev, ico) = one
                       raid's board post (before the lock rc.board_rosters — plays_in, the per-raid switch —, after it the locked roster; no Not
                       placed / Bench / marks / buttons; BOARD_NOBODY / BOARD_NOBODY_LOCKED; a second embed past 25 fields or EMBED_TOTAL_MAX —
                       _packed; then, per roster with anything assigned, ONE more embed "<raid> · [Roster N · ]Assignments" of
                       assignments.post_sections, each section split by _chunks into fields ≤ 1024 (a line longer than a field split at its
                       ", " by _split_line: nobody dropped, no **name** cut; a continued field repeats the section's heading) and packed the
                       same way, a continued message carrying the same title (_packed again=True); nothing
                       assigned = no embed, so the post's message count follows the assignments through _refresh_locked);
                       the loot council: loot_layout (session card) / batch_layout + loot_chunks (proposal cards) / item_layout (the ephemeral item card) /
                       loot_closed_layout / loot_stub_layout, loot_status_text + presence_line (the companion chip), why_not_text;
                       boss_lines = the lock card's "☠ Bosses 3 / 6" + "All bosses down — End the event?" (night_actions_row's End reads "End the event")
  raid_buttons.py      RUN_WORDS = THE label of every run verb (RunButton.LABELS is built from it; /api/meta.run_labels — design §5.56 phase 2);
                       persistent DynamicItem buttons: SignupButton (Join/Bench/No thanks/Can't make it + character picker; a press from someone may_join_as_pug opens PugWizard — class, spec, offspec, the pug_join_consequence confirm, then add_pug and the answer; spec_select / spec_button = the member's "Play another spec", ANY spec of the class for this event — rc.set_signup(any_spec=), rc.class_spec_role, rc.other_specs), FillButton, PlaceButton,
                       RunButton (officer Lock/Fill/Loot/Cancel on the cards; the lock card's second row Remind/Pause/Start now/Unlock/End — Start
                       now greyed unless rc.start_now_refusal(reg, None, ev) is None, Start now and Unlock greyed exactly when rc.start_now_refusal / rc.unlock_refusal refuse the event (night_actions_row(reg, ev, rs): a later raid's card reads its first raid), Unlock also while boss_progress finds a loot council on that raid; the closed card's Reopen; lock_decide / cancel_decide / remind_decide /
                       unlock_decide (cq.unlock_box: Unlock · Back, or the refusal; then unlock_run) / start_decide (cq.start_now_box: Start now · Back,
                       or the refusal; then start_now — end_decide's "hasn't started" refusal keeps a Start now button that opens it) / board_post_decide
                       (issue 16: cq.board_post_box through decide_box with `above` = flows_config._text_channel_select(BOARD_POST_TO,
                       current=board_where) — a pick shows the screen again, nothing written; Post → post_board(channel = the channel the
                       picker SHOWS, seen = the fp of the box on screen, fp=); Post and ping (cq.BOARD_PING_VERB, in `extra` while the box has a
                       verb) = the same press with ping=True; Remove board post (BOARD_REMOVE) in `extra` while a post is up →
                       remove_board_post(seen, fp); a changed box — decide_box's check through `redraw`, or rc.BoardChanged from the engine — is
                       drawn again from what is true now: the pick dropped, the picker on where the post is, Remove only while one is up) / end_decide = THE lock, cancel, remind, unlock, start and end screens: the server's
                       box through Wizard.decide_box — cq.lock_box (a complete board: Lock · Preview lock; with the fill choice two verbs, RUN_WORDS
                       lock_as_is / lock_fill: Lock as it stands · Lock and auto-fill · Preview lock, Lock and auto-fill opening its own
                       screen with the fill box, an empty board's refusal with Lock and auto-fill + Back; the preview = the shown choice's roster as decide_box's embed),
                       cq.cancel_box (Cancel event · Cancel event with a note = reason + Tell the channel? · a plain press:
                       no reason, the line posted — D3), cq.remind_box (Send reminder), bot.end_box (LootMixin's) or rc.end_refusal's
                       refusal box (End the event); `refresh` = the same builder on the run as it stands), LootButton `loot.<gk>:<session>:<drop|->:<action>[:<arg>]`,
                       LootPick `lootpick.<gk>:…`, LootStartButton `lootstart.<gk>:open`; constructors take the guild key first (`raid.<gk>:…` ids; old ids still match,
                       g=None → guild_routing.resolve_button + each button's legacy matcher); raid_views ⇄ raid_buttons import each other at the bottom
  raid_scheduler.py    RaidSchedulerMixin: the minute loop (discord_armory.armory_tick → auctions → cleanup_ephemeral → _warn_gone_raids → open on cadence
                       Opens a schedule's night when sheet_channel_of finds a channel (the schedule's own sheet channel, else the guild's) — a schedule naming its own opens in a guild with none; _warn_unopened(reg, sched, start) once per (guild, schedule, occurrence).
                       → sync_stands_for + complete_parts per live first part → health → lock → expire → fill → close), calls RaidMixin. Lock (issue
                       14): an open FIRST raid past its lock time with rc.auto_lock off is never locked and its pre-lock asks are not closed —
                       only an ask past its own deadline (the start) expires (rc.expire_fill_asks, its card closed, expired_asks_line in the thread); an open event is otherwise left alone
                       past its start and close (no end, no confirmations, no fill). Open (§5.67
                       phase 3): rc.occurrences(lead=True), skipped when rc.event_of_occurrence finds that (schedule, occurrence) in any state — never
                       by a key, so a cancelled occurrence never opens again —, else open_run_and_post(schedule=); _warn_unopened / _warn_open_refused
                       keyed by (guild, schedule id, occurrence); _warn_gone_raids = one ops warn per (guild, schedule) per hour for a schedule naming a
                       raid the game lacks ("… opens no events: … Change its raids on the Schedules page, or remove it there."); a later raid gets no
                       health card or lock of its own while a raid before it is open; an occurrence whose minute a live ONE-OFF holds
                       (rc.one_off_at) opens beside it, with one ops info line naming both (_note_night_beside)
  raid_commands.py     register_raid_commands: /raid open|sheet|health|lock|unlock|start|board|loot|distribute|end|set|cancel|reschedule|edit|lineup|list|out|fill
                       (reschedule / edit → flows_event, no arguments; unlock → flows_raid's raid_unlock: the locked-event picker, first raids only,
                       then unlock_decide; start → flows_raid's raid_start, the same picker, then start_decide; board → flows_raid's
                       raid_board: the live-event picker, first raids only, then board_post_decide — no argument, the channel is picked inside)
                       raid_message (/raid message, Jon 2026-12-13): the live-event picker, then a Form (one paragraph field, prose), then
                       decide_box over consequences.roster_message_box with the words as an embed; Send = BoardPostMixin.message_roster
  web/api_me.py        install_me_api (called from api.py): the inbox routes — asks/notices on GET /api/me (api.py), POST /api/me/run/{key}/answer|out|pug (pug: a first answer with class and spec, preview → the confirm sentences; role_ids_of from api.py),
                       /api/me/fill/{key}, /api/me/ask/{id}, /api/me/notices/read (a member's own answers through the RaidMixin verbs, by_id = me);
                       officers: GET /api/admin/inbox|actions, POST /api/admin/action (rev → 409; `spec`; §5.67 phase 4: `preview` → {box} =
                       consequences.member_action_box for every action (fp over rc.member_state_rev; phase 5 Task 7), `seen` → 409 with
                       the fresh box, a refusal → 400 {error, box}); sheet_row_extras; me_sheet_row(reg, rs, ev, m, uid) = GET /api/me's
                       `sheets` row (+ sheet_row_extras; `jobs` = assignments.jobs_of, the reader's own in any state), shared with the
                       members' event page's `answers`
  web/api_events.py    install_events_api (called from api.py; §5.67 phase 4) = thin callers of event_view, officers, each in a thread (GET
                       /api/events stays the live stream): GET /api/event-list?history_offset=, GET /api/event-new, GET /api/event/{key} (any part's
                       key; the officers' boards, each open raid's Auto-fill line from event_board.AutoFill.state — nothing solves; NO_EVENT 404
                       for a gone or dropped key), GET /api/event/{key}/activity (event_activity.activity_json, the Bot activity tab; reads only), POST /api/event/{key}/clear (More › Clear the board: consequences.clear_board_box — counts every
                       placed name rc.board_names holds, Bench answers too, said by back_sentence (back to Not placed or Bench) —, preview / seen, one save_board per open
                       raid, pins untouched, answers consequences.CLEARED), POST /api/event/{key}/end (consequences.close_open_box →
                       RaidMixin.close_open_run) and /delete (consequences.delete_box → RaidMixin.delete_event) through _boxed (preview,
                       `seen` required → 409 with the fresh box, refusal → 400 with its box), POST /api/event/{key}/edit {start?, timing?, lineup?} (Edit event:
                       `draft` → event_edit.draft_view, `preview` → its box, `seen` → RaidMixin.edit_event), GET /api/event/coming/{sid}/{occurrence}
                       (404 {error, key}), POST /api/run/{key}/switch {uid, character, spec, part, seat, option, rev, preview?, seen?} → one Role
                       switches row: before the lock RaidMixin.set_answer(spec=) on the first raid, after it send_plan(seats=[seat]) on its raid; a row
                       no longer listed → 409 {error: SWITCH_GONE, switches}; answers {message (rc.site_words), switches}; before the lock `scope`
                       raid | event (the box's choice; a press without one = the row's default) — raid = RaidMixin.set_raid_switch on the row's
                       raid. POST /api/run/{key}/play-as {uid, character, spec, preview?, seen?} = the board ⋮ menu's switch for raid `key`
                       alone (consequences.raid_switch_box; refusal → 400 box; PICK_A_SPEC). POST /api/event/{key}/board (Post board:
                       consequences.board_post_box preview / seen + `channel` → BoardPostMixin.post_board; refusal → 400 box) and
                       POST /api/event/{key}/board/remove (More › Remove board post). The page reloads on run:, member and config
  web/api_member_events.py  install_member_events_api(app, bot, *, who, role_ids_of) (+ pug_ok on an event: the viewer may answer as a pug) (called from api.py; 2026-11-25 §2), ANY member of the selected guild
                       (an officer gets the same member view), in a thread: GET /api/me/events → member_event_view.member_event_list; GET
                       /api/me/event/{key} (any raid's key) → member_event_json + `answers` (api_me.me_sheet_row per live raid, the first
                       first), `asks` (inbox.asks_of on this event's raids), `characters` [{label, is_main}] (main first); NotListed → 404
                       {error: PAGE_WORDS event_over_member}. Nothing here writes: answers go through the Me page's routes
  web/api_schedules.py install_schedules_api (called from api.py; §5.67 phase 4), officers, in a thread: POST /api/schedules/draft {id, fields, edit} → schedule_draft.draft_view (nothing written), GET /api/schedules → schedule_list, GET
                       /api/schedules/{id} → schedule_json (404 NO_SCHEDULE_HERE). Writes stay elsewhere: POST /api/ops/change (kinds schedule /
                       schedule_remove, the box first) and POST /api/admin/raid/regulars by the schedule's id
```
  timechoice.py        THE record and rules of an event with a choice of times (§5.71; no Discord, no network, no model): TimeChoice
                       (`<guild>/choices/<key>.json`: times, held, answers, layout = held time id → groups of uid (THE plan; plan = uid → time id is read from it, _sync), moves = hand placements, name, channels = time id → its event's own channels, event_channels = Edit plan's, for every event it opens (channels_for = THE merge, a time's own first, every opener and box reads it), post_as = time id → what Confirm posts (POSTS: sheet | roster | event; post_of, lead_channel), pings = Roster times that ping, keep_open = Roster times that keep signups open (post_kind → "open_roster"; set_keep_open), avoided, events
                       once confirmed or posted early, posted_in = the channel a time posted early went to) through ChoiceStore (save → LISTENERS, the web's `run:times:<key>` topic); create (2..MAX_TIMES future
                       times, MAX_OPEN open per guild), set_answer (a member's own refused once closed(c); officer=True until Confirm),
                       add_time / remove_time / set_held / move(uid, tid, group, index: swap on a person, GROUP_FULL) / auto_fill / clear (Reset Assignments) / edit (Edit plan: name + event_channels + closes, all checked before a write; rename = its name alone) / set_post / set_ping / set_channels / cancel — each saves; _regroup = the groups of each time after a spread (roster.solver, hand placements pinned); summary_of = comp.groups_summary of a time's groups (no solve); label = the plan's name else the raid's; only auto_fill and another_plan spread, the others place nobody (_prune drops a place on a time no longer held or ticked, a hand place on an unticked time aside until set_answer changes their times; move refuses a full time, never a time not picked: not_picked = its NOT_PICKED warnings + per-time count, not_picked_on = one held time's sentence, the board block's line); spread = THE
                       assignment (CP-SAT: one held time per person, only a ticked one or their hand place, size per time; seats, then full times, then minimums,
                       then first answer); view(reg, c, uid) = THE read model every surface prints (times rows: held → placed and
                       `short`, else `could` / `roles` of the people still free; people; left_out; cannot); left_out, state_words,
                       list_rows, characters, answerable (Answer for someone: every registered member, puppets last, with their answer so far; [] once not open). Refusal sentences are its constants (CLOSED, GONE, NONE_HELD, …).
                       History (the owner, 2026-12-15): `history` = Entry rows (at, by, kind answer | plan, uid / name / who / cls / spec for an answer, text);
                       note(c, by, text, a=…, kind=…) is THE writer (every act above and discord_times.confirm call it; the old string `log` is read, never written);
                       answer_words(reg, c, old, new) = THE answer line (None = nothing changed, no line); history_rows = newest first for the page;
                       past_rows = confirmed / cancelled plans for the Events list's History (key, title, subtitle, state, at = first time).
                       POSTED EARLY (the owner, 2026-12-15): posted(c) = THE set of held times already opened from an open plan (c.events while open);
                       to_open(c) = the held times Confirm still opens; mark_posted pins the time's people (moves) for good; _need_unposted refuses
                       every write that would change a posted time (move, set_held, remove_time, set_post / set_ping / set_keep_open / set_channels:
                       POSTED); spread, _regroup and clear keep its people; left_out leaves it out.
  discord_times.py     its Discord side: store(bot, reg) = THE per-guild ChoiceStore (kept on the bot); card(reg, c, ico) (open: one row
                       per time, time_row = the guild's day in bold + the native short time, the role icon + number of who ticked
                       it on the line under it, a blank line between times; the answered count and state in the footer; closed: no buttons; confirmed: each event and its people; cancelled),
                       post_card (card_channel: the channel offer_times names, else the guild's signup channel) / edit_plan = THE write of Edit plan on every surface (name, channels, card) / move_card (the card posted in its new channel, then the old one deleted) / refresh_card (every write calls it; it edits only when the card reads differently from the one last sent — _drawn / _sig) / cards_restore (on_ready's first boot, beside sheets_restore: every open card redrawn once so a new look reaches it) / close_due (the scheduler's minute:
                       a card whose answers closed loses its buttons, once); TimesButton `times.<gk>:<key>:(pick|none)` and the private
                       roll (the card's 'N answered' / 'N raiders not answered' inline fields, Jon 2026-12-19 and 12-28: everyone who answered + every raider (standing.is_raider) with a raid character who is not a puppet or gone, everyone registered while no roster is read ('N not answered'); _names caps a field at FIELD_MAX with 'and N more'; _reads_the_same compares fields too); picker (character, spec, times, no Save button: closing the Times dropdown SAVES, and so does a character/spec change once times are ticked, because a multi-select only reports when it closes and that closing click is spent — a Save pressed with the dropdown open never fired (video 2026-12-20); the view redraws at once, the write runs under one lock, the header (picker_text) then shows the saved answer, the card redraws after (_redraw_later); opens with my_answer, the member's own answer as native stamps, since the card is shared); answer (set_answer in a thread + the card);
                       post, clash (a held time a live event already starts at: a second event opens beside it — rc.open_run(beside=True), rc.lives_at; a placed person who answered that event is a warning, tc.ON_BOTH, never a refusal), confirm (every refusal first, channels included, then per held time open_run_and_post as a one-off with that time's channels + save_board of the plan's groups + rc.set_signup "in" for
                       the placed, "sub" for left_out who ticked it; one `times` notice each; no DM; per time post_of: sheet = open_run_and_post as ever; event = sheet=False, nothing posted;
                       roster = sheet=False, then post_roster locks it with the plan's groups as they stand (lock_run fill=False, by_person) and posts its
                       board (post_board, ping = the time is in pings) — a lock that fails posts the sheet after all (_sheet_after_all), a post that fails
                       leaves the locked event for Post board; the officer's line says why, ROSTER_NOT_*; open_roster = sheet AND board posted, no lock) and cancel — each one audit line.
                       _open_time = THE opening of one held time (confirm and post_now both call it); post_now(c, tid) = Post this roster now: one
                       held time opens, tc.mark_posted, the card strikes it (POSTED_WORDS + a link), the plan stays open; the picker leaves posted times out.
  web/api_times.py     install_times_api (from api.py): GET /api/times ({rows, past = tc.past_rows}), /api/times-new, /api/times/{key} (view + boxes), /api/me/times;
                       POST /api/times, …/answer (`member` = an officer answering for them), …/held, …/time {add|remove}, …/move,
                       …/fill, …/clear, …/name, …/post {time, post}, …/ping {time, on}, …/keep-open {time, on}, …/channels (each → {view}; GET's view also carries `members` = tc.answerable for Answer for someone and the Answers section's Not answered, each row plus `test` and `standing` = discord_armory.guild_standing's member / guest, None for a puppet or before the roster is read), …/confirm, …/post-now {time} (cq.times_post_now_box) and …/cancel (preview → box, seen = fp, 409 with the fresh box).
