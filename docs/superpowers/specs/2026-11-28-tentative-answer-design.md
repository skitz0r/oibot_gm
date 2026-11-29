# A Tentative answer on the signup sheet — design

Status: shaped with the owner in conversation, 2026-11-28. Marks: **[owner]** = the owner's words or answer.
**[call]** = the designer's call, open to correction.

## 1. Why
**[owner]** "A 'tentative' option for the signup. This indicates that they aren't sure if they can come or not yet, but
are interested. These should be displayed similar to bench, but we shouldn't roster them or do anything automatically.
Manual roster of a tentative person is OK."

## 2. Goals, non-goals, anti-goals
- Goals: a fourth answer, Tentative; shown like Bench; an officer can place a tentative person by hand.
- Non-goals: a "please decide" nudge (a later add-on **[owner]**); any change to Bench, Join or No thanks.
- Anti-goals: the bot rostering, asking, DMing or reminding a tentative person on its own; a tentative person counted
  as joined or toward a minimum; an old stored event changing meaning.

## 3. The answer
- **Order and words.** Join · Tentative · Bench · No thanks. The label is "Tentative". Glossary line (manual §1a):
  "Tentative — interested, not sure yet. The bot never rosters or asks them; an officer may place them by hand."
- **Stored value.** A NEW status value, `maybe` **[call]**. The legacy value `tentative` in old files keeps reading as
  Join (the model's migration and the old button id `…:tentative` are untouched), so the new answer must not reuse it.
  The new sheet button's id uses the new value.
- **Character and spec.** Same picker as Join and Bench, with Play another spec.
- **One answer per event**, as every answer (a lineup's later raids follow the first).

## 4. What the bot does with a tentative person: nothing **[owner]**
"ignore tentatives in all cases except for showing potential swaps."
- Not counted in "joined", role counts, minimums, the Short facts, health, readiness, or first-come queue positions.
- The lock's fill, Auto-fill groups, Automated Fill Requests (before and after the lock), the pre-lock suggestions the
  bot SENDS, and the "leftovers" all skip them.
- **Shown as potential swaps [owner]:** lists an officer reads to decide by hand — the Role switches list and the
  Fill seats / Suggest preview — may show a tentative person as a candidate, marked Tentative **[call: where exactly;
  the builder lists each list and says which show them]**. Showing never sends anything; an officer's explicit press
  on such a row (a switch, an ask sent by hand) is the officer's manual act and is allowed.
- **Remind the unanswered skips them [owner]** (they answered).
- **At the lock, unplaced: nothing [owner]** — no Not rostered notice, no ask, no DM. They stay listed as Tentative.
- After the lock they are not "in line for a freed seat"; their receipt says so in one sentence.

## 5. Placing by hand **[owner]**
- An officer may put a tentative person on the board (drag, Move to, Swap with, a pin) before and after the lock. A
  place an officer made stays through Auto-fill groups and through both locks; a lock rosters them like anyone on the
  board and they get the normal Confirm ask (that is where they give their real answer).
- The board marks them Tentative (a mark on the member line, words from the server; no label beside a spec icon —
  Iconography rule).
- **Join → Tentative removes them from the roster [owner]:** a placed person who changes their own answer to Tentative
  leaves the board at once (every raid of the event), with one log line. **[call]** the same for Bench → Tentative. An
  officer may place them again afterwards; that later hand placement stays.
- **[call]** After the lock a member cannot press Tentative (the lock closes the sheet to members; Can't make it is
  their way out). An officer recording Tentative for a ROSTERED person after the lock frees the seat quietly, as their
  No thanks does (nobody is asked or told); for someone not rostered it is the answer only.
- **[call]** Tentative → Join on a first-come event joins at the back of the queue (the time of the Join).

## 6. Surfaces — all of them **[owner]**
Discord sheet (button, picker, receipt), the Me page and `/me view`, the members' event page, the officer's answer for
someone (site Signups ⋮ / Answer for someone, `/raid set`), plain text ("set Nyx to tentative", a member's own
"tentative for Thursday" where answers are taken today), MCP `set_answer`. The parity test covers all four officer
surfaces. The sheet (Discord and site), the officers' cards and the Signups list get a Tentative block drawn as the
Bench block is: one member per line, a count in its heading.

## 7. Confirm sentences and receipts
Per the Confirm rule (≤ 3 sentences, ≤ 20 words, registered in `tests/test_confirm_readability.py`). The officer's box
for a placed person says they leave the roster ("Nyx is marked Tentative and leaves the roster."), who is told (a
notice, never a DM), and that it can be changed back. The member's receipt: "You're **Tentative** as Nyx (Holy) for
… — the bot won't roster or ask you; an officer may. Press Join when you know."

## 8. Constraints
CLAUDE.md Principles; the manual (§1a and every place that lists the answers) and `docs/layout` in the same commits;
every place that branches on the Bench answer is visited and the report lists the decision for each; stored events
from before load unchanged; no real guild data in tests.

## 9. Tests that must exist
- Tentative is never rostered by: the lock with the fill, Auto-fill groups, Automated Fill Requests (pre and post
  lock), and is absent from joined counts, minimums and reminders.
- Hand-placed tentative: survives Auto-fill and both locks, is rostered, gets the Confirm ask.
- Join → Tentative and Bench → Tentative while placed: off the board on every raid of a lineup, one log line.
- At the lock unplaced: no notice, no DM.
- After the lock: member press refused; officer's Tentative for a rostered person frees the seat quietly.
- An old file with `tentative` still reads as Join; the old button id still means Join.
- Each surface offers it and writes it; the sheet shows the block.
