# Assignments on the raid board — design

Status: approved to build by the owner, 2026-12-02 ("approve"); every question put to the owner is answered; the
calls stand unless corrected. Marks: **[owner]** = the owner's words or answer. **[call]** = the designer's call, open
to correction. Issue: #17. Mockup: the "Raid Board Assignments" canvas (the board's section, the Discord post).

## 1. Why
**[owner]** "there are a number of things to assign: sunder, faerie fire, warlock curses (reck), rogue expose armor,
paladin judgments; some of these are the same category (maybe sunder and expose?)". A raid leader names who keeps each
debuff up and who does each job; today that lives in a spreadsheet or a chat message beside the board. Forever limits
what addons can read, so a sheet from the bot is worth more than it was in Classic.

## 2. Goals, non-goals, anti-goals
- Goals: (a) an officer assigns people on a roster to the game's debuffs and blessings and to jobs they name
  themselves, under the groups on the board; (b) the game's rules are true by the SHAPE of each control, not by a
  message; (c) the assignments go out with the board post and each person sees their own.
- Non-goals (first pass): the bot suggesting or auto-filling (**[owner]** "manual only for a first pass; not clear on
  how we would weigh assignment prio"); per-boss assignments (**[owner]** per event); templates carried from one event to
  the next; a debuff-limit check; rotations with timings; caster-plus-target buffs as their own controls (the officer
  can write them as a custom label: "Soulstone on Ilse"; totems were added on 2026-12-03, §9); a different blessing for one person inside a class;
  job icons on the group member lines.
- Anti-goals: explanatory sentences in the UI (**[owner]** hint text such as "A warrior uses Sunder Armor, a rogue Expose
  Armor. Only one can be on the boss." is "NEVER desired in the UI. no slop strings") — a row is its name and its
  people; a "filled" count or a "nobody has X" line (not every row is meant to be used); an assignment changing the
  roster, a group or anyone's answer; a DM about an assignment (DM rule); a game rule hard-coded outside the profile;
  a person holding a job after they left that roster.

## 3. The three controls (**[owner]** accepted the review's seven changes, 2026-12-02)
Drawn as three cards: Debuffs, Blessings, Custom. The first two come from the game profile
(`profiles/<version>/assignments.yaml`, new); the third is the officer's own.

### 3a. Debuffs — press a candidate
A row per thing people keep up. The row shows every person on the roster who can do it as a pressable name (class
colour, the spell's icon in front, the spell's name in its tooltip); pressing one gives them the row, pressing them
again takes it from them. No picker. **Amended (Jon, 2026-12-09):** every row may hold several people (two on Armor):
pressing a second name adds them beside the first, each lit name keeps it up, and the board post reads a line per spell
with everyone on it.

| Row (Forever) | Candidates and their spell | Status |
|---|---|---|
| Armor | Warrior: Sunder Armor · Rogue: Expose Armor | reported; that they exclude each other is assumed (Classic) |
| Faerie Fire | Druid | reported |
| Attack power | Warrior: Demoralizing Shout · Druid: Demoralizing Roar | reported; exclusion assumed |
| Thunder Clap | Warrior | reported |
| Hunter's Mark | Hunter | reported |
| Scorpid Sting | Hunter | reported |

**[owner]** "when assignments are mutually exclusive, can we combine the row cleanly?" — spells that cannot be on the
boss together are ONE row named for what it does; the person pressed decides the spell.

### 3b. Debuffs — a select per person
For a kit where each person brings one of several: a line per person on the roster with a select.
- **Curses**, per warlock: Recklessness, the Elements, Weakness, Tongues, or none. (Curse of Shadow is removed in
  Forever; the Elements covers every school. Banes are each warlock's own.) Status: reported (tooltip: one curse per
  warlock per target).
- **Judgements**, per paladin: Wisdom, Light, the Crusader, Justice, or none. Status: reported (tooltip: one judgement
  per paladin; melee refreshes it).
Two people may be given the same choice; nothing is said about it **[call]**.

Left out on purpose: Improved Scorch, Winter's Chill, Shadow Weaving, Improved Shadow Bolt, Stormstrike, Nightfall —
personal in Forever.

### 3c. Blessings — the grid
**[owner]** "paladin buff class matrix; assign each pally buff per class". A row per paladin on the roster, a column
per class on the roster (class icon alone), a cell = that paladin's blessing for that class: Kings, Might, Wisdom or
none; pressing a cell steps through them. An "All" cell at the row's start sets the whole row; single cells override.
A person holds one blessing from each paladin, so N paladins give a class up to N. Shown directly in its card, not
behind a row. Status: reported (one blessing per paladin per player from tooltips; class-wide greater blessings from a
fan guide). Salvation is reported as no longer a blessing and gets no cell.

### 3d. Custom — one-off labels
**[owner]** 2026-12-02: "lets leave out Jobs for now, or if we want to do this then lets just have it be custom labels
assigned as one-offs." **[call]** Kept, in that smallest form: the officer types a label (prose, validated, not parsed)
and adds anyone on the roster to it; a label can be removed. Nothing else: no starter names from the profile, no
ordering or numbering, no rename, nothing carried to another event. People print in the order they were added.

### 3e. What is not drawn
A debuff row with no candidate on the roster, a kit with nobody of that class, and the Blessings card with no paladin
are not drawn at all. With nothing to draw and no label, the section shows its heading and Add a label.

## 4. Scope and life
- **[owner]** Per event. **[call]** One set per ROSTER: an event of several raids, or a raid run as several rosters,
  keeps a set for each.
- **[owner]** Assignments may be made at any time, before and after the lock.
- **On the board = can hold a job [call].** A person placed in a group of that roster's board (`rc.board_names`),
  including a Bench or Tentative answer an officer placed by hand.
- **A swap hands the jobs over [owner: review item 4].** When one person replaces another in one act (Swap with, a
  drag onto an occupied seat), the incoming person takes each debuff row, kit choice
  and blessing row the leaving person held IF they can do it (same rule as a candidate), and every custom label. What
  they cannot do empties. A fill does NOT hand over (planning ruling R2, 2026-12-02): it seats the replacement in a
  later save than the one that dropped the leaver, so the leaver's jobs empty when they leave.
- **Leaving the board otherwise empties the jobs.** Whatever else takes a person off that roster's board — a move off,
  Can't make it, an answer change, a pin out, a character or class change, Auto-fill groups, Clear the board, the lock's
  own solve, an unlock, a lineup trim — empties their jobs in the same save (one hook at the store's save, as
  `prune_board`), one log line per person. On a locked roster a changed display name re-keys the jobs; before the lock the board
  drops the old name, so the jobs empty with it (built 2026-12-02).
- **Undo [call]:** Undo my moves puts people back, not jobs; an assignment edit does not make a board Undo or an open
  confirm box stale.
- Editable by whoever may edit the board **[call]**. Stored on the event in the data repo, beside the board;
  assignments never feed the solver, health or readiness.
- **Profile keys [call]:** `buffs.yaml` already uses `slot` and `family` in another sense; `assignments.yaml` takes
  names that cannot be confused and carries its own spell and blessing entries (planning ruling R1: buffs.yaml has one
  `blessings` buff with no per-blessing ids, and no debuffs). A holder whose class or spec changes loses their jobs (R3).

## 5. Surfaces — all of them (**[owner]** "all surfaces")
- **Site, the event card [owner, 2026-12-02]:** Assignments is its own section of the event card between Board and
  Activity, open by default and foldable from its heading (the fold is the viewer's own, remembered in the browser
  **[call]**); inside, Debuffs, then Blessings, then Custom, each full width, in the groups' card style. Post board
  moves below it, since the post carries both. On an event of several rosters the card's raid switch picks the set. Each press saves at once; no confirm box
  (nothing is sent, everything is one press to undo) **[call]**. The spell rows carry icon and name together where a
  name is needed (**[owner]** "acceptable here": an exception to the Iconography rule, recorded in CLAUDE.md with the
  build).
- **Discord, officers:** a wizard opened from the raid's officer commands — pick the roster, then the same three
  parts with selects (a row → a person; a person → a curse or judgement; a paladin → a blessing for all, then per
  class; a label → people). Per the Wizard rule nothing is typed but a label's text.
- **Plain text:** "put Brakk on sunder", "Nyx curses recklessness", "Tessa blesses everyone with kings", "add a label
  Interrupts with Sile, Pim" become structured ops through `nl.py` / `configops`, shown and confirmed as every plain
  change is.
- **MCP:** read and write tools with the same ops.
- The parity test covers the four officer surfaces.
- **Discord board post:** an assignments embed after the groups, by job, as read out on raid night: Debuffs (the spell —
  the person), Blessings (one line per paladin: "Aldric — Might: warriors, rogues, hunters · Wisdom: everyone else"),
  then the custom labels. Only what is assigned is printed. It follows the board post's own life: whatever refreshes or updates the
  posted board refreshes this embed; no embed while nothing is assigned.
- **The member:** their own jobs on the Me page and in `/me view` for that event, and beside their name on the members'
  event page once the roster shows there. No DM, no notice **[call]**.

## 6. Constraints
CLAUDE.md Principles (Copy and Confirm rules for every sentence; game version is data; humans decide; DM, Wizard and
Iconography rules); the manual and `docs/layout` in the same commits; real icons through the existing Blizzard
render-CDN proxy, named in the profile; no real guild data in tests; stored events from before load unchanged.

## 7. Tests that must exist
- A debuff row offers exactly the eligible people on that roster's board; pressing gives, pressing again clears; the
  shown spell follows the person's class.
- A kit line exists per person of the class; the blessing grid's All sets a row and a cell overrides it.
- Nothing is drawn for a row, kit or grid nobody on the roster can do.
- A swap hands over what the incoming person can do and empties the rest; every other way off the board empties, one
  log line; several rosters keep separate sets.
- The board post prints only what is assigned and follows the board post's refresh; the Me page shows only the
  reader's own.
- Each officer surface writes the same ops (parity); an old event file with no assignments loads.
- No sentence in the section beyond a confirm box where one exists (the copy lint gains the section).

## 8. Open
1. **[call]** The row lists of §3a and §3b (anything to add or drop for your raids).
2. Separate from this build: a fan guide says the main totems, Battle Shout and Trueshot Aura are raid-wide in Forever;
   `buffs.yaml` has them per group. Unverified either way; it affects grouping, not assignments.

## 9. Totems (the owner, 2026-12-03)
**[owner]** "per shaman 4 assignment options, one per totem [element]"; "we are likely to only assign the ones that are
group specific". Approved as: a line per shaman on the roster with four picks, Earth, Fire, Water and Air, each one
totem of that element or none.
- **Lists** (Forever, checked against the client spellbook, build 1.60.1.71139, via foreverchanges.pro on 2026-12-03;
  each totem reported, its element assumed from the original game):
  - Earth: Strength of Earth, Stoneskin, Tremor.
  - Fire: Flametongue, Searing, Magma, Frost Resistance.
  - Water: Mana Spring, Healing Stream, Poison Cleansing, Disease Cleansing, Fire Resistance.
  - Air: Windfury, Grace of Air, Grounding, Nature Resistance, Windwall.
- **Not offered:** Mana Tide (a cooldown, not a standing pick), Fire Nova (no longer a totem in Forever), Earthbind,
  Stoneclaw and Sentry (situational, never assigned for a raid). Tranquil Air is not in the spellbook.
- **Site:** a fourth card, *Totems*, after Debuffs and before Blessings, drawn only when a shaman is on that roster's
  board: a line per shaman, a select per element (the element's word as its empty value, the totem's icon beside the
  pick). No hint text.
- **Board post:** a *Totems* heading, one line per shaman with only what is assigned, in element order: "Korr —
  Stoneskin, Mana Spring". No line for a shaman with no pick; no heading when nobody has one.
- **Everything else** follows the kits' rules (§3b, §4, §5): the four officer surfaces write the same ops, the member
  reads their own, a swap hands the picks to an incoming shaman, leaving the board or a class change empties them, a
  re-key carries them, an old event file loads.
- **[call] Kit groups.** The four elements are four kits of the profile (`totem_earth`, `totem_fire`, `totem_water`,
  `totem_air`) carrying `group: totems`, and the profile's `groups` names the card ("Totems"). Storage and ops stay the
  kits' own (`kit:totem_earth` = a choice id), so set and clear, hand-over, pruning, re-keying, parity and old files
  need no new path. The read model returns a group as ONE entry (`groups`: columns = its kits, a line per person with
  their picks) and leaves its kits out of `kits`; the board post prints a group per person; the wizard offers a group
  as its own part (a person, then a kit, then a choice). Plain text finds a grouped kit from a totem's name alone when
  only one kit holds it ("Korr mana spring totem").
