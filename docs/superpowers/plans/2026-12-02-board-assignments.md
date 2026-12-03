# Assignments on the raid board — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Officers assign people on a roster to the game's debuffs, a paladin × class blessing grid and one-off custom labels; the assignments go out with the board post and each member sees their own.

**Architecture:** One new pure module, `src/oibot_gm/assignments.py`, is THE place for the stored model, the candidates, the verbs, the prune / hand-over / re-key and every read model (site JSON, post lines, a member's own lines). The game's lists live in `profiles/forever/assignments.yaml`. All four officer surfaces (site, Discord wizard, plain text, MCP) call one write, `RaidMixin.assign`, with one field grammar.

**Tech Stack:** Python 3.12, Pydantic, discord.py, FastAPI, React + Mantine (Vite), pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-board-assignments-design.md` (approved 2026-12-02). Read it before any task.

## Global Constraints
- CLAUDE.md Principles. Game version is data: no spell, class or blessing name in Python or TSX outside tests; they come from `assignments.yaml`.
- **No explanatory sentence in the section** (spec §2 anti-goals): a row is its name and its people. No "filled" count, no "nobody has X" line, no hint, no helper text, no tooltip that explains a rule (a spell's name in an icon's tooltip is fine).
- Nothing is drawn for a row, kit or grid nobody on the roster can do (spec §3e).
- No DM and no notice about an assignment. Assignments never feed the solver, health, readiness, `board_rev` or `event_rev`.
- Copy rule and Wizard rule for every word; a refusal is one full sentence. New Python modules join `tests/test_copy.py` `PY_FILES`.
- The manual (`docs/manual.md`) and the touched `docs/layout/*.md` entry change in the SAME commit as the behaviour; a new module's name joins CLAUDE.md's Layout list.
- No real guild data in tests; made-up names only (Brakk, Odda, Sile, Fen, Thorn, Nyx, Morwen, Tessa, Aldric, Rook, Ilse).
- Old event files load unchanged (`RaidEvent` is `extra="ignore"`; new fields default empty).
- Checks before a task is reported done: the task's own tests, `uv run --with pytest-xdist pytest -q -n 8 -m "not slow" tests`, and after any `frontend/` change `cd frontend && npm run build` (commit the bundle) + `uv run python scripts/check_bundle.py`. Log with `; echo "exit=$?"`, never pipe through tail before `&&`.
- Work only in this worktree. Never restart the bot, never push.

## Rulings made while planning (the spec carries R1–R3 since the plan's own commit)
- **R1 Blessings and spells carry their own entries** in `assignments.yaml` (name, art, abbr): `buffs.yaml` has one `blessings` buff with no per-blessing ids and no debuffs at all, so there is nothing to reference (spec §4 "Profile keys" said reference).
- **R2 A fill does not hand jobs over.** The fill seats a replacement in a later save than the one that dropped the leaver, so the pair is unknown; the leaver's jobs empty when they leave (spec §4 named "a fill that seats a replacement"). Hand-over happens for the board's own swap / substitute only.
- **R3 The prune runs in every state** (its own function, not `prune_board`, which is a no-op after the lock), and a holder whose class or spec changed loses their jobs.
- **R4 Roster membership without `reg`:** `RaidStore.save` has no registry, so the groups-per-roster count is stored on the event at every assignments write (`assign_groups`) and whenever a writer with `reg` saves the board.
- **R7 Explicit intent on a debuff row** (ruled at Task 8's review; replaces Task 2's "the current holder again clears"): `row:<id>` with a member gives (refused when they already hold it), with `value=off` takes it from them, with no member clears. The page decides give or take from what it shows; the write never toggles.
- **R6 No ops-channel line per press** (ruled at Task 4's review): `RaidMixin.assign` records who did it in the event's log and the save's commit, as a board drag before the lock does; a plain-text change keeps configops' own audit line.
- **R5 One op, one grammar.** `ConfigOp` is at its 13-field limit; the plain-text op `run_assign` reuses `target` (run), `member`, `field`, `value`, `text`.

## Review Focus
1. A person swapped out for someone of ANOTHER class: the incoming person gets only what they can do, the rest empties, one log line.
2. A locked run where the lock's solve moved a placed person to another roster: their jobs in the old roster empty.
3. A paladin leaves: their whole blessing row and their judgement go; the grid redraws without the row.
4. A display-name change (nick, `move_on_runs`) re-keys rows, kits, blessings, labels and holders.
5. A label typed with Discord markdown, a mention or 200 characters: validated (1–40 characters after trimming, one line), escaped where printed, never parsed.

---

### Task 1: The game's lists — `assignments.yaml` and its loader

**Files:**
- Create: `profiles/forever/assignments.yaml`
- Modify: `src/oibot_gm/profiles.py` (`GameProfile.load`, new dataclasses), `docs/layout/core.md`, `CLAUDE.md` (Icons line names the file's art)
- Test: `tests/test_assignment_defs.py` (new)

**Interfaces — Produces:**
```python
@dataclass
class AssignOption:   providers: list[str]; spell: str; art: str; abbr: str          # "Warrior:*", "Druid:Guardian"
@dataclass
class AssignRow:      id: str; name: str; options: list[AssignOption]; status: str = "assumed"
@dataclass
class AssignChoice:   id: str; name: str; art: str; abbr: str
@dataclass
class AssignKit:      id: str; name: str; providers: list[str]; choices: list[AssignChoice]; status: str = "assumed"
@dataclass
class AssignDefs:     rows: list[AssignRow]; kits: list[AssignKit]; blessings: AssignKit | None
    def row(self, id) -> AssignRow | None; def kit(self, id) -> AssignKit | None
GameProfile.assignments: AssignDefs        # empty (no rows, no kits, blessings None) when the file is absent (tbc)
def option_for(row: AssignRow, spec: SpecInfo) -> AssignOption | None   # first option whose providers match (Buff.provided_by's rule)
```
YAML content = spec §3a (rows `armor`, `faerie_fire`, `attack_power`, `thunder_clap`, `hunters_mark`, `scorpid_sting`), §3b (kits `curse`: recklessness, elements, weakness, tongues; `judgement`: wisdom, light, crusader, justice), §3c (`blessings`: kings, might, wisdom; providers `Paladin:*`). Row and kit `name` are what the site prints ("Armor", "Attack power", "Curses", "Judgements"). `art` = Blizzard render-CDN icon names; mark each entry's `status` as the spec's table does. Demoralizing Roar's provider is the bear spec as `classes.yaml` names it.

- [ ] Test `test_forever_defs_load`: ids above exist; `armor` has a Warrior and a Rogue option; every `art` matches `^[a-z0-9_]+$`; every provider's class and spec exist in `classes.yaml`.
- [ ] Test `test_option_follows_the_class`: `option_for(armor, warrior_spec).spell == "Sunder Armor"`, rogue → "Expose Armor", mage → None.
- [ ] Test `test_tbc_has_none`: tbc profile loads with empty defs; `with_overrides` keeps the field.
- [ ] Implement, run, commit (yaml + loader + layout).

### Task 2: `assignments.py` — the stored model, candidates and verbs

**Files:**
- Create: `src/oibot_gm/assignments.py`
- Modify: `src/oibot_gm/raidcycle.py` (`RaidEvent` gains two fields), `tests/test_copy.py` (`PY_FILES`), `docs/layout/events.md`, CLAUDE.md Layout list
- Test: `tests/test_assignments.py` (new; build events the way `tests/test_board_post.py`'s `one_raid` does)

**Interfaces — Consumes:** Task 1. `rc.board_layout`, `rc.groups_per_roster`, `rc.run_size`, `rc.player_uid` / `uid_of_name`, `reg.profile.spec(cls, spec)`.
**Produces:**
```python
class Holder(BaseModel):  uid: str = ""; cls: str = ""; spec: str = ""
class Label(BaseModel):   text: str; who: list[str] = []
class RosterAssignments(BaseModel):
    rows: dict[str, str] = {}                       # row id → name
    kits: dict[str, dict[str, str]] = {}            # kit id → {name: choice id}
    blessings: dict[str, dict[str, str]] = {}       # paladin name → {"*": id, "<Class>": id or ""}  ("" = none, overriding "*")
    labels: list[Label] = []
    holders: dict[str, Holder] = {}                 # everyone named above
# RaidEvent: assignments: dict[str, RosterAssignments] = {}   (key = str(roster index));  assign_groups: int = 0

class AssignError(ValueError): ...                  # its text is one full sentence for the person
def roster_names(ev) -> list[set[str]]              # locked/started: ev.rosters' signup names; else layout chunked by ev.assign_groups (one roster when 0)
def stamp_groups(reg, ev) -> None                   # ev.assign_groups = groups_per_roster(reg, run_size(reg, ev))
def candidates(reg, ev, r: int, row_id: str) -> list[dict]   # {name, cls, spell, art, abbr, on}
def people(reg, ev, r: int, providers: list[str]) -> list[dict]   # {name, cls} on roster r matching
def blessing_of(ra, paladin, cls) -> str            # cell override, else "*", else ""
def apply(reg, ev, r: int, field: str, member: str = "", value: str = "", text: str = "") -> str   # the log line; raises AssignError
```
`field` grammar (R5), the ONLY write path:
| field | member | value | does |
|---|---|---|---|
| `row:<id>` | name or "" | — | gives the row to that candidate; "" or the current holder again clears |
| `kit:<id>` | name | choice id or "" | that person's choice |
| `bless:*` / `bless:<Class>` | paladin | blessing id or "" | the row's All (clears the row's cell overrides) / one cell |
| `label` | "" | "add" / "drop" | `text` = the label (1–40 chars, one line, unique per roster, case-insensitive) |
| `label` | name | "on" / "off" | adds / removes that person on label `text` |
Every `apply` calls `stamp_groups`, refuses a person not on roster `r`'s board or not a candidate, refuses an unknown id, and keeps `holders` exact (add on first job, drop when the last goes).

- [ ] Tests: `test_row_press_gives_and_clears`; `test_row_offers_only_eligible_people_on_that_roster` (a hand-placed Bench answer is offered, an unplaced one is not); `test_kit_choice_per_person_and_same_choice_twice_is_allowed`; `test_blessing_all_then_cell_override_then_all_clears_overrides`; `test_label_add_people_drop` incl. Review Focus 5 (`"**x**\n@everyone"` → AssignError; 41 chars → AssignError; duplicate → AssignError); `test_two_rosters_keep_separate_sets`; `test_old_event_file_loads_empty`.
- [ ] Implement, run, commit.

### Task 3: Life — prune, hand-over, re-key

**Files:**
- Modify: `src/oibot_gm/assignments.py`, `src/oibot_gm/raidcycle.py` (`RaidStore.save`, `move_on_runs`, the nick re-key beside `prune_switches`), `src/oibot_gm/discord_raid.py` (`board_move`, `_write_board`/`save_board` stamp groups), `docs/layout/events.md`, `docs/manual.md`
- Test: `tests/test_assignments_life.py` (new)

**Interfaces — Produces:**
```python
def prune(ev) -> list[str]            # in RaidStore.save after prune_switches, EVERY state (R3): drops anyone not in roster_names(ev)[r]
                                      # or whose signup class/spec differs from holders; returns one log line per person; applies ev._handover first
def hand_over(reg, ev, pairs: list[tuple[str, str]]) -> None   # (incoming, leaving): sets ev._handover (PrivateAttr) with what incoming CAN do, resolved now with reg
def rekey(ev, old: str, new: str) -> None
```
`board_move` calls `hand_over` when `rc.board_move_kind` says `swap` or `substitute` and the other person leaves that roster's board (a swap inside one roster hands nothing over; across two rosters each takes the other's). `prune` consumes `_handover`: debuff rows, kit choice and the whole blessing row move if the incoming person is a candidate; labels always move; then normal pruning. Log lines go where `prune_board`'s do.

- [ ] Tests (each through the real entry point, then `rs.save`): `test_move_off_empties_jobs_one_line`; `test_swap_same_class_hands_everything_over`; `test_swap_other_class_hands_only_labels` (Review Focus 1); `test_swap_inside_one_roster_changes_nothing`; `test_lock_solve_moving_a_person_to_another_roster_empties` (Review Focus 2); `test_paladin_leaving_drops_blessing_row_and_judgement` (3); `test_clear_board_autofill_unlock_lineup_trim_empty` (parametrised over `save_board` clear, autofill, `unlock`, `apply_lineup`); `test_class_change_after_lock_empties`; `test_nick_change_and_move_on_runs_rekey` (4); `test_undo_my_moves_restores_people_not_jobs`; `test_board_rev_ignores_assignments`.
- [ ] Implement, run, commit.

### Task 4: The write and the site's data — `RaidMixin.assign`, the route, the event JSON

**Files:**
- Modify: `src/oibot_gm/discord_raid.py` (`RaidMixin.assign`), `src/oibot_gm/assignments.py` (`view`), `src/oibot_gm/event_view.py` (`_part_view`), `src/oibot_gm/web/api.py` (route beside `run_pin`), `src/oibot_gm/constants.py` (`PAGE_WORDS["assignments"]`: heading, Debuffs, Blessings, Custom, All, Add a label, the label field's name, the add-a-person and remove aria labels), `docs/layout/events.md`, `docs/layout/web.md`
- Test: `tests/test_assignments_api.py` (new; client pattern of the `run_pin` tests)

**Interfaces — Produces:**
```python
async def assign(self, reg, rs, ev, r: int, field: str, member="", value="", text="", *, by: str, by_id=None, via: str) -> str
    # under the raid's board lock: assignments.apply → rs.save(ev, line) → returns the line; AssignError propagates
def view(reg, ev, r: int) -> dict
# {"rows":[{"id","name","who":[{"name","cls","spell","art","abbr","on"}]}],          only rows with ≥1 candidate
#  "kits":[{"id","name","choices":[{"id","name","art","abbr"}],"who":[{"name","cls","choice"}]}],   only kits with ≥1 person
#  "blessings": null | {"choices":[…],"classes":[cls on the roster, classes.yaml order],"rows":[{"name","all","cells":{cls: id}}]},
#  "labels":[{"text","who":[{"name","cls"}]}], "people":[{"name","cls"}]}                 people = the roster, for labels
POST /api/run/{key}/assign   body {roster:int, field, member?, value?, text?}  officer=True, live_event → {"message": line, …the reloaded part as run_pin returns}
# 422 with AssignError's sentence
```
`_part_view` adds `"assignments": [view(reg, p, r) for r in range(rosters)]` for officers; members get it only through Task 7.

- [ ] Tests: `test_assign_route_writes_and_event_json_shows_it`; `test_route_refuses_a_member` (officer check); `test_row_with_no_candidate_is_absent` and `test_no_paladin_means_blessings_null` (§3e); `test_refusal_is_one_sentence_422`; `test_saves_publish_the_run` (RUN_LISTENERS fires once).
- [ ] Implement, run, commit.

### Task 5: The site section

**Files:**
- Create: `frontend/src/components/events/Assignments.tsx`, `frontend/src/components/events/assignments.module.css`
- Modify: `frontend/src/pages/Events.tsx` (lift the raid pick out of `EventBoard` so both share it; order: EventBoard, Assignments, BoardPostButton, ActivitySection), `frontend/src/components/events/EventBoard.tsx` (takes the pick as props), `frontend/src/api.ts` (types, `assign()`), the committed bundle, `tests/test_frontend_source.py`, `docs/layout/frontend.md`, `docs/manual.md`
- Test: `tests/test_frontend_source.py` additions

**Interfaces — Consumes:** Task 4's JSON and route, `meta.page_words.assignments`, `ViewSection`, `classColour`, the fold pattern of `RoleSwitches.tsx`.

Layout per the mockup's event-card screen and spec §5: `ViewSection` titled from the words, its heading a fold button (`aria-expanded`, open by default, `localStorage` key `oibot.events.assignments`, read and written in try/catch). Inside, three cards in the groups' card style, each full width, in this order, each drawn only when it has content:
1. **Debuffs** — per row: name, then every candidate as a `<button aria-pressed>` (class colour, spell icon `/img/icon/{art}.jpg` with the spell as its `title`, name); press = `assign({field:"row:"+id, member})`. Then per kit: name, then per person their name and a Mantine `Select` of the choices plus an empty choice.
2. **Blessings** — a table: a row per paladin; first cell "All", then a column per class (class `GameIcon` alone); a cell press steps none → each choice → none and posts `bless:*` or `bless:<Class>`.
3. **Custom** — per label: its text, its people as chips (a press on a chip's × removes), a `+` that opens a `Select` of `people` not yet on it, a remove-label control; last line: an "Add a label" button revealing one `TextInput` (maxLength 40) + Add.
A roster pick (the page's existing control when a part has several rosters, else none) selects `assignments[r]`. With no card to draw: the heading and the Custom card's Add a label only. Each press is optimistic-free: await the POST, take the returned part, call `onReload`. A 422's sentence shows through the page's existing error notification.

- [ ] Tests: `test_assignments_section_has_no_sentence` (the TSX holds no string literal longer than 3 words outside `aria-label`/`title` props and takes its words from `page_words.assignments`); `test_assignments_names_no_spell_or_class` (no profile vocabulary in the TSX); extend `test_the_run_vocabulary_has_no_copy_in_the_frontend`'s sweep to the new file.
- [ ] Implement; `npm run build`; `check_bundle.py`; commit source + bundle.
- [ ] Offline look: serve a scratch copy of the data repo with `scripts/serve_scratch.py`, open the event card at 1280 px and 400 px, confirm against the mockup: three cards stacked, fold works and survives reload, no horizontal page scroll at 400 px (the blessing table scrolls inside its card). Attach two screenshots to the report.

### Task 6: The board post

**Files:**
- Modify: `src/oibot_gm/assignments.py` (`post_sections`), `src/oibot_gm/raid_views.py` (`board_post_embeds`), `docs/layout/events.md`, `docs/manual.md`
- Test: `tests/test_board_post.py` additions

**Interfaces — Produces:**
```python
def post_sections(reg, ev, r: int) -> list[tuple[str, list[str]]]
# [("Debuffs", ["Sunder Armor — **Brakk**", "Curse of Recklessness — **Nyx**", …]),
#  ("Blessings", ["**Aldric** — Might: warriors, rogues, hunters · Wisdom: everyone else"]),
#  ("Other", ["Main tank — **Brakk**", "Interrupts — **Sile**, **Pim**"])]   sections and lines only for what is assigned; [] when nothing is
```
A paladin's line groups classes by blessing in classes.yaml order; when one blessing covers every class on the roster: "Kings: everyone"; the largest group after the first may read "everyone else". Headings come from `PAGE_WORDS`; names and labels go through `discord.utils.escape_markdown`. `board_post_embeds` appends ONE embed per roster that has sections (title: the raid's name and the words' heading; on several rosters the roster's label as today's embeds name it), through `_Fields` so the 1024 / 5600 limits hold.

- [ ] Tests: `test_post_carries_assignments_after_the_groups`; `test_nothing_assigned_means_no_extra_message`; `test_an_assignment_change_edits_the_posted_messages` (model: `test_every_change_edits_the_same_messages`); `test_clearing_the_last_assignment_removes_the_extra_message`; `test_blessing_line_groups_classes`; `test_label_markdown_is_escaped`; `test_long_sets_overflow_like_the_groups_do` (30 labels).
- [ ] Implement, run, commit.

### Task 7: What a member sees

**Files:**
- Modify: `src/oibot_gm/assignments.py` (`mine`), `src/oibot_gm/web/api_me.py` (`me_sheet_row`), `frontend/src/components/MyAnswer.tsx`, `src/oibot_gm/discord_registry.py` (`me_view`'s Rosters field via `rostered_text`), `src/oibot_gm/member_event_view.py` (`_part` seat dicts gain `jobs: list[str]`), `frontend/src/pages/MemberEvents.tsx`, bundle, `docs/layout/events.md`, `docs/manual.md`
- Test: `tests/test_member_events.py`, `tests/test_roster_p0_readers.py` additions

**Interfaces — Produces:**
```python
def mine(reg, ev, name: str) -> list[str]   # ["Sunder Armor", "Curse of Recklessness", "Might: warriors, rogues, hunters", "Main tank"] — plain names, no sentence
```
`me_sheet_row` adds `jobs` (the reader's own, every roster they are on); MyAnswer prints them on one line after `plays`, joined with " · ". `/me view` appends the same line under that event's roster line. The members' event page prints each seat's `jobs` after the name, dimmed, once the roster shows there (locked only, as today).

- [ ] Tests: `test_me_row_shows_only_my_jobs`; `test_me_view_lists_my_jobs`; `test_members_event_page_shows_jobs_after_the_lock_only`; `test_nobody_is_dmed_or_noticed_on_assign` (no DM sent, no inbox notice written by `assign`).
- [ ] Implement, build bundle, run, commit.

### Task 8: Plain text and MCP

**Files:**
- Modify: `src/oibot_gm/configops.py` (op `run_assign`: the op list, `RUN_OPS`, `OP_GROUP`, label map, `describe`, apply → `bot.assign`, `SCHEMA_TEXT` with the field grammar of Task 2 and the roster's rows/kits/labels in `board_text`), `src/oibot_gm/mcp_server.py` (`get_assignments(run, guild=None) -> dict`, `assign(run, field, member="", value="", text="", roster=0, guild=None) -> str`), `tests/test_parity_matrix.py` (`SURFACES["run_assign"]`, Discord entry filled by Task 9 — list it in `PARITY_PENDING` until then), `tests/test_confirm_readability.py` (the `describe` cases), `docs/layout/ops-paths.md`, `docs/manual.md` (plain-text examples, §8b)
- Test: `tests/test_assignments_ops.py` (new), `tests/test_mcp.py` additions

`describe` prints one Confirm-rule sentence per op ("Brakk takes Sunder Armor on Hyjal Summit." / "Nyx's curse becomes Recklessness." / "Tessa gives Kings to every class." / "The label Interrupts is added with Sile and Pim."). A plain change is shown and confirmed as every plain change is. The parser maps a spell or row word to the row id from the profile ("sunder" → `row:armor` with the member; the member's class must then yield that spell, else the preview refuses in one sentence).

- [ ] Tests: `test_plain_text_examples_become_run_assign` (the four sentences of spec §5 with a stub provider returning the op, asserting describe + apply through `bot.assign`); `test_refusal_reads_as_one_sentence`; `test_mcp_assign_returns_the_message_line`; `test_mcp_get_assignments`; confirm-readability cases pass.
- [ ] Implement, run, commit.

### Task 9: The Discord wizard

**Files:**
- Create: `src/oibot_gm/flows_assign.py`
- Modify: `src/oibot_gm/raid_commands.py` (`/raid assign` → `FLOWS["raid_assign"]`), the FLOWS registry, `tests/test_price_watch_discord.py` (leaf count 97 → 98), `tests/test_parity_matrix.py` (drop the pending entry), `tests/test_copy.py` `PY_FILES`, `tests/test_quiet_edges.py` if it lists wizards, `docs/layout/discord.md`, `docs/manual.md` §7
- Test: `tests/test_flows_assign.py` (new; pattern of the `/raid set` SetWizard tests)

`AssignWizard(OfficerWizard)`, opened with `with_run(..., officer=True)`: pick the roster when there are several → a hub listing the current assignments as the board post prints them (`post_sections`) with buttons Debuffs · Blessings · Custom · Done. Debuffs: a select of rows and people-with-kits → a select of candidates (or choices) + "nobody". Blessings: select a paladin → select a blessing for every class, or a class then a blessing. Custom: select a label (or "New label…" → `wizard.Form` with one `Field`) → a multi-select of the roster's people; "Remove this label". Every pick calls `bot.assign(..., via="discord")` at once and returns to the hub (no Confirm: the same no-box rule as the site, spec §5). Selects cap at 25 options: more candidates than that page as the roster wizards do.

- [ ] Tests: `test_wizard_writes_each_kind`; `test_wizard_offers_only_what_the_roster_can_do`; `test_new_label_form_validates`; `test_non_officer_is_refused`; `scripts/check_commands.py`'s tree builds with the new leaf.
- [ ] Implement, run, commit.

### Task 10: Sweep

**Files:** `CLAUDE.md` (Iconography rule: the Assignments rows may print a row's name beside spell icons — the owner's exception, 2026-12-02; Layout list), `docs/manual.md` (§1a glossary: Assignment; §4 the event card; the board post; the Me page), `docs/layout/*` final read-through.

- [ ] Add `tests/test_assignments.py::test_parity_one_write_path`: every surface's entry point reaches `RaidMixin.assign` (grep-free: call each with a spy).
- [ ] Run the three full checks: `uv run python scripts/check_commands.py`, `uv run pytest -q -m slow tests`, `uv run python scripts/check_bundle.py`; record counts in the report.
- [ ] Offline end-to-end on a scratch copy of the data repo (`GitStore(scratch, push=False)`): assign one of each kind, swap a holder, lock, render the post embeds and the Me row; paste the outputs into the report. Delete the scratch copy.
- [ ] Commit.
