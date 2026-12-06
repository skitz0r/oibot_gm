# Your holdings on the Prices page — design

Date: 2026-12-05. Status: draft for the owner's review.
Mockups: https://claude.ai/artifact/DWM3g3pWMgYhZ3fgtHWWLC (three boards: the Prices page with *Your holdings* selected,
the watch list with position lines, the empty state). Prices and returns in the mockups are invented.

## Why

The owner tracks investments with the site's watch list, but the site doesn't know what they hold or what they paid, so
"am I up on this?" is mental work. TradeSkillMaster (TSM) on their gaming computer already records every bag, bank and
purchase, but it has no prices for this game version (its inventory shows "Total Value: 0c"). The site has the prices.
This joins the two: a member reads their TSM file on the site and sees what they hold, what they paid, and the return
if they sold today.

## Goals

- A member sees every item they hold with quantity, what they paid each, the price now, its worth, and the return.
- A net worth figure: gold plus items at today's prices.
- A watched item the member holds shows their position on their own watch list.
- Any member can do this for themselves. Nobody else sees a member's holdings.
- No file upload endpoint exists on the server (the owner: "I don't want to open an uploadable attack vector").

## Non-goals (this version)

- No advice: no "sell now", no alerts, no targets.
- No realised profit, sales history or gold-over-time chart. Only what is held now.
- No Discord command, no bot answer, no MCP tool.
- No automatic sync from the gaming computer. The member reads the file again when they want fresh numbers.
- No new addon and no change to the companion program.

## Anti-goals

- A member's holdings, gold or net worth visible to an officer, the owner's site view, the guild's watch list, a model
  prompt, a log line or the data repo.
- The server reading, storing or parsing a Lua file.
- Character names, trading partners' names or TSM settings leaving the member's browser.

## What the member sees

