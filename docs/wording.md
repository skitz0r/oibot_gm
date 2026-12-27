# Wording rules

Every line a person reads, on the site or in Discord, follows these rules. That covers labels, Save and confirm boxes,
refusals, tooltips, empty states, cards, DMs and replies. CLAUDE.md's Copy, Confirm, Iconography and No slop rules still
stand; this file is the one checklist that collects them with the rules the 2026-12-16 audit added.

**The test is reading it aloud.** A raid leader who never saw the code reads the line once, with a finger on the
button. If they have to guess what it means, it is wrong, whatever the lints say.

## The rules

1. **Say it once.** A label appears once per line. A before-and-after line reads `Label: old → new`, never
   `Label: old → Label: new`.
2. **Name the default.** A setting that follows the raid's or the guild's value says which value it is:
   `Off (guild default)`, `6:30 PM (raid default)`. Never `nothing of its own`, `the raid's`, `inherit`, `its own`,
   `nothing to change` as a value.
3. **A refusal names the values and the fix.** Say what is wrong with the numbers on screen, then what to set:
   `Confirm by is 4 hours before the start, but Locks is 2 hours before. Set Confirm by to 2 hours or less.`
   Never only `X can't come before Y.`
4. **A refusal names only what the reader can see.** Don't refuse over a control that is hidden in the current state
   (Confirm by while Lock Confirmation is off). Skip the check, or show the control.
5. **Name the thing.** No sentence opens with a bare `It`, `That` or `This` + verb (`It locks…`, `That is closed.`).
   Say `Signups lock…`, `Onyxia on Tue 22 Dec is closed.` Name the person once, then "they".
6. **Plain statements.** No dash-glued tails (`Done — the card shows…`), no `X? do Y` fragments, no semicolons, no
   parenthetical asides in member or officer text.
7. **No slash-command pointers** unless the reader asked how. Point at the page or the button.
8. **No explaining in the page.** A row, card, heading or control carries no sentence on how it works. The (?) beside
   a setting is the exception (the owner, 2026-12-16): it says exactly what the setting does, in short plain sentences.
   Empty states, confirm boxes and refusals are the other sentences that stand.
9. **No code words.** No field names, ids, `true`/`false`, `None`, `unknown X (one of …)` lists. Use the glossary's
   words (`docs/manual.md` §1a).
10. **Short.** One idea per sentence, twenty words or fewer, at most three sentences in a confirm.

## What enforces them

| Check | What it catches | File |
| --- | --- | --- |
| Banned words and empty states | code nouns, retired words, bare `none` | `tests/test_copy.py` |
| Confirm lint | rules 6 and 10 on every rendered confirm | `tests/test_confirm_readability.py` |
| Every setting's Save line | rules 1, 2, 9 for every key of `PAGE_WORDS` `schedule_fields` and `raid_fields`, both ways | `tests/test_wording_gate.py` |
| Refusal contract | rules 3 and 4 on every timing refusal, rendered with real values | `tests/test_wording_gate.py` |
| Ratchet | rules 2, 5, 6, 7, 8, 9 over every static string (rule 8: four or more sentences in one string, or a how-it-works phrase), counted per file; the count may only go down | `tests/test_wording_gate.py`, `tests/wording_baseline.json` |
| Rendered snapshot | every rendered confirm and Save line and every (?) sentence (`help.txt`), committed, so a PR shows its wording as a diff | `docs/wording/*.txt` |

A known offender is listed (an `xfail(strict=True)` case or a count in `tests/wording_baseline.json`) so the suite stays
green while it is fixed. A fix makes the strict xfail pass, which fails the run until the entry is removed; a lower
count fails the run until the baseline is lowered. Nothing new may be added to either list.

Update the snapshot after a wording change: `OIBOT_WORDING_UPDATE=1 uv run pytest -q tests/test_wording_gate.py
tests/test_confirm_readability.py -k "snapshot or reads_aloud"`. Lower the ratchet the same way.

## Review

Every PR that changes what a person reads gets a wording pass before merge:

1. Read the `docs/wording/*.txt` diff aloud against the rules above.
2. Look at the before-and-after shots, including the bad states (a refusal, an empty list), not only the happy path.
3. A line that breaks a rule blocks the merge. The review proposes the rewrite.