Placement: the Prices page gets a switch beside its title, **Market** (today's page, unchanged) and **Your holdings**.
No new left rail entry. The switch and the holdings view follow the Prices page's own gate (hidden wherever Prices is).

**Your holdings**, top right: when the file was last read (the Clock rule's formatter) and the button
**Read my TSM file** (a file picker; dropping the file on the view does the same). A second, quiet control
**Remove my holdings** deletes what the site keeps, behind a confirm box (Confirm rule).

Four totals:

| Label | Value |
|---|---|
| Net worth | gold + items at today's prices |
| Gold on N characters | summed gold, N = characters in the file |
| Items at today's prices | sum of every row's worth |
| Return on what you bought | sum of the rows' returns, and that sum ÷ what was paid for them |

A table, one row per held item, sorted by worth (highest first; rows with no worth last, by name):

| Column | Meaning |
|---|---|
| Item | icon and name (the page's `ItemName`); an item the bot can't name yet reads as the watch list does (`UNNAMED`), see *Names* |
| You hold | total across bags, bank, mail and the member's own auctions |
| Paid each | see *What you paid*; a bare dash when no purchase is on record |
| Price now | the lowest listed price, as the rest of the page shows it; "None listed" when there is none |
| Worth | quantity × price now; a bare dash when none is listed (counts as zero in the totals) |
| Return after the N% cut | see *Return*; gain in teal with "+", loss in orange with "−"; a bare dash when there is no paid figure or no price |

A row opens (as the page's other rows do) to show: Bags, Bank, Mail, On the auction house, Bought (how many of the held
quantity have a purchase on record), Paid in all, Listed now (the house's quantity).

Empty state (nothing read yet): "No TSM file has been read yet. Drop TradeSkillMaster.lua here to list what you hold."
and the button. While prices don't show (the page's existing hidden states), the view still lists quantities and paid
figures, with no price, worth, return or net worth, and the page's existing status sentence says why.

**Watch list** (Market view, the member's OWN list only, never the guild's list): a watched item the member holds gets
a second line: You hold N · Paid each X · return (or, with no paid figure, You hold N · Worth Y).

Copy, Iconography, Clock, Confirm and No-slop-strings rules apply as everywhere; the sentences above are the only new
prose.

## Names

Most of what a member holds is not on the recipe list or listed on the house, so the bot has no name for it yet. Held
item ids the bot can't name join the bot's existing throttled name read from Blizzard (item ids only; nothing about the
member is sent), within its existing hourly budget, and are remembered like every other name. Until a name arrives the
row reads `UNNAMED`; the 275 items Blizzard publishes no page for stay that way. The browser never sends names: free
text from a client is not accepted. (My call.)

## What you paid (builder computes on the server)

For an item held in quantity Q: take the member's purchase records for that item, newest first, and walk them until Q
units are covered. *Bought* = units covered (≤ Q). *Paid each* = copper paid for those units ÷ Bought, rounded to a
copper. Older purchases beyond Q are ignored (they were sold or used). No purchase on record → no paid figure.
(My call: TSM calls this a "smart average"; a plain average over all history would price in stock long since sold.)

## Return

Per row with a paid figure and a price: Bought × (price now × (1 − cut) − paid each), and that ÷ (Bought × paid each)
as a whole percent. Units held but never bought (farmed, crafted, looted) add to worth and net worth, never to the
return. The cut is the auction house's share of a sale and is game data: a new profile value in
`profiles/<version>/integrations.yaml` under `auctions` (forever: 5%; the column heading prints it). Deposits are
ignored. Worth and net worth are before the cut.

## How holdings reach the site

1. The member picks or drops `TradeSkillMaster.lua` (from the game's `WTF/Account/<account>/SavedVariables` folder).
2. The page reads it **in the browser** and extracts numbers only. The file is not sent anywhere. A large file
   (tens of MB) must not freeze the page.
3. The page posts one small JSON body. The server validates it strictly and replaces what it kept for that member.

The JSON body (version 1), the only thing the server accepts:

```
{ "v": 1,
  "gold": <copper, summed over characters>,
  "characters": <count>,
  "items": [ { "id": <item id>, "bags": n, "bank": n, "mail": n, "auctions": n } ],
  "buys":  [ { "id": <item id>, "qty": n, "price": <copper each>, "at": <epoch seconds> } ] }
```

- Quantities are summed across the member's characters in the browser; no character, realm, account or player name is
  in the body. The guild bank is not counted (it isn't the member's).
- An item with a suffix or variation collapses to its base item id. Battle pets and anything without a plain item id
  are skipped.
- `buys` holds only purchases of held items, newest first, and for each item only as many as cover the held quantity.
  The server does not rely on that: it sorts by `at` and walks the purchases itself, ignoring buys for items not held
  and anything beyond the held quantity. Order and surplus are never a reason to refuse. (My call.)
- Every character in the file's chosen game world counts, whatever its faction, and is priced at the guild's picked
  house. (My call; which worlds a file can hold is the open item below.)
- Server checks: signed-in member, the session's own id only (never a uid in the request; refused from MCP as the
  watch list is), body ≤ 1 MB, ≤ 5,000 items, ≤ 20,000 buys, every value a non-negative whole number within a sane
  ceiling, no unknown keys, ids unique in `items`. Anything else is refused whole with one sentence; nothing is kept
  from a refused body. One accepted read per member per minute.
- A malformed or unrecognised file is refused in the browser with a sentence naming the file to pick.

## Reading it again with one press (the owner, 2026-12-05)

Optional, per member, per browser. A website cannot keep a file's path, but Chrome and Edge let a page keep a handle to
a file the member picked. Where the browser supports it, the first read keeps that handle in the browser's own storage
(IndexedDB, on that computer only; nothing about it reaches the server), behind a checkbox **Remember this file on this
computer**, off until ticked. From then on **Read my TSM file** reads the same file again with one press; the browser
may show its own allow prompt first. A second control, **Pick a different file**, opens the picker and replaces the
handle; **Remove my holdings** also forgets it. Where the browser has no such support (Firefox, Safari), or the handle
no longer works (file moved, permission withdrawn), the button opens the picker as before; the checkbox is not shown
where it could not work. The game writes the file only on logout or an interface reload, so a read shows the state as
of then.

## What the server keeps

One file per member per guild under `out/holdings/<guild key>/` (owner-only permissions), replaced whole on each read,
deleted by **Remove my holdings**, as soon as the member is marked as having left, and when their record is removed. It holds the validated body plus the
time it arrived. Not in the data repo (no history, no push), not in any log, never passed to a model. (My call: this is
replaceable data the member can re-read at any time, and the data repo's permanent history is the wrong place for it.)

Routes (members; 404 where the Prices routes are): read my holdings (rows, totals, words), post a read, remove mine.
The watch list's rows gain the position fields for the session's own list only.

## Left to the builder

- The module split (a `holdings.py` beside `prices.py` is the expected shape), names, and the layout doc entries.
- How the browser reads the Lua file (a small tokenizer for the keys it needs, off the main thread).
- Manual and design-doc sections, tests (the confirm and copy lints will cover the new sentences).

## What the TSM file looks like (read from the owner's file, 2026-12-05; TSM settings version 155)

One Lua assignment, `TradeSkillMasterDB = { … }`, a flat table of string keys. The reader needs only these:

| Key | Value |
|---|---|
| `s@<character> - <world>@internalData@bagQuantity` | a table `["i:<item id>"] = <count>` |
| `…@internalData@bankQuantity`, `…@mailQuantity`, `…@auctionQuantity` | the same shape |
| `s@<character> - <world>@internalData@money` | copper, a whole number |
| `r@<world>@internalData@csvBuys` | one string: a CSV with `\n` between rows, header `itemString,stackSize,quantity,price,otherPlayer,player,time,source` |

- `<world>` is the game world's name (the owner's file has one, `Normal`); there is no faction or realm in a key. A
  file with one world uses it; with several the page asks which one before anything is sent.
- In a purchase row `price` is copper for ONE unit, `time` is epoch seconds, `source` is `Auction` or `Vendor`; both
  count as purchases. `otherPlayer` and `player` are read past and never kept.
- Every item string in the owner's file is the plain `i:<id>` form.
- Keys with no character or world part (`s@internalData@money` = a number) are TSM's own version markers inside
  `_lastModifiedVersion`; they are skipped. Everything else in the file (groups, operations, sales, the gold log,
  professions) is never read.
- A file where none of the keys above is found is refused in the browser.

The owner's file stays outside both repos; test fixtures are hand-made in this shape with invented data.
