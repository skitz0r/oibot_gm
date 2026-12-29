# oibot_GM — how the bot works (member and officer manual)

This is the bot's own description of itself. It is injected, with the live command list and the guild's
current settings, whenever someone asks the bot a question (`/ask`, a DM, or an @mention). Keep it truthful: if a behaviour changes, change it here in the same commit.

## 1. What the bot is

oibot_GM is the guild's raid administrator. It keeps the character registry, opens signup sheets on a
schedule, checks the roster's health, builds groups, fills freed seats by DM, and keeps a loot council whose
recommendations an officer confirms or overrides (items the tables don't know are recorded by name, §9). Code does the computing
(building groups, scoring, schedules); Claude only explains, judges against the written policy, and turns
plain-text requests (members' about their own record, officers' about anything the site or a slash command can do,
except handing the guild to a new owner — §8) into typed changes that are shown as a diff and
confirmed before they apply.
Humans always decide: every roster, award and config change has an approve step, and overrides are
stored with their reason as precedents.

Your Discord account is your identity. Character names can be added later (before launch a "planned"
main has no name yet). Roles come from the spec you register (Protection → tank, Holy → healer,
Fire → ranged…); an offspec in another role counts as flexibility. There is no standing availability to
fill in anywhere: you answer each event's sheet when it is posted, and you post absences for days you're away.

## 1a. The words

The bot, the site and this manual use one word for each thing. When you ask the bot, these are the words it answers in.
Before any button that changes something, the bot says what happens in at most three short sentences — what changes, who
is told and how, what can still be undone — so it reads aloud the first time (*"Kestrel goes to No thanks for Barrow
Deeps on Wed 4 Nov. The bot records a callout and how late it came. They see it on their Me page."*).
In Discord the first button under those sentences is the action itself (*Move*, *Save*, *Cancel event*), then the
same action with a note where one fits, then **Back**. If what it says changed while it was open, it shows again for you
to read before you press. A Discord button never ends in "…": the site's *Fill seats…* reads *Fill seats* there.

Older words: *run* is now **event**, a *follow-on* is a **later raid** of the lineup, *ad hoc* is **one-off**, a *pickup
template* is a schedule an officer opens, and *Who gets a seat* is **Priority**. People may still say "run" and the bot
understands; it answers in the words below.

- **Event** — one raid night people sign up for: one sheet, a **lineup** of raids played one after the other, and a
  roster for each raid at the lock. A schedule opens its events by itself; an officer opens a **one-off** with **New
  event** on the Events page or `/raid open`.
- **Lineup** — the raids an event plays the same night, from one signup: the **first raid** and up to three **later
  raids**, each starting when the one before it ends. One Join covers them all; the first raid's lock builds every later
  raid's rosters in order, each from the rosters before it (two 10s are the 20 split in two, bench joiners cover gaps);
  nobody confirms twice. *Leaving after …* on the Me page (or `/raid out`, picking the later raid) frees that place and
  keeps your other seats; *I'm staying* on the Me page undoes it. Cancelling any raid of the event cancels the whole
  event.
- **DMs** — the event page's second tab: the DMs waiting for an officer's OK (the bot sends none on its own), the asks
  waiting for an answer, and each person the bot DMed about that event with how they answered. Officers only; the
  event's own **Activity** log is a different list (what changed on the event).
- **One-off** — an event an officer opens for one night: with **New event**, or from a schedule an officer opens
  (*Opened by an officer*). It has no regulars; by default it is first come and locks 2 hours before, and it asks
  nobody to confirm.
- **Minimum** — the fewest of a role (tank, healer, melee, ranged), a class or a spec an event's raid takes: one number,
  with an optional reason, and no upper limit (*"at least 3 healers"*). A lock that fills meets every minimum first and never
  stops on one: an event that joiners can't fill to a minimum still gets its roster, and the event shows what it is short. A
  tank or healer past the minimum gets a seat only when nobody else can take it. Until the guild sets its own, a raid's
  tank and healer minimums come from the game, scaled to the roster's size and rounded up. A smaller roster (a 10-player
  roster of a 20-player raid) scales the guild's own minimums too, to the nearest whole number with a half rounded up, and a
  minimum of 1 or more never scales below 1. A class or spec short is shown on the event (*short 1 Paladin*) and nobody is
  asked to fill it; only a short tank or healer gets fill asks. Set minimums with **Edit** in the Raids page's Rules view, with `/roster comp`, in `/gm config raid` › *Minimums* or in plain text ("at least 3 healers in Barrow Deeps"). They belong to the raid,
  never to one event. A minimum is never 0: picking 0 takes away the guild's own minimum for that role, class or spec.
  Where the game gives one, the game's minimum applies again; where it gives none, the raid has no minimum of its own
  for it. Every preview says which before you press — *the game's minimum* or *no minimum of its own*, never *at least
  0*. A 0 an older version of the bot wrote is read the same way and stays in the file until the raid's minimums are
  next saved.
- **An event's week** — when an event's sheet **opens** (a few days before the event; it differs per raid), when those who
  haven't answered get a **reminder** (by default halfway between the opening and the lock), when it **locks** (a day
  before; the roster is decided then) and when the rostered must **confirm by** (6 hours before). Officers set them per
  schedule — each schedule holds its own — on the Schedules page or with `/gm config raid`; a new schedule starts with the
  game's suggestion. A one-off locks 2 hours before and, by default, asks nobody to confirm.
- **The four switches** of *From signup to raid* (New schedule, Edit schedule and Edit event; each has a **(?)** that says
  the same — hover it, tab to it or tap it). They had other names until 29 Dec 2026: *Lock Confirmation* is *Ask everyone
  rostered to confirm*, *Automated Fill Requests* is *Who fills open seats*, *Sheet Opening DM* is *DM the regulars when the
  sheet opens*, *Auto Lock* is *Lock by itself*, *Auto-fill on Auto Lock* is *Fill empty seats from people who joined*,
  *Extra Rosters* is *Add rosters when more people join than fit*. **By default the lock only closes signups**: *Ask everyone rostered to confirm*,
  and *Fill empty seats from people who joined* start *Off* and *Who fills open seats* is *An officer* on a new schedule and a new one-off, so the lock
  rosters the board as it stands, asks nobody to confirm and DMs nobody for an open seat until an officer turns one on.
  When this version first starts, the bot turns all three off once on every schedule and live event (on a locked
  event only the bot's fill requests); one an officer turns back on after that stays on. **No DM goes out about an
  event unless one of these switches allows it**: *Signup Reminder* and *DM the regulars when the sheet opens* start *Off* too, on a new
  schedule and a new one-off. A schedule saved before keeps what it holds. Someone the bot has marked as not in the
  Discord server is never DMed and is never expected on a sheet; an ask for them waits on their Me page. Even with a
  switch on, the DM waits for an officer's OK on the event's **DMs** tab (§4). The *Details* of an event, a coming-up night and a schedule name them the
  same way, with the same **(?)**: *Ask everyone rostered to confirm* (*Yes* / *No*), *Who fills open seats* (*The bot DMs players* / *An officer*) and
  the *Reminder*'s time:
  - **Signup Reminder** — when the reminder goes out (**Goes out**), each regular with no answer gets a DM with Join,
    Bench and No thanks. With no regulars yet, every member in the server without an answer gets it, except those
    with DMs off. It starts *Off*. One-off events remind nobody, and the officers' health card goes out at that time either way. A Save box
    names its time *Signup Reminder goes out*.
  - **Ask everyone rostered to confirm** — at the lock, everyone rostered on the event's first raid gets a DM to Confirm or say Can't
    make it (later raids of the event never ask). With DMs off the ask waits on their Me page, and a seat unanswered
    by **Confirm by** is freed. Someone who takes a seat by confirming a fill request isn't asked again. With it off,
    the roster stands as locked and nobody is asked.
  - **Who fills open seats** — on the forms' timeline it is the *Open seats* step. With *The bot DMs players*, after the lock the bot DMs players of each open seat's role, the bench first, then
    anyone with no answer. It asks one more person than there are open seats, up to three at once, and the first
    Confirm wins. Can't make it, or no answer in the time set under **Ask the next person after**, asks the next person. With *An officer*, a
    No to an ask an officer sent asks nobody else. A role switch waits
    for an officer; officers fill the other seats with **More › Fill seats…**.
  - **DM the regulars when the sheet opens** (the Schedules page only) — when the sheet opens, each regular gets a DM with their answer so
    far and the sheet's buttons, and when the roster locks. With no regulars yet, every member in the server gets it,
    and nobody with DMs off is sent one. It starts *Off*.
- **Lock by itself** and, under it, **Fill empty seats from people who joined** (*On* / *Off*; Lock by itself starts *On* and Fill empty seats from people who joined
  starts *Off*, so by default the lock only closes signups). A schedule holds them for its events, and
  each event takes them when its sheet opens, like the sheet timing. They sit under *Locks* in the Schedules page's
  editor, on the New event page for a one-off, and in **Edit event** until the roster locks (*"How an event locks
  is fixed once its roster locks."*), each with its **(?)**. The *Details* of an event, a coming-up night and
  a schedule name them the same way. In Discord: `/gm schedule` › *Lock by itself, Fill empty seats from people who joined*, `/raid edit`,
  and one list on `/raid open`'s one-off screen. Plain text (*"turn auto lock off for Thursday's event"*) and MCP
  (`schedule_set`, `reschedule_run`) name them `auto_lock` and `auto_lock_fill`.
  - **Lock by itself** — at the lock time, the bot locks the roster by itself. With it off, nothing happens at the lock
    time: the sheet stays open until an officer locks it (**Lock now**, the officer card, `/raid lock`, plain text or
    MCP), and the *Details* *Locks* row says *An officer locks it.* The signup sheet, the officers' card and the
    sheet's opening and reminder DMs show no lock time then. A "could you come?" ask sent while the sheet is open
    stays open until the event starts, whether it went out before or after the lock time, and its DM says so. An officer's
    lock closes any still open; one nobody answered by the start counts as no, its card edited and one line in the
    event's thread. Moving the event, changing its lock time or switching Lock by itself moves every open ask's deadline
    with it (the start with Lock by itself off, the lock time with it on), and each ask's card is edited to say the new time.
    Once the event has started nobody can be asked to come any more: *"The event has already started, so nobody can be
    asked to come before the lock."* The reminder, the officers' check and confirm-by keep their times. Switching it back on after the
    lock time locks the event within a minute, and the box says so first.
  - **Fill empty seats from people who joined** — when the bot locks the roster by itself, it fills its open seats from those who joined,
    and everyone on the board keeps their place. With it off, that lock rosters exactly the names on the board, each in
    its group: a Bench answer Auto-fill placed there is rostered, and someone pinned on who is not on the board is not.
    Everyone left under *Not placed* gets the usual *Not rostered* notice. If seats stay open and *Who fills open
    seats* is *The bot DMs players*, the lock pauses them on every raid of that event, so nobody is DMed for those seats; the notice
    then says *"An officer decides who takes an open seat."* One press of **Resume the bot's fill requests** — on any
    raid of the event, on the site, the lock card, plain text or MCP — resumes every raid of it. With nobody on the board, this lock still closes signups: that raid's roster
    locks empty, and officers place people on it after the lock. An event of several raids locks whole. Later raids of the event lock the same way as its first. It is greyed out (in Discord, not offered) while Lock by itself is off.
  - **Add rosters when more people join than fit** (*Off* until an officer turns it on: a schedule's on the site's **Schedules** page, a one-off's on
    **New event**, and each event's own in **Edit event** and `/raid edit`) — when more
    people join than the event's rosters seat, the lock builds another full roster from them, each with its tank and
    healer minimums. A character already rostered for the same raid on another event in the same lockout isn't counted.
    With it off, the lock never builds more rosters than the event expects, and the extra people wait in *Not rostered*.
  - **An event nobody locks** is still open at its start: the scheduler neither locks it nor sends confirmations or
    fill asks, and the sheet keeps taking answers. An officer can lock it, cancel it or end it (**More › End the
    event**). Once its close has passed the bot ends it quietly. **Reopen** undoes that for a day, and an event
    reopened after its close is never ended by the bot again: an officer ends it.
- **When it runs** — the events themselves: a sheet open for signup or locked right now (the Events page's *Open*), the
  next nights an active schedule opens (its *Coming up*), and (before any sheet has opened) when the first one does.
  A raid with none says so and how to change it (add a schedule; make a New event on the Events page).
- **Priority** — what decides between joiners at the lock on a schedule's event when more join than there are seats:
  rank, main over alt, who sat out last time, who signed up early, and being a regular (each with a weight officers set
  per raid on the Raids page's Priority view, or per schedule on the Schedules page). A one-off is first come instead;
  **Edit event** can set an event to *First to join* or *By priority*.
- **Rostered** — you have a place on a locked event's roster. On a schedule's event you are asked to Confirm or say Can't
  make it (by DM, or on your Me page) unless officers turned that schedule's confirmations off — then the event says *nobody is asked to
  confirm*. A joiner the lock left out reads **not rostered** (on the Me page too). The marks beside a
  rostered name are the Discord card's: ✅ confirmed · ⏳ waiting · ❌ can't make it · ⌛ no answer in time.
- **An event's state** — one word on every surface: *open for signup*, *locked*, *finished* (it ended)
  or *cancelled*.
- **Bench** — the sheet answer "call me if a seat would stay empty": the lock may roster you when a seat would otherwise
  stay empty (others on the bench may come before you), or when the event is short a tank or healer that nobody who
  joined can cover and you play that role. The bench is last. Only these put you on the roster ahead of someone who
  joined: an officer drags you into a group, an officer pins you, the comp policy says never to bench you, or that tank
  or healer minimum. Auto-fill, a whole board written at once and a swap never do, and a place you held as a joiner is
  decided again at the lock once you answer Bench. When a place frees up later, you are among the first asked.
- **Tentative** — interested, not sure yet. The bot never rosters or asks them; an officer may place them by hand. It is
  the sheet's second answer (*Join · Tentative · Bench · No thanks*): a tentative person is never counted as joined or
  toward a minimum, never sent a reminder, a fill ask or a Not rostered notice, and is left out of Auto-fill groups and
  of every lock's fill. An officer may drag them into a group, **Move to…** or pin them: that place stays through
  Auto-fill groups and the lock, the lock rosters them and they get the normal Confirm ask. A placed person who answers
  Tentative (from Join or Bench) leaves the board at once, on every raid of the event. After the lock a member can't
  press it (their way out is Can't make it); an officer's Tentative for someone rostered opens their seat quietly.
  Tentative → Join on a first-to-join event joins at the back of the line. Officers see who is tentative where they place
  people by hand: the board's *Tentative* list, the *Tentative* lines on the Roster health and lock cards and the
  Signups' *Tentative* tab. When a raid is short of a role a tentative person plays (their spec, offspec or a declared
  flex role), **Suggest… / Fill seats…** (Discord and the site), the Suggested block on the Roster health card and the
  Events page's **Role switches** add one plain line with no button — *"Tentative and could cover healer: Nyx (Holy)."*
  — and nothing is ever sent to them: Ask and Send never reach that line, and the bot's own fill asks skip a tentative
  person even when an officer rostered them by hand (an officer's own press on their row still may). Answering Tentative
  closes any ask the person still had open (the DMs tab says *closed because they answered Tentative*). A
  switch for one raid needs Join or Bench: for a tentative person it is refused with *"Nyx answered Tentative, so record
  their Join or Bench before a switch for Barrow Deeps."*, and answering Tentative drops such a switch in the same one
  log line. On a locked roster an officer's role switch for a rostered tentative keeps their seat.
- **The board** — an event's groups on the Events page, the one name for them (never "builder" or "bank"): before the lock
  it is the layout the lock will use (officers drag names into groups; a lock that fills places everyone else), after the lock it
  *is* the roster. The lock closes the sheet to members, not to officers: after it officers keep editing the roster —
  every change quiet, nobody asked to confirm, DMed or sent a notice. On the Events page it shows what officers placed; they shape it by dragging names (or a name's
  **⋮ › Move to…**), let the bot place the rest the way the lock would with **Auto-fill groups**, take their own moves
  back with **Undo my moves**, empty it with **More › Clear the board** (before the lock only), and pick how a split is made in **Edit event**
  (each raid's split). A test event's card on the Test bench keeps the older tools — **Place the rest**,
  **Propose roster / splits…**, **Clear** and its ⓘ legend; plain text and MCP keep them too.
- **Not placed / Not rostered** — the board's list of joiners who hold no place: *Not placed* before the lock (still
  joined — the lock seats them, or leaves them out; dropping a name there only takes it out of its group), *Not
  rostered* after it (joined, but not on the roster; dragging one into a group rosters them, with no confirmation asked and
  no DM). A pin icon on a
  name is an officer's pin: *pinned* (the lock keeps them where they were put) or *kept off* (the lock leaves them off
  the roster — set from the name's **⋮ › Keep off the roster**, and on the Events page the word *kept off* is on their
  line). The Events page's board has a second list under *Not placed* / *Not rostered*: **Bench**, the Bench answers no
  group holds (not shown when there are none), before and after the lock, and under it **Tentative**, the Tentative
  answers no group holds. An officer may drag one into a group; dropping them back on either list returns them to
  *Bench* (or *Tentative*). A tentative person placed in a group carries a ? mark on their line. Someone an officer takes off a locked roster keeps their answer and
  waits in *Not rostered* (or *Bench*, for a Bench answer). When a member gives a seat up the bench is asked first — by
  the bot itself or from **More › Fill seats…**, as the event's *Who fills open seats* says; a seat an officer leaves
  open on purpose is never asked for on its own (only **Fill seats…** asks for it).
- **Leftovers** — the joiners a full roster left out at the lock (more joined than there are places, or the roles
  didn't fit). They head the *Not rostered* list and the lock card, with what another event would be short.
- **Suggest… / Fill seats…** — the same screen under two names, on the site and in Discord: **Suggest…** before the
  lock (who could cover a tank or healer minimum — a yes changes their signup, nobody is seated until the lock) and
  **Fill seats…** after it (who to ask for an open place). Both show exactly the DMs **Send** will send. **Pause
  the bot's fill requests** stops the bot asking anyone on its own for that event; an officer's own Fill seats… still sends.
- **Schedule** — when a raid is played: weekly nights, days of each lockout, or opened by an officer, with its own sheet
  timing. Each schedule has an **id** of its own across the guild (*barrow-deeps*, *tuesday*), so one id always names one
  schedule. A raid has no event times of its own: its event times are an ordinary schedule (the one a guild had before is
  called *Raid nights*).
- **Raid team** — a schedule or one-off event nobody signs up for: every raider is expected unless they are absent. The other
  kind is **Signups**, where people join each event on its signup sheet. See *A raid team event* in §4.
- **Regulars** — the people expected every week on a schedule that repeats, each on one character. Regulars belong to the
  schedule, not to the raid: removing the schedule takes them off it. Officers keep the list (each schedule's *Regulars* on the
  Schedules page, or `/roster add`); nothing is answered for them, they press Join like everyone else, and being one
  counts at lock.
- **Listening** (owner) — a channel the bot reads without being tagged: it answers what is clearly for it there.
  *Watches* means it only notes what it would have answered; *Replies* means it answers. The owner chooses the channels
  (§8c *Listening*).
- **Memory** (owner) — a listening channel where the bot keeps what members say that is worth asking about later, as their words with the day, and repeats it when asked: "Mara said on 25 Sep that …". *Remembers* means anywhere it answers; *Remembers here only* means only in that channel. Anyone can make it **Forget** their own words (§8c *Memory*).
- **Who could play** — every member's main: the headcount the Raids page's Readiness view and the analytics cards measure against
  the raid's size and minimums. Alts and offspecs don't add to the headcount; they show as who could cover a role.
- **Your record** — your characters (name, spec, offspec, extra roles, which is your main, their professions) and your
  absences. You keep it on the Me page or with `/me char` and `/me absent`; professions are set from the character's
  **Professions…** on the Me page; a character linked to the armory keeps them up to date by itself. Officers can edit it for you, and they set your rank.
- **Profession / skill** — a character's trade (Alchemy, Leatherworking…) and how far along it is, a number from 1 to 300
  (or not said yet, when a recipe was recorded first).
- **Recipes** — what a character can make. A character linked to the armory has its whole recipe book read from the
  game; one kept by hand has the recipes its player recorded. A **crafter** is a character with a profession.
- **Specialization** — Tribal, Gnomish, Armorsmith and the like. The game doesn't report it, so the bot reads it from
  the recipes a character knows: it shows once the character has learned a recipe only that specialization can.
- **Who can make** — the finder: the crafters of a recipe, names only; nobody is pinged.
- **Main / alt** — your main is the character you raid on by default (one per member; your rank is on it); alts are
  your other characters.
- **Rank** — the member's standing: *trial*, *raider*, *core* or *social*, or *pug* for someone from outside the guild.
  It lives on the main and counts in Priority; every alt reads *alt*, which is never a rank an officer gives. Only
  another officer sets yours.
- **Pug** — someone from outside the guild who answers a sheet they can see in Discord. Their first Join, Tentative or
  Bench asks the class and spec they'd bring; no character name is needed, and the sheet shows their Discord name. A pug
  is rostered after every member: last among equals on a schedule's event, and after every member who joined on a
  one-off. Pugs can win loot, scored with a lower rank than trial. A pug who applies and is accepted becomes a trial
  member and keeps their answers.
- **Set name…** — where the game has an armory, a character gets its name from one armory lookup: the name you type is
  looked up and, when found, the character takes that name and is linked in the same press. A character counts as soon
  as it is registered; nobody confirms it (the owner, 2026-12-15).
- **Retire / delete** — **retire** takes a character off sheets, rosters and the regulars and keeps it on the record as
  retired, with its history; **delete** removes it from the record for good. Either way a seat it holds is released.
  Prefer retire.
- **Not in the server** — the bot noticed this member is not in the guild's Discord server (they left, or were imported
  from a signup list and never joined). Their record stays until an officer uses **Remove record…**.
- **Puppets** — pretend members the **test bench** creates for rehearsals (`/gm test seed`, or the Test bench tab on
  the Members page). They only ever take part in test events.
- **The council** — the loot council for an event: code scores each candidate, the bot explains the pick against the
  guild's loot policy, and an officer confirms or overrides it — in the event's thread in Discord or on **Loot › Tonight**.
- **The companion** — a small program the raid leader runs next to the game; it reads the game's chat log and tells the
  bot what dropped, who looted it and which bosses died. It needs a token from the owner (Config › Companions or
  `/gm config companion`).
- **Leveling guide** — your own RestedXP guide, unlocked on the **Leveling guide** page: you paste the **import string**
  the addon's Export button gives you and the **BattleTag** of the account it was issued to (its key), and you get back a
  **companion addon** that loads the guide on any of your characters, a one-file **route explorer** to browse offline, and
  the guides as readable text. For you alone: nobody else can open your files, and the string and the BattleTag are not kept.
  **Issue for your other account** (for your own accounts only): RestedXP sells the guide per account, so if you play
  on another Battle.net account of your own, this locks the guide you bought to that account too and lets you run your
  purchase there — a new import string for the other account's BattleTag, as a file to download (or DM the bot, below).
- **Guild guide** — a leveling guide the guild made itself, kept in the bot's library for every member (§3b): a member
  uploads it once, and anyone gets it **locked to** their own BattleTag, ready for the RestedXP addon.
- **Version** — one upload of a guild guide, named by its faction and when it was uploaded (*Horde · Mon 9 Nov 3:00 PM*).
  There are no guide names: each faction (Alliance, Horde, Both factions) is one line of versions.
- **Latest** — the newest version of a faction that is not withdrawn; it is the one offered first.
- **Withdraw / restore** (officers) — **withdraw** takes a version out of members' reach (it is kept, and the latest
  falls back to the one before); **restore** brings it back.
- **Armory** — Blizzard's public page for a guild or a character in the game. WoW: Forever has one; a game version
  without it never shows any of this, and nothing in the bot needs it.
- **The guild in the armory** — the one guild in the game this Discord server is linked to, or none. The owner links it
  (§8); a server with no guild works as before.
- **Linked** — a character whose record follows its armory character: every hour the bot asks the armory whether it
  changed and takes its name, level and, unless they are kept by hand, its professions. You link your own character, an
  officer links anyone's; linking is optional and works whether or not the character is in the guild (§3, *The armory*).
- **In the guild** / **not in the guild** — what the linked guild's roster in the armory says about a linked character.
  The roster is read every three hours, so someone who just joined can read *not in the guild* for a while. It is a
  fact, never a condition: someone not in the guild registers and raids like anyone else.
- **Not claimed** — a character on the guild's roster that no record here is linked to. Officers see them on the
  Members page and can give one to a member who has a record here.
- **Kept by hand** — a linked character's professions when its member edits them instead of the armory (**Keep
  professions by hand**; **Follow the armory again** lets the armory replace them once more).
- **Move to another member** (officers) — a character registered to the wrong person goes to the right one, with its
  past loot and attendance (§7).
- **The auction house** — the one auction house in the game the guild's prices come from. The owner picks it (§8); until
  then nobody sees a price. A game version without auction houses never shows any of this.
- **Lowest price** — the cheapest buyout listed on the guild's auction house, per item: what the cheapest one is up
  for right now, never what an item is "worth". **N listed** — how many are up in all. **None listed** — nothing with a
  buyout is up right now.
- **Prices as of …** — how recent the auction house's own listings are, as the game reports them. On the site's Prices
  tab the same line adds when the bot last looked and when it looks next (*"Last checked 11:48 AM. Next check about
  11:58 AM."*): the game publishes new prices about once an hour, so most looks find the same ones. The bot looks every 10 minutes; when the
  auction house hasn't changed, the time stays. After six hours the line adds *more than
  six hours old*; after a day no price shows at all and the line says the prices are out of date.
- **Cost to make** — a recipe's reagents at their lowest prices, added up, for one craft. When a reagent has none listed
  the sum reads *"Cost to make: at least 12g 40s — 1 reagent has none listed."* What the craft makes shows its own lowest
  price *each*; the bot never subtracts one from the other (no profit figure).
- **Your watch list** — the items you keep an eye on (**Watch** on a price answer puts one there, **Stop watching**
  takes it off), at most 25. It is yours alone: nobody else, officers included, sees it. Nothing pings you when a price
  moves; you open the list when you want to look.
- **Your holdings** — what you hold, read from your own TradeSkillMaster file on the site's Prices page (§3): every item
  across your characters' bags, bank, mail and auctions, what you paid and what it is worth at today's lowest price.
  Yours alone, like your watch list.
- **Paid each** — what your most recent purchases of an item cost per item, counting only enough purchases to cover what
  you hold now. Auction house and vendor purchases both count.
- **Return** — what the items you bought would bring at today's lowest price after the auction house's cut, less what
  you paid for them. Items you farmed, crafted or looted add to what you hold is worth, never to the return.
- **Lowest / highest in the last 7 days** — of the hourly lowest prices over those days, the lowest and the highest
  (never the dearest listing). A price that hasn't changed since before the span counts from the span's start; time with
  nothing listed counts for neither. *"The bot has kept prices since …"* is said while the bot's record is younger than 30
  days, so a short record isn't read as a calm one.
- **Item links** — on the site, an item's name with an id opens its page on Wowhead (the game version's section, in a
  new tab). An item known only by name stays plain text. Discord's loot item card links its item the same way.

## 2. Channels

- **#register (registration channel)** — read-only; the pinned card shows the guild's name over three buttons: *Apply to Join*
  (newcomers start here), *Register a character* (your main first, an alt after that), *View my characters*. Anyone can
  press them. The card shows the recruitment note while applications are open and one is set; the bot edits it in place
  when that changes. While applications are closed, *Apply to Join* says so when pressed.
- **Signup channel** — one sheet per event. An **open** sheet has **Join / Tentative / Bench / No thanks** buttons. The sheet's title is a link to that event on the site: officers land on its event page,
  everyone else on the same event on their **Events** page (§2a), with their own Join / Tentative / Bench / No thanks, so you can
  answer on the site from Discord. Once the event has finished or was cancelled the page says so above the events
  still open; your loot and attendance are on the Me page. The sheet is a card: raid emblem, date and countdown, joined count and role counts,
  joiners grouped by class with real class/spec/role icons, Tentative, Bench and No thanks as member rows, lock and confirm
  times; it updates in place on every answer, and every live sheet is redrawn when the bot starts, so a change to
  the sheet's look reaches sheets already posted. With more than one character, Join, Tentative, Bench and No thanks each ask which
  one (a Bench on your alt makes your alt the fill candidate): up to four characters are one button each, your main
  first; five or more are one list with your main already picked, plus a *Join as <main>* button — nothing is left
  out. **Play another spec:** while the sheet is open you can Join or Bench as any spec of your character's class for
  this one event, whether or not the character has it registered (a Restoration druid can join as Feral; an officer's
  switch follows the same rule). The
  character picker has a *Join as another spec* list under the characters, and the reply to a Join or Bench carries a
  **Play another spec** button; the sheet shows the spec you picked, your character keeps its own, and the officers'
  feed gets one line. Pressing Join again without picking a spec is your own spec again. The reply is your state, not the press: *"You're joined as Kestrel (Holy) for Barrow Deeps Tue 9 Dec 7:30 PM."*
  — the answer alone; only on a first-come event that is already full does it add your place in the queue (*"21st for
  20 seats: a seat opens only if someone drops"*). A Tentative reply says the bot won't roster or ask you, an officer
  may, and to press Join when you know. Answering is code only, no model. The sheet's footer counts officers' pins (*Pinned: 2 · Kept off:
  1* — numbers only), current whichever way the pin was set (`/raid set`, the site, plain text or MCP). A **locked** sheet shows the roster(s) group by group,
  a **Not rostered** row (joiners the lock left off), the Tentative, Bench and No thanks rows, and a single **Can't make
  it** button. A **cancelled** or **finished** sheet says so and has no buttons.
  The bot's lines about an event — *"🔒 Barrow Deeps at <time> is now locked."* at the lock, *"🛑 … is cancelled."* at a cancel —
  go into a thread on that event's sheet, named for the event, never loose in the channel. Every raid of the event and a
  lock after an unlock use the same thread. When the sheet is gone or the thread can't be made, no line is posted.
  The sheet lists who joined in columns, a class per column with one character per line (spec icon + name);
  after lock the columns are the groups, with ✅ / ⏳ / ❌ for each person's confirmation.
- **Absences channel** — a pinned card with *I'll be away*; each absence is announced there (no reason shown).
- **Roster channel (officers)** — health cards, roster cards at lock, fill progress (🧩 lines). Here and in the ops
  channel an event is always named by its raid and start time (*Barrow Deeps Tue 8 Dec 7:30 PM*), never by an internal id.
  A roster channel that is also the signup channel is never used for these: the officers' cards then go to the ops
  channel. A signup channel where the bot can post but can't start threads gets a warning on the ops feed (not an error
  alert): the sheets still post, but the lock and cancel lines can't. Saving a signup channel asks for the thread
  permissions too. Each event has one **updates thread**, under its first raid's officer card, where every ask, answer, freed
  seat, confirmation, expiry, pause, move and cancel (with its reason) is logged — every raid of the event writes there,
  and an archived thread is opened again rather than replaced. Before the event has a card, or when its card was
  deleted, those lines go to the ops feed instead; they never go to the signup channel. The
  **loot council's thread** lives here too (else in the ops channel), §9.
- **Analytics channel (officers)** — one card per raid: how many could play (mains) against its size, role counts
  have/need, buffs nobody brings, and where the minimums are short. The cards are edited in place
  (no re-posting), with a change-log line when the registry changes. Officers change the minimums here in plain
  text by @mentioning the bot. The character bank is the **Members** page; building groups is the board on the **Events** page.
- **Ops channel (officers)** — every action the bot takes, one line each. The same lines go to a rotating log file on
  the host (`out/oibot.log`). **Errors** also DM the owner — once per kind of error per 30 minutes: the same error again
  inside that half hour edits the first DM (*"and 4 more like this since 7:12 PM — details in #ops"*, at most once a
  minute) instead of sending another, and the Ops page shows how many were folded in. If the DM couldn't be delivered
  (closed DMs), the next error tries again rather than waiting out the half hour. `/gm config errors-to member: [remove:] [reset:]` (or
  **Change who** on the Config page's Setup card: the owner, these people, or nobody) picks who
  gets them (the owner by default; several people, or nobody — then errors stay in the ops channel); errors only, never
  info or warnings. If the bot can't post in the ops channel three times in a row, that is itself an error alert — once
  per 30 minutes however often it flaps, never while Discord has the server in an outage, and not again when the hourly
  channel check already reported that channel.
- **Applications channel** — one review card per application (§3a) with Accept / Decline buttons (they keep
  working after a bot restart).
- **Loot channel (the public loot log)** — one line per recorded award (item → character · boss), with an **Add to my
  wishlist** button; never a reason or a score (§9). Not set: the lines go to each event's updates thread.
- **Board posts channel** — where **Post board** on an event's page posts each raid's groups and keeps them current
  (§4 *The Events page*). Not set: each event's signup sheet channel. It may be any text channel, the signup channel
  too. Changing it moves no post already up; Edit event moves one.
- **Changelog channel** — a short *What's new* post after the bot restarts with changes: one line per change, at most five,
  then how many more. Not set: nothing is posted. A restart with nothing new posts nothing, and a channel picked now
  starts with the next update. The owner picks it under Config › Channels. Each server has its own.
- **A schedule's or an event's own channels.** A schedule, and each event, can name its own channel for four places:
  **Signup sheet** (the sheet and its thread with the lock and cancel lines), **Officers' cards** (the health card, the
  lock cards, the event's updates thread and a loot council's thread), **Loot log** (one public line per confirmed
  award, while a loot council is held) and **Board posts** (where **Post board** posts; with no channel of its own and none
  on the guild, the event's signup sheet channel — *The signup sheet's channel* in the select). Empty means the guild's channel above; an event opened from a schedule takes the
  schedule's channels when it opens (every raid of it alike), so a later change to the schedule never moves an event
  already open. They are set on the **Channels** line of New schedule and Edit schedule (**Change** opens it), and in a folded
  **Channels** section under the timing on New event (a one-off) and Edit event, each select's empty choice naming where it falls back to (*#raid-signups (the guild's)*, or
  *(the schedule's)* on an event from a schedule that names one); in Discord a **Channels** step in `/gm schedule` and
  `/raid edit` and the one-off of `/raid open` with Discord's own channel picker (a channel the bot can't post in is
  named at once, as on the Config page); in plain text and MCP as `sheet_channel`, `officers_channel`,
  `loot_log_channel` and `board_channel` on the schedule and event settings and on a one-off's open (*"open Barrow Deeps Friday 8 PM with
  its sheet in #alt-signups"*). A schedule's own sheet channel lets it open even when the guild
  has no signup channel. The officers' cards can never share the sheet's channel (*"The officers' cards can't go in the
  channel where the signup sheet is posted. Pick another channel."*), and a channel is checked as the Config page checks
  the guild's (the bot can see it and post there, threads included for the sheet). An event's channels change until it
  ends or is cancelled — after the lock and after the start too — and **changing one moves what is posted**: the sheet
  is posted in the new channel with every answer and the old one is deleted (on a locked event the *is locked* line is
  written again in the new sheet's thread); the officers' cards of every raid move and a new updates thread starts there,
  the old thread getting one last line (*"Updates for this event continue in #alt-officers."*) before it is archived;
  later loot log lines go to the new channel and lines already posted stay; a board post up is posted in the new
  channel and its old messages deleted. A loot council already open keeps its thread
  where it is; the next council opens in the new channel. The new posts go up first: when the bot can't post in the new
  channel nothing old is touched, the event's channel for that place goes back to what it was, the reply says it did not
  move and why, and the ops feed says so once. A move a restart cut off finishes by itself when the bot is back (or
  within a minute), and saving the same channel again finishes it too. A lock waits a few seconds for a move still
  posting. Nobody gets a DM, and DMs already sent keep their old channel link. A channel later deleted or closed to the bot falls back to the guild's, with one line on the
  ops feed. The ops feed itself always stays the guild's. Details on the Events and Schedules pages show these channels
  only when one differs from the guild's, with where it comes from.
- **A channel made for one event.** Signup sheet, Board posts and Loot log each offer **A new channel for this event**
  — on New event, New schedule and Edit schedule (each event the schedule opens gets one) and on Confirm plan for a
  held time. Each post picks it on its own: picking another channel for one post takes that post out of the made
  channel, and taking the last one out means no channel is made. On an event's form, picking it shows **Name** (the raid
  and the day, *barrow-deeps-thu-17-dec*, until you type another, which is used as typed; the bot keeps letters, digits
  and hyphens), **In** (the Discord category; empty means the guild's, *Raid nights (the guild's)*), **Channel topic**
  (the line Discord shows at the top of the channel), **Who can see the channel** (whoever
  sees its category, or one role: then only that role, the officers' roles and the bot see it), the tick **Move the
  event's channel to Archive** with how many days **after the event** (1, 2, 3, 7, 14 or 30), and under it **Delete the
  event's channel from Archive** with how many days **after the move** (the guild's days, *14 days (the guild's)*, until
  you pick others; unticked, the channel stays in Archive even when the guild deletes). Every one of these has a (?)
  saying exactly what it does. Once the event is open, **Edit event** shows the channel's name under *The channel made for this
  event* and changes its topic, its move to Archive and its delete until the event ends (site and MCP). Discord allows two
  topic changes in ten minutes; a change it refuses saves nothing. Rename the channel, move it or change who sees it in Discord.
- **Each event's channel** (New schedule and Edit schedule, at the top of **Channels**; site only). The
  switch **A new channel for each event** turns it on; then the schedule holds the whole setup and every event it opens
  copies it: **Name** (the start of each channel's name; empty means the raid's), **Then** (what follows it from each
  event's own day: *the day and date* → *onyxia-mon-21-dec*, *the date* → *onyxia-21-dec*, or *nothing*, when every
  week's channel has the same name), **In**, the next three events' channel names, **Posts in the event's channel**
  (Signup sheet, Board posts, Loot log: at least one; Board posts brings the roster's assignments thread with it; each
  unticked post goes where Channels says), **Channel topic**, **Who can see the channel**, and the Archive move and
  delete as above. The Channels selects below it show the ticked posts as *A new channel for this event*. A change
  starts with the next event the schedule opens; events already open keep what they have. The schedule's Details show
  the next event's channel, its posts, who can see it and the Archive days. A name typed on a schedule before Then
  existed keeps being used as typed (Then shows *nothing*).
  The bot makes the channel when the event opens, or at Confirm for a held time; the posts it holds go there (the
  signup sheet with its thread, the board post with its ping and assignments, loot log lines) and the officers' cards
  stay in the officers' channel. It copies its category's permissions unless a role is picked. A channel is made once
  per event and never unasked. When it can't be made (no category, the bot lacks **Manage Channels** in it, or a role is
  picked and the bot lacks **Manage Permissions** there or the role is gone) a one-off is refused with that sentence
  (*"I can't make channels in Raid nights. Give the bot Manage Channels there."*, *"I can't limit who sees channels in
  Raid nights. Give the bot Manage Permissions there."*), and a schedule's event opens in the guild's channels with one
  line on the ops feed. With the Archive tick, the channel moves to the guild's Archive category that many days after
  the event ends, taking Archive's permissions (a read-only Archive makes it read only; a channel limited to one role
  keeps its own, so it stays hidden from everyone else); without it the channel stays
  where it is. An Archive with no room (Discord holds 50 channels in a category) or none set leaves the channel where it
  is, with one line in the officers' channel (*"Archive is full, so #barrow-deeps-thu-17-dec stays where it is."*). Edit
  event shows the event's channel like a picked one; it offers no new channel once the event is open. In Discord, plain
  text and MCP the made channel is not offered yet: use the site.
- **Event channels** (Config › Channels, the owner edits; officers read) — **New event channels go in** (the category
  a made channel uses unless its event picks another), **Archive** (where the tick moves an event's channel) and
  **Delete channels in Archive** with how many days **after they move there** (the default; an event or schedule that
  picks its own days, or unticks the delete, wins): off until the owner ticks it, and turning
  it on asks first (*"Channels in Archive are deleted 30 days after they move there. … A deleted channel can't be brought
  back."*). Only channels the bot made for an event and moved to Archive are ever deleted; one moved out of Archive by
  hand is kept. The card says how full Archive is (*"Archive holds 31 of Discord's 50."*) and, in yellow, a category
  the bot can't use. The bot needs **Manage Channels** on these two categories only, never server-wide.
- **News channel** — a Wowhead webhook posts game news there. The bot reads only the post itself (title and
  summary, never the linked article) and keeps the items about our game version, our raids, or the extra news
  keywords on the Config page. A daily review compares them with what the bot believes about the game; a
  contradiction becomes a **news proposal** card in the ops channel (§7a).

## 2a. The website

**https://gm.earlyandoften.gg** — the homepage (for visitors who aren't logged in) shows the guild's name and
Discord icon, a one-line intro, the owner's *about* paragraph, **Join our Discord** when the owner has set an
invite and **Log in with Discord** for members. Anyone can join the Discord server;
new raiders apply there with `/apply` (there is no application form on the website). With no invite set there is no
Join button and the card says *"Invitations are closed — ask an officer in game."* Someone who logs in
with a Discord account that isn't in the server yet gets a short page saying so, with the Join button (or that same
line) and a log-out link, instead of an error; after joining they log in again. A logged-in member goes straight to **Me**.
Every page wears the site's mark in the browser tab and names itself there (*Events · Oi*), and a link to the guide,
the homepage or a schedule shows a title and a line under it when pasted in Discord. An address with no page behind it
shows *Page not found* with links to the guide and the homepage.

**Raid schedule** (the link on the card, `/schedule`): a public page — no login — with each raid's name and size and,
per schedule, when it runs and its **next three events** in words (*"Fri 6 Nov 8:00 PM"*, guild time; a paused schedule
says so, a schedule opened by an officer says an officer opens those events). Nothing about members is on it. With several servers it
lists them; `/schedule?g=<key>` opens one.

**Raid guide** (the link beside *Raid schedule*, `/strats`): a public raid guide, no login, and not tied to any guild: the same page for anyone, naming no server. Where the host has set a front address (`OIBOT_WEB_FRONT`), the guide is that address's front page for everyone, signed in or not; `/strats` there leads to it, a login started there returns there, and one bar sits across the top of the guide and the guild pages alike: *Strats*, *Guild* (the guild homepage at `/guild`; your own page once you are signed in), the *Dark* switch and *Log in* or your name. On that address the guild pages wear the guide's look, light unless you choose *Dark*; the one choice holds for both, and for the guild homepage and the public raid schedule, which carry the same bar there; going from one to the other keeps the bar on screen while the page under it changes. The site's usual address is unchanged, until the host moves the site: then links in Discord carry the front address, and a page opened on the old address (`OIBOT_WEB_OLD`) lands on the same page of the front one. The raids are tabs along the top and the picked raid's bosses a numbered row under them. Each raid has an overview
(raid makeup, entrance, attunement, lockout, reward, the encounters, progress); each encounter is one sheet: its key facts (tanks, healers and armor debuff as bars from the logged kills), **the
plan** as numbered steps for everyone, tanks, healers and damage, the **abilities** right under it (each with what it does, its share of the damage taken, biggest first, and its casts on one time axis from pull to kill; a plan step's ability name jumps to its row; under them, once you pick a spec, when its players pressed each cooldown and potion in the fastest kills), **positions** (a replay of the fastest logged kill, with the 2nd and 3rd fastest a press away in the bar beside the speeds: every player as a dot shaped and coloured by role, played at 1×, 4× or 10×, with your spec's players ringed; on a boss with a replay it sits above the abilities, whose time axis is its time line: click or drag any row to move the replay, a line marks the moment through the abilities, a Deaths row and your cooldowns; a boss with no replay yet keeps its top-down diagrams of where each role stands, danger areas and the moves as arrows, under the abilities), the **kit** (your spec's trinkets and consumables from the logs, each with its share of the fastest kills and how many of the top parses used it, beside the tips for your class and role, and under them *Against <type>*: the items whose bonus works only against this boss's creature type, such as Seal of the Dawn on an undead boss, each with its bonus and who it is for)
and the evidence with its sources. **Raid prep**, first in each raid's row, is the per-spec checklist from the logs, filled out with what the logs miss (food, healer potions, boss-specific protection potions): a grid of what to bring (trinkets, potions, elixirs and flasks, food, weapon stones and oils, runes, engineering) against every boss in kill order, a mark where the logs used it and a yellow one for a boss-specific swap, and under it a packing list to tick off, each item with its bosses. Items that share a cooldown or give the same buff, such as Dark Rune and Demonic Rune, share one row: either one ticks it. An item that works only against one creature type is a yellow swap on the bosses of that type. The boss's **Type** in its facts comes from Wowhead's WoW Forever data. On a phone only the packing list shows. Pick your class and spec once, top right:
it sets the kit, the tips, the prep list and which plan column is highlighted, and holds across encounters and visits. **Dark**, beside it (inside the pick panel on a phone), turns the sheet dark on that device until it is pressed again; the page is light for everyone who has not pressed it, whatever the device's own setting. Every line is tagged *live*, *confirmed*, *reported*,
*pre-launch* or *inferred*. The guide comes from `profiles/<game>/boss_guide.yaml` (or beside the address in
`OIBOT_BOSS_NOTES_URL`) and refreshes without a restart; with no guide file the page shows the plain boss notes.

**Unlisted guilds.** The owner can switch a guild to *unlisted* (Config › Recruitment and more › **Homepage**, or
"unlist the guild" in plain text): it then has no card on the homepage, no public schedule, and the not-a-member page
doesn't name it — nor does any refusal someone outside it gets: a link to it reads like a link to a server the site
doesn't serve, and someone in none of the servers who DMs the bot is never told its name or given its invite. Its members still log in and find it in their own server list as before. Config › Overview and
`/gm config show` say which it is (*Homepage: listed* or *unlisted*).

**Test servers.** The owner can mark a server as a *test server* (Config › Recruitment and more › **Homepage**, the
**Test server** switch). Its card then sits under the homepage's **Test servers** tab, never beside the guild's own
card: the page opens on **Guilds**, so a guild member only sees the guild. The not-a-member page does the same, the
raid schedules index puts test servers under the same tab, and `/schedule` with no server named opens the guild's own
schedule. A test server is still listed: its card and its `/schedule?g=` page stay public.

**When the bot looks after more than one Discord server**, the homepage shows the servers side by side, each with
its own icon, name, about text, **Join our Discord** (its own invite) and **Log in with Discord**. Once you're logged
in, a **server selector** above each page's title lists the servers you can use (you're in that Discord server, or
you own its guild) with your role in each; pick one and every page, save and live update is for that server only. Your
choice is remembered in this browser. Links the bot posts in Discord (a sheet's title, Open the board, Members, Raid rules) open the
right server, and after a Discord login you land on the page the link named. If you leave the server you had selected, the site opens on another one you're in and tells you so; if
you're in none of them you get the not-a-member page with every server's Join button. A link to a server you aren't
in opens one you are in, with a note saying so. If Discord doesn't answer whether you're in a server (it happens for
a few seconds now and then), the site says so with a **Try again** button rather than switching you to the other
server. Owners and officers are per
server: owning or running one guild gives you nothing in the other. With one server there is no selector and the site
looks exactly as before.

With unsaved edits on a page (an edit mode with changes), the server selector asks you to **save or discard your
edits first** — switching reloads the page. If Discord can't confirm right now that you're still in the server, the
site keeps showing what you could see for up to six hours, but an officer's change waits until Discord answers (a
yellow line at the top says so; a change you try meanwhile answers *"Discord can't confirm your officer role right now —
reading works, changes wait."*).

Log in with Discord. Every member gets **Me**, **Events** (below; an officer has it under *Officers*), the **Loot log** (every award the council recorded, §9) and
**Professions** (who can make what, §3 *Professions*).
Someone who has applied sees **Your application** at the top of Me: waiting, or the decision.
Everything below can also be done there:
your characters (**Add a character**: main or alt, class, spec/offspec, first + last name; the crown marks your main; each row's **⋮** menu has *Make main*, *Spec…*, *Extra roles…*, *Name…* for a planned one where the game has no armory (*Set name…* where it has one, §2a), *Professions…*, the armory's actions, *Retire* and *Delete* — when the change reaches a sheet or a seat, the confirm says so first; a planned character says *Planned: no name yet.* under its name where there is no armory line; **Add a character** looks the name up first (**Look it up**) and fills in the class the armory shows, then **Add and link**, or **Add without linking** when the armory doesn't find it; the card's header shows **Member** or **Guest** and your in-game rank, §8), absences (**Add an absence**: **From** a day **for how long**, previewed; **Change absence…** and **I'm back** on each),
your sheets and confirmations, **My loot** and your **Wishlist** (§9), and the DM switch on **Me**.
**What the bot remembers you saying** lists your own words the bot keeps from a remembering channel, each with **Forget** (§8c *Memory*): one line with how many, and **Show** opens the list. **Me is your
inbox** (§4 *Your inbox*): every ask waiting for you — Confirm / Can't make it, a seat or swap question, a pre-lock
"could you come?" — as a card with its two buttons and its deadline, then your **Notices** (what happened that you
should know: not rostered, a seat released, an officer answered for you, an event cancelled…; the ones you marked read wait under **Earlier notices**), and
**My raids and absences**, one list by date: each absence, and each open or locked raid with
Join · Tentative · Bench · No thanks (and *Can't make it…* once an event is locked) — the same answers as the sheet's buttons; each sheet's badge says where you stand (*rostered*, *not rostered* when the lock left you out, or your answer) and the event's state (*open for signup*, *locked*), and its raid links to the event on **Events**. **Events** shows what the signup sheet in Discord shows everyone: a list of live events (*Open*, each with your own answer, and *locked* beside it once it locks) and the next nights (*Coming up*, a line each until their sheet opens), beside one event — its date with the raids it plays under it, **Your answer** (an ask waiting for you, then the same buttons as the Me page; with no character yet it says to register one first), its *Details* (lineup, priority, when it locks, when to confirm by, the sheet in Discord), the *Signups* by class (*Joined*, *Tentative*, *Bench*, *No thanks*, *Away*) and, once it locks, the *Roster*: each roster's groups, one member per line, with the confirmation marks on the first raid and, under each name, what that person keeps up in the raid (a raid that locked with nobody on it says so). If the page can't load, it says so and tries again by itself. Nothing there changes anything but your own answer. Every Discord link to an event opens it, and a link to an event that has finished or was cancelled says so above the list. On a phone the list comes first, then the event under *Back to Events*. An officer's Events page is the one below, unchanged; officers get **Events** (every event in a list — *Open*, *Coming up*, *History* — beside one event in sections, with **New event**, **Edit event** and the **More** menu for the raid-night levers: §4 *The Events page*; the old Rosters address opens it, and an old link to one night opens its event), **Schedules** (every schedule in a list — *Active* and *Paused*, each with when it repeats — beside one schedule in sections; on a phone the list first, then the schedule under *Back to Schedules*. A schedule's header has **Edit**, **Pause** / **Resume** and **Remove**, each showing the bot's box first — what changes, who is told, what can be undone — and writing on its second press; a box whose facts changed while it was open shows the new ones and waits again. *Details* (when it repeats, its first event — or the next one if resumed —, priority, *Ask everyone rostered to confirm* (*Yes* / *No*), *Lock by itself* and, while it is *On*, *Fill empty seats from people who joined* (*On* / *Off*), *Who fills open seats* (*The bot DMs players* / *An officer*), one answer for the whole evening when it plays several raids; those and *From signup to raid*'s *Reminder* carry the editor's **(?)**, the same sentence), *Lineup* (each raid with its start and seats), *From signup to raid* (when the sheet opens, the reminder, the lock — *An officer locks it.* when Lock by itself is off —, confirm by, and how many open events keep their own timing), *Next events* (the next three nights with when each sheet opens and locks — or *An officer locks it.*; a night links its event, or its coming-up page on the Events page) and *Regulars* (how many for how many seats, who is expected without regulars, what the regulars are short, the next four weeks — each short night with **Open this event early** while it can open, greyed with the reason when it can't —, **Add a member** by searching the members, and each regular with a **Remove** that asks first; their answer on an open event is untouched). A schedule whose raid left the game is listed, says so, shows no next events and keeps its Remove. Regulars of a removed schedule are listed under the list, each with Remove. **New schedule** and **Edit** open the lineup builder: *Start from* (a new one copies a lineup), *Details* (the name; a new one's id), *Lineup* (the same builder as New event; an edit keeps the first raid), *Repeats* (**Weekly** event times, a row each with **Add another time** — the day and time a row shows count as they are —, **By lockout** and its start — both picked, never typed — or **Opened by an officer**, chosen once when the schedule is made), *From signup to raid* (when the sheet opens and locks from a list such as *5 days before*, a preset, **Lock by itself** with **Fill empty seats from people who joined** under it (greyed while Lock by itself is off), **Signup Reminder** with when it **Goes out**, **Ask everyone rostered to confirm** with **Confirm by**, **Who fills open seats** with **Ask the next person after**, **DM the regulars when the sheet opens** — each switch with a **(?)** that says exactly who is sent what and when, §1a *The four switches*) and *Priority* (the five weights from 0 to 6 and the split; **Use the raid's** clears them). One **Save** shows the bot's box first — changing event times while an event is open says that event keeps its timing — and saves nothing when nothing changed. If another officer saved the schedule meanwhile, your edits stay, the bot says the schedule changed, and **Reload** drops them after *Leave without saving?*; an id another schedule already has is refused under the Save, and you change the id there. The Raids page's *Played in* links here), **Raids** (the game's raids as a list beside one raid — on a phone the list first, then the raid under *Back to Raids*; three views, switched at the top: **Rules** — *Details* (size, groups, lockout, length, when the first sheet opens, and the schedules it is played in, each a link) and *Group make-up* (each minimum a roster takes, *In each roster* · *Minimum*: the game's tank and healer minimums and the guild's own); **Priority** — when the priority is used (*More people join than there are seats*), that one-off events are first to join whatever the priority, and the five weights as bars, highest first; **Readiness** — *Who could play* (a *ready* / *thin* / *short* chip with the bot's sentence saying why when it isn't ready, mains for the raid's seats, alts, who could switch role) and *Against the make-up* (each minimum with how many mains the guild has, red when short — the same minimums as the Rules view, one answer). Any officer presses **Edit** on Rules or Priority: the lockout, the length (in half hours), the first opening (a day from a calendar and a time in 15-minute steps, never typed), a minimum per row (on a minimum the guild set, 0 takes it away so the game's applies again — a 0 is never kept; a minimum only the game sets starts at the game's number and can only be raised), **Add a role or class**, and each weight from 0 to 6; the size is the game's and is never edited. **Save** shows the bot's box first — what changes, old → new, and when it applies — and writes on its second press; **Discard edits** leaves the edit mode. **Reset to defaults** shows what goes back to the game's defaults (the minimums by name, and the schedules) before it does. Leaving a page with unsaved edits — the top bar, a list pick, *Back to …* — asks *Leave without saving?* with **Keep editing** and **Discard edits**. The old Readiness address opens the Readiness view), **Auras** (what the guild knows about each buff; the owner edits),
**Members** (find a person, fix one thing on their record: a line of counts that are also filters — *in the server*, *away now*, *not in the server*, *no character yet* — a search over member and character names and **Add a member** (§3); then the tabs **Members** · **Test bench** (absences have their own page, **Absences**, below). **Members** has one row per member: the name with an *owner* / *officer* / *puppet* badge only when they are one, their attendance sentence under it, each character as one line of icons — class, name in its class colour, a crown on the main, the spec, the offspec dimmed, extra roles dashed, *regular of …* under it (a link to the Schedules page) — the in-game rank (§8), and a standing line only when there is something to say: *away until Fri 6 Nov*, *⏳ Barrow Deeps on Tue 3 Nov waits for their Confirm* (a link to its event), *DMs off, so asks wait on their Me page*. The member's **⋮** holds **Rank…** (a pug or puppet's, §8), **Always a raider…** (§8), **Record an absence…**, **Turn DMs on / off for <name>…**, **Edit characters** and **Remove record…** (not in the server); each character's **⋮** holds **Spec…**, **Extra roles…**, **Make main**, **Retire…** and **Delete…**. An item that doesn't apply stays in the menu, greyed, with the reason under it (*already the main*; on your own record *Another officer sets your rank.*). Every press shows the bot's own sentences first — the same words Discord's `/roster char` prints — and changes nothing until you press again. **Edit characters** turns that one member's row into inputs with **Cancel** and **Save <name>'s characters** beside it; Save says first what the change does to their events (a seat handed back, a sheet answer that now reads the new spec) and, if someone changed the record meanwhile, keeps your edit and asks you to reload. Once the guild's roster is read the rows stand in two sections, **Members** (a character on the guild's roster) then **Guests**, in search results too. At the foot, folded: **Not in the Discord server** (each with *not in the server · noticed Sun 25 Oct* and **Remove record…**), **No character yet** and the test bench's puppets. **Test bench** seeds or composes puppet members, opens and answers test events, follows them in a live feed and opens a comp sandbox, see §8a. On a phone every member is a card with thumb-sized buttons), **Absences** (after Members in the *Guild* section: everyone's absences. **Calendar** | **List** beside the title, kept in the address. **Calendar** is the month: a week per row, each absence a bar across its days with the member's name, each raid night in teal on its day with its time and raids (an event's opens it); the arrows move a month. Pressing a bar opens **Change <name>'s absence**, pressing an empty part of a day opens **Add an absence** from that day. **List** has one row per absence — the member, when, the reason, who recorded it, *away now* in grey under the days — and a **⋮** with **Change absence…** and **Remove absence…**; **Past absences** shows the ones that ended too; on a phone each absence is a card. **Add an absence** (top right) picks the member, then **From** on a calendar, **For how long** and a reason; **Change** fills in the absence on file. Each shows the bot's sentences first: what is recorded and which sheets it answers, or for a change the new days and each sheet that opens again or is answered; a change of the reason alone touches no sheet. **Record an absence…** in a member's ⋮ on Members still works), **Config** (an **Overview**: the **Setup** checklist, then the whole configuration in words — the owner also sees the host's facts — then **Settings** (with *The guild in the armory* where the game has an armory, §8), **Channels**, **Recruitment and more** (with the **Loot scoring** weights, §9) and, for the owner, **Companions** — the loot companion tokens, §8; owner edits; officers read; it shows who owns the guild — handing it over is `/gm config owner` in the server, §8), **Loot** (Tonight — the live council; History; Precedents with Retire and Distil;
Items — the untiered list, the tier grid and the loot history import; Wishlists — who wants what, and the ThatsMyBIS import; §9), **Ops** (the
bot's recent actions and the plain-text permissions; a badge counts errors folded into an earlier alert), **Applications**
(the open applications oldest first with every answer in full, the earlier verdicts, Accept / Decline with the same
sentences as the Discord card and an optional note, the last 20 decided — who decided, the note, what happened to the
member role), **Policy** (the loot policy, the standing comp instructions and the
persona: what was written beside what the bot applies, a red bar when they differ, the waiting draft with Confirm /
Discard, Edit and Add a rule — §7) and **Agents** (the news review and apply jobs on the host: running or not, what the current run is doing step by step, past runs, the news kept, the proposals with Approve / Dismiss, §7a). Everyone also gets **Help**: the
whole manual, section by section (sections for officers or the owner are marked, not hidden), and the commands you may
use; `/help` in Discord links to it. Only
members of the Discord server can log in; officer pages follow the same rules as the officer commands.

**Getting around** works as it does in the raid guide. The black bar at the top holds **Strats**, **Guild**, then the
guild's areas where the guide has its raids. The row under the bar holds the area's pages where the guide has its bosses,
the page you are on in yellow. **Me** holds **Me**, **Loot log** and **Help**, with **Events** and **Absences** after Me for a member who is not an officer. **Tools** holds **Professions** and, where the
game version has auction houses, **Prices**, **Writs** and **Crates**, and on WoW: Forever the **Leveling guide** (an old Me ›
Leveling guide link opens it). Officers get three more areas, the rail's officer sections: **Raiding** (**Events**, **Schedules**, **Raids**), **Members**
(**Members**, **Absences**, **Applications**, **Loot**; the rail's Guild section) and **Setup** (**Policy**, **Config**), then **Bot**. An area with one page is named after it.
The row's right end has **Log out** under Me. On a phone both rows scroll
sideways. **Auras** is the last entry of the Raids list, under *Buffs*. **Ops** and **Agents** are tabs of **Config**. Where
this manual says the Ops page or the Agents page, it means that tab, and their old addresses open it. The old Rosters and
Readiness addresses open the Events page and the Raids page's Readiness view.

**What the raid pages leave to Discord, plain text and MCP.** A few things the older raid pages did are not on Events,
Schedules or Raids; each still works elsewhere. A cancel's reason and its line in the thread on the sheet: the card's
*Cancel event…* or `/raid cancel`, plain text, MCP `cancel_run`. Another layout for an event (*Propose roster*, *another
split like this*) and **Clear** of every officer's moves on a board: plain text, MCP `propose_split` / `set_layout`, a
test event's card on the Test bench (on the Events page **Undo my moves** takes back your own). Opening the event of a
schedule an officer opens: `/raid open` › *One-off event*, plain text, MCP `open_run` (New event opens one-offs and schedules'
nights). Setting one timing value of a schedule back to the game's suggestion: plain text, MCP
`schedule_set`. A start at a minute that isn't a quarter hour (the site's pickers step by 15 minutes): plain text or
MCP. On the Raids page, a minimum's reason (*why*), a raid's notes and its split policy: `/roster comp` or
`/gm config raid`, plain text, MCP `raid_set`.
On the Events page and the Test bench, every pick in a row's **⋮** (a callout with its note, a pin, *Keep off the roster*,
Confirm or Can't for someone, a fill answer) asks in the same box as every other press: the bot's own sentences, then its verb.
Me, Events, Schedules, Members, Loot, the Loot log, Ops, Agents, Raids, Auras and Config update live the moment something changes (a press on a sheet, a drag by another
officer, a change in Discord); a 45-second refresh is only the fallback when the live connection drops. A page in edit mode is never
reloaded under you: the Config page's Settings say *Someone changed the settings since you opened them* with **Reload (keeps your
edits)** — a field you didn't touch takes the new value; a field you edited that someone else changed too is listed
(*yours … · saved now …*) with **Keep mine** / **Take theirs**, and Save waits until you've picked for each.

**Leveling guide** (every member, the **Leveling guide** page in Tools — WoW: Forever only): RestedXP locks a bought guide to the Battle.net
account it was issued to. Paste the **import string** the addon's Export button gives you (it starts with a number and a bar, `78|…`)
and that account's **BattleTag**, press **Build my guide**, and the site unlocks it for you: **RXPGuides_LocalGuides.zip** (a companion
addon — unzip it into *Interface/AddOns* next to RXPGuides and the guide loads on any character of yours), **explorer.html** (the
route explorer: pick faction, race and class, and the map draws the route zone by zone with every step's text; one file, it works
offline from your own computer) and **guide-text.zip** (the guides as readable text, one file per group, with a summary of the zones
visited, dungeons and walking distance). The explorer also works on the page itself. *What you got* lists the guide groups with their
levels, steps, zones in order and dungeons. Your files are yours alone — nobody else, officers included, can open them — and the
import string and the BattleTag are read once to unlock the guide and not kept; **Remove my files** deletes the outputs, and pasting
the string again rebuilds them. When the host has a copy of the RXPGuides addon (`OIBOT_RXP_ADDON` in `.env`), the explorer adds the
free 1–20 starter guides, so a bought 20–60 guide reads as one 1–60 route. A wrong BattleTag answers *That BattleTag doesn't unlock
this guide*; a paste that isn't an import string says so.

**Issue for your other account** (the second card on the **Leveling guide** page; for your own accounts only). RestedXP sells the
guide per Battle.net account; if you play on another account of your own, this lets you run your purchase there. Paste the
**import string**, the **BattleTag it was issued to**, and **your other account's BattleTag**, then press **Issue an import string**:
a file `RXPGuides-import-<Name>.txt` downloads with the import string that account's RestedXP accepts (open the addon's Import on that
account and paste it). Nothing is kept — the string and both BattleTags are read once, and your files on the site are not touched.
The same refusals as the build: a BattleTag that doesn't unlock the guide, a paste that isn't an import string, a second BattleTag that
isn't *Name#1234*, or the same BattleTag twice (*Those are the same BattleTag*). **In a DM** the bot does the same: write
`convert guide from Name#1234 to Other#5678` and attach the import string as a **.txt** file (or put it after the BattleTags:
`… to Other#5678 given 78|…`; a long message Discord turns into *message.txt* works too). The bot answers with one line and the file.
It works for anyone in a server the bot looks after, in a DM, whatever a server's plain-text setting for DMs is, like the Me page.
It reads that message in code — the string never goes to the model, the bot's memory or a log, and any message carrying an import
string is left alone the same way, command or not. Asked in a server channel, the bot answers *"Send me that in a DM. The import
string is your purchase, and the answer is a file for you alone. Delete your message here."* where it may talk (an @mention, a channel
where it replies), and stays silent anywhere else. When two conversions are already running it says *Other guides are being converted
right now. Try again in a minute.*; a string that would unpack past any real guide's size is refused as too big.

**The armory on the site** (where the game version has one, WoW: Forever, and the host has set the Blizzard keys; a
character links whether or not the owner has linked the guild — §8; what a link does is in §3, *The armory*).
- **Me.** Under each named character a line says *Linked to the armory · Updated Thu 12 Nov 8:00 PM · in the guild* (*not in
  the guild* when the guild's roster doesn't list it; nothing when that isn't known yet; *professions kept by hand* when
  you switched them off), or *Not linked to the armory yet.* The
  character's **⋮** holds **Set name…** — a window with the first name and surname filled in from your record (empty for a
  planned character); **Look it up** shows what the armory found (the class icon, the name, the level) with the
  bot's own sentences, or why not in one sentence (not found, the name is taken, *Wait a moment before looking up another
  name.*, or the armory is down), and **Set name** names and links exactly the character on screen; nothing is linked before that.
  A planned character the armory doesn't find can still take the typed name with **Set name without linking**.
  Once linked: **Sync now** (checks it with the armory at once; no confirm), **Keep professions by hand** (or **Follow
  the armory again**) and **Unlink…**, each showing the bot's sentences before anything changes. While the armory keeps a
  character's professions, its professions line says *Updated from the armory Thu 12 Nov 8:00 PM. Keep professions by
  hand to edit them.* and **Professions…** in the ⋮ is greyed with why. While a character's professions are open for
  editing, its armory actions and **Move to another member…** are greyed (*save or cancel the professions you're editing
  first*).
- **Members (officers).** Each character line carries a small shield — filled when it is linked, hollow when not; hover it
  for the same line as on Me — and, when something looks off, a short badge: *the armory shows a Mage* (the record keeps
  its own class), *the armory no longer finds it* (for a day or more; the link stays) or *not in the guild* (information,
  not an error). The character's **⋮** has the same armory actions on that member's behalf, and **Move to another
  member…** (every game version): pick the member from the list, the bot's sentences say what goes with the character
  (its loot history, attendance and regular spots) and who is told, then **Move it** — what a move does in
  full is in §7. Under the list, the
  card **The armory** names the guild's roster and when it was read and how many characters are linked; with no guild
  linked, or its roster not read yet, it says so and what happens next.
  - **Link characters to the armory…** opens the proposed links in three groups, each with a sentence: **Sure** (same
    first name and class as exactly one character in the guild, and nobody else here could be it) — **Link the sure
    matches…** shows the bot's count and any it would refuse, then links each on its own and names any refusal;
    **Likely** (same class and a close name) — each with its best match and why, **Confirm**, or **Pick another…** for
    another match (**Link this one**) or **Look it up by name…**; **No match** — **Set name…** per character.
    If the roster or the records changed since you looked, it shows the new proposal and says so; nothing was linked.
  - **In the guild, not claimed (N)** (folded) lists the guild's characters no record here is linked to — class, name,
    level — each with **Give to a member…**: pick the member, then which of their characters it is (one of the same class
    not linked yet) or **A new character, registered for them** with its spec; the bot's sentences show under the picks
    and **Give it** links it (or registers and links it). If it was registered but couldn't be linked, the page says
    exactly that and why. Nobody without a record here can be given a character.

**Bot** (officers): the **Bot** page, the last area in the top bar, is your conversation with the bot, kept between visits (name the event: *"Thursday's event: …"*), and
every test event's card on the Test bench has **Tell the bot about this raid** (it starts with the event's name). Type a question ("who hasn't answered tonight?") and the answer comes
back from the same snapshot `/ask` uses, the officer view (where the owner has turned the lookup answers on, §10a, from
the same lookups, and a question the change reader catches is answered there too, never changed); type a request ("bench Jonny tonight", "Barrow Deeps alt nights lock 12 hours
before") and the bot shows the change first — the same current → new lines an @mention shows in Discord, refused lines saying who may
and where — with **Apply N changes** / **Cancel**, then the result line by line. Nothing is saved before Apply; a preview is good for
ten minutes and an older one shows **Preview again** rather than being applied unseen. A message the bot finds nothing in gets a sentence
saying so, never an empty reply. There is no box on **Me** (owner decision): members ask with `/ask` or a DM, or press the buttons. With the
AI off the box says *The bot can't read sentences right now — use the controls on this page.* There is no
standing signup: each event is answered on its sheet in Discord, or by telling the bot ("bench me for tonight").

## 3. Members: registering and keeping your record current

- **Raid with us as a pug.** Anyone in the Discord server who has no record and holds no member role can press Join,
  Tentative or Bench on a sheet they can see (or answer on the site's **Events** page). The first press asks your class,
  spec and an optional offspec, then shows what happens before anything is saved; after that every press is one press. You
  are a *pug* (§1a) until you apply and are accepted. No thanks before you ever answered says there is nothing to change.
  Officers, and anyone holding a member role, register instead.
- **New here? Apply first.** Anyone can join the Discord server with the public invite; joining the guild is an
  application, made in Discord (§3a). Someone with nothing registered who presses *Register a character*,
  or uses `/register`, `/me plan main|alt` or `/me char action:Add an alt`, is sent to the application with one line:
  *"New here? Apply first — the officers take it from there."* Plain text ("add my alt …", "plan my main as …") says
  the same, with the **Apply to Join** button on the reply while applications are open. Where the owner turned **New people apply first** off (§8), nobody is sent to the application and everyone registers directly. Officers, and anyone holding one of the guild's **member roles** (set by the owner, §8), register
  directly; anyone already registered is never affected and keeps adding alts as below.
- **An officer adds you**: on the site's Members page, **Add a member** lists the people in the Discord server who
  have no record yet. The officer picks one, fills in the character and presses **Save**; the record is made under the
  name the server shows. Someone outside the in-game guild is added the same way. Nobody is DMed, and nothing is
  written until the save.
- **Register / plan a main**: press *Register a character* in #register (class → spec → optional
  offspec → first and last name; Forever characters have two-word names; leave them blank until the
  character exists) or use `/register` / `/me plan main`. Each opens the same picker (class → spec → offspec →
  names). Nothing is typed but the name, and a refused name reopens the form with your picks kept.
  Pressing the button again replaces a planned main (roster placement and rank carry over). A named
  character waits for an officer to confirm it.
- **Your characters: `/me char`** — one command. Alone it lists your characters and asks what to change; with
  `action:` (Spec · Main · Flex · Retire · Delete · Name a planned character · Add an alt) it goes straight there. You
  pick the character from your own list (spec choices are always that character's class), then one confirm screen
  says what changes (*"Your character Larkspur retires, and Wrenna becomes your main with rank core."*) — and what it
  does beyond your record, worked out by the bot: *"Larkspur's healer seat for Barrow
  Deeps on Tue 9 Dec is released. The bench is asked to fill it."*, *"The Join answer for … now reads Shadow."*,
  *"Larkspur stops being a regular of Barrow Deeps Raid nights, because retired characters aren't regulars."*. The Me page's characters card and telling
  the bot do exactly the same (one verb behind all three): on the Me page the row's ⋮ (**Make main** · **Spec…** ·
  **Extra roles…** · **Retire** · **Delete**) and **Add a character** print the very sentences `/me char` prints before
  anything changes (a seat handed back, a sheet answer that now reads the new spec); when it touches no event, the
  first press saves. A new character counts at once; one without a
  name stays planned. The crown marks your main; an alt carries no mark.
  - **Alts**: the *Register a character* button once you have a main, `/me char action:Add an alt` (first and last name, like the button), `/me plan alt`.
  - **Spec/offspec**: a sheet you answered shows the new spec at once (sheets keep the spec you answered with) — a
    planned character without a name too, whose name on the sheet follows ("Priest (Holy)" becomes "Priest (Shadow)"). On a
    locked roster, a change in the same role follows your seat, and a place on its bench reads the new spec too; a change of role (healer → damage) on a **schedule's
    event** keeps the seat as the roster was built and tells the officers on the event's card — they decide; on a
    **one-off** event it hands the seat back (Join again to queue). Nobody is DMed.
  - **Main**: your rank moves with it (below). **Retire** keeps history; **Delete** removes a character outright
    (prefer Retire if you may come back to it). Either way a seat the character holds on a locked event is handed back
    and the bench asked, an open sheet's Join or Bench with it is cleared (a No thanks moves to your other character),
    and it comes off the regulars of any schedule; if it was your main, your next character becomes main. Your own
    change writes you no "seat released" notice (you did it); when an officer retires or deletes it for you, your Me
    page says so.
  - **Name a planned character at launch**: `/me char action:Name a planned character` — pick it (skipped when
    there is only one), type first and last name, and the confirm screen says what follows (*"Answered Join on … — the
    answer now names Stormcall"*); answers and seats it holds take the new name.
  - **The armory** (where the game version has one, WoW: Forever). Linking a character is optional, and it never
    depends on the guild: a fill-in from outside it links the same way. A linked character takes the armory's name and
    surname (its old name still finds its history, and its sheets show the new one), and every hour the bot asks the
    armory whether it changed: its level, a new name, and — unless you keep them by hand — its professions, which then
    replace the ones on record whole. It never changes spec, main, rank, absences or class (when the armory shows another
    class, officers see it). If the armory stops finding the character, the record keeps what it had and stays linked;
    officers see *the armory no longer finds it* after a day. One armory character links to one record only, and a name
    another record here holds can't be taken; either is refused in one sentence (ask an officer). Nobody gets a DM or a
    notice about any of this. The same actions are on the Me page (§2a). Under each named character the hub says
    *Linked to the armory · Updated 5 minutes ago · in the guild* (*not in the guild* when the guild's roster doesn't list
    it; nothing when that isn't known yet), or *Not linked to the armory yet*. **Link to the armory…** opens a box with the
    first name (filled in) and the surname — type them as the game spells them, and leave the surname empty when the
    character has none. The bot looks the character up (*Looking in the armory…*) and the confirm screen says what it
    found — name, class, level — that your character takes that name and that the armory's professions replace its own;
    **Link it** links it, **Back** changes nothing. A character below level 10 is found on the guild's roster when the
    owner has linked the guild; its confirm says the roster shows it and that its professions follow the armory from
    level 10, when the armory first shows them (until then they stay as they are). Not found says so in one sentence (*reach level 10 and log out once*) with **Try again**.
    Six lookups a minute per person at most (*Wait a moment before looking up another name.*). Once linked: **Unlink…** (your record keeps what it last had; its professions are kept by hand),
    **Keep professions by hand** (you edit them yourself from then on; whatever the armory gave stays as it was until you
    change it, even a recipe the game's list doesn't have yet; **Follow the armory again** lets the armory replace
    them once more) and **Sync now** (checks it with the armory at once and updates the record where the armory differs —
    at most every few minutes; no confirm). Nobody is DMed.
  - There is no "delete my record": a member who leaves keeps their history with the officers.
- **Professions**: each character can carry its professions with their skill (1 to 300, or left unsaid until you know it) and its **recipes**.
  On the Me page each character shows its professions on one line
  under it: the profession's icon with its skill beside it (green at 300; the icon alone while the skill is not said
  yet). Recipes are not on that line: hover or tap an icon for the specialization and how many recipes are on record,
  and open the Professions page for the recipes themselves. The character's ⋮ has
  **Professions…**, which edits that character's professions in place: pick a profession, type its skill (leave the box
  empty if you don't know it), add or remove
  recipes. A recipe is added by searching the game's own recipes of that profession: type part of its name
  ("ironfeather") and pick it from the matches — two recipes with one name are told apart by their category, recipes
  the character already has are left out, and past 25 matches it says how many more and asks you to type more of the
  name. A recipe typed before the bot knew the game's list that the list doesn't have is marked with a **?**; saving
  keeps it as it is, and an officer fixes it on the Professions page. Changing a row's profession clears its recipes.
  **Save** first shows the bot's own sentences (*"Your Alchemy is recorded at 300."*), then writes.
  In Discord, `/me professions` does the same: pick the character (skipped when you have one), and it lists that
  character's professions with **Add profession…**, **Change skill…**, **Add recipe…** and **Remove…**. The profession
  and the skill are picked from lists (the skill list starts with **Not said yet**). **Add recipe…** asks for part of the
  recipe's name ("devilsaur", "ironfeather sh") and lists the matching recipes of that profession from the game's own
  list to pick from (two recipes with one name are told apart by their category; past 25 matches it says how many and
  asks you to narrow it; recipes the character already has are left out); a name the list doesn't have gets *"That isn't a recipe in the game's list."* with
  **Search again…**. Each ends on one confirm screen with the same
  sentences (*"Your Leatherworking is recorded at 300 with 1 recipe."*), and nothing changes before **Do it**.
  A character linked to the armory whose professions follow it shows its list with one sentence why it is not changed
  there — press **Keep professions by hand** in `/me char` (or on the Me page) to edit them — and no edit buttons.
  When both trades are taken it says so (*"Two trades are taken. Cooking, First Aid and Fishing are open."*) and offers
  only those.
  The bot does not take professions or recipes from a message. In chat it only looks them up ("who can make a
  Mooncloth Bag?"). Say "I just learned Devilsaur Gauntlets" in a channel it listens in and it stays quiet; ask it
  outright to record one and it answers *"Professions and recipes aren't changed by message. A character linked to the
  armory updates by itself. Edit any other with /me professions or on the Me page."* A character has at most two trade professions (Alchemy,
  Blacksmithing, Enchanting, Engineering, Leatherworking, Tailoring, Herbalism, Mining and Skinning count); Cooking,
  First Aid and Fishing are free. A recipe is one of the game's own recipes for that profession: the bot takes the
  game's spelling, and refuses a name the game doesn't have (*"Devilsaur Gauntlet isn't a recipe in the game's list."*)
  or one another profession makes (*"Devilsaur Gauntlets isn't a Tailoring recipe."*). The game's list gives a few
  recipes to Mining (its smelting), Herbalism, Skinning and Fishing too. Recipes typed before the bot knew the game's
  list were matched to it once, when the bot started; one the list doesn't have stays on the record as it was written,
  still names its crafter, and every save keeps it until an officer fixes it on the Professions page. Officers do the same for anyone: on the Members page the
  character's ⋮ › **Professions…** opens the same editor, and the search box there finds recipe names too. Professions belong to the character: they stay with it
  when you change your main, and a retired character is no longer named as a crafter. Reading an addon's export of your
  professions is planned; nothing is imported yet. Anyone in the guild can then ask who can make a thing (§10a).
- **Who can make a thing**: the **Professions** page, or just ask the bot — by the recipe's name or part of it, by what
  it makes ("who can do arcanite bar transmutes" finds *Transmute: Arcanite*), or by a kind of thing ("who has flasks"), or by what it does ("who can do 10 strength to gloves" finds *Enchant Gloves - Greater Strength*, the bot reads each recipe's effect from the game's list). Ask who can USE or apply a thing ("who can apply mithril spurs") and the bot names the characters on record who have the profession skill using it needs, not only who makes it. In Discord `/professions who` does the same — start typing the recipe's name and pick it from the
  game's whole list of recipes (the ones somebody in the guild makes come first; two recipes with one name are told
  apart by their category); the answer names its crafters, highest skill first, and only you see it. Nobody is
  pinged. A recipe nobody makes yet says so (*"Nobody in the guild makes Ironfeather Shoulders
  yet."*); a name the game doesn't have gets *"That isn't a recipe in the game's list."*
  When the guild has prices (§8, the guild's auction house), a recipe's answer also says its cost to make at the lowest
  prices listed (*"Cost to make: at least 3g 20s — 1 reagent has none listed."*), with how recent the prices are. `/professions list`
  — pick a profession and see everyone who has it, highest skill first, with their specialization (Tribal, Gnomish,
  Armorsmith…) once their recipes show one. The Professions page on the site shows the same.
- **What a thing costs, in Discord**: `/price` — start typing an item's name and pick it; the answer says how recent the
  prices are, then the item's lowest price listed at the guild's auction house and how many are listed (or *none
  listed*). Typed text that isn't picked lists up to ten matching items and how many more match. Only you see it. When
  no auction house is picked, prices haven't been read yet, or the last ones are more than a day old, it says that alone.
  When the answer is one item, it also says how the price has moved (the lowest and highest of the last 7 and 30 days),
  watched or not, and has a **Watch** button (**Stop watching** when the item is already on your list):
  pressing it puts the item on your watch list at once and says so (*"You're watching Plaguebloom."*); press again to
  take it off. `/price` with no item shows **Your watch list**: each item's lowest price and how many are listed, how
  recent the prices are, and a menu of the items. Pick one to see its price, the lowest and highest price of the last 7
  and 30 days (*"Lowest in the last 7 days: 12s 40c · highest: 19s 2c"*), **Stop watching** and **Back**. Nobody else,
  officers included, can see your list. The site's **Guild** tab shows which items the guild's members watch and how many
  watch each (*"3 members watching"*), never who. It holds 100 items (*"Your watch list holds 100 items. Stop
  watching one first."*), and you need to be registered to keep one. Nothing pings or messages you when a price moves:
  open the list when you want to look. While prices aren't shown, the list shows the items' names alone, and nothing new
  can be watched until they are (**Stop watching** still works).
- **Who can make a thing, on the site**: the **Professions** page is for every member. Type a recipe's name, or part of it
  ("ironfeather" finds every Ironfeather recipe), or what it does ("+10 strength" finds Enchant Gloves - Greater Strength
  and the foods and elixirs that give 10 Strength), in the one search box: it searches the game's whole list of recipes,
  the ones somebody in the guild makes first, and the answers show right under it in one card — **Who makes it** and,
  while prices are shown, **What it goes for**, each with its count; the one that found something comes first, prices
  before recipes, and the prices show five items with **Show all** for the rest. Each matching recipe shows its
  profession's icon, the game's category ("Leather Pauldrons"), what it does in the game's words, what it makes and its
  reagents, and beside it its crafters, highest skill first, with their skill — names only, nobody is pinged. A recipe nobody makes yet says so (*"Nobody in the guild makes Ironfeather Shoulders yet."*) and that a crafter
  adds it on the Me page or with `/me professions`; a name the game doesn't have gets *"That isn't a recipe in the game's
  list."*; past 25 matches it says how many more (*"And 12 more recipes match."*). A recipe the game's list doesn't have,
  typed before the bot knew the list, still names its crafter and is marked *Not in the game's list*. Below it, a tab per
  profession lists everyone who has it with a skill bar and their specialization when their recipes show one, then **What the guild makes**: every recipe of that profession
  somebody has, grouped by the game's category, each with its crafters (recipes not in the game's list last, under their
  own heading). A profession nobody has added a recipe for says so, and that a crafter adds theirs on the Me page or with
  `/me professions`. Recipe names are the game's, so there
  is nothing to rename or merge. Officers see the recipes on record that the game's list doesn't have — typed before the
  bot knew the list, or kept from the armory on a character whose professions are now kept by hand — (*"3 recipes are
  not in the game's list"*), each with who has it (never a character whose professions follow the armory: the armory
  keeps those), **Pick the recipe…** (search that
  profession's recipes in the game's list, starting from the typed name, and pick the one it meant) and **Remove**. Both
  show the bot's own sentence first (*"Thornwick's Leatherworking lists Devilsaur
  Gauntlets in place of Devilsaur Gauntlet."*) and change nothing before you confirm. On a phone the search comes first, each
  recipe and each of the officers' rows is a card, a made recipe stacks over its crafters and the tabs scroll sideways.
- **What a thing costs, on the site** (once the owner has picked the guild's auction house, §8): on the Professions page
  each recipe the search finds shows its cost to make under it — one line per reagent with how many it takes, its lowest
  price each and that line's total (or *none listed*), then *"Cost to make: …"* and what one craft makes with its own
  lowest price each and how many are listed. **What the guild makes** shows each recipe's cost to make too. Each card says
  once how recent the prices are (*Prices as of …*). The same search box, under **What it goes for**, takes part of any
  item's name and lists the items it matches with their lowest price and how many are listed (or *none listed*), up to 25
  and how many more. With no auction house picked there are no prices on the page: the owner reads one line saying how to
  turn them on, and nobody else sees anything. Item names there — a recipe's name (it opens the item
  the recipe makes), what it makes, its reagents, the price answer's items — open the item's page on Wowhead in a new tab.
  An enchant makes no item, so its name stays plain text.
- **Prices, on the site**: where the game version has auction houses, **Tools** has **Prices** for every member.
  The page says once how recent the prices are (*Prices as of …*) and has two views beside its title: **Market**, described
  here, and **Your holdings**, further down.
  - **Search any item** is the box at the top. Type part of an item's name: up to 25 items replace the rest of the page, the
    closest name first and already open. Clear the box to go back.
  - **Watching** shows your newest watched items, six on a wide screen and two on a phone, each with its price now and how
    far that is from its usual price over 7 days. Press one to search for it. **All** opens your whole watch list in the table.
  - **The table** answers one question at a time: which items, compared with what. The menu on the left picks the items:
    everything; the raid consumables; the materials they are made from, all together or one kind (herbs, ore and stone, and
    so on); one type of item (Blizzard's own item classes); **Leveling materials**; your watch list; or the guild's.
    Leveling materials come from leveling zones (item level 10 to 45) and go, directly or through something crafted, into a
    consumable of level 50 or more; what a vendor sells is left out. The game's recipe list decides, not a list of "the
    right" consumables.
  - Beside the menu you pick what to show, a menu of its own on a phone:
    - **All**: every item of the list against its usual price, the furthest under it first.
    - **Dropped** and **Rising**: items 10% or more under or over their usual price. Only items with at least 20 listed and
      worth a silver or more count, so one seller's odd price doesn't top the list.
    - **Cheap for Classic**: materials at least twice as cheap here as most materials are, measured against their Classic
      price. A new server holds less coin, so nearly everything is cheaper here, and what most materials cost against
      Classic is the yardstick. Compared are materials with at least 20 listed here that sell at least once a day in
      Classic, for a silver or more. The Classic prices are TradeSkillMaster's public figures, read once a day.
    - **Below vendor**: items listed for less than a vendor pays, with the gain on each. Only the cheapest listing is known
      to be that low.
    - **Weekly flips**: raid consumables and materials that swing with the raid reset and usually made money, after the
      auction house's cut, when bought Sunday to Monday and sold Tuesday to Thursday. **Weeks it paid** counts the last four
      resets. It needs two resets of kept prices.
  - **24 hours**, **7 days** and **30 days** set how far back the usual price looks. An item's usual price is the middle one
    of its lowest prices over that time, weighted by how long each stood, so one odd listing for an hour moves nothing. A
    blue figure is 10% or more under it, an orange one 10% or more over it. While the bot's record is younger than the
    window, a line above the table says since when it has kept prices.
  - Each row has the lowest price now, that comparison, a line of the lowest price over 30 days and how many are listed. An
    item nobody lists shows its last price and the day it was last seen. Press a heading to sort by it, again for the other
    way. The table shows 25 rows, and **Show more** adds 25. An empty list says why, and **Show 22 in Everything** offers the
    same comparison on every item.
  - **By day of the week**: over the raid lists stand seven bars, the usual price on each day against the lists' own trend,
    with the cheapest and the dearest day named and today marked. They need two resets of kept prices.
  - **Open a row** for the item's price over time: **24 hours**, **7 days**, **30 days** (shown first), **90 days** or
    **1 year**. A price holds until the next change. A break in the line means nothing was listed, or the bot didn't read the
    auction house (*not read*). Point at the line, or press its arrow keys, to read one change's time, price and how many
    were listed. The grey bars under it are how many were listed at each moment; days older than 90 days have no bars.
    Blizzard publishes no sales, so nothing here says what sold. Beside it stand the price yesterday, the usual price over 7
    and 30 days, Classic, what a vendor pays, how many are usually listed, what the item goes into and what the weekly flip paid.
  - These are things to look into, not advice: a price is the lowest listing, and a thin market moves when you buy or post into it.
- **Your watch list**: the star beside an item, or **Watch** in its open row, puts it on your list at once, with no confirm;
  press it again to stop. The same list shows in `/price`. You need to be registered to keep one (*"Register a character
  first to keep a watch list."*). It holds 100 items; `/price` shows the newest 25 with a line saying so, the site shows them all.
  - **Visibility**, above your list in the table, decides whether your items count on the guild's list: **Public** to start
    with, and **Private** takes them out at once. The **Guild watch list** in the items menu shows what members watch, the
    most watched first, with how many watch each item (*"3 members watching"*) and never who.
  - While prices aren't shown (no auction house picked, or the last prices more than a day old) the page shows your items'
    names alone. Nothing new can be watched then, but **Stop watching** still works.
- **Writs, on the site** (`/app/writs` opens it, and so does the old `/app/prices/writs`): **Writs** in Tools lists every *Craftsman's Writ* (the 150 on record,
  listed or not). A writ asks you to buy an item and turn it in, so a row shows that item, the writ's lowest
  price, the item's, and **Writ + item**, both together; the cheapest first. Crafted Solid Shot is the one order that asks
  for more than one (×200), and its price is for all of them. Press a heading to sort by it (lowest
  first, then highest, then back). A dash means none is listed, or the bot can't name the item yet. Type part of an
  item's or a zone's name to narrow the table.
  - **Level** (Journeyman, Expert, Artisan) and **Turn in** (the zone, with the customer and map coordinates when
    known) are **unverified**: copied by hand from fan sites. The **!** names the source; a check mark beside a zone
    means it was confirmed in game. **By level** or **By zone** groups the table; **One list** puts it back. The page remembers your choice.
  - **Expected profit** is the average Coin Pouch for the writ's level, less **Writ + item**: about 67s 20c for
    Journeyman, 1g 95s 90c for Expert and 4g 41s 75c for Artisan. A minus sign means it usually loses money. Press the
    heading for the best first. The averages are **unverified**, and one pouch can pay well above or below them. Each
    writ can be done once per character, and its reputation isn't counted.
  - **Done yet?**: a row's copy button copies a line like
    `/run print("Writ for Mithril Spurs: "..(C_QuestLog.IsQuestFlaggedCompleted(94328) and "done" or "not done"))`.
    Paste it in the game's chat to see whether this character has done that writ. The quest numbers are unverified too.
- **Crates, on the site** (`/app/crates` opens it, and so does the old `/app/prices/crates`): **Crates** in Tools lists every crate that earns *Merchant's Favor*. You buy a Waylaid
  crate, fill it with one stack of what it asks for, and turn it in for Favor and some money. A row shows the crate's
  lowest price, its **Cheapest fill** (the stack and what it costs), what it **Pays back**, the **Cost** left after that,
  and the cost **Per Favor**; the cheapest per Favor first. A cost with a minus sign means the crate pays back more than
  it costs. Press the arrow beside a crate to see every way to fill it, each stack priced. Press a heading to sort by it,
  pick **By level** to group the crates, or type part of a crate's or an item's name to narrow the table.
  - The crates, their fills and the **Favor** they pay are **unverified**: copied by hand from fan guides. The **!**
    names the source. Expert pay is from the game's test server, and Artisan pay isn't known, so those crates sort last.
  - Prices are each item's lowest listing, so buying many crates or a big stack can cost more than the table shows.
- **Your holdings, on the site**: beside the Prices page's title, **Market** is the page above and **Your holdings** shows
  what you hold, read from your own TradeSkillMaster file (the TSM addon). The page remembers which one you looked at
  last. There is nothing about holdings in Discord, and the bot can't answer questions about them.
  - **Reading your file**: press **Read my TSM file** and pick `TradeSkillMaster.lua`, or drop the file on the view. It is
    in your game folder, under `WTF`, then `Account`, then your account's folder, then `SavedVariables`. The game writes it
    only when you log out or reload your interface (`/reload`), so what you see is your bags as of then: log out or reload
    first for fresh numbers. A file that isn't TradeSkillMaster's is refused with *"That file isn't a TradeSkillMaster
    file. Pick TradeSkillMaster.lua from the game's SavedVariables folder."* When the file holds more than one game
    world, the page asks which one (**Game world**) before anything is sent. Every character of that world counts,
    whatever its faction, and is priced at the guild's auction house; the guild bank doesn't count.
  - **What leaves your computer**: your browser reads the file itself. The file is never sent anywhere. Only numbers
    reach the site: item ids and how many you hold in bags, bank, mail and on the auction house, your purchases of those
    items (how many, the price each and when), your gold added up, and how many characters it covers. No character,
    account, realm or other player's name is sent.
  - **Which character holds it**: under each item's name are the characters holding it, with how many each when it is
    more than one (*Thalindra 40 · Brakka 12*). Your browser keeps these names itself, so they show only in the browser
    that read the file; read it again in another browser to see them there. The name box finds a character too.
  - **Once a minute**: you can read your file once a minute. A second try sooner says *"Your TSM file was tried less than
    a minute ago. Try again in a minute."*, even when the first try was refused and even after **Remove my holdings**.
    You need to be registered to keep your holdings (*"Register first with /register to keep your holdings."*). If
    something goes wrong on the site while reading, the page says what is true afterwards, for example *"Something went
    wrong and this read of your TSM file was not kept. Your holdings are as they were before."*
  - **What it shows**: when the file was last read (*"TSM file read Sat 5 Dec 3:25 PM"*), then four totals: **Net worth**
    (your gold plus your items at today's lowest prices), **Gold on N characters**, **Items at today's prices** and
    **Return on what you bought** (in gold and as a percent of what those items cost). Under them a row per item, the
    most worth first: **You hold**, **Paid each**, **Price now** (the lowest price listed, or *none listed*), **Worth**
    (how many you hold times the price now, before the cut) and **Return after the 5% cut** (the game's cut; a gain in
    green with +, a loss in orange with −). Open a row for where the items are (**Bags**, **Bank**, **Mail**, **On the
    auction house**), **Bought** (how many of them have a purchase on record), **Paid in all** and **Listed now** (how
    many are up on the auction house). Press a column's heading to sort by it (a name A to Z, a number largest first),
    press again for the other way and a third time for the first order again; rows with no figure in that column stay
    last, and your browser remembers the choice. The box above the table filters the rows by name, the choice beside it (**Any worth**, **1g or more**, **10g or more**, **50g or more**) hides the rows worth less, and the chips under it show one kind of item (Blizzard's item classes). The totals always count everything you hold. While prices show, each row has **Watch** or **Stop watching**, which puts the item on your watch list or takes it off; an item the bot can't name yet has no button. A dash means there is no figure: no purchase on record (or only ones that cost
    nothing), none listed, or prices not shown right now.
  - **How Paid each and the return are worked out**: for an item you hold 40 of, the site takes your purchases of it,
    newest first, until 40 are covered; older purchases were sold or used and don't count. Paid each is what those
    purchases cost divided by how many they cover. The return counts only those bought items: each sold at today's
    lowest price, less the auction house's cut, less what it cost. Deposits aren't counted. If you hold 40 but bought only
    10, the return is on the 10 and the worth is on all 40.
  - **Items with no name**: an item the bot hasn't named yet reads *An item the bot can't name yet*. The bot asks
    Blizzard for names once an hour (only the item's id is sent, never who holds it), so the name usually shows within the
    hour; a few items Blizzard publishes nothing for keep that line.
  - **While prices aren't shown** (no auction house picked, or the last prices more than a day old) the view still lists
    how many you hold and what you paid, with no price, worth, return or net worth, and the page's status line says why.
  - **On your watch list**: an item on your list that you hold gets a second line: *You hold 40 · Paid each 10s* and the
    return, or *You hold 2 · Worth 97g 99s 96c* when nothing bought is on record. The guild's list never shows anyone's
    holdings.
  - **Read it again with one press** (Chrome and Edge): tick **Remember this file on this computer** and, after the
    next pick, **Read my TSM file** reads the same file again; the browser may ask your permission first. **Pick a
    different file** chooses another. Only this browser on this computer keeps where the file is; the site never learns it.
    If the file was moved or the permission withdrawn, the box clears and the button opens the picker, on that press or
    the next. Firefox and Safari can't do this, so there the box isn't shown and the button always opens the picker.
  - **Who sees it, and what the site keeps**: only you. No officer, not the owner and nobody else sees your holdings,
    on the site, in Discord or through the bot's tools, and the bot's background Claude jobs' file-reading tools are denied them.
    The site keeps your last read only, as numbers, replaced whole by your next read; it is not in the guild's records
    and never written to a log. **Remove my holdings** deletes it, after a confirm (*"The site forgets what you hold and
    what you paid. You can read your TSM file again once a minute has passed since your last try."*), and forgets the remembered file.
    It is also deleted when you leave the server or your record is removed.
- **How long prices are kept**: the bot keeps every change of every item's lowest price and how many are listed — not
  only watched items — for 90 days; after that one lowest and one highest price per item per day, up to a year; nothing
  older. The record belongs to the auction house, so a guild whose owner picks another house starts that house's record
  (*"The bot hasn't kept any prices for this auction house yet."* until its first read). Turning prices off deletes
  nothing.
- **Rank** is the member's, not a character's: it lives on your main, every alt reads *alt*, and switching mains moves
  it to the new main. Only officers set it (`/roster rank`, `/roster char`, the Members page) — never your own (the
  owner aside), never on an alt, and never to *alt*: the ranks to give are trial, raider, core, social and pug. Once
  the guild is linked to the armory and its roster read, the in-game rank replaces trial, raider, core and social for
  seats and loot (§8); only pug still counts, and the Members page greys **Rank…** for everyone else.
- **Extra roles**: your role follows your spec and your offspec counts as flex; `/me char action:Flex` (or the Me
  page's *Flex* column in Edit) picks roles a character could also play — only the roles its spec and offspec don't
  already give — and telling the bot does too ("I can also tank on Xanthe", "no extra roles on Jonny").
- **Absences**: `/me absent list` shows yours with a **Clear** button on each (they survive a bot restart); a Clear,
  `/me absent clear` and **I'm back** on the absences card all open the same screen: pick the absence, see which
  sheets re-open for you (a seat it handed back stays handed back), press *I'm back*. The Me page's **My raids and absences** list
  has yours between the raids around them, with **Add an absence** on top, **Change absence…** and **I'm back** on each,
  and **I'm back** prints the same sentences first. Members also get an **Absences** page in Me, after Events: their own absences
  as the same month **Calendar** (bars named by the reason, the raid nights in teal) or a **List** whose **⋮** has
  **Change absence…** and **I'm back**; **Add an absence**, a day or a bar opens the same window as the Me page, and a
  change shows its sentences first. A bar's window also has **I'm back**, or **Remove absence** for an officer, until the
  absence is over.
- **Away for a while**: press *I'll be away* on the card in the absences channel, or `/me absent add`, or the Me
  page. Nothing is typed: pick the **first day** (Today, Tomorrow, then the days after — *Later than this…* picks a
  week further out; on the site, a date picker) and **how long** (1 day up to 4 months — the same list everywhere),
  with an optional reason (up to 200 characters) only you and the officers see. A confirm
  screen shows the days in words and which live sheets it touches before anything is saved; on the site that is the
  **Record an absence** window, where the bot's sentences sit above **Add the absence** (*"Your absence on Tue 9 Dec
  is recorded. The sheet for Barrow Deeps on Tue 9 Dec is answered No thanks. Press I'm back if your plans change."*). Each event is named once — an evening of several raids by its raids, or *the Hyjal Summit event* when that is long — and with more than three events in those days the bot counts them (*"The sheets for four other events that day are answered No thanks."*), always naming a seat that is released. *I'm back* previews the same way. Days that overlap an absence already on file are refused with that absence named ("already away
  Tue 9 Dec → Thu 11 Dec (recorded by Kessa) — clear that one first (I'm back), or pick days outside it"). Sheets on those days
  get *No thanks* for you, and if you were already rostered the seat is released (your confirmation card in your DMs is
  edited to say so — no new DM) and the bench is asked; the reply names the sheets it touched (on the Me page and over MCP too). Officers record one for
  someone else with `/roster absent` and a member picker, same screens. Your own absence writes you no "seat released"
  notice (you did it); when an officer records it for you, your Me page and `/me view` say your seat was released
  because you're marked away.
- **See everything the bot has on you**: `/me view` (your inbox first — open asks and unread notices, with **Mark
  notices read** — then characters, rosters, absences, your attendance, your last ten awards and how many items are on
  your wishlist) or the *View my characters* button.
- **Attendance**: *"5 of 6 in the last 30 days"* in `/me view`, and the Me page's **Attendance** card lists each raid —
  day, raid, the character's spec icon and what happened (rostered, benched, away, can't make it, no thanks, no
  answer). It counts finished raids only, over the window your loot policy uses (30 days unless the guild changed it):
  a raid counts when you were one of its regulars or joined it, and a day you marked away **before the raid started** is
  shown but never counted (an absence added after a raid you missed doesn't take the miss away).
  Every character of yours counts toward the same number. Rostered and benched both count here; for **loot** only
  raids you were rostered on — and on a regular raid confirmed — count, and attendance counts in loot scores only once
  the guild has three finished raids in the window (until then it is neutral for everyone). A one-off event counts only
  for those who joined it. Before the first raid ends it reads *"not tracked yet — counts from the first raid that ends"*.
  Officers see each member's sentence under their name on the Members page (*attended 5 of 6 in the last 30 days*),
  and once the guild has three finished raids in the window the lock prefers better attendance too — someone
  with no finished raid yet is treated as full attendance, never held back for being new.
- **DMs on or off**: `/me dms on|off`, the switch on the Me page, or "turn my DMs off". The bot says it in one sentence
  everywhere: *"With DMs off, Confirm and fill asks wait on your Me page and the sheet."*
- **Wishlist**: `/me wishlist` — per character, up to 10 items in the order you want them, main spec or offspec, a
  note; the Me page's Wishlist card is the place for long lists and re-ordering (§9). **My loot** on the Me page shows
  what your characters received.
- All `/me` commands also work in a DM with the bot.
- **Or just tell the bot.** DM it or @mention it: "I'll be away Nov 1–3", "back early, clear my absence",
  "make Xanthe my main", "change Xanthe to Holy" (or "change me from Shadow to Holy": when only one of your characters
  fits, the bot names it itself instead of asking which), "add my alt Jonny, Mage Frost", "add Jonny as my main",
  "plan my main as a Holy Priest" (a planned character, no name yet; saying it again replaces the plan and keeps
  its rank and roster placement), "delete my alt Jonny", "I can also tank on Xanthe", "bench me for tonight",
  "I can't make tonight" (a callout like `/raid out`; "… — work trip" adds a note only the officers see), "I confirm for
  tonight" (also answers a fill ask the bot DMed you), "turn my DMs off", "put the Robe of Tests on my wishlist as #2
  for offspec", "take the wand off Jonny's wishlist", and in a DM only "convert guide from Name#1234 to Other#5678" with
  your RestedXP import string attached as a .txt file (your own guide for your own other account, §2a *Leveling guide*;
  it answers with the file at once, no Apply). For the rest it shows what it will change and waits for
  your **Apply** — only you (or an officer) can press it. Plain text only ever changes *your own* record: a
  request about someone else is refused with who can do it, and the rest of what you asked still applies.
  Ranks are officers' (see §8c for who may do what, and where).

## 3a. Applying to join

Press **Apply to Join** on the registration card, or run `/apply` (also in a DM with the bot). It is one private
message that moves forward screen by screen; nothing is sent until you press **Submit**, and closing it changes
nothing.

1. **Class, main spec and an optional offspec** — the same picker as registering. The guild's recruitment note (e.g.
   "Looking for healers") is shown here.
2. **Your character's first and last name** (2–12 letters each) and an optional logs or armory link. If the guild
   has no questions of its own, this form also has an optional *Anything else?* box.
3. **The raid schedules you can make** — pick every one that fits (or none) from the guild's active schedules, e.g.
   "Barrow Deeps · Tuesdays and Thursdays 7:30 PM". Skipped when the guild has no schedules yet.
4. **The officers' questions** — the guild's own list (the owner edits it, §8), five per form. With more than five,
   a *Next questions (2 of 3)* button leads to the next form. Required questions must be answered; each answer
   holds up to 1000 characters. A refused answer says what is missing and **Fix this** reopens that form with
   everything you typed kept.
5. **Review** — every answer on one screen (long ones shortened for the screen only). *Change a step* goes back to
   any step and returns here; **Submit** sends it; **Cancel** drops it.

When applications are closed, `/apply` and the button say so instead of opening. You can have one open application
at a time; *View my characters* on the card tells you it is waiting.

**Your own application comes first.** While it is open, `/register`, *Apply to Join*, `/me view` and the Me page say
*"Your application for Kessa Dawnfire is waiting for an officer"* — even if applications have closed since (you are
never told "isn't taking applications" about one you already sent). Once decided, the Me page and `/me view` show the
decision, its date (and the note, if any) — never which officer decided; you also get the decision by DM, since you
were waiting on it. Officers see who decided on the Applications page.

**Officers** get a review card in the applications channel: the full character name, class and spec icons, the logs
link, the schedules the applicant can make in words, and every answer as its own line. When the same person applied
before, the card says so first: *"Applied before: declined 12 Mar by Jonny — full on healers"*. A very long
application is shortened on the card with "…", and its last line points to the site's **Applications** page (officers),
which shows every answer in full, the earlier verdicts, and Accept / Decline with the same sentences as the card.
**Accept** registers the character as the applicant's main, rank trial, already confirmed, and gives them the guild's
**member role** (the first one in the recruitment settings) when the bot has Manage Roles and the role sits below the
bot's own — otherwise the verdict says it couldn't and you add it by hand; **Decline** turns them down. A second
decision on the same application is refused with who made the first (*"Jonny already declined it on Tue 12 Mar 8:02
PM."*); the note to the applicant holds up to 400 characters. Both open the same small screen first: one sentence saying exactly what happens to the applicant, then
**Accept** (or **Decline**), **Accept with a note** (or **Decline with a note**: a box for a note that goes into their DM) and **Back**. Nothing is
written before that press. Either way the applicant gets a DM, the card updates to show the decision, and the ops
channel logs it. The same decision is on `/roster applicant`, in plain text ("accept Nyx", "decline nyxie: we're full on
healers" — officers by default, and the note goes to the applicant) and over MCP (`decide_application`), all through
the same code. A newcomer who tells the bot to register a character is refused with *"New here? Apply first"* and
gets the **Apply to Join** button on that reply. A declined applicant is never
removed from the Discord server; they can stay and apply again later.

## 3b. Guild guides

The guild's own leveling guides, for every member (WoW: Forever only, like the *Leveling guide* tool of §2a). Someone in
the guild builds a route with their own tools and exports it from RestedXP as an import string; they upload it once, and
every member gets that guide **locked to** their own BattleTag, so the addon on their account imports it like a guide
they bought. Each upload is a **version**, named by its faction — Alliance, Horde or Both factions — and when it was
uploaded (*Horde · Mon 9 Nov 3:00 PM*); there are no guide names to type. The **latest** of a faction is its newest
version that is not withdrawn. Every upload is kept.

**No BattleTag is kept.** The uploader's BattleTag unlocks the string once and is dropped; the bot keeps only the
unlocked guide, and locks it to each requester's BattleTag when they ask. Neither BattleTag is written down, logged, or put
in an ops line, and the bot never asks for one in chat: you type yours only in a private pop-up or on the Me page.

In Discord (every reply is private to you):

- `/guide list` — each faction's latest and up to four older versions, with who uploaded them, and the Me page's link.
- `/guide get` — pick the faction, then the version (latest first; withdrawn ones aren't offered), then type your
  BattleTag in the pop-up. The bot DMs you the guide as a **.txt** file: *"Your guild guide (Horde · Mon 9 Nov 3:00 PM),
  locked to Name#1234: import the attached string with RestedXP. Download the file and copy all of it. Discord's preview shows only the start."* You asked for it, so this DM is one you act on. If your
  DMs are closed to the bot, the file comes on the private reply instead. If Discord won't carry the file (too big for
  the server, or refused for another reason), the bot says *"Discord won't take this file, so get it on the
  Leveling guide page"* with the link. The file is named for the guild's day of the upload. Nothing is written and no ops
  line is posted.
- `/guide upload file: faction:` — attach the import string saved as a text file and pick the faction (a **.txt**, or the
  file as the guide tools save it, with no ending at all). The bot checks
  that you belong to the guild and that the file is text of a sensible size before it reads it, then asks in a pop-up
  for the BattleTag the string was issued to, reads the file, and shows what happens: *"This becomes the latest Horde
  guide for <guild>. Nobody gets a DM. An officer can withdraw it."* Under it, a small line: *Upload only a guide the guild
  made itself, never one bought from RestedXP.* **Upload** keeps it (*Uploaded: Horde · …*) and the
  ops channel gets one line. A wrong BattleTag answers *That BattleTag doesn't unlock this guide*.
- `/guide withdraw` / `/guide restore` (officers, checked on every press) — pick a version, read what happens (*"The
  Horde guide of Mon 9 Nov 3:00 PM is withdrawn and Quill gets a notice. Members get the one from Sun 8 Nov 12:00 PM as
  the latest. You can restore it."*), confirm. The uploader sees the withdrawal as a notice on their Me page, never a DM
  (none when they withdrew their own, and none when they no longer have a record here — the sentence then just says the
  guide *is withdrawn*). One ops line each.

On the site, the **Leveling guide** page starts with two cards. **Guild guides** lists each faction's versions (when, who
uploaded it, a *Latest* badge, how many guides it holds); type your BattleTag once in the field at the top (it is kept
for this visit only) and press **Get it for my BattleTag** on any version: the file downloads. Officers also see
withdrawn versions, dimmed with who withdrew them and when, and each row's **⋮** has **Withdraw…** or **Restore…** with
the same sentences as Discord; an officer can still download a withdrawn version there. **Upload a guild guide** takes the
import string (paste it, or pick the .txt file), the BattleTag it was issued to and the faction, shows the same sentence
above **Upload**, and the list updates for everyone at once. With no upload yet the card says *No guild guide yet. Upload
one below.*

Limits: five uploads per member a day (the guild's day); an import string past the tool's size is refused as too big; a
guide that unlocks to more than 12 MB of text answers *"That guide is bigger than any leveling guide. Upload the guild's
guide alone."*; the whole library holds at most 200 MB of guides, withdrawn ones included, and past that every upload
answers *"The guild guide library is full, so nothing more can be uploaded. Ask an officer."* — nobody can delete a
version from Discord or the site, so an officer has to have old ones removed by whoever runs the bot;
two guides being locked at once is the most (*Other guides are being locked right now. Try again in a minute.*). Upload
only guides the guild made itself (the Me page's upload card says so); every version shows who uploaded it, and an officer
withdraws one that isn't the guild's. Plain text
can't upload, get, withdraw or restore a guild guide (a BattleTag and an import string never reach the model); ask the bot
*"is there a Horde guide?"* and it answers with each faction's latest and where to get it. Over MCP (§8b) the owner's
tools list the library and withdraw or restore a version; they never upload or get one.

## 4. Raids, events and the signup cycle

A **raid** is an instance and its rules: size, lockout, expected duration, its **minimums** (the fewest tanks,
healers, or of a class an event's raid takes — §1a). When it runs — its **slots** — and **an event's week** (when a sheet opens,
locks and must be confirmed by) belong to each of its schedules, below. At launch: **Barrow Deeps**
(10-player, 3-day lockout guess), **Hyjal Summit** (20-player, weekly), **Onyxia's Lair** (40-player,
5-day like Classic). Each raid has a **first opens at** (seeded 9 Dec 2026, 3:00 PM PST for all three); no
sheet opens before it. Officers set all of this — a raid's rules and its schedules — with `/gm config raid`, on the
Raids and Schedules pages, in plain text (`raid_set`, `schedule_set`) or over MCP. Every event is built from its own sheet; a schedule that repeats also has **regulars** (below) — the
people expected each week — but nobody's answer is ever filled in for them.

A **slot** is a weekly event time in the guild's timezone (US Pacific), e.g. Tue 7:30 PM (on the site and in Discord you pick the weekday and time; nothing is typed). A raid can have
several. One **event** = one slot occurrence = one sheet. An event is **open**, then **locked**, then **done**
(or **cancelled**). Members never keep standing availability; they answer each sheet.

**Raid level.** A character must have reached the game's top level (60 on WoW: Forever) to play an event. The level is
what the armory last read: a linked character's own check, else the guild's roster in the armory under the same name. A
character the armory shows below it is never offered for an event: not in the sheet's character picker, the Events
page's answer boxes and *Answer for someone*, a choice of times, a role switch, a fill ask or Auto-fill. Your own Join on
it is refused (*"Nyx is below level 60, so it can't join an event yet."*); **No thanks** still works. An officer may still
record it or drag it onto the board, and the bot adds *"… is below level 60, so auto-fill never places them."* A
character whose level nobody has read counts as able to raid.

**Schedules** say *when* a raid is played; the raid itself keeps what it is (size, minimums, lockout, weights, split
policy) and has no event times of its own. Each schedule has a name and an **id** that no other schedule of the guild has
— two raids can't both have a *tuesday*. A guild whose raid had event times of its own before keeps them as an ordinary
schedule named *Raid nights* (its id from the raid's name, e.g. *barrow-deeps*), and its regulars stay on it; the ops
channel gets one line at the next start naming each such schedule (*"Each schedule now stands on its own instead of under
one raid, and its regulars came with it: Barrow Deeps · Raid nights."*). A raid can have several schedules. Each
schedule holds its own **sheet timing** in full: when its sheet opens, nudges, locks and asks to confirm, how long
fill asks wait, autofill and the DM on open. A new schedule starts from the game's suggestion for its raid (a schedule
opened by an officer from the one-off values below); setting one of them back to the default gives it the suggestion again. The
raid's own settings no longer hold timing: change it on the schedule. A guild that set timing on a raid before has it
on that raid's schedules from its next start, and the ops channel gets one line saying where each value went and which
ones no schedule took. Moving a schedule's opening or lock past its
reminder moves the reminder back to halfway between them. Weights and split policy stay the raid's unless the
schedule sets its own. Three kinds:
- **Weekly nights** — event times like "Saturdays 8:00 PM". A Tuesday main night and a Saturday alt
  night of the same raid, each with its own lock time.
- **Days of each lockout** — "Day 1 of each 3-day lockout, 8:00 PM": day 1 is the day the lockout resets, counted
  from the raid's first opening every `lockout_days`, so a 3- or 5-day reset is followed exactly (and daylight saving
  never moves the wall-clock time; a time the clocks skip that night moves past the gap).
- **Opened by an officer** — never opens by itself. `/raid open` → *One-off event* offers it (*Pick a time for <its name>*; an unnamed one reads *On demand — pick a time*); the event gets the schedule's settings. (The site's **New event** page makes
  one-offs; a schedule opened by an officer opens from Discord, plain text or MCP.)
Each schedule also says how many **rosters** an event expects (1–4). With 2, the sheet advertises 2 × the raid's size
(20 seats for a 10-player raid), the health check and the fill engine measure against two rosters, and the lock builds
two. The board on the Events page shows every roster the event expects before the lock (a 10-player ×2 event has 20
places, *Roster 1* and *Roster 2*), and *Rosters* reads *2 of 10*. A lock that fills builds the second roster as soon
as more people joined than one roster holds, even when the tanks or healers who joined only cover one: the missing
seats stay open and are filled like any short seat. Everyone who joined for the short role gets a place before one of
its seats is left empty. Someone pinned out or kept on the bench never counts as cover, so a short role doesn't
stop the lock: the rosters are built and the empty seats wait to be filled. That holds when the same few players who
can switch between tanking and healing are needed as both at once too: they take one role each and the rest waits.
With one roster's worth of joiners or fewer it builds a second
roster only when the tanks and healers allow two. The lock never builds more rosters than the event expects: more
joiners than its seats are leftovers, and an officer raises its rosters in **Edit event** to make another, or turns on
the event's **Add rosters when more people join than fit**. A
schedule can be **paused** (nothing opens from it). The bot finds a schedule's event by the schedule and the start it
was opened for, never by its key, so two schedules starting at the same minute are two events, and a start whose event is
already open, finished or cancelled never gets a second sheet — also after the guild's timezone changes. A schedule
that names a raid the game no longer has opens no events at all, not even the raids it still has. Until it is changed or
removed, the ops feed says so once an hour, naming the schedule and the raid; both are done on the Schedules page.

**A schedule's event or a one-off.** Every event is one or the other, and nobody sets it by hand — it follows the schedule's kind:
- **A schedule's event** — weekly nights and days of each lockout. Opens by itself on its
  week, has **regulars**, and its lock weighs being a regular (below). Confirmations off by default, like every one-off.
- **One-off** — the event of a schedule opened by an officer, or an event with no schedule at a time an officer picks (*One-off event* › *Pick my own day and time* in `/raid open`, **New event** on the site, or plain text / MCP with a time that is none of the
  raid's upcoming events).
  It takes the raid's size, comp, lockout and length but none of its schedules' timing — its own lighter defaults: no
  reminder, no DM on open, **no confirmations** (Join is the commitment; *Can't make it* frees your seat), locks
  **2 h** before, fill asks wait **1 h**, and seats go **first come, first rostered** (the joiners in the order they
  first pressed Join take the seats — pressing Join again, switching character or saying yes to an officer's ask keeps
  your place; Bench or No thanks and then Join again puts you at the back — except that a seat still needed for a tank or healer minimum is kept for the first later joiner who plays
  that role, and a tank or healer who joins once that role's minimum is met waits until everyone else who joined has
  a seat, then takes what is left in the order they joined). An officer's *Bench* pin (or a comp-policy *always bench*) takes that joiner out of the line, so the
  next joiner gets the seat; a comp-policy *never bench* name keeps a seat even if they joined late. Nobody is expected on a one-off sheet, so there's no "No answer" list and nobody is reminded. Opening a
  one-off at the minute of one already open points at that event instead of making a second. For a schedule opened by an officer the Schedules page's editor hides the fields that mean nothing there (sheet opens, reminder, DM
  on open); every timing field shows the schedule's own value, and a new one starts from *the default for a schedule
  opened by an officer*. An officer opens its event with `/raid open` in Discord, in plain text or over MCP; the site's New event page opens one-offs and schedules' nights. Officers can change any of them per schedule, including **confirmations**
  (on/off) and the **Priority** weights — on the Schedules page, in plain text, over MCP, or in `/gm config raid`
  (*Schedules* › a schedule › *Change* › the four switches: Signup Reminder, Ask everyone rostered to confirm, Who fills open seats and
  DM the regulars when the sheet opens, each picked there).

**More raids the same night (later raids).** A schedule (Schedules page › the editor's *Lineup*; in Discord `/gm config raid` ›
*Schedules* › a schedule › *Change* › *Lineup*, where each later raid's start reads *1 h 30 min after the first*; plain text `<schedule>.follow = barrow_deeps x2`) or a one-off (the lineup on the site's **New
event** page; plain text *"set up a one-off Hyjal raid for 6:30 on Dec 10 with
10-man Barrow Deeps splits afterwards"*) names a later raid: another raid with its own rosters per event, starting when the
one before it ends (that raid's length: a 6:30 PM Hyjal Summit of 3 hours is followed at 9:30 PM, and a Barrow Deeps of
2½ hours after it at midnight). An event holds up to four raids, all from one signup: the first raid and up to three
later raids, in order (a fifth is refused: *"An event holds at most 4 raids."*). Each is another raid, never one twice in an
event, and each starts after the one before it (*"Each raid starts after the one before it."*). A schedule of three or four raids is made on the
site's Schedules page (its editor is the lineup builder) or over MCP (`schedule_set` with `fields = {lineup: [{raid,
rosters}, …]}`, the first raid first) or in Discord (`/gm config raid` › *Schedules* › *Change* › *Lineup*, up to four raids); plain text sets the second raid only. The site's **New event** page and the Schedules page's editor take the
whole lineup, up to four raids, and at four they say *"An event holds at most 4 raids."* in place of the empty step; a
schedule's Save there, and in Discord, writes the whole lineup. Editing a schedule in plain text changes only the first raid and
the second raid; the raids after them stay as they are, and clearing the second raid moves the third up into its place. Two events at the same time each keep their
own later raids. A schedule never opens a night on which a later raid would start before that raid first opens: the
schedule's next events skip it. A one-off Open on such a night says so before you press (*"Barrow Deeps first opens Wed 9
Dec 3:00 PM, after this event starts."*) and still opens. The first raid's sheet is the night's sheet (*Hyjal Summit, then
Barrow Deeps ×2, then Onyxia's Lair*, with each later start); a later raid has no sheet and no answers of its own — they
follow the first raid's, and answering it directly says *"Answer on the Hyjal Summit sheet. It covers the whole night."* Each
later raid's health shows on the first raid's card as one line (*Later raid Barrow Deeps short*, with the role icon and a
number). The Events page shows them as one event, *Hyjal Summit, then Barrow Deeps*: one Signups section (the
first raid's sheet answers for the evening) and, on the Board, a button per raid.
The first raid's lock locks every raid of the event, in order: each later raid prefers the people rostered on the raids before
it (most of all those who played every raid so far), so the 10s are the 20 split in two and bench joiners only cover
gaps (a tank or healer the 20 can't give twice); first come applies to the first raid only. A later raid short of a tank still
locks with whoever can play. One whose roster can't be built stays open with the reason, the later raids after it wait,
and the bot tries it again (after 15 minutes, like any failed lock), then carries on down the lineup. A later raid can't be
locked on its own while a raid before it is open (*"Lock Hyjal Summit Thu 10 Dec 6:30 PM first. Its lock builds every
raid of the event."*), and it never asks anyone to confirm: the first raid's Confirm covers the night, and a *Can't make it* on
the first raid frees every seat of the night, however it comes (the Confirm card, the Me page, `/raid out`, an absence, an
expired confirm). Its lock cards, board, fill asks and loot councils are its own (*Barrow Deeps · after Hyjal Summit*);
a fill ask on it is a DM like any other.
Leaving after a raid (*Leaving after Hyjal Summit…* on the Me page, or `/raid out` picking a later raid) frees only that
later raid's place and your other seats stay (*"You're leaving after Hyjal Summit, so you're out of Barrow Deeps."*).
An officer taking someone off a later raid (its board, or their answer set to No thanks there) is the same: they leave
that raid, keep their other seats and stay off it when the first raid's answers change. *I'm staying* on the Me
page undoes it (*"Noted: you're staying … A freed seat can come back to you through Fill."*): the place you left may
already be filled, and nobody puts you back by hand. A *Can't make it* on the first raid says the later raids' places go too
(*"Your Barrow Deeps place goes too."*). Once a later raid has started and its loot council is open, the companion's
drops go there, even while the council before it is still open; until then the earlier council takes them. Cancelling
any raid of the event cancels the whole event in the same press, its sheet and every later raid (*"Both raids of this
event are cancelled."*). Once the first raid has finished, a cancel takes only the raids still to play — pressed on
any raid of the event, the finished one too (the Events page's **Cancel event**, its card in Discord, plain text, MCP):
the finished raid stays done, and no line goes to the thread on the sheet — the sheet and its thread belong to the
first raid — so the cancel screen has no *Tell the members?* choice then (*"The Barrow Deeps raid of this event is
cancelled."*). The event then moves from *Open* to *History* as finished. Such an event can't be unlocked (*"This
event's first raid has ended, so its roster can't be unlocked, only cancelled."*), and Edit event is gone. A cancelled event is never reopened. If the bot restarts while an event is opening,
the next minute adds the later raids that didn't open yet, once, with no second sheet. Discord's `/raid open` sets a
one-off's later raids; its schedule wizards show a schedule's later raids but don't set them — the site, plain text and MCP do. On the site's schedule editor the
*Lineup* is the lineup builder: up to three later raids, each with its rosters (1–4) and its start, in 15-minute steps
after the raid before it (by default when it ends); saving the schedule sends the whole lineup. Plain text
lists them in one line (*"open Hyjal Thursday 6:30 PM with barrow deeps x2, onyxia"*), and MCP's `open_run` takes
`lineup`.

**Regulars** (recurring schedules only). Officers keep, per recurring schedule, a list of **regulars**: one member and
the one character they raid on there. Regulars are the people the bot *expects* on every sheet of that schedule:
- **Nothing is answered for them.** A regular starts every sheet unanswered like everyone else and presses Join, Bench
  or No thanks. Anyone with a recorded absence covering the day — regular or not — is marked away (No thanks, the
  *Away* row) automatically: when the sheet opens, and on a sheet already open when the absence is recorded; clearing
  the absence puts them back to unanswered.
- **Officers see who hasn't answered**: an event's Signups on the Events page has a *No answer yet* tab with its count and the
  names (grouped by class, one per line, spec icon + character). Anyone whose characters are all below the raid level
  (60) is left out. A member whose main is below it is listed on a character of theirs that can raid. A character
  whose level the bot hasn't read stays listed. Once the guild's in-game roster is read, the tab lists **Raiders** first, then
  **Non-raiders and guests**. A raider has a linked character in the guild at the rank Config › Settings › **Raiders**
  names, or above it (*Rank 3 and above* until the owner changes it), or is marked **Always a raider** (§8). The officer
  health card's **No answer** names them; MCP `get_run` and an officer's `/ask` carry the same list. The list is
  officer-only: a member's `/ask` gets the count of who hasn't answered, never the names (nor the names of who could
  cover a short role but hasn't signed).
- **The reminder** (the nudge DM) goes to the regulars who haven't answered, only on a schedule or event whose
  *Signup Reminder* is on (it starts off). While a schedule has no regulars yet, every main still in the Discord server
  counts as expected.
- **At lock** being a regular on your regular character is a seat weight (`regular`, 4 by default — more than one rank
  step): between equals the regular sits, but a much better fit for the comp can still win a seat. A regular who agreed
  to an officer's ask to bring an alt (or play an offspec) keeps that weight, and the main weight, on what they were
  asked to bring. A non-regular's Join
  stays a Join; they are rostered after regulars and are the first asked when a seat frees.
- **Fill seats…** asks the bench first, then the regulars who haven't answered, then other members (each ask says how
  it reaches them — *from the bench* / *a regular, no answer yet* / *not a regular* / *extra role* / *offspec* /
  *on an alt*, the same words on the site, the Discord screens and the health card's "who could cover"; on a one-off
  event or a schedule with no regulars yet, where everyone counts, it says *no answer yet* — nobody is called a regular there). The DM says only what the bot
  knows: "you haven't answered the sheet" — never that you're free that night. See *Suggestions* below for short tanks and
  healers.
- **Regulars coverage** (no event needed): per schedule that repeats, the regulars' role counts against the tank and healer
  minimums (role icon and *count/minimum*, red when short), coloured **green** (the regulars' own characters cover the
  minimums with a spare in each), **amber** (exactly the minimum with no spare — one absence leaves it short, e.g.
  tanks 2/2 — or covered only with offspecs, a declared flex role or alts; the card says which, and who could cover) or
  **red** (they can't field the minimum — the card names members who play the missing role, best rank first, to
  recruit). Beside it a **4-week forecast**: for each upcoming
  event in the next four weeks (counted from the raid's first opening until then) the regulars minus recorded absences, e.g. "Tue 15 Dec: short
  1 tank, 1 healer (Thorn, Ona away)" — the hole shows a week ahead instead of at reminder time. These numbers show
  on the Schedules page's *Regulars* section (*Regulars are short*: role icon and number; *Next four weeks*: a line per
  short night — role icon and a number per short role, who is away on hover, **Open this event early**), in an officer's `/roster overview` (*Regulars*), on each raid's analytics card (one
  line per schedule: a 🟢/🟠/🔴 dot, role icons with counts, ⚠ when short, regulars / seats, then a line per short event)
  and in an officer's `/ask` about readiness.
- Officers edit regulars on the Schedules page (a schedule's *Regulars*: **Add a member** by search, then the character
  when they have several; the regulars one per line, each with a **Remove** that shows the bot's box first), with `/roster add`,
  `/roster remove` and `/roster members` (pick the schedule, then the member, then the character), in plain text ("make
  Ana a Tuesday Barrow Deeps regular with Anabelle") or MCP `set_regular`. One character per member per schedule; the
  same character on two schedules of one raid is allowed with a warning (one lockout). A test puppet is never a
  regular — a test event treats every puppet as one. Removing a schedule never strips its regulars silently: the Schedules
  page lists them to clear. Removing a regular (× on the site, `/roster remove`) and clearing a removed schedule's one
  both ask first with the same sentences — *"Bramble is no longer a regular of Raid nights. They keep their answer on
  the open event. You can add them again."* (the middle sentence only while the schedule has an event open) — and if
  the member's record changed since the page loaded, nothing is written and the page asks you to reload.
- The **Members** page shows each member as **Member** or **Guest** with their in-game rank, which weighs on seating once
  the guild's armory roster is read (§8; before that, the rank officers set with **Rank…** or `/roster rank` does); under
  each character, *regular of …* (the schedules it is a regular of); officers change regulars on the Schedules page.
- **Members** see *My regular raids* on the Me page and *Regular on* in `/me view`; **Step down** (either place)
  takes you off a schedule's regulars. Becoming a regular is an officer's call — ask one.

**Suggestions: covering a short tank or healer seat.** When an event's tank or healer minimum is short, the bot works out
who could cover it — and **sends nothing until an officer presses Ask**. It never changes anyone's spec on its own.
- **Who counts.** Before lock: who joined, plus (on a schedule with regulars) the regulars who haven't
  answered and aren't away — they are expected anyway, so the suggestions go beyond them — plus anyone already asked and
  not yet answered. After lock: who is rostered.
- **Cheapest first**, each with a reason written by the bot (e.g. "short 1 healer · Ana can also play Holy · DPS
  stays 6"): someone on **Bench** who plays the role or a joiner's **declared flex role** (`/me char` ›
  *Extra roles*) · a joiner's **offspec** or a **regular who hasn't answered** · an **alt** of the role (never one already
  rostered on this raid in the same lockout) · a **member who isn't a regular**. When every seat is already taken,
  switches by people coming go first — a new healer would only push a DPS to the bench at lock. A switch that would
  drop the role someone leaves under its minimum is offered only tied to someone covering it, and both must say yes:
  the first yes changes nothing until the other answers; the second yes makes both changes; a no (or silence, or the
  lock arriving first) from either closes the other: its DM card is edited to "never mind" (never a new DM); when
  the second yes comes, the first one's card is edited to say it's on. Nobody is suggested for two seats (the
  *Suggest* screen refuses picking one person for two), and the bot never takes the one person a later seat can't do
  without. Test puppets are never suggested or asked on a real event.
- **Two alternates** per short seat, so you can ask someone else without typing a name, and a **Still short if all say
  yes** line ("nothing", or what to recruit).
- **Where.** The officer **health card** gets a *Suggested* block (up to three seats; one member per line, the spec
  icon they'd play and the character) with **Ask** (sends what the card shows — only those seats: when more are short
  the card says *+N more* and Ask leaves them alone) and **Suggest** (every seat with its alternates in a select, then
  *Send*). The block, the regulars who haven't answered and the buttons are for
  officers: a member who runs `/raid health` sees the counts, what is short and the missing buffs only. On a schedule with
  regulars the health card is posted **as soon as the sheet opens** when the regulars (minus anyone away) can't cover a
  minimum — an early warning — and posted again, rebuilt, at reminder time. On the site, the card's **Suggest…**
  button (the Discord card's word) opens the same list (pick the suggestion or an alternate per seat, then *Send*); its tooltip says how many
  seats are short and how many suggestions there are. `/raid fill` on an open
  event, plain text ("suggest fixes for Tuesday's event", then "send them") and MCP `fill_seats` give the same list.
- **A stale list is refused.** If the suggestions changed since you looked (someone joined, someone answered), *Ask*
  sends nothing and the list is redrawn as it is now — check it and press again.
- **What the member gets** (before lock): a DM — "Barrow Deeps <time> is short a healer. Could you come as Holy?"
  with **Yes, as Holy** / **No**. **Yes** changes their sign-up (Join, as that spec or character) and rosters nobody:
  the lock still builds the roster and now sees the agreed role. **No** frees the seat in the suggestions and the next
  alternate shows on the card. At most one ask per member before lock; unanswered asks close when the roster locks
  (pressing them afterwards says "That question closed when the roster locked"). After lock the bot may ask
  the same person again for a seat freed later — someone who said yes before lock and wasn't rostered is the first
  asked.
- **Someone asked can't come after all.** If a member you asked records an absence for that day, answers No thanks or
  calls out, their ask closes at once (the other half of a swap is told it's off), the seat shows short again and the
  card suggests someone else; a late yes on the old DM is not taken (they're told to clear the absence first).
- **The health card follows the sheet**: every answer, and an absence recorded or cleared, redraws it. Once the event
  locks it says *Locked* and points at the lock card — its *Suggested* block and **Ask** go (pressing an old Ask says
  the event has locked).
- **After lock** the bot's fill requests (step 6 below) use the same list. On every event — a schedule's or a one-off — it asks people for the
  same role on its own, but a **role swap** (a flex role, an offspec or an alt, with or without someone covering)
  waits for an officer: the lock card shows it under *Suggested* with **Ask** — while it waits, a seat freed later
  (a missed confirmation) still gets its same-role asks automatically. An officer's Ask after lock counts the asks
  still out (nobody is asked twice for one seat) and keeps the cap of 3 questions out at a time: what doesn't fit
  stays on the card ("1 more waits"). A **one-off** event works the same way: no swap goes out without an officer.

Timeline for each event (per-raid settings; defaults in brackets, Barrow Deeps opens 48 h before):

1. **Sheet opens** — `signup_lead_hours` [120 h] before the slot the bot posts the sheet in the signup
   channel: **Join** (I'm coming), **Tentative** (interested, not sure yet: the bot never rosters or asks you; an officer
   may place you, and the reply says so — press Join when you know), **Bench** (call me if a seat would stay empty), **No thanks** (⚑ after a name = called
   out after answering). With more than one character you pick which one. Anyone with a registered absence that day
   is listed under **Away** instead (names only, the first 15 then "+N"; reasons stay with officers): they aren't
   nudged or asked to fill, and pressing Join or Bench anyway takes them out of Away. A Join on a day you're away
   answers that sheet only: the receipt says *"joined for this event; your absence … still stands for the other sheets"*
   with an **I'm back** button for the whole absence. On a schedule with
   regulars, if the regulars minus anyone away can't cover a tank or healer minimum, the officer channel gets the
   health card with its *Suggested* block right away (an early warning; see *Suggestions* above). With `open_dm` on [off] everyone
   the sheet is for (the schedule's regulars, or every main while it has none) is also DMed when it opens. Officers can
   open a sheet early from the Events page, however far ahead the night is: each night under *Coming up* has **Open the
   sheet now** (greyed, with why, only when that night's event was cancelled or has ended), and **New event** (the page is `/events/new`) makes a one-off — see *New event*
   below. `/raid open` does the same in Discord: pick the raid,
   then **Next event: <time>**, **Another upcoming event** (the next three weeks, and each schedule's next three nights
   however far ahead) (each labelled with its schedule's name when there are several)
   or **One-off event** (each schedule an officer opens as *Pick a time for <its name>*, or *Pick my own day and time*: day, hour and minutes in
   15-minute steps from lists; nothing typed; more than three schedules opened by an officer come as one *Pick the
   schedule* select). **Another upcoming event** pages by week (*← Earlier week* / *Later week →*) when the raid has
   more upcoming events than one list holds.
   A schedule's night prints the same box as the Events page's **Open the sheet now**: how early the sheet opens,
   where it posts and when it still locks, with **Open the sheet** and Back. If the night changed while the box was
   open, the box is shown again for you to read before you press; a night already open, cancelled or ended says so
   instead. A one-off picked at exactly the minute of a schedule's upcoming event **is** that event: it opens as scheduled,
   with its regulars and confirmations, through that box. Any other one-off builds its lineup as on the New event page:
   add up to three later raids, each with its rosters and start, then **Review changes** shows *What this makes* (one
   signup sheet, seats, priority, confirmation, each raid's time) with **Locks** (2 or 24 hours before), the first
   raid's **Rosters** and **Lock by itself** (one list: *Lock by itself: On · Fill empty seats from people who joined: On*, *… Off*, or *Lock
   by itself: Off*); **Open the sheet** opens it, **Change** goes back to the lineup. On a daylight-saving night it
   says which time it used (2:30 AM on the spring-forward night becomes 3:30 AM; on the fall-back night the first 1:30
   AM is taken). With no signup channel set, the sheet is posted in the channel where you ran `/raid open` (from a DM it waits until
   one is set; `/raid sheet` posts it where you run it). A
   raid with no schedule yet says so and points at the Schedules page. On the Events page
   *Coming up* lists each active schedule's next three nights however far ahead, and every one of them opens with **Open
   the sheet now** (one press, then its box). The sheet goes up at once and stays until the event; its lock, reminder
   and confirm-by are counted from the event's start as usual, and the schedule never opens that night a second time.
   **The Events page** replaced the Rosters page: officers reach it from the top bar (**Events**), from New event's *Back
   to Events*, from Open the sheet, and from every Discord card's link to an event (a later raid's card
   opens its evening). An old Rosters address opens the Events page, and an old link to one night opens its event —
   or, when the event is gone, the bot's sentence that it is no longer on the list. On the left the list: **Open** (every live event, soonest first, its start and
   the raids it plays or the schedule it comes from), **Coming up** (each active schedule's next three nights with no
   sheet yet) and **History** (finished and cancelled events, newest first, 20 at a time; **Show older** adds the next
   20; confirmed and cancelled choices of times stand among them by their first time, each opening its plan page with
   its history). Each part's heading has its count and a line across the list; History's events are drawn dimmer, and a cancelled
   one's date is struck through. On a desktop the first open event is shown (else the first night coming up); on a phone the list comes first
   and an event opens under *Back to Events*. An event reads in sections. The header has its start, its state
   (*open for signup*, *locked*), **Edit event** (its start, its raids and its
   own settings, see *Moving an event, and its own sheet timing* below) and **Lock now** (open only) and **More** (below). **Details** has
   the lineup, its *Schedule* (the schedule's name, a link; *N/A* for a one-off), the event's own priority, *Lock
   Confirmation* (*Yes* or *No*), when the sheet opened, the *Reminder* (before the lock), when it locks (*An officer
   locks it.* when its Lock by itself is off), *Lock by itself* and, while it is *On*, *Fill empty seats from people who joined*, then *Add rosters
   when more people join than fit* (before the lock, §1a), *Who fills
   open seats* (before the lock: *The bot DMs players*, or *An officer*, who sends the
   asks) — *Ask everyone rostered to confirm*, *Reminder*, *Lock by itself*, *Fill empty seats from people who joined* and *Who fills open seats* each with the editor's **(?)**, the same
   sentence as in **Edit event** — *Confirm by* (when the rostered are asked to
   confirm) and the signup sheet (*Open in Discord*), with *In Discord* beside it: the officer card, the updates thread
   and the loot thread, those that exist. A locked event adds the confirmations (*Not sent yet. The bot sends them
   within a minute.* while they go out), each raid's open seats (*Open seats · Barrow Deeps* on an evening of several)
   and *Reminded* (when, and by whom). Before the lock it says *Who fills open seats: Paused by Jon* for a raid whose asks
   are paused; once locked, that raid's *Open seats* sentence says it (*The bot's fill requests are paused by Jon. 3
   seats are open.*), once. Any time it shows *Also on another event* (who joined another event that night) and *Away that day* (each with the reason
   recorded). The list says once which time zone every time on the page is in (*Times in Berlin.*), and a test event's
   page carries a *test event* chip beside its state. **Signups** has five tabs, each with its count — *Joined* (shown first), *Tentative*, *Bench*, *No thanks*, *No answer yet*
   — and a tab lists its names grouped by class (*No answer yet* in two parts, **Raiders** and **Non-raiders and guests**), a class per column under its icon as on the Discord sheet, one per
   line, each with its spec icon and the row **⋮** (the same on-behalf
   list the Test bench's cards have). When **Role switches** has a line for that member, their **⋮** offers it too,
   after *Join* and before *Bench*: the spec's icon with *Switch: Holy* (or *Answer for them: Holy*, *Ask: Holy*), and
   it opens the same box as that line's button. **Answer for someone** opens the bot's box with *Member* (someone with no answer yet),
   *Answer* (Join, Tentative, Bench or No thanks) and *Character* (a character and the spec it plays, *Tavi, Holy*); every pick
   shows the bot's sentences again, and **Record answer** writes. **Role switches** (only while a raid is short) and
   **Board** come next. The Board has a button per raid of the evening (*6:30 PM · Hyjal Summit*, *9:30 PM · Barrow
   Deeps*; none for a one-raid event), then *Rosters* (*1 of 20*), *Placed* (*18 of 18 joined*, or *16 of 18 joined and
   2 from the bench* when Bench answers are in the groups) and *Short* (the role
   icon and how many — what the raid lacks whoever is placed), then *Not placed* and under it *Bench* (the Bench answers
   no group holds, each with its count; *Bench* is left out when nobody is on it) beside the groups — *Roster 1*,
   *Roster 2* when the raid makes several — and under them *Auto-fill groups fills the open seats now as the lock would, from
   Not placed first, then the bench.* with **Undo my moves** (greyed until you have moved
   someone; its tooltip says so). Before the lock the board is what officers placed: nothing is worked out when the
   page opens, when someone answers or when a name is dragged. A drag (or a name's **⋮ › Move to…**, on a phone or a
   keyboard) moves at once, with no box. **Move to…** opens a list of the groups (each with its count, *4/5*; the
   name's own group greyed) and *Not placed*; a group opens its own short list — *An open seat* when it has room, then
   under *Swap with* one entry per person there (*Nyx*). It works with a tap, and with the arrow keys and Enter.
   The name you moved is dimmed where it was until the bot has written the move, then the board shows the bot's answer;
   nothing else on the page moves. A move the bot refuses (a full group, an event that locked meanwhile) leaves the name
   where it was and says why. Everyone in *Not placed* is still joined: the lock seats them where a seat is open, unless
   they are kept off — with more joiners than seats (or late joiners on a first-to-join event) some stay out. Dropping a name
   there, or pushing it there by a swap, only takes it out of its group. A Bench answer drags from *Bench* into a group
   the same way, and dropped back on *Not placed* or *Bench* returns to *Bench*. Keeping someone off the roster is their **⋮ ›
   Keep off the roster** (a placed person comes off the board at once; the word *kept off* then shows on their line;
   **Unpin** takes it back; dragging them into a group takes it back too, and **Undo my moves** puts it back). A placed
   person whose answer leaves Join and Bench (No thanks, Can't make it, an absence, leaving the server, a retired
   character) or who changes the character or spec they come as comes off the board at once too — Auto-fill or the
   a lock that fills places them again if they still play; a placed name moving between Join and Bench stays on the board, but a placed joiner who answers Bench is decided
   again at the lock, like a Bench place Auto-fill made; if they join again, a place an officer dragged them to is theirs again. **Auto-fill groups**, under the *Not placed* heading,
   places everyone still there the way the lock would right now (and the Bench answers the lock would roster: only where
   a seat would stay empty or a tank or healer is short) — the lock's own placement, with every name you placed
   by hand kept where it is and every *kept off* honoured — and writes it into the groups; it asks nothing first (it
   changes only the board). While it works the button shows *Filling the groups the way the lock would. The board
   updates when it is done.* (about 12 seconds a raid; a lock being built goes first and stops it, *A lock started
   while the groups were being filled, so the board stays as it was.*). Press it again after moving people and it
   replaces only its own placements — yours stay; with nothing changed it writes nothing and says *The groups are
   already filled the way the lock would fill them, so nothing changed.* Auto-fill's placements are a change to the
   board: **Undo my moves** doesn't take them back, **Clear the board** does. If someone moved a name or an answer
   changed while it worked it writes nothing (*The board or the answers changed while the groups were being filled, so
   the board stays as it was.*); a Preview lock on the same event stops it too (*A lock preview started on this event
   while the groups were being filled, so the board stays as it was.*), and when no roster fits it
   says why under the button (the lock would fail the same way). With nothing changed afterwards, **Lock** rosters
   exactly the board Auto-fill wrote. A Bench answer Auto-fill placed is the one exception: the lock decides their seat
   again, so someone who joins after the Auto-fill comes first. The same goes for a Bench answer a whole board put there
   (*Use this* on a proposal, plain text's board, MCP's set_layout). Only your own drag (or **⋮ › Move to…**) of that
   Bench answer fixes their place; a swap that only pushes a Bench answer to another group doesn't. A whole board
   written later keeps a Bench answer you dragged as yours while it leaves them in the same group. If you never press it, a lock that fills (the clock's with
   Fill empty seats from people who joined On, or a person's with Auto-fill empty roster slots ticked) fills the open seats from *Not placed*; a person's lock
   otherwise rosters only the board. **More › Clear the board…** empties every group of the event (your placements and Auto-fill's alike,
   Bench answers too; pins stay) after the bot's box (*The 14 people on the board go back to Not placed.* — *… go back to
   Not placed or Bench, by their answer.* when Bench answers are among them · *Nobody is told.* · *Auto-fill groups can place
   everyone again.*). A locked event's board is the roster and stays the officers' to change until the event ends: a drag
   or **⋮ ›
   Move to…** (a group's *An open seat* or *Swap with* a person there, or back to *Not rostered*) shows the bot's box first — which move it is (*Move*,
   *Swap*, *Put on the roster*, *Put in the seat*, *Take off the roster*), what changes, *Nobody gets a DM.* and *Undo puts
   the roster back as it was.* — and the press makes only that move. A Bench answer can be put on the roster too.
   **Auto-fill groups** still sits beside *Not rostered*: it fills only the open seats, from *Not rostered* first, then the
   bench, and moves nobody already rostered (*Every seat on the roster is taken, so there is nothing to fill.* when there
   is none). **Undo my moves** takes back your last change on the locked roster (one step; refused once anyone changed it
   since; plain text's and MCP's moves and whole-board writes count as your change too). Undo puts the person back on
   the roster but does not reopen a Confirm ask the move closed: they are rostered with no ask, so nothing expires for
   them. A locked event with more than one roster has **Remove roster N** beside it, for its last roster: its people wait
   in *Not rostered* with their answers kept, its assignments and lock card go, the event's *Rosters* comes down to match, nobody is told, and it can't be undone.
   A locked event with fewer than four rosters has **Add roster N**: an empty roster comes after the last one and the event's
   *Rosters* goes up to match. Its seats are open for you to fill by hand: nobody gets a DM or a fill request for them, and
   **Remove roster N** takes it away again.
   Assignments (a debuff to keep up, what a person brings, a blessing row, a label) belong to a person on one roster,
   before and after the lock. A swap, or a drop onto someone's place, hands that person's assignments to whoever takes
   the place, as far as they can do them: each debuff they have a spell for, what they bring and their blessing row when
   they have none of their own, and every label. Whatever they can't do is emptied. Leaving that roster's board any
   other way empties every assignment the person had there: a move off, Can't make it, a changed answer, Keep off the
   roster, another character, class or spec, Auto-fill groups, Clear the board, the lock putting them on another roster, an unlock
   or a lineup with fewer rosters. Each person's emptied assignments get one line in the event's **Activity** log. A
   fill that puts someone in an open seat hands nothing over. **Undo my moves** puts people back, not their
   assignments. On a locked roster a new display name keeps them. Before the lock the board drops the old name, and
   the assignments go with it. **Clear the board** and the split strategy stay closed after the lock: *The roster is locked, so Unlock the event
   first to clear the board.*; when the board changed while the box was open the new box comes back and waits again; *Placed* becomes *Rostered* (*10 of 10 seats*), who holds a
   seat now. A finished event shows **Board, as it was locked**. The
   page updates by itself when someone answers or another officer moves a name, never under a drag in progress, and
   the Role switches list stays folded or unfolded as you left it. **Activity · N lines** is the event's log, folded
   until **View event history**, with the quiet **Cancel event** at its right. Lock now, Cancel event (red: it cannot be
   undone) and Edit event's Save each show the bot's box first, and the press writes only what that box said: when what the
   box says changed while it was open — another officer moved the event, or someone joined while a box that counts
   them is open (Cancel event's *The 18 who joined…*, a scheduled event's Lock naming who is asked to confirm) —
   nothing is written and the box comes back with the new sentences under *This changed while the box was open. Read
   it again before you press.* A one-off's Lock names nobody, so a join does not change it and the lock goes ahead. A
   refusal (a time already past, an event that ended meanwhile) is its own sentence with only **Back**. A box stays
   open while the page updates behind it, even when the event ends underneath; its page follows once you close it.
   On a name's **⋮**, Join, Join as …, Bench and No thanks show the same box as **Answer for someone**, with that
   member fixed; a callout and the pins keep their own confirm for now.
   **More** (the header's last button) keeps the raid-night levers on the event, a group per raid on an evening of
   several, each named as on the Discord card: **Suggest…** before the lock and **Fill seats…** after it (the fill
   screen: each seat with its alternates, then *Send N asks*), **Remind the unanswered** and **Pause the bot's fill requests** /
   **Resume the bot's fill requests** once locked, **Re-post the sheet…** (it moves the sheet to another channel), **Loot** (open
   the loot council; once open, a link to Loot › Tonight) and **End the event** once locked, or once an event nobody
   locked has started (quiet: its sheet is edited, nobody is told). The fill asks and the
   callouts are on the **DMs** tab (below), no longer in this menu. What can't be pressed
   yet is greyed with the bot's reason under it. Remind and End show the bot's own box first; when it changed while open
   (someone answered, a drop was distributed) the new box comes back and waits again, and nothing is sent or ended; on a finished event
   **More** has **Reopen** for an end made by mistake, within the hour (within a day when the bot ended it at its close); on a finished or cancelled event, **Delete event** removes
   it from History for good, and a finished one from attendance too (refused while loot awards are recorded for it or a loot council is still open on it, or while its schedule would open that night again). A scheduled lock that failed shows its
   sentence in red under the header. How each raid's rosters are split — *Balanced*, *Raid one first* or *Rotation* —
   is picked in **Edit event** (before the lock), with the event's other own settings; once locked it says *The roster
   is locked, so its split can't change.* Not here, by design: another layout (*Propose roster* /
   *another split like this*) and **Place the rest** — **Auto-fill groups** is the lock's own placement, and **Clear the
   board** is in the event's More menu; plain text, MCP (`propose_split`, `set_layout`, `autofill`) and a test event's card
   on the Test bench keep the older tools.
   **DMs** — the event page has two tabs at the top: **Event** (everything above) and **DMs**, with a number beside it
   when DMs wait for an officer's OK (amber) or for an answer. A link to `/events/<event>#bot-activity` opens it.
   **The bot never DMs anyone about an event on its own** (Jon, 14 Dec 2026): the sheet's *Sheet opening DM*, the
   *Signup reminder*, an *Open seat* ask the fill engine picks and the lock's *Confirm* asks each wait as one batch per
   kind. An amber bar under the event's buttons says so (*1 DM waits for your OK · Signup reminder to 15*), and a card
   in the officers' channel names the event and the people, with **Send to 15**, **Choose who**, **Don't send** and
   **Open the event**. On the tab, **Waiting for your OK** lists each batch with since when and who; **Send…** shows
   everyone ticked (untick who should not get it), *15 people get the Signup reminder DM. A sent DM can't be taken
   back.*, then **Send to N**. Only those people get it, and only if it still applies to them (someone who answered
   meanwhile gets no reminder). **Don't send** closes it and nobody is DMed. A batch nobody sent closes by itself once
   it can't go any more (*The event locked before anyone sent it.*, *The deadline passed before anyone sent it.*), and
   the officers' card says so. A seat whose Confirm ask was never sent is never freed for want of an answer. An
   officer's own **Ask** and **Remind the unanswered** are the OK and send at once. **Waiting for an answer** follows
   when asks are out (*Confirm*, *Open seat*, *Could you come?*, *Role switch*, with when it was sent and closes, and
   **Withdraw** on a waiting ask). **Each person** lists everyone the bot DMed or wants to, people with something
   waiting first: each DM on a line with when it went and how it ended (*Joined Tue 15 Dec 10:35 AM*, *Bench …*, *No
   answer yet*, *Not delivered*, an ask's *said yes* / *no answer in time*, *Waits for your OK*, *Not sent*), the first
   12 with *Show N more*, and a filter by person. An event opened before 28 Nov 2026 says its earlier DMs were not
   recorded. Board moves, settings and loot are on the event's **Activity** log instead.
   **Assignments** (under the board, open or locked events) is who does what in the raid the Board's raid switch
   picked. It folds from its heading; it starts open and your browser remembers your choice. Up to four cards: Debuffs,
   Totems and Blessings show only when someone on the roster can use them, and Custom always shows. **Debuffs**: a line per debuff
   with everyone on the roster who can keep it up; press a name to give it to them, press them again to take it away.
   One debuff can go to several people: press a second name and both keep it up (two on *Armor*, say). Debuffs that cannot be on the boss together are one line, and the person you press decides the spell (a
   warrior's Sunder Armor or a rogue's Expose Armor for *Armor*). Then a line per thing each person of a class brings —
   *Curses* per warlock, *Judgements* per paladin — with a select per person; clear it for none. **Totems**: a line per
   shaman on the roster with four selects, *Earth*, *Fire*, *Water* and *Air*; each picks one totem of that element, and
   clearing it means none. Mana Tide, Fire Nova, Earthbind, Stoneclaw and Sentry are not offered. **Blessings**: a row
   per paladin, a column per class on the roster; press a cell to step through the blessings and back to none, or press
   **All** to set the paladin's whole row (a cell set on its own wins over All). **Custom**: labels you type (one line,
   up to 40 characters, such as *Main tank* or *Soulstone on Ilse*); **+** puts someone on the roster on it, the ×
   beside a name takes them off, the × at the line's end removes the label, and **Add a label** makes a new one. Every
   press is saved at once, with no confirm box and no DM; a refusal says why in one sentence. Someone who leaves the
   roster loses their assignments there; a swap on the board hands over what the newcomer can do. A raid of several
   rosters shows the cards once per roster, each under the roster's name as the board shows it; each roster's
   assignments are its own.
   **Post board** (under the board, open or locked events) posts the event's board to a Discord channel: a box with
   only its title, one select **Post to** — it opens on the event's *Board posts* channel (§2; with none set, the
   signup sheet's channel) and lists the server's text channels —, the ticks **Ping everyone on the roster** (unticked)
   and **Ping everyone with an assignment** (ticked on a first post, unticked while a post is up), and **Back** · **Post**
   (in Discord, `/raid board`, the first tick is a second button, **Post and ping**, and the other a button that reads
   Yes or No). Picking another
   channel there posts to it and makes it the event's own *Board posts* channel. With the roster tick, the bot posts the board
   and then one message under it that mentions everyone on the roster: the people placed in a group before the lock, the
   locked roster after it. The answer says how many were pinged. Only that press pings the whole roster: the post's later updates, a
   move and a re-post never mention anyone, and Remove board post leaves the ping message where it is. Every raid gets one message, in lineup order:
   the raid and its start, each roster's groups (one member per line, the spec icon of what they play in that raid,
   a per-raid switch included). Only the board: nobody unplaced, no Bench, no confirmation marks, no buttons, no
   mentions in the board itself; a raid with nobody placed says *Nobody is placed in a group yet.* (*Nobody is on the roster.* once
   locked). The assignments go in a thread on the post's first card, one **Assignments** message per raid and roster
   that has any: *Debuffs* (the spell and who keeps it up, then each curse or judgement and who brings it), *Totems* (a
   line per shaman with their totems in element order: *Korr — Stoneskin, Mana Spring*), *Blessings* (a line per
   paladin: which blessing each class gets), then *Other* (your labels and who is on each). Only what is assigned is
   printed; with nothing assigned there is no such message. The thread starts with the first assignment while a post
   is up, or when the board is posted. Each later change edits its messages a few seconds after it, and clearing the
   last assignment deletes them. With no board post up nothing is posted, and Remove board post takes them down too.
   When the post moves (`/raid move` with **Roster**, a new channel) they go up again in the new post's thread. Once
   the event ends or is cancelled they stay as they last were. The bot also catches up every live event when it
   starts. With **Ping everyone with an assignment** ticked, the
   assignments go up with everyone who has one pinged above the first card, in the same message (*4 people with an
   assignment are pinged in the roster thread.*). Someone given their first assignment later is pinged too, a minute
   after the last change: the cards go up again with only that person notified, and the earlier copy is deleted
   (Discord notifies nobody when a message is only edited). A changed assignment or a moved post pings nobody again.
   On a post that is up, ticking it and pressing **Post** pings everyone with an assignment again. A test event pings nobody. Nobody gets a DM. `/raid move` with **Roster** posts the whole board post again as the newest
   message in its channel and deletes the old one. From then on the bot keeps those same messages current, a few seconds after each change — a move,
   Auto-fill groups, Clear, a per-raid switch, a lock, an unlock, an officer's edit after the lock, a new start, an assignment — and
   after the lock they show the locked roster. A raid added to the lineup gets its message; a removed raid's is
   deleted. A message someone deleted by hand is posted again at the next change to its raid; a message Discord only
   refuses or fails to edit is left as it is and tried again at the next change, so there is never a second post. While
   a post is up the button reads **Update board post**: on the same channel it checks every message now and posts again
   any that is gone, and its answer says so (*A message of the board post was gone, so it is posted again in #board.*,
   or *The bot couldn't edit the board post in #board, so it tries again at the next change.*); with another channel
   picked it moves the post (posted in the new channel first, the old messages deleted after, the old kept when the bot
   can't post there). If another officer pressed first, the box comes back with what is true now and waits again; changing *Board posts*
   in Edit event moves it the same way, and a post that sits on the signup sheet's channel (no *Board posts* channel on
   the event, its schedule or the guild) and is in the sheet's old channel moves with the sheet. A post whose channel was deleted is posted again where
   *Board posts* goes now, with one line on the ops feed saying where; never once the event is over. If that channel refuses the
   post too, nothing is said and the next change to the event tries again. When the event ends or is cancelled the post is edited once more (*Finished*
   over the roster, or *Cancelled*) and stays, no longer updated. **More › Remove board post** (while a post is up on
   an open or locked event; once it has ended the post stays as it ended) deletes the messages and stops the updates. Nobody gets a DM or a notice; the first post, a move and a removal write one line in the
   event's log and the ops feed, the updates none. Not on an ended or cancelled event (*This event is over, so its
   board can't be posted.*).
   - **Where.** The button under the board and **More › Remove board post** on the Events page; in Discord
     `/raid board` (officers; it asks which event when several are live), the same box: Discord's own channel picker,
     open on the *Board posts* channel, then **Post** · **Back**, with **Remove board post** beside them while a post is
     up — picking a channel only changes the picker, nothing is posted before **Post**; plain text *"post the board for
     Tuesday"*, *"post the board for tonight in #raid-boards"*, *"update the board post"* or *"remove the board post for
     Tuesday"* (always reviewed first: the review names the box's title, the event and the channel); MCP `post_board`
     (an optional `channel`) and `remove_board_post`. Each is the same post, with the same refusals and the same one line.
   **Message the roster** (beside **Update board post** while a post is up) sends your own words to the roster thread
   on the board post, the thread the assignments go in. The bot posts them as *Kara: your words*, then mentions everyone
   on the roster: the people placed in a group before the lock, the locked roster after it. Only they are pinged; a
   mention typed in the words, a role or @everyone stays plain text. The box says where it goes and how many it pings
   (*It pings the 8 people on the roster.*), then **Send**; the answer says how many were pinged. Up to 1500
   characters; a long roster gets its mentions in the messages after the words. Refused with no board post up (*This
   event has no board post, so post the board first to start its roster thread.*), with nobody on the roster, and once
   the event is over. Nothing is DMed and nothing is stored; one line goes to the ops feed. A message once sent can only
   be deleted in Discord. In Discord, `/raid message` (officers; it asks which event when several are live) opens a
   form for the words, then the same box with **Send** · **Back**; MCP `message_roster`.
   **Edit event** (`/events/<event>/edit`) is one form for everything the event holds, laid out as New event is. *When* is
   its **Day** (from the guild's today) and **Starts** (quarter hours). *Raids* is a row per raid with when it starts and
   its rosters; the first raid stays, each later one can move earlier, move later or go, and **Add a raid** adds one. A raid
   that fills several rosters has its split there too. A raid that stays keeps its start unless the change moves it (taking
   out the second raid brings the third forward). *From signup to raid* shows each step with its own date, and *Channels*
   and *Priority* are one line until you press **Change**. *Your changes*, beside the form, lists each change with its old
   value struck through and its new one, what happens to people's answers and who gets a notice, what a removed raid takes with it, and a refusal (*Fri 20 Nov 7:00 PM
   is in the past, so the event stays at Thu 26 Nov 6:30 PM.*). **Save** then shows the bot's box, *Change Thu 26 Nov 6:30
   PM?*, with every change in one list, and one press saves them all: a moved start, the raids and the settings together, or
   none of them. Each person who answered gets one notice, however much changed. If the event changed while the box was open,
   the box comes back with the new sentences and the next press saves. Leaving with changes asks *Leave without saving?*
   with the count. On a locked event the raids, the lock and the priority are fixed (*The roster is locked, so its raids,
   lock and priority can't change.*) and the start can still move. A time another event of the same raid already starts at is
   not refused: *Your changes* warns (*Another Barrow Deeps event already starts at Fri 27 Nov 7:00 PM, so the two events
   start side by side.*), with *Another Barrow Deeps event* a link to that event. An old link to an event's Edit lineup page
   opens Edit event. A night **coming up** shows *no sheet yet*,
   its details (with *Sheet opens* and *Locks*) and **Open the sheet now**, however far ahead; its box says how early
   it opens and that the sheet stays up until the event, where it posts, when it locks and that the schedule won't
   open that night again, and the event's page follows. A coming-up night has no Edit event: it is the schedule's (edit the
   schedule). A **History** event shows its details (*Rostered*, *Ended*) and its activity. The page updates itself
   when anyone answers or a setting changes, and an open box keeps what you picked.
   **New event.** *How people join* at the top picks one of three kinds: **Signups**, **Raid team** or **Choice of
   times** (see *A raid team event* and *A choice of times* below). What you filled in for one kind is still there when you
   come back to it. For Signups and Raid team, *When* is the **Day** (a calendar, from the guild's today) and **Starts** (quarter
   hours, 12-hour clock). *Raids* starts with the first schedule's raids. **Copy from a schedule** puts another
   schedule's raids there (a schedule opened by an officer is not offered), and **Add a raid** adds one, up to four, never the same
   raid twice. Each raid is a row with when it starts (the first starts when the event does; a later one starts when
   the raid before it ends, or pick a later time, up to 12 hours after the raid before it), its rosters
   − / + (1 to 4, 10 seats each for *Barrow Deeps*), and buttons that move it earlier, move it later or remove it. *From
   signup to raid* shows each step with its own date: the sheet opens now, the roster locks (*2 hours before* or *24
   hours before*), the raid starts. **Lock by itself**, **Fill empty seats from people who joined** and **Add rosters when more people join than fit** are under the
   lock (Lock by itself *On*, the other two *Off* to begin with, §1a). A Raid team has *From roster to raid* instead, with its
   Roster post settings. *Channels* is one line until you press **Change**. *This event*, beside the form, is
   the bot's answer, asked again on every change: when it starts, its raids and seats (*20, then 10 + 10 seats*), where the
   sheet posts, when it locks, its priority (*First to join* for a one-off with signups) and who gets a DM, and any
   note — the daylight-saving line, a raid that first opens after the event starts. That summary is the confirmation:
   **Open the sheet** (**Open the event** for a Raid team) opens the event at once and takes you to its page.
   A time that already has an open event of that first raid is not refused: the
   page warns (*Another Barrow Deeps event already starts at this time, so this one opens beside it.*) and
   **Open the sheet** opens a second, one-off event beside it. A time in the past is refused. A time that **is** one of a schedule's nights stops
   the page there: *Tuesday raid night already has its event at this time*, with that event's lineup. Everything you
   picked stays. **Pick another time** clears the start, and **Open that event early** opens the schedule's event with
   the schedule's lineup and settings, asking first with the *Open the sheet for …?* box, however far ahead the night
   is, so it never becomes a one-off beside the event the schedule would open later. Asked for as a one-off or from a
   schedule opened by an officer — in Discord, in plain text or through MCP — a schedule's night still opens, as a
   one-off beside that night's event, with a warning: *This time is a night of Raid nights, so this one-off opens beside that
   night's event.* When a one-off already starts at a schedule's night, the schedule still opens its own event at
   that minute; its box warns (*A one-off Barrow Deeps event already starts at this time, so the Raid nights event opens
   beside it.*) and the ops feed says once that the two start side by side. In every one of these warnings the other
   event's words (and the schedule's name) are a link: on the site to its page, in Discord to its signup card once
   it is posted. **Back** and *Back to Events* (and a link in the top bar) ask *Leave
   without saving?* with how many edits you made. With **no signup channel set** the scheduler opens nothing: each event that was due
   gets one warning on the ops feed ("Barrow Deeps Tue 7:30 PM did not open: no signup channel is set") and its
   row in *When it runs* says *needs a signup channel* in red. A raid with no night to open offers *Add a schedule*, which opens the schedule wizard on that raid. An event opened closer
   than its week assumes keeps a usable window: a one-off two hours out nudges, locks and confirms inside those two
   hours instead of inheriting a lock time that has already passed. A start more than five minutes in the past is
   refused however the event is opened (the site, `/raid open`, plain text, MCP), with the time named in words.
2. **Nudge** — at `nudge_hours_before` [halfway between open and lock: lock + (lead − lock) / 2, so 72 h for a
   sheet that opens 120 h out and locks at 24 h] the officer channel gets a health card (headcount, tank/healer
   tiles with who could cover via offspec/alt, buff coverage, **No answer** — the regulars who haven't answered, one per
   line — double-booked members, and the *Suggested* block with **Ask** / **Suggest…** when a minimum is short; an early
   card from the sheet's opening is replaced by this one) and those regulars (every main while the schedule has none) are nudged once by
   DM. A one-off event reminds nobody; its health card comes an hour before its lock. The tiles count against the seats and tank/healer minimums of the
   rosters the event expects (1, or its schedule's *Rosters*) — the same numbers Fill works from; when the
   tanks and healers don't cover them all, the "Enough people for 2 rosters …" line says what the last roster is short. `nudge` [off] switches the DM on per schedule; the health card
   still comes.
3. **Officers shape the roster** (before lock; the Events page's Board — see *On the Events page* below — and, for a
   test event, its card on the Test bench, which this paragraph describes): the event's card shows its week as a strip (the steps
   done in teal, a *now* mark), the headcount (*7 / 10 joined*) with the role counts and one *short* line (role icon +
   number, and why — *2 regulars haven't answered: …*), every Join by class, the other answers in one line (Bench, No
   thanks, Away that day — each only when someone is in it), and the **board**, one line (*Board 7 joined, 2 placed*) until you press **Open the board** — **Not placed** (everyone
   who joined and isn't in a group yet) and the groups of the event; its ⓘ says what the marks mean. Drag names from Not placed into groups, between groups, or back to Not placed; dropping on
   someone swaps them. On a phone, or without a mouse, each name's **⋮** menu has **Move to…**: the groups (*Group 2 ·
   3/5*), each opening *An open seat* (when it has room) and *Swap with* each person there, and *Not placed* — tap one, and the confirm says where they go (*"Move Nettle to Group 2? Nettle
   takes an open seat in Group 2. Nothing is sent before the lock."* · **Back** ·
   **Move**). It is the same move a drag makes. On a phone every button and menu row on the page is at least 44 px. Every group shows its auras as you go (coloured = present, greyed with a red edge =
   someone in the group wants it and nobody brings it, one totem per element) and the raid-wide buffs
   update too. The board is **shared**: every officer sees the same one, a change anywhere (another officer, a
   new Join in Discord, the scheduler) reaches open pages within a second, and two officers can drag at the same
   time — each drag is applied to the board as it is, so nothing is overwritten. Only whole-board actions (*Clear*,
   *Use this split/layout*) are refused if someone changed the board since you looked; the page shows the current
   board and you press again. Not placed sorts by **signup** (who answered first), **spec** or **role** (tanks, healers,
   melee, ranged); the choice sticks in your browser. On a joiner's menu, **Pin to roster** guarantees a seat and
   **Keep off the roster** keeps them off this event — a pin icon beside the name says which (its tooltip names it; never
   a "bench" badge); pins are per event and the lock honours them (plain text
   works too: "pin Xanthe to roster", "keep Jon off the roster", "clear the pin for Xanthe"). **Propose
   roster** shows the groups the bot would build for the event (your placements and pins kept), with *another layout*
   for a different one, and *Use this layout on the board* puts it on the board; **Place the rest** lets
   the bot place whoever is still not placed around what you placed (nothing is sent; the button spins while it works,
   and if someone changed the board since you looked it is refused and the board reloads); **Clear** empties the board after a
   confirmation. Whatever is on the board when the sheet locks is the roster; the bot fills the empty seats only in a
   lock that fills (§4 *Lock*). An answer or pin that changes while the lock is building the roster (someone presses *No thanks*,
   you keep someone on the bench) makes the lock build it again from the sheet as it now is, so nobody is rostered
   from an answer they already took back; if the sheet keeps changing, the lock fails, the sheet stays open and
   you lock again in a moment.
   **On the Events page** the board before the lock is the officers' own: who they placed, and everyone else who
   joined in *Not placed* — nothing is worked out until someone presses **Auto-fill groups** (the lock's own placement
   for that raid; on a later raid of the evening it reads who the raids before it will roster, as the lock does). It
   opens a preview first: the groups it would make, each named by the group plan, the people it places or moves
   tinted, and what changes (*Auto-fill places Sorrel and moves Ivy.*). While it works the preview shows the groups as
   they take shape: each time the bot finds a better way to fill them the people slide to their new groups (the ones
   who moved tinted), with *Better layout 3 · 11 moved* above a bar of how far it has got. The groups often stop moving
   well before the bar is full: the rest of the time is the bot making sure nothing beats them. **Keep my placements** fills around the
   people placed by hand; **Start over** places everyone again. Nothing is written until **Apply**; if the board or
   the answers changed while the preview was open, Apply writes nothing and says so.
   **The group plan** (the game's, in Forever): one Shaman in every group; a *Healers* group with the Shadow Priest; a
   *Casters* group (Mages, Warlocks, Elemental Shamans, Balance Druids); a *Tanks and melee* group (tanks, Warriors,
   Rogues, Feral Druids, an Enhancement Shaman); and *Everyone else* (mostly Hunters). Auto-fill and the lock fill it
   first, after the minimums; party buffs, signup order, attendance and the other weights only break ties. With fewer
   than four Shamans the earlier groups get one. A 40-man uses the plan twice; a 10-man groups by party buffs alone.
   There is no limit on healers or tanks in one group. The plan also decides who is rostered when more join than fit:
   someone who fits it (a fourth Shaman, a Rogue for the melee group) is rostered over a higher-ranked player who doesn't. Each raid has its own board and its own button. A drag keeps that person where you put them when
   the lock comes; dropping on someone swaps the two, and dropping on *Not placed* only takes them out of their group —
   a lock that fills can still seat them. A Bench answer is listed apart under *Bench* and can be dragged into a group too. A
   lock that fills takes the open seats from *Not placed*, then from *Bench*. **Undo my moves** takes back only your
   own moves; another officer's and Auto-fill's stay. Its confirm counts the people you moved — a swap moves two — (*You moved 2 people on this board, and those moves are dropped.
   Those people go back to Not placed.* — *to Bench* for a Bench answer, *to Not placed or Bench, by their answer* for
   both), and if the board changed while it was open you see the new count first. A
   locked roster's seat a minimum still wants shows its role icon and *open seat*. Once the sheet locks the board is
   the roster, and a finished event shows the board as it was locked. Names kept off by a drag onto *Not placed* before
   this change stay kept off: they were pinned on purpose, and **⋮ › Unpin** takes one back.
   More Join answers than a raid needs → the board shows a second (third…) roster for the same
   slot while a full roster with its tank/healer minimums is possible, and the button becomes **Propose
   splits**: pick a philosophy — **Balanced** (both rosters equally strong in buffs, tanks, healers and seat quality),
   **Raid one first** (roster 1 gets the best, roster 2 the rest), **Rotation** (whoever sat out or was in
   the weaker roster last window moves up) — check the one preview, press *another split like this* if it
   doesn't feel right, and *Use this split on the board*. The preview says how the rosters compare in words — *the two
   rosters are close* or *roster 2 is the weaker* — never the numbers the bot builds them with. The bot builds both rosters in one go, so a shaman
   lands where it lifts the pair the most. Each raid has a **split policy** (`/gm config raid`,
   plain text) that the scheduled lock uses when nobody chose one for the event.
   **When it can't split.** If enough people joined for the event's rosters but the tanks and healers allow fewer, the board's
   header says so where the split count would be — e.g. "Enough people for 2 rosters — a second is short" followed by
   the tank and healer icons with a number each (2 and 2) — and the same line is on the Discord health card,
   `/raid health` and the lock card. If not even one roster meets its tank/healer minimums it says "1 roster is short"
   and what. The bot then makes the **one healthiest roster** it can: the tank/healer minimums come first (every tank
   and healer who joined is rostered before anyone's rank or signup order counts), then buffs and weights. The
   joiners it couldn't fit are listed apart as **Leftovers (n)** — at the top of the board's *Not rostered* list, in the Propose preview and
   on the lock card, one per line — with what another roster is short under them. When the leftovers plus the Bench
   answers plus everyone else who could play (people who haven't answered and aren't away) could make another roster, one more
   line says so, and says when that needs offspecs or alts. Nothing is sent for it: open another event, or ask people,
   yourself. After lock the leftovers are simply the bench — the first people Fill seats… asks when a seat frees up; each
   gets one notice on the Me page (*"You weren't rostered for Barrow Deeps Wed 9 Dec 7:30 PM (20 seats, 23 joined). You're in line for a freed seat"*),
   never a DM until a seat is actually offered.
   **Cancel** shows the same sentences everywhere: first the sentences from the event as it stands — how many of its raids
   go, who sees it and where (*"Both raids of this event are cancelled. The 18 who joined see it on the sheet, and
   nobody gets a DM. A cancelled event cannot be reopened."*; after the lock *"The 10 rostered see it on their cards…"*)
   — then an optional **reason** (officers only: it goes to the
   event's updates thread, or the ops feed when the event has no officer card yet, never to the signup channel) and
   **Tell the members?** (a fixed line in the event's thread on its sheet — "🛑 Barrow Deeps … is cancelled." (after the
   lock, "Rostered seats are released." too) — on by default, or no line). **Nobody is DMed.** Every open ask is closed and its card in the member's DMs is edited to *Cancelled*;
   the sheet changes to *Cancelled*; the Me page shows it. In Discord the card's **Cancel event…** and `/raid cancel` show
   the same box as the Events page with **Cancel event** (red: no reason, and the channel line is posted), **Cancel event
   with a note** (the form with the reason and the channel choice) and **Back**; a test event's card on the Test bench has
   the reason and the channel choice too; plain text takes the reason and "…, no announcement" for no channel
   line, MCP takes `reason` and `notify`. The Events page's **Cancel event** is the box alone: no reason and no channel
   line (use Discord, plain text or MCP for either); a sheet card's **Cancel** (the Test bench) shows the same box with
   the reason and *"Post a line in the thread on the signup sheet, without the reason"*, works through it the way
   every box does, and just closes if the event was already cancelled. A cancel waits for a lock that is being built and then cancels the locked event — the lock
   stops asking people the moment the event is cancelled, and so do fill asks, suggestions and a Remind that are going
   out: nobody after the cancel is DMed, and a card that arrived just as it happened is edited to *Cancelled* at once.
   Clearing the test bench cancels its test events without a line on the sheet's thread. A cancelled event is final: it
   can't be reopened, and opening an event at the same time is refused ("That time's event was cancelled, and a
   cancelled event isn't opened again. Pick another time."; the open screen and the site say so before you press
   anything). A test event opened in the same minute as one
   you just cleared starts a minute later.
4. **Lock** — `lock_hours_before` [24 h] before the slot by the clock when **Lock by itself** is On, or whenever an officer
   presses *Lock now* / `/raid lock`. Which lock fills empty slots: **a lock a person presses rosters the board as it
   stands** unless they choose **Auto-fill empty roster slots** (below); **the clock's lock** fills them when **Fill empty
   seats from people who joined** is On and rosters the board as it stands when it is Off; with Lock by itself Off the clock never locks.
   **A lock that fills:** everyone officers placed on the board keeps their place, and the lock places those still
   under *Not placed* in the open seats, then the bench. The order is everyone who joined, then the Bench answers in the event's own order (by priority, or by
   when they answered on a first-to-join event): a Bench answer takes a seat only where it would otherwise stay empty,
   or where the event is short a tank or healer that nobody who joined can cover. A Bench answer an officer placed by
   hand or pinned keeps that place, even ahead of someone who joined. The number of rosters comes from those who joined;
   the bench never adds one, unless an officer placed a Bench answer in a later roster's group. A Bench answer the lock
   rosters gets the Confirm ask like anyone rostered (someone who already confirmed, or whose ask is still open, is not
   asked again). Lock now asks first.
   **A lock an officer presses** (Lock now, the sheet card's Lock, the lock card and `/raid lock`, plain text, MCP) never
   fills silently: whenever any roster of the event has open slots — even when everyone who answered is placed — the
   box offers one choice, **Auto-fill empty roster slots**, unticked. Unticked, the lock rosters exactly the names on
   the board, each in its group — nobody else, not even someone pinned on who is not on it — and the box says so:
   *"The roster has 4 open slots, and Ash is not rostered. Only the 6 people on the board are rostered and get the
   Confirm or Can't make it DM. The bot's fill requests pause until an officer resumes them from the event."* (with
   those asks off or already paused, the last sentence is the confirm deadline instead). The open slots are per roster
   (*"Roster 1 has 3 open slots and roster 2 has 1."*); an event of several raids names the raid when only one has them
   (*"The Barrow Deeps roster has 5 open slots."*), else the total (*"The rosters have 11 open slots across 2 raids."*).
   With people signed up and nobody on the board the unticked lock is still yours to press — a roster short of full,
   even empty, is the officer's choice: the box says *"Nobody is on the board, so the roster locks empty."* (in an event
   of several raids, first: *"Nobody is on the Barrow Deeps board, so its roster locks empty."*), and Lock locks it.
   Everyone who joined gets the usual *Not rostered* notice — for one raid the box says so in place of the open slots
   (*"The 8 who joined each get a Not rostered notice."*) — and the bot's fill requests pause for the event, as for any
   lock that leaves seats open; in the sheet's thread the lock line is the usual *"… is now locked."*; Unlock brings back the empty board. An event of several raids locks whole: a raid with
   people placed rosters them, an empty one locks empty. Ticked, the lock
   fills as described below, and the box leads with the open slots when every roster has someone on it; where ticking
   places nobody (everyone who answered is already placed) it says what follows: *"The bot then asks others to
   take the open slots."* Changing the choice redraws the box, and **Preview lock** shows the roster for the
   choice ticked now. A board with no open slot shows the box below with no choice, and its lock is the usual one. Discord has no
   checkbox: the screen shows **Lock as it stands** · **Lock and auto-fill** · Preview lock · Back, and Lock and auto-fill
   opens its own screen with its own box. Plain text *"lock tonight's event"* locks as it stands; *"lock and fill tonight's
   event"* fills — the review line says which. MCP `lock_run` takes `autofill` (false unless asked). Its confirm states the rule the lock follows,
   never a guess at who it picks — **Preview lock** shows the exact roster. *"The lock builds the roster for Hyjal
   Summit and both Barrow Deeps rosters from those who joined."* with nobody placed (*"… from those who joined, then
   from the bench."* with Bench answers, a pinned one too), *"Everyone on the board keeps their place, and the lock fills the open slots
   from Not placed."* with some (*"The lock keeps the board and fills open slots from those who joined, then from the
   bench."* with Bench answers), *"The board becomes the roster for Hyjal Summit and both Barrow Deeps rosters."* when
   every seat of every roster the lock builds is placed, or nobody is left to place, and everyone pinned on is on the
   board. Where it applies the first sentence
   says instead: *"A Bench answer an officer placed or pinned is rostered ahead of people who joined."* when as many
   joined as there are seats; *"If those who joined cannot meet the healer minimum, a healer on the bench is
   rostered ahead of them."* when those who joined together can't meet the healer minimum, a healer is on the bench and a seat
   is left for them; *"The lock decides again where each Bench answer goes, unless an officer dragged them there as a
   Bench answer."* when Auto-fill or a whole board put a Bench answer in a group, or a placed joiner answered Bench. Then who is told: *"Everyone rostered gets the Confirm or
   Can't make it DM."* (*"… ask, as a DM or on the site."* when some have DMs off), counted only when the board is the
   whole roster (*"The 20 rostered get the Confirm or Can't make it DM."*), and *"They have until Tue 15 Dec 12:30 PM
   to answer."* A lock after its own confirm-by time (an officer's lock on an event nobody locked) gives the
   rostered until the start or an hour from the lock, whichever is sooner; a lock at or after the start gives them an
   hour from the lock. On a one-off the box says *"Nobody is asked to confirm. You can still move people after
   the lock."* On the site every such confirm is one box: a title naming the action (*Lock Tue 15 Dec 6:30 PM?*), at
   most three sentences, **Back** and the action's own verb (red only when it can't be undone). If what the box said
   changed while it was open — someone joined, the event moved — pressing the verb changes nothing and the box shows the
   new sentences under *"This changed while the box was open. Read it again before you press."* Once you press, the
   verb greys out and the box says *"Working on it. The box closes by itself when it is done."* until the answer comes;
   a second press does nothing. If the action had already happened — the event is already unlocked, locked, cancelled
   or started, by you or another officer — the box just closes and the page shows the event as it is now. An Unlock
   answers as soon as the event is open again; its Discord cards are tidied a few seconds later. The sheet switches to its locked form (groups, Not rostered, Bench, No thanks, one *Can't
   make it* button); the officer channel gets the roster cards. A roster that came out under its tank/healer minimum
   (nobody else could fill it) says **Locked short** with the role icons and a number, instead of locking quietly; the
   card also lists who the lock moved to an offspec (*Playing an offspec*, one per line) and, on a recurring schedule,
   the **regulars not rostered** (who joined but sat out — they get priority next time). Pre-lock asks nobody answered
   close now. Every rostered member gets a DM: **Confirm** / **Can't make it** — showing the spec they're rostered as
   ("You're rostered as **Protection**, your offspec"). The Me page shows the same ask; with DMs off, or when the DM
   can't be delivered, the ask waits there instead (same deadline — a failed DM never counts as an answer) and the lock
   card marks them *(site)*. **Preview lock**: the lock's confirm screen (the card's *Lock now* and `/raid lock`: the same box as the
   site's, with **Lock**) has a *Preview lock* button that draws the roster(s) the lock would build right now — every group, one member per line
   with the spec icon, then the leftovers (the first 15) — without saving anything; **Lock** or *Back* from there (a box that changed during the preview is shown again first).
   It can take up to half a minute: on a later raid whose first raid is still open, the bot places the first raid too,
   so the preview counts who that raid will roster, as the lock will.
   On the Events page **Auto-fill groups** writes that preview into the board; a test event's
   card on the Test bench has the same **Preview lock** button beside **Lock now**. If the bot stops half way through the confirmation DMs (a restart, a
   Discord outage), the lock card says *confirmations not yet sent* and within a minute the bot asks exactly the
   rostered who weren't asked — nobody twice. If a lock fails (the bot couldn't find a roster in time), the sheet's footer says
   *Lock failed <time> — the sheet stays open, retrying* and so does the site. With confirmations off (the one-off default) nobody is asked and
   no seat expires: the sheet keeps only its **Can't make it** button. After lock the board stays the
   officers' to edit — the lock closes the sheet to members, not to officers — and every change is quiet: nobody is
   asked to confirm, DMed or sent a notice. A drag or **Move to…** asks first with the bot's box: *"Nettle moves to Group
   2 and stays rostered. Nobody gets a DM. Undo puts the roster back as it was."*; *"Nettle and Ivy swap seats. …"*;
   bringing someone in from *Not rostered* (or *Bench*) rosters them at once (*"Nettle takes an open seat in Group 2. …"*)
   — they get no Confirm ask, so nothing expires for them; dropping them on someone is a **substitution** (*"Nettle takes
   Ivy's seat in Group 2, and Ivy waits in Not rostered. …"*); dragging someone out takes them off the roster with their
   answer kept (*"Nettle comes off the roster and waits in Not rostered. …"*). A removed person's open Confirm card is
   edited to say the seat was released (an edit, never a DM); someone who had confirmed and is only moved keeps their
   confirmation. A seat an officer opens is held in its roster: it is not asked for on its own — not as a seat, and not
   for the tank or healer it leaves short — and a yes to an automatic ask for another seat never lands in it (on an
   event with several rosters it lands in the roster the member left). The person taken off is a joiner who isn't
   rostered like anyone else: a seat a member gives up later may be offered to them. While only held seats are open the
   lock card says *Officers are keeping 1 seat open, so it is asked for only with Fill seats.* (never *Nobody left to
   ask*). **Fill seats…** asks for a held seat when you want; once a held seat is filled any way, it is held no more. The
   lock itself, a member's *Can't make it* and an expired confirmation work as before (their seat is asked for when
   the bot's fill requests are on). A
   drag started on the open board and dropped after the event locked is refused ("The event locked while you were
   dragging") and the board shows the roster — it is never applied as a change to the locked roster.
   A lock a person presses on a board that changed after the box was shown gets the new box first (*"This changed
   while the box was open…"*); everyone who joined kept off is refused with the box's sentence; nothing is recorded as
   a failed lock and the sheet's footer stays as it was. Only the scheduled lock records a failure (an empty board
   among them) and tries again 15 minutes later.
   **Unlock** puts a locked event back into open signup with its rosters still on the board, so it can be changed and
   locked again. It works for any event, test or not, while it is locked and before its start; it is refused, one sentence
   each, once the event has started (*"This event has already started, so it can't be unlocked."*), while a loot council
   is open on it, for an event that is still open, ended or cancelled, and while the lock is still posting its cards
   and DMs (*"The lock is still sending its cards and DMs, so the event can't be unlocked yet."*). Every raid of the event
   unlocks together.
   - **Where.** **Unlock** in the event's **More** menu on the Events page (once, for the whole event) and beside **End the
     event** on the sheet card; **Unlock** on the Discord lock card's second row (greyed once the event's first raid has
     started, and while a loot council is open on that raid) and `/raid unlock` (it asks which event when several are
     locked); plain text *"unlock tonight's event"*, *"reopen the roster for Tuesday"* or *"undo the lock"* (always reviewed
     first, and Apply refuses with *"Someone changed this event a moment ago…"* when the event changed after the review;
     *"reopen …"* of an event that **ended** is Reopen, not this); MCP `unlock_run`. On the site Unlock shows only for a
     locked event: an open, ended or cancelled event has no Unlock at all, and a started event or one with a loot council
     open shows it greyed with the refusal under it. In Discord a refused press shows the refusal with only Back. Plain
     text names the other verb when it is the wrong one: reopening a locked event answers *"… is locked, not ended, so
     unlock it to change its roster."*, unlocking an ended one *"This event has ended, so reopen it within the hour after
     its end instead."* The site's Unlock and Start now check that you are still an officer at the press.
   - **It asks first**, the same box everywhere: *"The event goes back to open signup with its rosters on the board."*
     (an event of several raids: *"The whole event goes back to open signup, with every raid's rosters on the board."*),
     then *"Nobody gets a DM."* — followed, when fill asks are out, by *", and the 2 people asked to fill a seat see their
     ask withdrawn"*, or else, when confirmation asks are unanswered, by *", and 3 confirmation asks stay open"* —, then
     *"The event no longer locks by itself, so an officer locks it."* If anything it counts changes while the box is open, the
     fresh box is shown instead of unlocking.
   - **The board is the locked roster.** Every rostered name stays in the group the lock, a later drag or a fill put it in,
     and counts as placed by hand: the next lock keeps it there, and nobody's **Undo my moves** takes it off. Joiners who
     weren't rostered are in *Not placed*, Bench answers in *Bench*. Someone the lock rostered on their offspec (a
     Retribution paladin rostered as Holy) stays on the board as that spec; if they then switch to that spec themselves
     they keep their place, and any other change of spec or character takes them off the board as usual. Locking again as it stands with nothing changed
     rosters exactly the same people in the same groups, as the same characters and specs.
   - **Who comes back.** Someone whose seat went after the lock without them saying so — their confirmation ran out, or an
     officer took them off the roster (they kept their answer) — is a joiner again, in *Not placed* (a Bench answer in
     *Bench*). Someone who pressed *Can't make it*,
     called out, is marked away, or whom an officer set to *No thanks* stays out. On a later raid of a lineup, someone an
     officer took off that raid alone stays out of it (the bot can't tell that apart from leaving early).
   - **Confirmations are kept.** An answer already given stays. An unanswered Confirm / Can't make it ask stays open and
     can still be answered: *Confirm* is recorded, *Can't make it* sets the answer to *No thanks* and takes the name off
     the board. Each card still open is edited in place (never a new DM) to say the roster is open again, their answer
     still counts, and the question stays open until the next lock. While the event is open no confirmation expires, no
     seat is freed for silence and **Remind the unanswered** can't be pressed; the next lock's Remind starts fresh.
   - **Fill asks are withdrawn.** Each one still out is closed and its DM card edited to say the officer unlocked the
     event to change the roster.
   - **Lock by itself goes off** for this event, so the clock does not lock it again; an officer locks it, or switches Lock
     by itself back on in **Edit event**. The bot's fill requests paused at the lock are no longer paused. The sheet's reminder
     counts as sent: an unlock never brings a reminder DM, even past the reminder time.
   - The lock cards in the officer channel and the *"🔒 … is locked"* line in the sheet's thread are deleted (an event
     locked before the bot kept that line's id keeps the line); the health card comes back if the event had one. The
     lock's *Not rostered* notices are taken off the Me page, and so is the *seat released* notice of anyone put back to
     Join. Nobody gets a DM. One line in the event's thread and one
     audit line say who unlocked it.
   - **The next lock** works like any lock, from the board. Someone rostered again who already confirmed is not asked
     again; someone rostered again whose ask is still open keeps it, and its card shows their group now; someone newly
     rostered is asked. Someone who held an ask or a yes and is not rostered now has the ask closed, their card edited
     (*"… locked again without you on the roster, so this question is closed."*), and gets the *Not rostered* notice —
     never two of them for one raid. The lock box counts the same people: *"Only the 8 on the board are rostered, and
     nobody new is asked to confirm."*, *"…, and 1 newly rostered gets the Confirm or Can't make it DM."*; when someone
     holding an ask or a yes is left off, its last sentence says so (*"Bramble is left off the roster, so their Confirm ask
     closes."*, *"The 2 people left off the roster have their Confirm ask closed."*) in place of the pause or the deadline.
     Ticked, it says *"Everyone rostered who wasn't asked before gets the Confirm or Can't make it DM."*, or counts them
     when the board is the whole roster (*"The 2 newly rostered get …"*, *"Nobody new is asked to confirm."*). A first
     lock reads as before.

   **Start now** starts a locked event this minute, before its scheduled start — for a raid that forms early, so it can
   end when you are done. The first raid's start becomes the current minute (the seconds dropped) and every later raid of
   the event moves by the same amount. It works for any locked event, test or not, until its start; it is refused, one
   sentence each, for an event still open (*"This event is still open for signup, so lock it before starting it now."*),
   once it has started (*"This event has already started, so there is nothing to start."*), ended or cancelled, when its
   first raid has already ended (*"This event's first raid has already ended, so the event has started."*). When the
   same raid has another event starting this very minute, the box warns (*"Another Barrow Deeps event already starts this
   minute, so the two events start side by side."*, the first words a link to that event) and **Start now** still goes ahead.
   - **Where.** **Start now** in the event's **More** menu on the Events page (once, right under the greyed **End the
     event** whose note says it hasn't started) and beside that greyed **End the event** on the sheet card; on Loot ›
     Tonight beside *"This event hasn't started yet."* for a locked event with no council open; on the Discord lock card's second row (greyed
     once the event has started), on **End the event**'s *"The event hasn't started yet…"* screen (a **Start now** button
     beside Back) and `/raid start` (it asks which event when several are locked); plain text *"start tonight's raid
     now"*, *"we're starting"* or *"start the raid"* (always reviewed first; *"start a sheet"* still opens a signup sheet
     and *"start the loot council"* still opens the council); MCP `start_now`.
   - **It asks first**, the same box everywhere, titled *Start the Wed 9 Dec 10:20 PM event now?*: *"The event starts
     this minute and ends by itself at Thu 26 Nov 11:56 PM."* (an event of several raids: *"The event starts this
     minute, later raids move up, and it ends by itself at …"*) — an early Start now brings that end forward by the same
     amount —, then *"The 10 who answered each get a notice, and nobody gets a DM."* — or, while confirmations are
     unanswered, *"The 10 who answered each get a notice, and 3 confirmation asks keep their deadline."* —, then *"The
     event cannot be rescheduled or edited afterwards."* If anything it counts changes while the box is open, the fresh
     box is shown instead.
   - **Confirmations stay open.** The confirmation deadline does not move, so an unanswered Confirm / Can't make it ask
     keeps the deadline it had and nobody loses a seat because of Start now. No ask outlives its raid: when the raid
     ends — **End the event** or the bot's own close — every Confirm ask still unanswered closes as *no answer in
     time*, its card edited to *"Barrow Deeps on Wed 9 Dec has ended, so this question is closed."* No seat is freed and
     nobody gets a notice or a DM. A **Reopen** within the hour leaves those asks closed and asks nobody again.
   - **Who is told.** Everyone who answered gets a notice on the Me page and `/me view`: *"Barrow Deeps has started, at
     Thu 26 Nov 8:56 PM instead of Wed 9 Dec 10:20 PM."*; the sheet, the lock cards and every open Confirm or fill-ask
     card are edited in place to the new time. Nobody gets a DM. One line in the event's thread and one audit line say
     who started it.
   - **Afterwards** the event has started like any other: **End the event** works — on every raid of the event, since
     an event has started when its first raid has —, moving its start and **Unlock** are closed, and a new
     fill ask closes at once because its deadline is the start.
5. **Confirmation deadline** — `confirm_hours_before` [6 h] before the slot, anyone who hasn't answered
   counts as out; their seat is released and their confirmation card is edited to say so (never a new DM). Only someone who
   was actually asked can time out: a seat whose confirmation never went out (an interrupted lock) is never freed for
   "no answer". **Remind the unanswered** (the lock card's second row, the same button on the site's locked event) sends the Confirm / Can't
   DM again to everyone still unanswered — the same ask, the same deadline — at most once an hour per event; the ones
   waiting on the site aren't DMed. It asks first, on both surfaces, with the same sentences: *"The 3 rostered who
   haven't answered get their Confirm or Can't make it DM again. One more waits on the site with DMs off. Remind works
   once an hour."* The older Confirm card loses its buttons and reads *A newer reminder for … is below*, so only the newest card answers. Two officers pressing it at once send one round; the second is told who reminded.
6. **Fill seats…** — the bot asks people on its own (*Who fills open seats*) only after lock (before lock an officer sends suggestions, see
   *Suggestions* above). Whenever a seat frees (decline, callout, absence, missed
   confirmation, officer removal) and `autofill` is on [on], the bot DMs the next best people, in the suggestions' cost
   order: joiners the lock left off and *Bench* answers first → the schedule's regulars who haven't answered (every
   main while it has none; on a one-off, every main) → other members → **swaps** (a rostered player's declared flex
   role, offspec or alt in the needed role; never the spec the lock already moved them to). On every event (a schedule's or a one-off)
   a swap is not sent on its own: the lock card shows it under *Suggested* and an officer presses **Ask** (or Fill
   seats); the updates thread says so once. A swap goes out only when the role it vacates stays covered; otherwise the bot looks ahead
   for someone on the bench, or anyone else who could play that role, and sends both asks tied together — the swap and its backfill — and
   nothing changes until both say yes (the first yes waits; the second makes both changes and tells the first);
   a no (or silence) from either withdraws the other — its card is edited to "never mind". It asks the shortfall + 1 at a
   time, never more than 3 outstanding, and never asks someone who is rostered on another raid within 4 hours or
   absent. A fill DM that can't be delivered leaves the ask on the person's Me page (same deadline; the lock card counts
   "N wait on the site") — never a no. **Pause the bot's fill requests** (the lock card's second row, the same button on the site's
   locked event) stops the bot asking anyone on its own for every raid of that event; an officer's own *Fill seats…* / *Ask* still
   sends, and *Resume the bot's fill requests* picks up where it left off. Every fill DM says when silence starts counting as no: `fill_ask_hours` [4 h] after
   it was sent, never later than the event's start; the updates thread logs the timeout and the next person is
   asked. A yes goes straight into the freed seat (a swap changes the seat in place). A roster that is full but
   short a tank or healer has no seat for a newcomer, so only swaps are asked for it; a yes that finds every seat
   taken meanwhile is a Join, not rostered, and the bot says so (move them in on the board). Officers can run a batch
   by hand: **Fill seats…** in an event's **More** on the Events page (locked events) or on the lock card in the roster channel, and
   `/raid fill`, first show the batch — what is short, who is still being waited on, each seat with its alternates,
   and **exactly the asks Send DMs**, one per line: who, as which character and spec, for which short role, a role
   swap marked **SWAP** (with the role it leaves) and its tied backfill named; what waits under the 3-at-a-time cap;
   what stays short — then *Send N asks* or *Cancel*. Send sends only what was shown: if the board or the answers
   changed the plan meanwhile, nothing is sent and the batch is shown again as it is now; when another officer pressed
   first the screen says so ("Already sent by Jon at 8:12 PM — the plan is redrawn"). An officer's Send includes
   the role swaps it lists. On a very long list the reasons go first, then the last seat lines ("+N more seats"); when
   even the batch can't fit one screen, the screen lists the asks of the first seats that fit and the button reads
   **Send these N (the rest on the site)** — it DMs exactly those; the site's Fill seats… sends the rest. **Withdraw an ask…**
   on the same screen (and *Withdraw* on an ask in the site's event detail) closes an ask already out before its
   deadline: its card says "never mind", its tied half is released.
   `/raid fill preview:true` shows the same batch without a Send button. With `autofill` off
   nothing is asked until an officer presses Fill seats…. On the site one button opens the right screen — **Suggest…**
   before the lock, **Fill seats…** after it, the Discord cards' own words; when a role swap waits for you (any event, a
   one-off too), a banner above the roster says *Waiting on you: …* with Fill seats…, and the fill state is a sentence
   ("Asking for open seats — waiting for answers (1 on the site)."; a closed event's is "The event is finished.").
7. **Raid** — `/raid loot` (or the lock card's **Loot**, or Loot › Tonight on the site) opens the loot council;
   `/raid end` ends that raid and its council (§9) — so does **End the event** on the lock card's second row and on the
   site's locked event (**More › End the event**), both after the scheduled start (before it: *"The event hasn't started
   yet. Before the start, use Cancel instead."*, with **Start now** beside it — §Lock) and both through one confirm screen with the same sentence
   (*"Barrow Deeps on Wed 9 Dec is finished and its loot council closes with 6 awards and 1 override. The summary posts in the council's
   thread. Reopen works for an hour if this was a mistake."*; with no council: *"Barrow Deeps on Wed 9 Dec is finished. The sheet and the
   lock card close and no more fill asks go out. Reopen works for an hour if this was a mistake."*). Ended by mistake? The closed
   officer card keeps a **Reopen** button (and the event under History on the Events page has **More › Reopen**) for an hour: the event goes back to
   locked with its roster and asks as they were (the loot council stays archived — open it again with /raid loot).
   Never a cancelled event, and not after its scheduled close. An event the bot ended itself at its close can be
   reopened for a day, and the bot never ends it again: an officer does.
8. **Close** — 3 h after its scheduled end (start + the raid's length) the event is **done** and the sheet says so.
   An event nobody locked (Lock by itself off) closes the same way, quietly: the sheet is edited, nothing new is posted.
   In History it shows *Board, as it stood* (the officers' groups, *Placed*) instead of a locked roster.

**Reading an event.** `/raid health` works at any time: on an open sheet the health card, on a locked event a brief with
rostered against the seats, what is short (role icon + number), the confirmations tally and the fill state in words —
officers also see who is waiting and the lock card's buttons; members see the counts only. On the site a sheet shows,
under its role counts, who could cover a short role (officers) and the party buffs nobody in the event brings (icons only in one dashed frame, the names in its tooltip; shown once someone has joined); links to the sheet, the officer card and the updates thread in Discord; and, once locked, *Playing an
offspec* and *Regulars not rostered* (one member per line, the spec icon alone) — that is a test event's card on the
Test bench; an event on the Events page reads in its sections, its fill asks and callouts under **More › Asks and
callouts…**. An event's **What happened · N lines** lists its fill
asks (who answered for whom, which wait on the site), callouts with their notes, and the **log** — every line with its
time in words, lines only officers would read marked *officers*. Past events are the Events page's **History** (20 at a
time, **Show older** for more); each opens read only, its board as it was locked.

**Moving an event, and its own sheet timing (officers).** One event can move to another start without touching its
schedule: every raid of it moves together and keeps its gap to the first (counted in real time, also across a clocks
change night). Answers stand — nobody answers again, and pins, the board and a locked roster stay as they are. Away
answers are worked out again for the new day: an away row goes when the absence no longer covers the new day, and
someone away on the new day who hadn't answered is marked away. Everyone who answered gets a notice on the Me page and
in `/me view` (*"Barrow Deeps now starts Wed 2 Dec 8:00 PM."*); nobody gets a DM. The sheet is edited in place (the same
message), the officer cards follow, and every card still waiting for an answer — a Confirm / Can't make it card, a fill
ask — is edited to show the new time with its buttons, so the ask they hold still works. A confirm-by moves with the event;
one the move would leave in the past is set to within the hour. A fill ask keeps its own deadline. Moving an event whose
lock time is then past locks it at the scheduler's next minute, and the confirm says so first. Before the lock an event
can also take its own settings, kept on that event alone (its schedule is never changed): the **sheet timing** — the
reminder (on or off, and when), the lock, Lock by itself and Fill empty seats from people who joined, confirm-by, who fills open seats and how long a fill ask waits —, whether the
rostered are **asked to confirm**, the **priority** (first to join, or the five weights: Regular, Rank, Main character,
Sat out last time, Signed up early — a one-off can switch to priority and back) and each raid's **split**. An event
carries its own priority from the moment it opens, so a later change to its schedule or its raid no longer changes it
(an event already open when this came in keeps the priority it had). Once the roster locks only the start,
who fills open seats and how long the bot waits for each answer can change; the rest is refused in one sentence each (*"Asking the rostered to
confirm is fixed once the roster locks."*, *"How an event locks is fixed once its roster locks."*, *"The priority is fixed once the roster locks, because the roster is already
chosen."*). Switching the seat order says what decides it now (*"Join order no longer decides the seats."* or
*"The first to join now get the seats, whatever the priority."*), and the sheet, the member's own line, the Me page and
the bot's answers follow the event's own choice. A weight changed applies to every raid of the event, each keeping its
other weights. A reminder that is off moves with a lock set earlier than it, so the officers' check still comes before
the lock. A new lock time is told to everyone who answered, as a new start is; a change to the confirmation, the
priority or the split tells nobody. The confirm
reads, for example, *"The event moves to Wed 2 Dec 8:00 PM. All 7 answers stand, and each person gets a notice. The
sheet in Discord shows the new time."*; it names people also on another event that night when there are any. The first
sentence says only what really changes: the move, this event's own settings (*"For this event, an officer fills open seats."*),
or both (*"… moves to Wed 2 Dec 8:00 PM with its own lock time."*). An event is refused in one sentence when it is finished
or cancelled, when it has already started (*"This event has started, so it can't move."* — its timing doesn't change
either), when the start is in the past (*"Fri 20 Nov 7:00 PM is in the past, so the event stays at Thu 10 Dec 6:30
PM."*), when nothing would change, and when its raid already has another event at that minute. A moved event still counts as the event of the date its schedule gave it: that date never opens a second sheet, and
the schedule's next events open on time wherever the moved one now sits. Moved exactly onto another night of its schedule
that hasn't opened yet, it becomes that night's event, and the confirm says so (*"That night's Raid nights event is this
one."*). When a schedule's event time changes while its event is open or locked — a later hour, past midnight or another
weekday — the bot decides once, at that save, which new time the event stands for: the event time put in place of the one
it came from (two changed at once pair up by time, whatever order they were typed in), in the same lockout as the event
(a raid with no first opening: the same Monday-to-Sunday week). The event keeps its old time, that lockout gets no
second event, and the next one opens at the new time; a new time that falls in the next lockout opens there. An event
time that was only taken away stands for nothing new, an event already finished or cancelled is never changed, a
cancelled event gives back the night it stood for (it opens after all), and a schedule with two event times keeps both:
editing one never stops the other opening. An edit that gives the event's own time back — Tuesday moved to Wednesday, then
both Tuesday and Wednesday set — makes the event answer for its Tuesday alone, and that Wednesday opens a sheet of its own. Lockouts, the alt filter and *also on another event* read the new
start. **Where:** on the Events page, an open or locked event's **Edit event** (§4 *The Events page*): its day and time, its
raids and every one of its own settings in one editor — *From signup to raid* (Lock, Lock by itself with Fill empty seats from people who joined under it, Signup Reminder and when it Goes out, Ask everyone rostered to confirm and
Confirm by, Open seats and how long an ask waits, each switch with its (?) — §1a *The four switches*),
*Priority* (Seat order: First to join or By priority, the five weights from 0 to 6 — hidden for one raid seated First to
join, which goes by answer order whatever they say — and each raid's split) — all
picked from lists, the same labels as the Schedules page's editor. **Save** shows the bot's box first: each change as
*label: old → new* (*Locks: 24 hours before → 12 hours before*), then what changes, who is told and what can still be
undone; if the event changed meanwhile the box comes back with the new facts and waits again. **Cancel event** sits at the
editor's foot too, with the same box as on the event's page. After the lock the
editor shows only who fills open seats and how long the bot waits for each answer; once the event has started it shows only its
*Raids* until the roster locks and its *Channels* (*"This event has started, so only its raids and channels can change."*), which change until it ends — see §2 *A
schedule's or an event's own channels* (the box says what moves, *"The signup sheet moves to #alt-signups with every
answer."*, then *"Nobody gets a DM."*). The split moved here from **More**. Plain text says it (*"move tonight's Barrow Deeps
to Wednesday 8 PM"*, *"lock Thursday's event 12 hours before"*; the diff prints the same confirm, and a time the clocks
skip or pass twice that night is refused: *"That time doesn't exist that night because the clocks go forward. Pick
another time."*). MCP's `reschedule_run` previews first and sends the preview's `rev` back. If someone changed the event
between the confirm and the press, nothing is saved (*"Someone changed this event a moment ago, so nothing was saved.
Check it and try again."*). In Discord, `/raid reschedule` (officers) asks which event when several are open, shows the same box asking for the time, and **Pick the day and time** opens a day, an hour and the minutes in quarter hours (*Later than this…* asks for the week first). The box then says what the move does, with **Move**, **Pick another time** and **Back**; a time the clocks skip or pass twice is the refusal with **Back** alone, never shifted. `/raid edit` (officers) is Edit event: a line per setting it may change now, in the same words, each change shown as *old → new*. **Change a setting** opens one setting at a time from a list (the five weights together in one box of five lists, each raid's split on one screen), and **Review changes** shows the bot's box with **Save**. A box that changed while it was open comes back with the new facts and waits again. If the roster locked meanwhile, the box says what is now fixed, with **Back** alone, and nothing is saved.

**Changing the raids of an open event (officers).** Until the roster locks, one event's lineup can change: a raid added
after the first, one taken out, the later raids put in another order, or a raid's number of rosters changed. The first
raid stays (*"The first raid of an event can't change. Start a new event instead."*), the four-raid limit and the order of
the starts hold as for a schedule, and a raid the game doesn't have is refused. Each raid without its own start begins
when the one before it ends, so taking out the second raid brings the third forward, and a new order moves every raid
after the first. The confirm says the first change (*"Barrow Deeps goes from two rosters to one."*, *"Onyxia's Lair
joins the lineup after Hyjal Summit."*) and, on the site, lists every change above it (*Barrow Deeps: 2 rosters → 1
roster*). When a raid that stays starts at another time the confirm gives its new time (*"Onyxia's Lair now starts at
9:30 PM."*) and everyone who answered gets a notice on the Me page and in `/me view`
(*"Onyxia's Lair now starts Thu 10 Dec 9:30 PM."*), as when an event moves. Adding a raid that hasn't first opened by its
start is allowed, and the confirm says when it opens. Only that event changes — its schedule keeps its own lineup, and the
confirm says so on a schedule's event when it has room. The first raid's answers are never touched, and every raid of the new lineup takes
them, a new raid included (*"All 18 answers stand."*). A raid that stays keeps its board, its pins
and the plans to leave before it, in its new place. A raid going down to fewer rosters loses the board places (and their
pins) on the rosters that go: those people stay joined and go back to Not placed, and the confirm always says so
(*"Moves made on the removed roster are dropped."*). A raid taken out is cancelled with what it held, always counted in
the confirm (*"Barrow Deeps is taken out with its 3 board places, 1 pin and 1 plan to leave early."*); an open ask on
it closes and its card says so. A raid taken out answers as itself afterwards: cancelling it again says it is already
cancelled and never touches the event. Nobody gets a DM: the sheet is edited in place to the new lineup (*Hyjal Summit,
then Onyxia's Lair*), and the event's thread hears it. Once the roster locks the lineup is fixed (*"The lineup is fixed
once the roster locks."*). **Where:** plain text (*"add onyxia after tonight's Barrow Deeps"*, *"take onyxia out of
Thursday's event"* — the later raids are named in order, *"barrow deeps x2, onyxia"*, or *"none"* for the first raid alone;
a raid that stays after the same raid as before keeps its own start, so adding a raid at the end moves nobody's night)
and MCP's `edit_lineup` (the whole lineup, previewed first, its `rev` sent back); an event changed meanwhile is refused as
when it moves. On the site it is the event's **Edit event** (§4 *The Events page*). In Discord, `/raid lineup` (officers) asks which
event when several are open and lists its raids, one line each with its rosters and start (*2. Onyxia's Lair · 1 roster ·
9:30 PM*). **Add a raid** picks one the event doesn't hold yet, until it holds four (*"An event holds at most 4 raids."*).
**Pick a step** opens one raid: its rosters, its start (*When Hyjal Summit ends · 9:30 PM* first, then quarter hours after
the raid before it), **Move earlier**, **Move later** and **Remove** — the first raid offers its rosters alone. Moving or
removing a raid puts every raid after it back to starting when the one before it ends. A new start for one raid moves
every raid after it by as much, so they keep their gaps. **Review changes** shows the
same box as the site with **Save lineup**; if the roster locked meanwhile, the box says the lineup is fixed, with
**Back** alone, and nothing is saved. A locked event's `/raid lineup` says so at once.

Seat selection at lock is deterministic: the raid's minimums (filled first, never a stop), buff synergy, the comp policy's
standing instructions, officer pins, and the schedule's **weights** (the raid's unless the schedule sets its own) —
rank (the in-game rank once the guild's roster is read, §8; else core > raider > trial), main over alt, sat out last window (matched by member, so a Discord rename keeps it),
earlier signup, and being one of the schedule's **regulars** on their regular character. A one-off is first come
instead (see *A schedule's event or a one-off* above). A comp-policy line such
as "at least 3 healers" raises that role's minimum and leaves the others (the raid's tank minimum stays). Officers tune the weights per raid (*Selection weights* in `/gm config
raid`, the Raids page, or plain text: "weight rank 5 for Barrow Deeps").

If you can't make an event you joined: press *No thanks* on an open sheet, *Can't make it* on a locked one, or
`/raid out` (a box asks for an optional note; it goes to the event's updates thread for officers, not to the public sheet). After
lock this releases your seat immediately and the bench is asked; *Can't make it* is recorded as a callout like `/raid
out` (hours before, late after the lock). The same two words mean the same thing on every surface, before and after
lock: **No thanks** is an answer change (no record), **Can't make it** is a callout with an optional note for the
officers. On the Me page *My raids and absences* has Join · Tentative · Bench · No thanks while the sheet is open and *Can't make it…* (with
the note box) once it is locked; your own "I can't make tonight" in plain text is a callout too, note or not — also
when an officer presses Apply on your request for you.

**Officers record anything a member can do, for them, from one place per surface.** In Discord: `/raid set
member:<someone>` (optionally `what:` to go straight to one thing) picks the event first — only events where something
applies to that person, never a test event (answer for puppets with `/gm test answer` or the Test bench) — then offers **only what applies to them on that event**, in the members' own words, raid-night
first: *Confirm for them* / *Can't make it for them* (their open Confirm ask; the box's title names it) · *Confirm their fill* / *No to their fill*
(their open seat or swap question) · *Record a callout…* (with an optional note; before lock it is No thanks + the
callout) · *Join* (as which character, "as <alt>") · *Tentative* · *Bench* · *No thanks* · *Pin to roster* / *Keep off the roster* /
*Unpin* (open sheet). *Join* and *Bench* then ask **Plays which spec?** — any spec of that character's class (its own
spec first, then its offspec, then the rest of the class), the one it plays now picked already, and another spec is a
role switch (below). For someone rostered on a locked event a spec of the same role is fine
(their seat stays a healer seat); *Play another character* on a character of another role moves their seat to that
role, and the box says so first (*"Kestrel plays Thornpaw and moves from healer to melee on the roster."*). The confirm screen is the bot's box, the same one the site's ⋮ menu
shows: what happens and who is told — *"Kestrel goes to No thanks for Barrow Deeps on Tue 9 Dec. No callout is
recorded. They see it on their Me page."* — under a title that names them (*Record a callout for Kestrel?*, *Keep
Kestrel off the roster?*; an answer is *Answer for someone*), and its button says what it does (*Record answer*,
*Record the callout*, *Keep off*). If the member pressed something meanwhile, the press shows the box again under
*"This changed while the box was open. Read it again before you press."* and writes nothing; press again to go
ahead. What the bot would refuse — a
spec of another class, an action that no longer applies — is that one sentence with
**Back** alone. On your own record it is your own answer, so the screen promises no notice. On
the site every row of a sheet (joined, Bench, No thanks, and the *not answered* list) has a **⋮ menu** with the same
list, and **Answer for someone** beside the event's headcount does it for anyone who hasn't answered yet (its Member list leaves out everyone with an answer on the sheet): the bot's box with *Member*, *Answer* (Join, Tentative, Bench or No thanks) and *Character* (a character and the spec it plays), each pick shown in the bot's sentences before **Record answer**; a callout stays on the row's ⋮, in the same box with a *Note for the officers* field. Plain text ("Kestrel can't make it tonight,
her baby is sick" is a callout; "set Kestrel to No thanks" is not) and MCP `set_answer` (`out` is a callout unless
`callout=false`) do the same. Whatever an officer records for someone reaches them as a **notice** on their Me page and
in `/me view` ("Jon set you to No thanks for Barrow Deeps Tue 7:30 PM"), and an open DM card of theirs is edited to
*answered for you by Jon* — never a new DM. After the lock an answer recorded for someone from an officer's place (the
Signups **⋮**, **Answer for someone**, `/raid set`, plain text, MCP `set_answer`) works for anyone — yourself and someone
who never answered included — and is quiet (*Nobody gets a DM.*, and no notice): **Join** records their answer and they wait in *Not rostered* for you to put them on the board (a
rostered person's seat follows a new character or spec at once), **Bench** is the answer only, **Tentative** opens a
rostered person's seat as No thanks does (for anyone else it is the answer only), and **No thanks** takes
their seat with no callout recorded and no fill ask. **Record a callout** stays what it was: their seat is asked for
like any *Can't make it*. Pins are officers' planning: nobody is told, and after the lock a pin is refused (*The roster
is already locked, and a pin only shapes the lock.*). When an officer drags someone onto a locked board, the event's
thread says *in* — nobody is asked to confirm. In plain text an officer's own *"I can't make it"* (or No thanks about
themselves) is still recorded as a callout, as any member's is. A member's own places (the sheet's buttons, the Me page) refuse Join,
Tentative, Bench and No thanks after the lock for everyone, officers included; *Can't make it* is always there.

**Role switches (an officer picks the spec someone plays).** An event's page on the site has a **Role switches**
section when one of its raids is short of a tank or healer minimum: *Hyjal Summit is short* with the role icon and how
many, then **Show N possible switches** — one line per person: *Nyx: Shadow → Holy*, *Nyx: Nyx, Shadow → Nyxbear,
Guardian* when it is another character, *Tavi: no answer yet → Holy* for someone who hasn't joined, and the raids it
helps beside it. The lines are the bot's own suggestions for those seats (the same ones **Suggest…** shows before the
lock and **Fill seats…** after it), the suggestion first and then the alternates. Before the lock, **Switch** changes
their answer: they are Join as that spec for the whole event — the answer is one for the evening, so every raid of it
they stay for plays them as that spec (a raid they leave before is not changed). They get a notice, nobody gets a DM,
and you can switch them back until the event starts (*"Nyx plays Holy for Hyjal Summit and Barrow Deeps, not Shadow."*). On
your own line the box speaks to you (*"You play Holy for Hyjal Summit, not Shadow."*). For someone who hasn't joined
the button is **Answer for them**: it records their Join as that spec, as **Answer for someone** does. After the lock
a line for someone rostered is still **Switch**: their seat in that raid plays the new spec at once, and nobody is told
(*"Sham's seat plays Restoration for Barrow Deeps, not Enhancement. Nobody gets a DM. You can switch them back until the
event starts."*). A line for someone not rostered is **Ask** — an offer of an open seat, as **Fill seats…** sends: a DM
with Yes and No, or a card on their Me page with DMs off, and they take a seat only when they say yes (your own line is
left out then). A swap that needs someone else to cover the role it leaves is not on this list; it stays on **Suggest…** before
the lock and **Fill seats…** after it. When a raid is short but no line can help, the section says why in one
sentence: the regulars who haven't answered are counted as coming, the asks already out cover it, the only switches
need a cover (**Suggest…** / **Fill seats…** shows them), or nobody free can play the role. If the list changed since
you opened it, the press is refused and the fresh list shows. The same line is in that member's **⋮** under Signups
(*Switch: Holy*), so you can switch them from their own name without opening the list. The spec may be any spec of the character's class, whether or not
the character has it registered, so every switch has its way back; a spec of another class is refused (*"Nyx doesn't play Fire."*). In Discord, `/raid set` → *Join*
(or *Bench*, or *Play another spec* for someone who joined) → **Plays which spec?** does it. Plain text ("set Nyx to Join as Holy"), **Answer for someone** and MCP
`set_answer` with `spec` do the same, before and after the lock: once the event is locked, someone who holds a seat
has that seat switched at once, quietly (no notice, no DM). Every switch is in the event's log and the ops feed with
who made it.

**A switch for one raid of the event.** On an event of several raids (a 20-man, then two 10-mans) an officer can
switch someone for ONE raid, before or after the lock: a Shadow priest heals the 10-mans as Holy and stays Shadow in the
20-man. Their answer stays as it is for the other raids, and the switch counts wherever that raid's roster lands
them — its board, what it is short of, Auto-fill groups, Preview lock and the lock itself, both with the fill and as
the board stands. With the fill the switch is fixed: the lock may leave them out of that raid, never put them in
another spec there. They need a Join or Bench answer, not a place on the board. Where:
- the raid's board: the member's **⋮** offers each other spec their character plays (*Play as Holy in this raid*) and,
  once switched, the way back (*Play as Shadow again in this raid*). One press switches them, with no box to confirm;
- **Role switches**: on an event of several raids the **Switch** box has a **For which raid?** choice inside it: each
  raid the line helps by name, then *The whole event*. It opens on the first raid the line helps when it doesn't help
  every raid they play, else on the whole event. The Signups row's *Switch: Holy* still means the whole event;
- Discord: `/raid set` → *Play another spec* (or *Join*) → **Plays which spec?** → **For which raid?** (*The whole
  event* or a raid by name). For someone on Bench or with no answer, *Join* with one raid records both: they join for
  the whole event as their own spec and play the picked spec in that raid (*"Nyx joins as Shadow and plays Holy for
  Barrow Deeps."*). *The whole event* always replaces a switch for one raid, even with their own spec;
- plain text: "Nyx plays Holy for Barrow Deeps only" or "set Nyx to Holy in the 10-mans" switches that raid alone (a
  size names the raid when only one raid of the event has it; otherwise the bot names the event's raids). A Join or
  Bench asked for in the same sentence is recorded too. A raid named without a spec is refused in the review;
  "…for the whole event", or no raid named, is the whole-event switch. A role switch is always reviewed first;
- MCP: `set_answer` with `spec` and `raid` (its name or id; left out = the whole event).

The box says what changes for that raid and what stays (*"Nyx plays Holy for Barrow Deeps and stays Shadow for Hyjal
Summit."*), who is told (*"They get a notice, and nobody gets a DM."*; after that raid's lock *"Nobody gets a DM."*
and no notice) and that you can switch them back until the event starts; on your own line it speaks to you. The member gets one notice on their Me page naming the raid and the spec,
and their Me page row for that raid (and the members' event page) says *You play Holy for Barrow Deeps.*; the public
signup sheet keeps showing their answer. Their own word wins: if they later answer with another character, or their
answer becomes what the switch says, the switch is dropped with one line in the event's log; a Bench keeps it, a No
thanks drops it. A later switch for the whole event replaces it, and its box says so (*"This replaces their switch
for Barrow Deeps."*). A switch to another character puts that character on that raid's seat, and the loot records that character; if that character is later retired, moved to another member or no longer plays the spec, the switch is dropped with a line in the log. After that raid's lock the
switch is written onto their seat there at once (the board's ⋮ still offers *Play as …*); after an **Unlock** the switch is back on the board with the event (if the
locked seat was changed after the lock, the seat wins and the switch is dropped). A single-raid event has no such
choice: a switch there is the whole event.

**Your assignments.** What you keep up in a raid (a debuff, a curse or judgement, your totems, your blessings, a label you are on)
shows under that event on the Me page, before and after the lock. In `/me view` it shows under the event in *Rosters*
once you are rostered, and before the lock in *Assignments*. You get no DM about it.

**Your inbox (Me page, `/me view`).** Asks — what you must act on — come first, one card each: what it is (*Confirm
your seat*, *A seat is open*, *Could you switch?*, *Could you come?*), the event, the spec icon you'd play (its tooltip
says *as Holy*), the group it puts you in
(spec icons, one member per line), *answer by Tue 6:30 PM*, and the two buttons. Pressing one is the same as pressing
the DM's button — the card shows the reply, and a second answer (from another device, or the DM) is refused with what
the first was (*"Already answered (yes, by Kestrel at 5:12 PM)."*). A tied pair you said yes to shows *waiting for
Kestrel's answer*. Under the asks, your **Notices**: outcomes the bot used to DM, or never told you, now land here
instead — *not rostered* at lock (how many seats, how many joined, and that a freed seat would reach you), a seat
released (by the board, an absence, a missed confirmation), something an officer answered for you, an event cancelled,
a schedule you were a regular of removed, your application's decision, a loot award (a
correction reaches both — the one who gets the item and the one who held it). Notices
are kept 30 days (the newest 20); *Mark read* clears the bold. **DMs off** changes where asks wait, never whether you
are asked: before lock and for confirmations you are asked in the same order as everyone else, on the Me page, with
the same deadline (the lock card and the updates thread mark it *(site)*). After lock, in the last hours before the
start (when a fill ask can no longer last its whole wait), a seat offered to someone with DMs off is also offered to
the next person a DM can reach, at the same time: the first yes takes the seat and the other ask closes (*"Never mind the seat question for …. Someone else took the
seat first."*).

**Where the buttons are (site and Discord).** One label per verb, the same on the site and on the Discord cards. On
the Events page an event's header holds **Edit event** · **Lock now** · **More** (the rest of the verbs
below, §4 *The Events page*), with **Cancel event** at Activity's right. A test event's card on the Test bench keeps the
older layout: its actions sit in one bar under its board and never move: *Cancel event…* far left (and, once locked, *End the event*),
then on the right — before the lock **Suggest…** · **Preview lock** · **Lock now**; after it **Remind the unanswered** ·
**Pause the bot's fill requests** · **Fill seats…** · **Loot**; what does not apply yet is greyed with the reason. The card's
**⋮ menu** (top right) holds *Re-post sheet…*. The board's own tools sit above the groups: **Place the rest**, *Propose
roster/splits…*, and *Clear* set apart. Officer cards in Discord use the same fixed order — Open the board · Lock now ·
Fill seats… · Loot · Cancel event… (the *Suggested* block has its own row: **Ask** · **Suggest…**), and the lock card adds
a second row: **Remind the unanswered** · **Pause the bot's fill requests** · **Start now** · **Unlock** · **End the event**. **One confirm screen, the same
words everywhere.** Before a lock, a cancel, clearing the test bench, deciding an application or approving / dismissing
a news proposal, the bot shows one sentence computed from the event as it stands — for a lock with Auto-fill empty roster slots ticked: *"Everyone on the board keeps
their place, and the lock fills the open slots from Not placed. 16 of the 18 rostered get the Confirm or Can't make it DM and 2 see it on the site. They have until Tue 9 Dec
6:30 PM to answer."*; on a one-off: *"On a one-off event Join is the commitment, so nobody is asked to confirm."* — then the verb's own button (*Lock*, *Cancel event*, *Send reminder*, *End the event*, *Approve*…), **<verb> with a
note** where a note makes sense, and **Back**. In Discord, Lock, Cancel event, Send reminder and End the event print the very
box the site's confirm shows — its title, its sentences, its verb; a box that changed while it was open is shown again
first, and one that can't go ahead says why with Back alone. The site's dialogs print the
very same sentence (it comes from the bot, the page never writes its own), so no surface promises a DM the bot would
not send. Tables (Me, Members, Raids, Auras)
share one edit mode: an Edit button in the header, then a footer with any reset far left and *Cancel* / *Save changes*
on the right. Config's **Settings** and **Channels** are edit modes too (**Edit settings** / **Edit**, then one Save, reviewed like any other); only the loot-log switch saves as you flip it, and the news keywords when you leave the field (*✓ saved*). **How much a Save asks depends on what it
does** (the same rule on every surface): a routine, reversible edit (a note, a status, a strength, an hour) saves at once
and the toast says what happened — *"2 saved"*, or *"1 saved, 1 refused"*, never a bare "saved". A change that moves
where things post or who counts — a channel, the timezone, an officer role, a schedule removed or paused, a buff's scope
or stacking family, an aura reset, applications closed, plain text in DMs or the ops channel — or one with a
consequence (regulars coming off a schedule, say) opens a **Review** first: one block per thing it writes, each setting
*current → new*, any part the bot would refuse already marked ⛔, the consequences in a yellow box, then **Apply N
changes** or **Back to edits** (your draft stays). After Apply the same window lists ✅ / ⛔ per write — a refused one
names why, and nothing else was changed; the table stays in edit mode holding only what was refused. Each thing is one
write: a buff's fields save together or not at all. If someone else saved the same settings while you were editing, the
Save is refused (*"…changed since you looked"*) and your edits are kept — reload to see their change. If the review sat
open past ten minutes it is checked again on Apply and goes through when nothing moved; after a bot restart it says
*"The bot restarted — review again"* and shows the fresh lines. Pages update on their own.
Every yes/no DM (confirmations and fill asks) reads **Confirm / Can't make it**;
a pre-lock ask reads **Yes, as <spec>** / **No**.
An event is locked once, whoever asks first — the site, a card, chat, MCP or the schedule: a second *Lock now* while the
roster is being built is told the groups are already being built. A move made while the lock (or *Place the rest*) is
building them waits, then is refused as *"the board changed since you looked"* instead of being lost; check the board and
move again.

### A raid team event

A schedule or a one-off event is one of two kinds, picked at the top of New schedule, Edit schedule and New event under
**How people join**. **Signups** is the signup sheet described above. **Raid team** has no signup sheet: every raider is
expected unless they are absent. A schedule can switch kind at any time. Events that are already open keep theirs.

**Who is available.** A raider has a linked character at the in-game rank Config › Settings › **Raiders** names, or above
it, or is marked **Always a raider** on the Members page. A schedule with regulars expects its regulars instead. A raider with an absence that day is under **Away**. A raider
rostered on another event at the same hours, or already rostered for that raid this lockout, is under **Can't make it**
with the reason. The bot checks again every minute until the roster is posted, so an absence recorded late still counts.
**Guests** are the people officers add with **Add a guest**. A member whose character isn't linked counts as a guest, and
the form names them. A member can press **Can't make it** or **I'll be there** on the event's page or their Me page.

**Officers.** The event opens a week before it starts, so there is time to build the board. Drag people into groups or
press **Auto-fill groups**, as on any event. **Post roster** is where *Lock now* would be. It keeps the board exactly as
it stands and posts it in Discord. Nothing posts on its own, and nobody gets a DM. After that the board still moves, and
the post follows. These steps do not exist on a raid team event: a time the sheet opens, Lock by itself, the signup reminder,
the lock confirmation DMs, the bot's fill requests, and *Unlock*.

Its **Roster post** settings, on the schedule or on the event:

- **Confirmation buttons** (off by default) put **I'll be there** and **Can't make it** under the roster post. I'll be
  there puts a ✅ beside the name, and the post counts how many said so. No answer keeps the seat. Can't make it opens
  the seat and tells the officers in the event's updates thread. Someone can change from one to the other until the
  event ends. They get their seat back if it is still open, else an officer places them. The Post roster box has the
  same choice for that event, **Ask everyone on the roster to confirm**. It starts as the event is set, and the schedule
  keeps its own setting.
- **Confirmation reminder** (off by default) posts one message under the roster, that long before the raid. It pings only
  the rostered people who haven't answered. No reminder goes out when the roster is posted after that hour.
- **Ping the roster** (off by default) ticks *Ping everyone on the roster* in the Post roster box.

**Send confirmation reminder** beside *Message the roster* sends the same reminder at once, at most once an hour.

Attendance counts who was rostered. A raider left out of a posted roster never counts as a miss, because they didn't
sign up. In plain text: *"make the Tuesday schedule a raid team"*, *"turn on confirmation buttons for Tuesday"*, *"remind
the people who haven't confirmed tonight"*. Over MCP: `open_run` with `raid_team`, `schedule_set` with `raid_team`,
`confirm_buttons`, `confirm_remind_hours` and `roster_ping`, and `remind_unconfirmed`. The schedule and event screens in Discord
don't offer the kind yet. A choice of times always uses signups.

### A choice of times

When the officers don't know which night works, they offer several times for one raid and let people say which they
can make. The card in the signup channel lists every time ("Thu 10 Dec 9:30 PM") with how many tanks, healers and
damage dealers could play it on the line under it. Under the times the card lists everyone who answered and every raider who hasn't, one per line, so you can find your own name. A raider has a linked character at the in-game rank Config › Settings › **Raiders** names, or above it. Other members and guests are listed once they answer. Press **Pick my times**, choose your character and its spec and tick every time you can make. Your answer saves as soon as the times list closes, and the top of the picker then shows the times you picked. Changing the character or spec afterwards saves again;
press **Pick my times** again to see and change your answer: it opens with the times you picked, in your own clock. **Can't make any** says so. The Me page on the site has the same picker under
**Times to pick**. You are placed in at most one of the times, even with several characters.

**Officers.** `/raid times` › **Offer new times** (a raid, each time from the day, hour and minutes selects, and when
answers close), or **New event** › **Choice of times** on the site. Up to 10 times, at least 2, and up to 5 choices open at
once. The plan is on the site under Events › Open and in `/raid times`:

- **Answers** shows who picked which time before anything is held: a column per offered time with everyone who picked it,
  grouped by class and alphabetical inside each class. A held time's column carries its letter, and someone the plan puts on
  another time is dimmed. Under the columns, **Not answered** lists every member who has not answered, Members first, then
  Guests, as the Members page splits them; **Can't make any** lists those who answered none. A name opens Answer for them.
  The arrow beside *Answers* folds the section away, and this browser remembers it.
- **Tick the times to hold.** The **Roster** section appears under Answers: the held times' groups, then **Not placed**,
  sorted by class like Answers. Nobody is placed by holding: everyone who picked a held time is listed under Not placed.
  A held time says what it still needs; a time not held counts the people who are still free. Unticking a time puts
  its people back under Not placed.
- **Auto-fill** spreads the people over the held times: each person plays one time they picked, a time takes the
  raid's size at most, the most seats are filled first, a time is filled before another is started, then each time's
  tank and healer minimums are met, and an earlier answer goes ahead of a later one. People placed by hand stay where
  they are. Each time's people are put into groups the way an
  event's groups are built, and a group you placed someone in by hand keeps them.
- **Letters.** Each held time has a letter (A, B, … in time order), on its row and on its block of the board. A
  person's line carries the letter of every held time they picked, the one they play filled in. **Not placed** lists
  everyone who picked a time and plays none.
- **Groups.** On the site's board every held time shows its groups, as an event's board does: the raid-wide buffs,
  and under each group the auras it has and the ones it misses.
- **By hand.** Drag a person into a group of a held time, or use their menu (**{time} · Group 2**); in the
  table, press their tick under a held time. A time they did not pick is allowed: the page and that time's board warn, their letter turns amber (*Korr did not
  pick Fri 11 Dec 7:00 PM, but the plan puts them there.*), the confirm box's line counts them, and Auto-fill keeps
  them there. If they change their own times later, their answer wins and they go back to Not placed. A drop on a person of the same group puts the dragged person in that place and shifts the people between (**Move
  up** and **Move down** in the menu do it one place at a time); a drop on a person of another group swaps the two; from Not placed onto a full group it
  takes their place and they go back to Not placed. **Not placed** takes a person off. A full group or a full time
  takes nobody else. **Come as** in a person's menu changes the character or spec they answered with.
- **Reset Assignments** puts everyone back under Not placed; the held times stay held.
- **Edit plan** gives the plan a name of its own (60 characters at most; empty is the raid's name again). The card,
  the Events list and `/raid times` show it. On the site, **Answers close** moves when members' answers close: at a time
  you pick, or when the plan is confirmed. A later time opens answers that had already closed. MCP's `times_plan` does
  the same with `closes`. Edit plan also sets where things post:
  - **Where members pick times** is the Discord channel with the post that lists the times and has the **Pick my times**
    button. If you pick another channel, the bot moves the post there. The answers stay, and nobody is pinged.
  - **Channels for the events this plan opens** are the four of Edit event (the signup sheet, the officers' cards, the loot log, the board
    posts), for every event the plan opens. One left empty is the guild's. A time's own pick at **Confirm plan** or
    **Post now** wins over the plan's.
- **Add a time** and **Remove** change the offer while the plan is open. A new time starts with nobody ticked, so
  people press **Pick my times** again; nobody gets a DM. A removed time takes its ticks with it.
- **Answer for someone** (officers): beside *Answers* on the site, and on the plan in `/raid times`. Pick
  a member (everyone registered, the test bench's puppets last), tick the times they can make, and their character and
  spec when they have a choice, then **Save** or **Can't make any**. Their answer so far is filled in, so it also
  changes one. **Answer for them** in a person's menu on the board opens it for that person. Nothing is written before
  Save, the member is not told, and it works after answers close too. MCP does the same with `times_answer`.
- **Confirm plan** opens one ordinary one-off event per held time, with its people already joined and the plan's
  groups on its board. Each held time gets its own **Post as**:
  - **Signup sheet** (the default) posts the event's signup sheet, and the event locks on its own clock like any one-off.
  - **Roster** locks the event at Confirm with the plan's groups exactly as they are and posts only its roster, where
    board posts go. Tick **Ping everyone on the roster** to mention them under the post, as Post board does. If the
    raid asks the rostered to confirm, they get the usual confirm DM. If the event can't lock, its signup sheet posts
    instead and the answer says why.
  - **Don't post yet** opens the event with nothing posted. Place its sheet later with `/raid sheet`, or post its
    board from the event page.

  A Roster time can also tick **Keep signups open**: the event posts its roster and its signup sheet and does not lock,
  so someone who joins later shows under Not placed on its board, and it locks on its own clock like any one-off.

  Under the choice is the one channel it posts in (the signup sheet's, or the board posts' for a Roster); the other
  places fold away under **Channels**, the same four as a one-off event's (the signup sheet, the officers' cards, the
  loot log, the board posts). A channel left empty is the plan's (**Edit plan**), else the guild's. In `/raid times` you pick a time, then Post as, then
  a place and Discord's channel picker (**Use the plan's channel** or **Use the guild's channel** clears it). Each pick is saved at once. A pick the
  bot refuses (such as the signup sheet in the officers' channel) is shown under that time, and that event keeps the
  channel it had. **Continue** shows the confirm box, whose line per time names its Post as and its channel. A held time that already has an open event of that raid opens a
  second event beside it (the box's line says *a second event at this time*), and the first event is not touched.
  When someone the plan places on that time already answered the first event, the plan page warns (*Korr, Nyx and 2
  more already answered Barrow Deeps Fri 11 Dec 7:00 PM. Confirm puts them on both events.*), the box's line adds
  how many, and Confirm still goes ahead. Someone
  with no seat who already answered the first event is not put on the second one's bench. Anyone who picked
  a held time and has no seat goes on that event's bench. The card is edited to show each event and who has no seat,
  and everyone placed or left out gets a notice on their Me page. From then on each event is locked, moved or
  cancelled like any other.
- **Post now** beside a held time (on the site's Times table, or **Post one time now** in `/raid times`) opens that one
  time's event at once, with the same Post as, ticks and channels as Confirm, and the plan stays open for its other
  times. Its people stay on it: Auto-fill, Reset Assignments and a change of their own answer leave them there, and the
  time can't be moved, let go of or removed. Anyone who picked it and has no seat goes on its bench. The card strikes the
  time and links the channel it posted in, and **Pick my times** no longer offers it. The site's row links to its event.
  **Confirm plan** later opens only the held times not posted yet; with every held time posted it just closes the plan.
- **Cancel these times** ends the plan; no event opens. The plan stays under the Events page's **History**, struck through, with its answers and its history.
- **History** (under Roster, folds like Answers) keeps every line of the plan, newest first: *When*, *Who* and *What*.
  A member's line names their character: *Picked Wed 16, Fri 18*, *Added Sat 19*, *Dropped Wed 16*, *Can't make any*,
  *now comes as Kazor · Arms*, *Placed on Fri 18 · Group 1*, *Back to Not placed*, with *by <officer>* when an officer
  answered or placed them. An officer's line names what they did to the plan: offered, added or removed a time, held or
  let go of one, auto-filled, reset assignments, named it, set how a time posts, confirmed or cancelled it. **Who**
  shows one person or officer and **What** shows only answers or only plan changes. 30 lines show; **Show older** adds
  30 more. A confirmed or cancelled plan keeps its History and stays under the Events page's **History** by its first
  time, linking to the plan page.

Over MCP: `offer_times`, `get_times`, `times_answer`, `times_plan`, `times_confirm`. `times_plan` with `fill` is Auto-fill, and it also takes `group` with a move, `clear`, `name`, a time's or the whole plan's `channels`, and `card_channel`. `offer_times` can name another
channel of the guild's server for the card. Plain text does not offer or confirm a choice of times.

## 5. How groups are built

The bot builds groups in code (no AI), maximising party-buff synergy: totems, auras and shouts
are party-wide in Classic, so it puts the Enhancement shaman with the melee, hunters together, casters
with the Balance druid, and tanks with healers. Groups are seeded by archetype (tank/heal, melee, ranged,
casters — officers can change the layout, e.g. "tank, healers, melee, casters"). Totems are one per
element per shaman, so a group gets the single best totem per element for its members. It may
switch someone to their offspec to meet a tank/healer minimum and says so in the advisories. Raid-wide
cast buffs (Fortitude, Spirit, Mark of the Wild, Arcane Intellect, one Greater Blessing per paladin) are
counted on the whole raid. Officer pins (Pin to roster / Keep off the roster) and board placements are hard
constraints; everything else is the objective.

Every buff assumption carries a status — confirmed, reported, or assumed from Vanilla — shown on the Auras page
and in the board's aura tooltips, because WoW: Forever has not published totem scoping yet.

**Auras page (officers read, the owner edits).** As the guild learns how Forever's buffs really behave, the
owner records it here and how groups are built, the cards and the roster board follow. Each buff has a **scope**
(party or raid), a **stacking family**, a **strength** and a status; each family says which buffs don't
stack (the strongest present one counts) and **who benefits** from it, as points per role, damage type,
mana user, or a specific spec. Examples: put Blood Pact into Fortitude's family if they turn out not to
stack; set Devotion Aura to raid if it turns out to reach the whole raid; set "only mana users" on Intellect. Plain
text works too ("fortitude and blood pact don't stack", "devotion aura is raid-wide", "hunters don't
benefit from blood pact"; naming a family that doesn't exist yet creates it). On the page, **Edit auras** turns the buff table
into one draft: scope, stacking family (or **New family…** — you name it, the bot makes its id from the name; ids are never
typed), strength as a preset (×0.5 … ×3, or *other…* for any number), status and note, then one **Save changes**; a scope or
family change is reviewed first (above). A family's editor saves only the beneficiaries you changed, so a key someone else
set meanwhile is kept. `/gm config aura` works the same way in Discord: pick the buff, then change what you like — each pick
only updates a draft, shown as one line (*"✏️ Not saved yet: Scope party → raid · Who benefits: Healers 2 → 3 · 2
changes"*) — and **Save this buff** writes it all at once; *Another buff* or *Done* with unsaved changes asks Save /
Discard / Back. *Who benefits* changes one beneficiary at a time and leaves the rest of the family's map alone. **Reset
everything to game defaults** (on the buff list) says exactly what goes — *"The guild's changes to 3 buffs (…) and 1 family (…)
go…"* — before it does it. Amber on the page marks what the guild changed from the game's default (a value set back to the game's own drops out, so a buff is never amber for nothing; every buff of a family of several says *doesn't stack with* the others); *Reset* returns one buff or family to the game
defaults, and asks first on the page as in Discord (*"Blood Pact goes back to the game's scope, family, strength, status
and note…"*). Choosing *Stands alone* for a buff that shares a family gives it a family of its own: *Who benefits* then
edits that new family and leaves the one it shared alone.

## 6. Analytics (officers)

- **One card per raid** in the analytics channel, native (no images): mains vs the raid size, a role icon with
  have/need for each role (⚠ = short), ⛔ followed by the buffs nobody who could play brings, a **Short** line from the
  minimums (class or spec icon with have/want), and links to the Members and Raids pages.
- **Minimums** per raid (§1a): one number per role (tank, healer, melee, ranged), class or spec, with an optional
  reason, and no upper limit. Until the guild sets its own, the tank and healer minimums come from the game and the
  class wants from the raid buffs (one provider per group for a party aura, one paladin per blessing). Set them under
  **Group make-up** in the Raids page's Rules view (**Edit**), with `/roster comp` (pick the raid, a role, a class or *A
  particular spec…*, then the number and why), in plain text ("at least 3 healers in Barrow Deeps", "clear the paladin
  minimum"), in `/gm config raid` › *Minimums*, or MCP `set_minimum`. One write per raid whichever way. A maximum is refused (*"A minimum has no upper
  limit. Give only the minimum."*), so is one event's own (*"Minimums belong to the raid. Set them on the raid, not on
  one event."*) and a minimum past the raid's size. The reason is kept with the minimum and shown on the Raids page (on hover),
  `/ask` (readiness) and MCP `raid_readiness`, next to the line it explains. The group layout (`comp_groups`) stays
  plain text only. A guild that kept role ranges and officers' wants before has them as minimums from its next start:
  each tank and healer range's lower number, each class, spec, melee or ranged want's lower number with its reason; the
  upper numbers, the damage dealers' range, an officers' tank or healer want and one event's own wants are dropped, and
  the ops channel gets one line naming each. If a value there can't be read, nothing of it moves and the ops channel
  gets one warning saying what was left and how to fix it.
- The same readiness as data: MCP `raid_readiness` (one raid or all) and `GET /api/readiness` — headcount, each role's
  have/need with who could cover it, buffs nobody brings, every minimum with its reason, what is short, and who could
  play by role (officers only; a member's request gets 403). The analytics card reads the same numbers,
  so the card, `/ask`, the API and MCP never disagree.
- Every member's characters live on the Members page and **groups** are built on the Events page's board (by hand,
  or with **Auto-fill groups**, the lock's own placement); the old bank, optimised-groups and comp images are gone.
- `/roster overview` (no arguments) shows the plan summary on demand, only to you (officers get **Post to the roster
  channel** under it for the officer version): every planned main by class, the role counts
  against each raid's size with who could flex in, buff coverage (nobody / only one), the alts, and the recruiting ask
  against the biggest raid, and — for officers only — **Regulars**: one field per recurring schedule with its regulars
  coverage and 4-week forecast (recruit candidates and who is away are planning data; a member's overview leaves them out). `/roster members` lists a recurring schedule's regulars by role (pick the schedule).

## 7. Officers: day-to-day commands

- Raids and schedules: `/gm config raid` — a raid's rules (its schedules, each with its lineup and sheet timing, its
  minimums, priority, lockout and length, first opens, the split, notes, reset), §8 *Raid rules* and *Schedules*.
  Every officer may; so may the plain-text policy's *Raids, schedules and policy* group (§8c).
- Registry: `/roster list|confirm|rank|set-main|char|professions|armory|add|remove|members|absences|absent|back|comp` (`comp` = the
  raid's minimums, §6). They take at most a member
  (Discord's own picker) and a fixed choice; the character, rank or schedule is picked from a list and confirmed before anything saves.
  `/roster char member: [action:]` is `/me char` on their behalf (Spec · Main · Flex · Rank · Retire · Delete, and the
  armory's Link to the armory… · Unlink… · Keep professions by hand · Follow the armory again · Sync now, which also show what looks off: *the
  armory shows a Mage*, *the armory no longer finds it*), with the
  same ripple on the confirm screen. **Move to another member…** (officers, on every game version, with or without an
  armory) moves one character to another Discord user — for a character registered to the wrong person: pick them in
  Discord's own member picker, the confirm says what goes with it (its loot history, attendance and regular spots) and
  **Move it** moves it. Both members get a notice on their Me page, and nobody is DMed. Everything follows
  the character: its record (with its armory link and professions), its past loot awards and its raid attendance count
  for the new member as if they had held it all along (on a night both played, the better of the two counts, once), an
  open question to the council about one of its awards becomes the new member's, and its answers and seats on live events
  move with it. It arrives as an alt, or as the main when the new member has none; if it was the old member's main,
  their next character becomes main. A regular spot is given up when the new member already has one in that raid's
  schedule (a member holds one spot per schedule) — the confirm names it. The loot history itself is never rewritten:
  the move is recorded, and every lookup reads it. A move is refused in one sentence, with **Pick someone else**: an
  open ask on the character (withdraw it first), a new member with no record here or who left, one who already has a
  character of that name, one already on a live event the character is on (sort that out first), or a test character
  moving to or from a real member. An officer can't move a character to themselves; another officer does it. The owner
  can.
  `/roster armory` (where the game has an armory) shows the guild linked and when its roster was read, how many
  characters are linked, the ones not linked yet as *sure*, *likely* and *with no match on the roster*, and how many of
  the guild's characters no record here is linked to — the same number as the site's **In the guild, not claimed** —
  with how many of them have a sure match (with no guild linked, or its roster not read yet, it says so and what
  to do). **Link the sure matches** says first what linking does, then lists them, one per line (*Tessa's Bram → Bram
  Kettle, level 60*), with the reason beside any the bot already knows it will refuse; **Link them** links each on its own
  and says how many were linked (*3 characters are linked to the armory.*) and why any one was refused — the site's
  **Link the sure matches…** says it in the same words. When every one
  would be refused it says so, with only **Back**. If the roster or the records changed
  since you looked, it shows the new counts and links nothing. The likely matches, the guild characters no record is linked to and moves
  between members are on the site's Members page (the button opens it); `/roster professions member:` is `/me professions` on their behalf, and its confirm
  names them (*"Kestrel's Tailoring is recorded at 275."*); `/roster rank` and `/roster set-main` are its Rank and Main. **Rank** is the
  member's (on the main): no character to pick, and the choices are trial, raider, core, social and pug; once the guild's
  armory roster is read only pug still counts (§8). Every confirm names
  the member once (*"Kestrel's character Kestrelle retires, and …"*) and prints the same sentences as the Members page.
  Rank and every character change go through the one character save, whichever surface you use (Discord, the Members page,
  plain text, MCP), so two officers at once never half-apply each other's change.
  `/roster absences` lists the guild's upcoming absences
  (days in words, with reasons) for the next 30 days; a select switches the horizon (a week … three months) — no
  number is typed; a long list ends "and N more — the Members page lists them all". `/roster back member:` is their
  *I'm back*: pick the absence, see which sheets re-open, confirm. Test puppets stay out of these lists, the absences
  card and the absences channel. Officers only, checked on every press: lose the officer role mid-screen and the next press is refused.
- Guild guides: `/guide withdraw` and `/guide restore` take a version of the guild's own leveling guides out of members'
  reach or bring it back (§3b); the uploader gets a notice on their Me page.
- A roster from a signup list: before everyone has registered, an officer can register the people who signed up on
  Raid-Helper in one go. `scripts/raidhelper_roster.py --members event.json` turns the event's export into rows (each
  person's Discord id, display name, character, class and spec) and MCP `import_members` (§8b) writes them through the
  Members page's route: each person gets the record `/register` would have written, keyed by their real Discord id, with
  that character as their main at rank trial (rank them on the Members page as usual).
  Someone already registered is skipped and named, never changed; so is a character name someone else holds. Preview
  first: the same lists, nothing written.
- Regulars: `/roster add` (pick the recurring schedule, then the member — or name them in the command — then the
  character), `/roster remove`, `/roster members` (a schedule's regulars by role, one per line). Same list as the
  Schedules page's *Regulars*, plain text and MCP `set_regular` (§4 *Regulars*).
- Applications: `/roster applicants` (oldest first, ten cards; the rest are on the site's **Applications** page),
  `/roster applicant member: decision: [note:]` (the same one confirm screen as the card's buttons), the Accept /
  Decline buttons on the review card, the Applications page, or plain text ("accept Nyx", "decline nyxie: full on
  healers") (§3a).
- Someone **not in the Discord server** (§1a): their record stays. The bot notes the day it noticed as soon as Discord
  tells it so — when it looks them up (a page, a DM, a sheet), when an officer opens the Members page (the bot reads the
  server's member list once, then again every few minutes while the page is open) or in its hourly check of the whole
  server — and clears the mark if they come back. Someone imported from a signup list who never joined reads
  the same way: the bot knows they are not in the server, not that they left. The
  Members page lists them with *not in the server · noticed Sun 25 Oct* and **Remove record…** (one confirm saying what
  goes and what stays: *"Orrin's record goes, with Wrenna, their absences, wishlists and notices. Loot already awarded
  stays in the ledger, and nobody gets a DM. …"*); in Discord `/roster remove-record member:`; MCP `remove_record`. Refused
  while they're still in the server or hold a seat on a live event. Members can't delete their own record.
- Events: `/raid open|sheet|health|fill|lock|unlock|start|set|assign|cancel|reschedule|edit|lineup|list|loot|distribute|end` (officers) and `/raid out` (anyone).
  `/raid reschedule` moves an event to a day and time picked from lists, and `/raid edit` changes the event's own settings
  (§4 *Moving an event, and its own sheet timing*); `/raid lineup` changes its raids before the lock (§4 *Changing the raids
  of an open event*). `/raid assign` gives the people on a roster their jobs, the same as the event's **Assignments** on the
  site (§4): it asks which roster when the event has several, then shows what is assigned with **Debuffs**, **Totems** and
  **Blessings** (each only when someone on the roster can do them), **Custom** and **Done**. Pick a debuff and then who keeps it up (pick several to share it, none to take it off), a
  warlock's or paladin's choice, a shaman, then an element, then its totem (*None* clears it), a paladin's blessing for **All** or for one class, or a label and who is on it (**Add a
  label** makes one). Each pick is saved at once and nobody gets a DM.
  They need no arguments: with one live event they act on it; with several they ask which. `/raid set` takes the member
  (and optionally `what`), then offers only what applies to them (§4 *Officers record anything…*). `/raid sheet`
  (anyone): an officer **moves** the live sheet here, or to `channel:` — its buttons and updates follow it and the old
  message says *Re-posted in #raids*; anyone else posts a **read-only copy** labelled *copy — the live sheet is in
  #signups* that follows the sheet but never moves it (a member's `channel:` is not followed — the copy lands in the
  channel they ran it in, and the reply says so). Channels where the bot keeps quiet (plain-text mode *ignore*)
  are refused. The site's sheet menu has **Re-post sheet…** with a channel list. `/raid move` (officers) picks
  **Signup sheet** or **Roster** and the event, then posts it again as the newest message in its channel and deletes
  the old one, so chat never buries it. With `channel:` it moves there instead, and that channel becomes the event's own
  for it. Every answer, ask and DM stays as it was, a locked event's *is locked* line follows the sheet into its new
  thread, and nobody is told. A roster with no board post yet is posted. `/raid cancel` asks for an optional
  reason in a box.
- Precedents: `/gm precedents` — read the council's precedents and retire one with a reason (§9).
- Policy: `/gm policy show|edit|reload`, `/gm rule loot|comp` (the bot shows the end of the current document; press
  **Write the rule** and write it in a paragraph box) — prose is compiled by Claude into rules and
  an officer confirms the reading before it goes live. Plain text does the same: "add a loot rule: tanks first on
  shields", "drop the loot rule about attendance", "recompile the comp policy", or a whole new text; after **Apply**
  the bot shows its reading with **Confirm this reading** / **Discard edit** (Discard puts the previous text back).
  If the reading can't be made right then (Claude unavailable), the change is refused and the text is put back as it
  was — nothing is left half-done. The **persona** gets the same two steps: its draft is shown back as written (no
  Claude needed) and the bot keeps speaking with the old one until someone presses Confirm. A document has one edit
  waiting at a time, whoever started it and wherever (Discord, the site, plain text, MCP): Discard goes back to the
  text before that edit. The waiting edit is kept on disk, so a bot restart loses nothing — the draft, its reading and
  the text to go back to are still there. A reading only goes live against the text it read — if anyone changed the
  document after it was compiled, Confirm (and a stale Discard) refuses, names whose draft is waiting, and asks for a
  fresh compile. **Adding a rule** (`/gm rule`, "add a loot rule: …", the site's *Add a rule*, MCP `policy_append`)
  while ANOTHER officer's draft waits is refused with their name — confirm or discard theirs first; your own draft you
  may keep adding to.
  `/gm policy show` sends the written text (up to three messages, then "continued on the site"), one **Compiled
  reading** card with the live rules numbered (fifteen, then "+N more on the site") and a footer saying when it was
  compiled and by whom, whether the text still reads that way, and whose draft waits — and, when a draft's reading is
  waiting, that reading with **Confirm this reading** / **Discard edit**. `/gm policy edit` opens the whole document in
  the box when it fits Discord's 4,000 characters; a longer document is never shown cut — the box then only adds what
  you type at the end ("the full text is on the site"). The site's **Policy** page shows each document's written text
  beside what the bot applies (compiled when), a red bar when they differ, the waiting draft with Confirm / Discard,
  **Edit** (no length limit) → Save draft → Compile → the reading beside the draft → Confirm or Discard, and **Add a
  rule**.
- Plain-text config: `/gm change <text>`, or @mention the bot in the ops or analytics channel — the bot
  shows a "current → new" diff with Apply/Cancel. It never guesses: ambiguous requests come back as a
  question, and a plain question ("who is rostered tonight?") gets the same answer `/ask` would give. Whoever presses
  Apply needs the rights for the change (§8c); a slow change (a lock, fill DMs, a compile, a proposal) is acknowledged
  at once — the buttons go, the diff reads *Applying…* and turns into the result when it is done, and a second press
  (or Cancel) by anyone is refused, so nothing applies twice. A diff nobody presses within ten minutes is deleted:
  nothing was changed, and nothing is left in the channel. A policy reading nobody confirms in fifteen minutes is dropped
  with its edit, exactly as **Discard** would: the previous text is back, the reading is deleted, and the ops channel
  gets one line saying so. A draft edited again since (on the site, say) is left alone. A press on a diff (or a
  policy reading) from before a bot restart answers *The bot restarted before anyone pressed a button. Nothing was
  changed.* instead of Discord's "interaction failed". When something breaks inside a change,
  every surface says the same thing — *Something went wrong and nothing was changed. The owner has the details.* — and
  the owner gets the details in the ops channel and a DM; when the model itself can't be reached (a bad API key, no
  network, the provider down) the sentence is *The model isn't reachable right now, so I couldn't read that. Nothing was
  changed; the owner has the details.*; a refusal ("that event is locked") always reads as written. A board change (a move, the groups, auto-fill, using a
  proposal) is refused with *"the board changed since you looked"* when someone else changed that board between the
  diff and your Apply — nothing is overwritten, even when an unrelated step of the request (a DM setting) comes first;
  the request's own earlier steps (a pin, a move) never count as a change, and once one board step is refused the request's later board steps on that event are refused too. Absences
  entered this way are announced like `/me absent add`; channel changes post (or drop) their card like the Config page
  does. Several raid or schedule settings in a row are saved as one change, so "open 100 hours before and lock 60
  before" can't fail half way.
  A whole night and a weekly schedule in one message works too: *"set up an ad hoc hyjal raid for 6:30 pst on Dec 10th with 10 man
  barrow deeps splits afterwards. also set up a scheduled hyjal raid for 6:30 pst every tuesday"* opens the one-off Hyjal
  Summit with Barrow Deeps ×2 as its later raid (*"…, then Barrow Deeps ×2 at Thu 10 Dec 9:30 PM"*) and sets the weekly Tuesday
  schedule — one diff, one Apply. Its first event follows the raid's first opening (Hyjal Summit's is Wed 9 Dec, so the
  first Tuesday is the 15th); a later start for the whole raid is its *first opening* ("Hyjal opens first on Dec 15"),
  as no single schedule has a start date of its own. An event already open takes or drops a later raid with **Edit event** on its page, `/raid lineup` or plain text ("add onyxia after tonight's Barrow Deeps"), until its roster locks (§4 *Changing the raids of an open event*).
- Status: `/gm status` (uptime, data repo, registry counts, LLM spend vs budget, companions, the news review — last run,
  its result, the next run, proposals waiting — and the apply job: idle, running, busy with another server's proposal or
  failed with why, recent ops),
  `/gm config show` (the effective configuration in words, one block per section — Guild (timezone with the time
  there now, owner, officer roles, who may ask), Channels (by name; one the bot can't see any more is marked), Raids and
  schedules (in words, paused ones say so), Recruitment (open or closed, the questions, the invite link and whether it
  is a Discord invite), Plain text, Test bench (with the analytics cards paused while puppets exist) and, for the owner,
  **Host** (who gets the error alerts, the host superusers by name — who can act as owner here — the AI spend against the
  shared cap, MCP in one sentence — configured, local only or not, its last write in the guild's 12-hour clock, registered in .mcp.json — a parked guild, *Settings on disk (.env) changed since the bot started. Restart the bot to apply them.*); officers read *Host facts: owner
  only.*; a long block ends *+N more on the site* — the Config page's **Overview** prints the same sections in full
  (for a host superuser the Host lines join the Setup card's one **Host** card — the invite link, servers that aren't guilds
  yet, parked guilds — instead of a second Host card).
  Never the raw file). An officer's `/ask` about the settings, the setup, the channels or the host reads the same
  sections (the owner's with Host).
- Every refusal and error reads the same on Discord, the site, in plain text and over MCP: a refusal as written, a bug
  as *Something went wrong and nothing was changed. The owner has the details.* (the details go to the ops channel).

## 7a. News proposals (officers)

Once a day (9:00 AM by the host's clock) a review reads the news the bot kept from the news channel and compares it with
what the bot believes: the buffs and which ones stack, the raids (size, lockout, opening), the comp rules, and the
guild's own changes to them. When a post clearly contradicts one of those, it posts a **news proposal** card in the ops
channel: the change in words, what it touches, the sentence from the news it rests on, links to the posts, and a
confidence (low / medium / high). Most days there is no card: nothing new, or nothing that contradicts anything.

- **Approve** first shows what approving does, then *Approve* / *Approve with a note* / *Back* — the press itself never
  writes. A **guild setting** (a raid's lockout, what the guild knows about a buff, a minimum) reads "The apply job makes this change at its next run, Tue 7:45 PM. The bot doesn't restart for it." (or "…within 15 minutes") and the change as a diff line; it is applied like the same
  change on the Raids or Auras page. A **game data** change reads "At the apply job's next run, Tue 7:45 PM, Claude edits the game data for <version>. After the tests, the bot restarts for about two minutes for <every server it serves, by name>.", plus "⚠ <server> is raiding
  right now, so the job waits until the raid is over." for each server that is raiding. **Only the owner approves a game-data change** (it
  restarts the whole bot, for every server), even when the bot serves one guild; an officer's press is refused at once
  and says so. The same holds for a guild setting that only the owner may change on any surface — a buff, a stacking
  family, an aura reset: **the owner approves it** (an officer's press is refused, an
  officer can't post one on the site either, and the apply job checks again who approved it before it applies — a
  game-data change an officer approved before this rule is not applied: it reads **Failed** with "only the owner approves
  a game-data change … (approved by <officer>) — the owner approves it again to apply it");
  officers approve the rest (minimums, raid and schedule settings). Approving records who approved it and when; the apply job on the host (every 15 minutes) carries it out.
- **Dismiss** (officers) gets the same screen (D34): nothing changes, and the review is told not to propose it again
  unless newer news says more. For a game-data change that is a rule, not only a request: a new game-data proposal
  that cites nothing but news a dismissed one cited (in your server or another on the same game version) is refused. Once approved, the button reads **Withdraw approval** — it can still be withdrawn until
  the job picks it up. There is no "edit before approve" (D35): dismiss it and say the change in plain text.
- A second press after someone decided is told who did and when ("already approved by Jonny Tue 8:12 PM — nothing to
  do"), and the card catches up.
- **Needs a developer** — the change can't be expressed as a setting or a data edit; the card has no Approve and says
  so in its Status. Dismiss it once someone has handled it.
- **Raid time (D33).** A game-data change restarts the bot, so the apply job never restarts it while any server it
  serves is busy: a locked event from 4 hours before its start until it closes, an open event within the hour, or a live
  loot council (however late it runs — a council still open past its raid's scheduled end counts until it ends). It waits, and writes why on the proposal ("waiting: Barrow Deeps raids until 11:30 PM") — the card's
  Status and the Agents page show it. If a raid begins during the edit and the tests, the change is committed and
  the restart waits for the next quiet poll ("committed c0ffee1; the restart waits: …"). It also waits while the host's
  checkout has uncommitted changes or is on another branch (the bot runs from it), saying so on the proposal. A
  committed change waits for its restart even when its server is no longer served: it changes every server on that
  game version. If the proposal was dismissed while the edit ran, the commit stays and the bot restarts for it at the
  next quiet poll (the Agents page shows "Restart owed" to the owner, with **Apply now** to do it sooner). If the
  bot doesn't come back healthy, exactly that commit is undone (never whatever landed since); if it can't be undone
  cleanly the proposal reads **Failed** and says to revert it by hand. Guild settings never wait: they need no restart.
- The card updates in place: **Applying now**, then **Applied** (with the commit for a game data change),
  **Failed — nothing changed** (the setting was refused, or the tests failed and the edit was undone; a failed one can
  be approved again), or **Reverted — the change was rolled back** (the bot did not come back healthy after a game
  data change, so the commit was undone and the bot restarted on the old version).
- The same list is on the site's **Agents** page — cards stacked on a phone, each with its history (every decision and
  every "waiting" note) and the same consequence text in the confirm (with an optional note). The owner gets **Apply
  now** when something is approved or a restart is owed (the page follows the job for ten seconds and shows its result), the apply mode
  (applies to main, or opens a pull request), the MCP server's state (configured, local only, last write) and this
  month's Claude spend per server under the one shared cap (D45). A job that is busy with another server's proposal
  says just that. If an apply run died part-way (a proposal stuck on **Applying now** while the job isn't running), the
  owner can **Mark as interrupted**: it becomes **Failed** with "the apply run was interrupted; approve again to retry"
  — the job does the same by itself at its next poll. A proposal whose change is already committed and only waits for
  its restart is not interrupted: it isn't offered, and the page says "Committed c0ffee1; only the restart waits". A run
  that stopped after its commit (a push that hung, say) leaves the restart owed the same way. Without an ops channel the page says the cards aren't posted. Plain text does it too: "approve
  proposal 260927-a1b2", "dismiss 260927-a1b2: handled by hand" (officers by default; the note is kept on the card).
- **Several servers.** Each server's news is reviewed on its own (its own news channel and keywords, its own cards and
  Agents page — you see your server's review runs only). A **game data** change is shared by every server on that game
  version: the review proposes it once, approving it needs the owner of every server on that version (in practice one
  person) — on the card, on the Agents page and in plain text alike; anyone else's Approve is refused with the names
  of the other servers that use it (Dismiss stays with your officers). When it lands or is rolled back every one of
  those servers gets an ops line. The restart takes every server's bot down for those two minutes. The Agents page
  and `/ask` show a job's current step and last result only for your own server's runs.

## 8. Owner: setup

**Who the owner is.** Each guild has one **owner**: the person with owner-only rights there (channels, auras, timezone,
recruitment, plain-text permissions, the test bench's setup, ownership transfer) and the person MCP acts as. A raid's
rules and its schedules are every officer's (§7). When a server is set up (`/gm config owner` in it), the owner defaults to **the Discord server's
owner**; the setup screen can pick someone else, and `/gm config owner user:` transfers it later. (Discord doesn't tell
a bot who invited it, so "whoever added the bot" can't be read; the server's owner is the reliable stand-in.)

**Superusers.** `OIBOT_SUPERUSERS` in `.env` (Discord user ids, comma-separated; restart the bot) lists the host's
superusers: owner rights in **every** guild the bot serves, whether or not they are in that server or own it. They can
set up any server the bot is in, open every guild on the site, and use every owner-only command and plain-text change.
The setup screen still makes the server's own owner the guild owner, so a superuser can configure someone else's server
without taking it over. Keep the list to the person who runs the bot.

**Setting up a server.** Inviting the bot never sets anything up. In the new server, the Discord server owner (or
someone with Manage Server) uses `/gm config owner`: a short screen shows the server's name, the guild key the bot
picked from it (it never changes; the site and MCP use it), the game version (WoW: Forever unless you pick another) and
the owner (you, or pick someone). Nothing is saved until **Confirm**; then the server is a guild of its own — empty:
its own members, raids, schedules, policy and settings — and you continue with the channels below. When the bot is
**added** to a server that isn't a guild yet, the host's superusers (or, with none configured, the owner of the one guild it serves — with several guilds and no superusers nobody is DMed: the process log and the Host card carry it) get
one DM: *"I was added to X. It isn't a guild yet — `/gm config owner` there claims it. Missing permissions: …"*. When
the bot is **removed** from a guild's server, that guild is **parked**: nothing opens, no DMs go out, the site and the
DM server picker no longer list it (the host still sees it on the Config page's **Host** card, in `/gm status` and in
MCP `list_guilds`); nothing is deleted, and inviting the bot back serves it again at once. A Discord outage never parks
anything. Every other
command used in a server that isn't set up answers "This server isn't set up for oibot_GM yet". The bot can look
after **several** servers, each its own guild with its own data; when another one is claimed the host's superusers
(`OIBOT_SUPERUSERS`) get a DM, and every other guild's ops channel gets one line — their owners get no DM. The host's
superusers also get the Config page's **Host** card: the bot's invite link (with exactly the permissions it uses), the
servers it is in that aren't guilds yet, and the parked guilds. Keep **Public Bot** switched off in the Discord Developer Portal, so only you can invite the bot (any server
the bot is in could otherwise claim itself, show on the homepage and draw on the shared AI budget). The invite link:
`uv run python scripts/move_guild.py --invite-link` (`--guild <server id>` preselects the server). Commands are global (every server and DMs); the
development mode `OIBOT_COMMAND_SCOPE=guild` puts them only in the test server and the configured servers, so a new
server can't be claimed in that mode. A command used in the test server acts on the test server's own guild only — if
the test server isn't the guild's server, it answers "isn't set up". Cards the bot posts in a channel (an
application's Accept / Decline, the absences card, an agent proposal's Approve / Dismiss) answer only in the server they
were posted in. A sheet is only ever re-posted in a channel of its own server (the site, MCP and plain text refuse
another server's channel). The companions shown by `/gm status` and on the site's **Ops** page are the ones feeding
this guild. **Loot companion with two servers:** each server's companion needs that server's own token —
`OIBOT_FEED_TOKEN_<KEY>` in the bot's `.env` (the guild key in capitals, `-` as `_`; e.g. `OIBOT_FEED_TOKEN_OI`) — and
feeds that server's raid only, whatever `--guild` says. The shared `OIBOT_FEED_TOKEN` feeds no real raid once two
servers are looked after; to keep an existing companion as it is, give its server's token
the shared value. Never hand one server's raid leader another server's token. (Simpler: issue each server's tokens from
the bot, below — an issued token always feeds its own server only.)

**Loot companion tokens (owner).** The raid leader who runs the loot companion needs a token. Issue one per PC — no
`.env`, no restart:
- **In Discord:** `/gm config companion` lists your tokens (label · live / quiet / disconnected / not connected · last
  seen). **Issue…** asks for a label (whose PC — *"Jon's PC"*), then Discord's member picker for the raid leader, then
  one confirm: the bot **DMs the token to them once** (it's a credential they must install — the one DM this sends).
  You only ever see *"Token “Jon's PC” sent to Rhozy."* If their DMs from the server are closed, nothing is issued — ask
  them to allow DMs, or issue it on the site. **Revoke…** picks a token and confirms what it does.
- **On the site:** Config › **Companions** (owner tab): type a label, **Issue a token** — the token is shown **once**
  with **Copy** and **I've saved it**; after that it can't be shown again. Hand it to the raid leader privately. Each
  row has **Revoke** (it confirms first) and shows whether that token's companion is connected now.
- **From Claude Code (MCP):** `list_companions` and `revoke_companion` — never the values; MCP can't issue one (a token
  must not end up in a transcript).

A token feeds this server's raids only, whatever the companion's `--guild` says. **Revoking** cuts the companion off at
its very next message, no restart; it stops with *"the bot refused this companion's token"* and needs a new token. (If
the bot only can't check a token for a moment — say it just restarted and the server isn't back yet — the companion says
so and keeps reconnecting; it doesn't stop. The same holds for a server's `.env` token while that server is briefly not
looked after.) Token records (labels, who they went to) show only on the Companions hub,
never in the Config page's "As stored" view or anything the bot's assistant reads. At
most 10 active tokens per server; labels must be different. The bot keeps only a fingerprint (hash) of each token —
nobody can read a token back, not even the owner — and token values never appear in the ops channel, logs or the data
repo (the lines name the label and its id, `ft-…`). The raid leader starts the companion with `--token <token>`,
`--token-file <file>` or the `OIBOT_COMPANION_TOKEN` environment variable (companion/README.md). The host sets
`OIBOT_FEED_BIND` (the tailnet address the bot listens on) and may set `OIBOT_FEED_URL` (the address the DM quotes); the
listener starts by itself with the first token. Without `OIBOT_FEED_BIND` it listens on the bot's own machine only, and
the Companions hub (and Loot › Companions) says so: *listening on this machine only — set OIBOT_FEED_BIND for companions
on other PCs* (the address itself is never shown). If the token's DM can't be delivered — for any reason — the token is
withdrawn at once and the hub says *not delivered — nothing is active*. A companion's drops that were waiting for a
council when its token was revoked are not recorded (the ops channel lists them, to record by hand). The older `.env`
tokens above keep working.

**The guild in the armory (owner).** Where the game version has an armory (WoW: Forever) and the host has set the
Blizzard keys, the owner links this server to its guild in the game — one guild or none. A name alone isn't enough:
another guild can share it, so the bot looks the name up and shows what it found before anything is saved — the name,
the faction, the kind of guild (PvP, Normal, Roleplay or Roleplay PvP), how many members it has and the day it was created.
- **In Discord:** `/gm config armory` opens a box for the guild's name as spelled in the game; the bot looks it up and
  the confirm screen says what it found, then **Link this guild** (or **Back**: nothing changes). A name the armory
  doesn't know says so in one sentence, with **Try another name**. Once a guild is linked the command shows it (name ·
  faction · who linked it and when) with **Change…** (the same box) and **Unlink…**.
- **On the site:** Config › **Settings**, the card *The guild in the armory* (officers read it): type the name, **Look
  it up**, read what was found, **Link this guild** (it confirms with the same sentences); **Unlink…** when one is linked.
- **From Claude Code (MCP):** `armory_guild` reads it; `set_armory_guild` with `preview=true` says what the armory found
  (and the guild's id), then links with that `guild_id` and the `rev` it shows — the owner's decision, so it needs `OIBOT_MCP_ACTOR` set to the
  owner's Discord id.

Nobody is DMed; the ops channel gets one line naming the guild. Once linked, the bot reads the guild's roster every
three hours: it says who is *in the guild*, which guild characters no record here is linked to, and what officers review
when they link characters in bulk (§7 `/roster armory`, §2a Members). It reads the in-game rank only for the Members page: **Member** when a linked character is on the roster, **Guest**
when none is, and the rank under it (*Guild Master*, *Rank 3*: the armory never names a rank, so the owner types the names under Config › Settings › **In-game rank names**, and the site and Discord show them instead). That in-game rank seats people
(the guild master first, the lowest rank where *trial* stood, then guests, alts and pugs) and weighs loot: everyone
in the guild reads the *member* factor, a guest the *guest* factor (§9). An officer can mark someone **Always a raider** on
the Members page, for a raider who drops the guild for a while: they stay under **Members**, count as a raider everywhere, and keep at
least the **Raiders** rank's priority for seats and loot. Tick several rows, or a section's box for everyone in it, to mark
them together. *Take off Always a raider…* hands them back to their in-game rank. Discord roles stay the authority for officers. If the armory ever shows another guild at that name's address, the bot stops
reading it and says so once in the ops channel; link the guild again to fix it. When the armory is down or answers
oddly, the last data stays and the ops channel gets at most one warning an hour. When it answers oddly for one character
only, that character keeps its last data, the warning names it, and every other character is still updated. **Unlinking** keeps every character's
own link; only *in the guild* stops being known. Plain text can't link a guild (a name can answer with a stranger's guild).

**The guild's auction house (owner).** Where the game version has auction houses (WoW: Forever) and the guild is linked
(above), the owner picks the auction house the guild's prices come from; until then prices are off everywhere.
- **In Discord:** `/gm config armory` shows the auction house under the guild (which one, who picked it and when, and
  how recent the prices are) with **Auction house…**: the bot reads the guild's faction's auction houses that have
  something listed (a few seconds) and offers them as *Auction house 1 of 2* and so on, each with how much is listed in
  all and the lowest price of three well-known items the screen names, so you can match them against the game. Pick
  one, read the confirm, **Pick this auction house**. Picking the one already in use says so and changes nothing. With
  one picked, **Turn prices off…** forgets it. When no auction house has anything listed, or the armory can't be
  reached, the screen says so in one sentence with **Try again**.
- **On the site:** Config › Settings shows **The auction house** under the guild card (officers read it): which one,
  who picked it and when, and how recent the prices are — or what is missing and how to fill it. The owner presses
  **Pick the auction house…** (*Pick another auction house…* once one is picked): the same choices as in Discord, each
  with how much is listed in all and the three items' lowest prices, then **Pick this one…** shows the bot's own
  sentences before **Pick this auction house** writes anything. **Turn prices off…** confirms the same way. If someone
  changed it in the meantime the page says so and shows it as it is now.

Nobody is DMed; the ops channel gets one line per pick or switch-off. The first prices are read right after the pick,
then every hour.

**Moving a guild to another server** (rather than claiming the new server as a guild of its own):
`scripts/move_guild.py --to <new server id> [--key <guild>]` with the bot stopped (which stops every server it looks
after), `--dry-run` first. Members, characters, schedules, policy and history carry over; channels, card messages,
roles, the invite and per-channel plain-text settings are cleared to set again in the new server. Once the
several-servers update is live, don't roll the bot's code back to before it: buttons posted since carry their server in
a form older code doesn't read.

`/gm config owner [user]` in a configured server transfers ownership (first claim needs the Discord server owner or
Manage Server): pick the person (Discord's member picker), then **one confirm screen** — *"X becomes the owner of …
You lose owner rights here (you keep officer rights only if your Discord roles grant them). The site, MCP, plain text
and the error alerts treat them as the owner from now on; nobody is DMed."* — and *Transfer ownership*. Refused: a bot,
the current owner, yourself, someone not in the server (or a Discord lookup that can't say right now). The owner, or the
host's superuser, may do it — a superuser can hand over a guild they host but don't own (the screen then says *"you act
as the host here"*: they had no owner rights of their own to lose, and the ops line is marked *(host)*). Only in the
server, by design: never the site (its **Config** page shows who owns the guild), plain text or MCP — an MCP token acts
as the owner, so a transfer through it would give the guild away and silently change whose rights the token carries. Then
`/gm config ops-channel`, `registration-channel`, `analytics-channel`, `roster-channel`,
`signup-channel`, `absences-channel`, `applications-channel`, `news-channel` — each takes `channel:` (Discord's picker)
or `clear:` (stop using one; neither or both is refused) and shows **one confirm screen** first: what happens — the card
posted and pinned there and the old one removed, cards forgotten (not deleted), applications falling back to the ops
channel, *"Sheets will have nowhere to post until a signup channel is set"* — and *"I can't post in #x without Send
Messages and Embed Links."* when the bot lacks a permission there (then nothing can be saved until it's fixed). A card is
always posted in the new channel **before** the old one is removed, so a refused post loses nothing. `/gm config
channels` is all of them on one screen: each function with its channel (and a ⚠ line for one the bot can't post in),
**Change which?** → Discord's channel picker or **— not set —**, as many as you like as a draft, **Review** (every change
and what it does), **Save** (a change refused at Save stays in the draft with why). For the news channel the bot creates
the **news webhook** itself when it has Manage Webhooks there, and hands you its URL (privately) to point your news
source at; without the permission it says what to add. Every hour the bot re-checks each channel it uses: a channel
deleted or a permission taken away is one warning in the ops channel (and on the Setup card) — not repeated until it
changes; for the ops or signup channel, without which the bot can't tell anyone anything or open an event, it is an error,
so it also reaches whoever gets the error alerts. A change someone else made to the settings after you opened a
channel screen or the hub makes Save refuse that channel (nothing posted) and keep it in your draft. `loot-channel
channel: | clear: [log:]` (the public loot log, §9 — the same one confirm screen as the other channels, with the log
switch said on it), `officer-role role: [remove:]` (applies at once; removing the last one
says *"No officer roles now: only the server owner and Manage Server count."*), `officers` (Discord's role picker with the
current roles chosen, a **Map <name>…** button for an old role name the bot never found, Review, Save; @everyone and a
bot's or integration's own role are refused), `timezone` (five common zones as buttons, or a region then a city; it shows what
now and the next event become before saving; `about` likewise shows the text first — if someone changed the guild settings
meanwhile, Save says so and writes nothing) — or all of these on
the site's **Config** page — **Setup** (a checklist: owner, each channel, officer roles, the server-wide permissions
the invite asks for, the optional ones — Manage Roles to give accepted applicants the member role, Manage Channels to
make the registration channel read-only — the error alerts and the homepage invite; each ✓ is the same test the bot runs
before it posts, named when you hover it; *Open in Discord*), **Channels** (press **Edit**, pick per function or *— not
set —*, **Save** → one review of every change and what it does → the result; while Discord is unreachable editing waits
and the page says so instead of calling channels "not found"; *Webhook URL* beside the news channel), and **Settings**: press **Edit settings**, change any of the timezone, who may ask the bot, the officer roles and the
about text, then one **Save settings**. The **timezone** is picked from a searchable list grouped by region (type a city to
find it; never an IANA name to spell); under it the bot shows each raid's next event under the new zone and on today's clock,
and every event already open or locked whose time reads differently on the new clock (*"Barrow Deeps Tue 20 Oct 8:00 PM stays at its real moment. That reads Tue 20 Oct 11:00 PM in America/New_York. Move open events with the clock to keep its time."*). Then you pick:
**Keep events at their real moment**, or **Move open events with the clock** — an open event keeps its 8:00 PM on the new clock,
same sheet, same signups, nobody asked again. A **locked** event never moves (its roster confirmed that moment), and while one
is affected the change only goes through once you've picked. `/gm config timezone` offers the same two Saves. A timezone or officer-role change is reviewed before
it is written, with those lines; the rest saves at once. Widening **who may ask** asks first: *widening this shares the
model budget with everyone who may ask*. The **about** text counts its characters against the cap and shows the homepage
card as it will look. Under Channels the **News** card keeps the news **keywords** (saved once when you leave the field),
shows the terms that are **always matched** (the game version's names and the raids'), the news channel's state (*Last item
kept … · N recent items kept*, or *Nothing received yet — is the webhook pointed at the news channel?*) and **Re-read the
channel** — and per raid
**Raid rules (officers).** `/gm config raid`: pick the raid, then a section — Schedules, Minimums, Priority, Lockout
and length, First opens, Split people between the rosters (the split), Notes, Reset. Sheet timing is never the raid's: when a sheet opens, the
reminder, the lock, the confirm-by time, how long a fill ask waits and the four switches belong to each schedule (*"Sheet timing belongs to each schedule now.
Change it on the schedule."* answers a try on the raid, on every surface). *Minimums* is the same screen as
`/roster comp`: a number for a role, class or spec and an optional reason, saved on its own with **Save minimums**
(a role's old *tank min* in plain text is answered *"Set a role's minimum as a minimum: at least 3 tanks."*). The
other changes collect in a draft; **Review changes** shows the Raids page's own Save box (*"Save Barrow Deeps?"*, each
change as *Rank: 3 → 5*, and when it takes effect) and **Save** writes them as one change. If another officer saved
the raid meanwhile, the box is shown again under *"This changed while the box was open. Read it again before you press."*, nothing is
written and your draft is kept; **Save** on that box saves it. **Reset** shows the Raids page's own Reset box (*"Reset Barrow Deeps?"*, what goes back to the game's defaults), red, before it does. The same settings are on the Raids and Schedules pages and in plain text (`raid_set`, `schedule_set`).

**A raid of your own (officers).** The game's list holds its raids; anything else the guild plays — a dungeon like Upper
Blackrock Spire, a battleground — is added as a raid of the guild's own. On the Raids page press **Add a raid**: a name
(32 characters or fewer, no other raid's name), a size (5, 10, 15, 20, 25 or 40 players) and how long it takes. In
Discord, `/gm config raid` › **Add a raid** asks the same and shows *"Add UBRS: 10 players, about 2 hours?"* before
**Add**; in plain text, "add a 10-player raid called UBRS, 2 hours" (`raid_add`); over MCP, `add_raid`. The new raid
works like any other: schedules, one-off events, sheets, lineups, minimums and seat weights. Three things differ. It has
no lockout and no first opening, so a weekly schedule opens it once each calendar week and no character is ever saved
to it. It has no tank or healer minimum until you set one. And **Edit** also changes its name and size, while **Remove**
stands where *Reset to defaults* does (*"Remove UBRS?"* — *"UBRS leaves the guild's raids. Its minimums and settings go
with it."*). Remove is refused while a schedule plays the raid (*"UBRS is played in Raid nights. Remove it from the
schedule first."*) or an event of it is open (*"UBRS has an open event. Cancel or finish it first."*). Events already
played keep their record.

**Schedules** in Discord: `/gm config raid` › *Schedules* opens the schedule wizard on that raid's schedules (its
Back returns to the raid's sections with your draft as it was). The list is grouped **Active** and **Paused**, each
schedule by its name and when it repeats; an empty one says *"No schedule plays Barrow Deeps yet. Add one with New
schedule."* Pick one to open its screen: Repeats, Lineup, From signup to raid (Sheet opens, Signup Reminder and when it goes
out, Locks, Ask everyone rostered to confirm and Confirm by, Who fills open seats and Ask the next person after, DM the regulars when the sheet opens),
Priority and Split people between the rosters, a channel of its own only when it has one, in the Schedules page's words, and its next event (a paused one says
*"Paused, so no event opens. Resume it to open events again."*). **Change** edits one thing at a time: the name; the
event times (a day, an hour and the minutes in quarter hours; ✕ a time to drop it) or a lockout schedule's days and
start; the lineup (the same lineup screen as `/raid lineup`: add a raid, its rosters, its start after the first); Sheet
timing (a preset — Standard, Short notice, Same week — or one setting's hours); the four switches; Priority (five
picks, each a number or *Same as the raid*); the split; **Channels** (pick the place, then Discord's channel picker or
*Use the guild's channel*). Each change shows as *was → now* until you save. **Review
changes** shows the Schedules page's Save box (*"Save Alt night?"* with each change and what it reaches: *"The change
starts with the Tue 15 Dec event. The Tue 8 Dec event is already open and keeps its timing."*); **Pause**, **Resume**
and **Remove** show theirs (Remove's verb is red: a removed schedule cannot be brought back). Pause, Resume, Remove or
Back with changes not saved first ask *Leave without saving?* with **Discard edits** and **Keep editing**. **New schedule** starts from *An empty lineup* (*Copy a lineup* fills it from another schedule) and asks the kind
(Weekly, By lockout, Opened by an officer) and a name, then opens the same screen; its box is *"Create Alt
night?"*. A value the schedule refuses (a reminder after the lock) is the box's one sentence with Back, the draft kept.
If someone changed the schedule meanwhile, the box is shown again under *"This changed while the box was open. Read it again before you press."*,
nothing is written and your changes are kept; pressing the verb on that box saves them.
On the site: the **Schedules** page lists every schedule under *Active* and *Paused*, each with when it repeats; one
schedule shows its *Next events* (a paused one its *Next event if resumed*). Officers add and edit them with **New
schedule** and **Edit**, one form: *Name*, *How people join*, *Raids* (**Add a raid**, when each starts, its rosters,
the arrows for the order; **Copy from a schedule** fills them in; an edit keeps its first raid), *When*, then *From
signup to raid*. That is a timeline of the next event: when the sheet opens, the reminder, the lock and what it does,
Confirm by, who fills open seats and the raid, each step with its own date and its settings beside it. A **Preset** sets
the hours at once. A Raid team has *From roster to raid* instead. *Channels* and *Priority* are one line each until
**Change** opens them. **Next event** beside the form says what the schedule would make as it stands: when it starts, its
raids and seats, where and when the sheet posts, when it locks, who gets a DM. It also names what stops the save. On a
phone it is under the form, and the save button stays at the bottom of the screen. Officers remove a schedule on its page. **Pause / Resume** sits beside Edit with one confirm (*"Nothing new opens from Alt night.
… is already open and keeps its sheet. Its regulars stay."*). The editor saves only the fields you changed, so a pause made in
Discord a moment ago is never undone by a Save on the site. **Remove** confirms with what goes: *"The Alt night schedule is
removed. Ana, Bo and Cy come off its regulars and see a notice on their Me page. Barrow Deeps Sat 12 Dec 8:00 PM is already
open and keeps its time and sheet, but locks with no regulars."* (an open event keeps the priority it opened with) — the
same lines on the wizard, the review, plain text and MCP. Changing a schedule's event times or its week with events already
open says *"The open event keeps its old times."* — those events keep the times they opened with. If someone changed the
schedule meanwhile, Pause, Remove and the editor's Save say so and write nothing; the page reloads. A schedule is always
named by its own id, which no other schedule in the guild holds; a new one also names its raid, and naming a raid
always means a new schedule, so an id already in use is refused rather than rewritten. A raid's Reset checks the raid
and every schedule it removes: one added since you looked stops the reset, and nothing is removed. In plain text:
`schedule_set` (e.g. "add an alt night on Saturdays at 8 to Barrow Deeps", "the alt night locks 12 hours before",
"short-notice week for the alt night", "make the alt night two rosters") and `schedule_remove`. Minimums: *Minimums* in `/gm config raid` ↔ `/roster comp` ↔ the Raids page ↔
"at least 3 healers in Barrow Deeps" in plain text ↔ MCP `set_minimum`.

**Recruitment.** `/gm config recruitment` opens one screen with the whole draft: applications **open or closed**, the
**note** shown on the Apply screen and the registration card (one line, up to 200 characters; empty clears it), the
guild's **questions** (up to 15, each a question of at most 45 characters, an optional hint of at most 100 shown under
it, and required or optional — *Add a question…*, or pick one to *Edit…*, *Move up*, *Move down* or *Remove*), the
**member roles** (Discord's role picker; anyone holding one registers without applying, e.g. members who joined
before the bot), whether **new people apply first** (on unless you turn it off; off, anyone in the server registers a
character with *Register a character* or `/register` without applying, and *Apply to Join* stays for whoever wants an
officer's answer first) and the public **invite link** (https://discord.gg/…, what the website's Join button opens). A
question that breaks a rule is refused the moment you add it, with your text kept. Nothing is saved until **Save**,
which writes every change at once (a bad invite link is refused there, draft kept) and updates the registration
card. In plain text (`recruit`): "close applications", "set the recruitment note to Looking for healers", "add a
required question: Why do you want to join us?", "reword question 2 to Warcraft Logs link, make it required" (same
question, same place, so answers already given still line up), "move the logs question to the top", "remove question
2", "@Veterans can register without applying" (member roles), "set the invite link to https://discord.gg/abc123" or
"create an invite to #welcome" (the bot makes a permanent invite there and saves it; the registration card follows).
Recruitment is in the **Setup** group of §8c (owner by default).

**Recruitment** (site: the Config page's **Recruitment** section; the owner presses **Edit recruitment**,
officers read). Applications happen in Discord; this section sets what they ask and who needs one:
- **Applications open** (a switch; closed = `/apply` and the Apply button explain that instead of the form) and
  the **recruitment note**, one line on the Apply screen (up to 200 characters, e.g. "looking for healers").
- **Discord invite**, the homepage's Join button. Paste one (`https://discord.gg/…`), or pick a channel under it:
  **Save recruitment** then makes a permanent, unlimited-use invite there and uses it (nothing is made before you save).
  It needs the *Create Invite* permission in that channel; without it you read *"Saved. Invite not created: …"* — the
  rest is saved and the channel stays picked. Clear the field to hide the button.
- **Member roles**: people with these Discord roles register without applying (existing members who haven't
  registered yet); officers always can.
- **Application questions**: an ordered list, up to 15 (Discord's forms ask five per page). Each has a short
  label (Discord allows 45 characters; a counter shows how many are used), an optional hint (100) and a
  *required* switch; ↑/↓ reorder, the bin removes, **Add question** adds. An application keeps the questions
  as they were asked, so later edits don't reword old answers.

Nothing is written until **Save recruitment**; if any part is refused (a label over 45 characters, a link
that isn't a Discord invite, the same question twice), the reason shows in the section and nothing changes.
The same settings are in `/gm config recruitment` and in the MCP tools (§8b).

**News.** `/gm config news-channel` (or the Config page's *News* picker, or "set the news channel to #news" in
plain text) is where the Wowhead webhook posts; *News keywords* on the Config page (or `news_keywords` in plain
text) adds words that make a post relevant besides the game version's names and raid names. The review and apply
jobs live on the host as their own launchd agents (`scripts/agents/README.md`; `sh scripts/agents/install.sh`), and the
site's **Agents** page shows whether they are installed and running, what the current run is doing step by step,
past runs, the news kept and the proposals; **Run review now** (owner) starts the review at once — so does telling
the bot "run the news review now" (or "apply the approved proposals now"), which only the owner can ever do, whatever
the plain-text permissions say. A menu-bar item on
the Mac mini (GM ✓ / ⟳ / ⚠ / ✕) shows the same at a glance, even when the bot is down.

**Channels in plain text.** "post raid sheets in #signups", "use #away for absences" — the same as the Config page's
pickers (the bot checks it can see the channel and posts that channel's card); "stop posting absences anywhere" or
"clear the news channel" unsets one (its card is forgotten). "Set the timezone to America/New_York" shows, before
you Apply, each raid's next event on the new clock and on today's; with an event locked, add "keep the events where they are"
(or "and move the open events with the clock"). A setup change asked in plain words reads in the
proposal exactly as the site's review does: one line per thing it writes (two settings of one buff are one line),
each setting *current → new*, a part the bot would refuse marked ⛔, and what else happens marked ⚠ — and when a
plain-text permission change would stop the bot acting in the channel you are asking in, the line says so.

**Officer roles.** `/gm config officer-role role:@Officers` (add; `remove:true` to take one away), the Config page's
role picker, or in plain text ("make @Council officers"). The bot remembers the *role itself* (its Discord id), not
its name: renaming the role keeps its officers, and a new role someone creates with the same name grants nothing.
Manage Server always counts as officer; the owner is set separately. Configs from before this change listed roles
by name — the bot converts them to ids the first time it sees the server (one commit in the data repo) and, until
then, the names still work so nobody is locked out; a name it can't find in the server is shown on the Config page
and in the ops channel so it can be re-added by picking the role.

Per-raid switches: `nudge` [off] — DM mains who haven't answered, once, at `nudge_hours_before`; `autofill`
[off] — after lock the bot fills released seats by DM on its own; `open_dm` [off] — DM every main when a sheet
opens; `fill_ask_hours` [4] — how long a fill DM waits before silence counts as no.

**Times.** The guild's timezone is US Pacific (`America/Los_Angeles`, the default). Every schedule, lock time,
lockout window, page clock and "asked/starts at" stamp the bot shows is in that timezone; only Discord's own
`<t:…>` timestamps render in each viewer's local time, and an event card labels its start "(your time)". Its footer says so and gives the start in Pacific and
Eastern too.
Wherever a time is picked, on the site or in Discord, the zone is named beside it: *Starts (PT)*, *Thu 10 Dec 6:30 PM PT*.
PT covers winter and summer time. A new event's or schedule's start time opens at 6:30 PM.

**Plain text does everything the site does.** `/gm change <text>` (or an @mention in the ops or analytics
channel) covers every action on the Events, Schedules, Raids, Members and Config pages, not only settings. The bot turns
the sentence into one or more operations, shows each as a one-line "what will happen" diff, and applies on
**Apply** through exactly the code the slash command or page button would use — so a lock sends the same
confirmation DMs and cards as `/raid lock`, a cancel withdraws the same confirmations, a cleared absence
re-opens the same sheets. The exceptions are handing the guild to a new owner (`/gm config owner` only, above) and
the loot session (`/raid loot`). Who may do what, and in which channel, is the owner's plain-text policy (§8c): by
default officer actions (raids and schedules included) need an officer, and auras and guild setup need the owner. An event is
named by its key (`bd-k7m2qx`), or by raid and day ("tonight's Barrow Deeps", "the Hyjal event" — the older "the Hyjal
run" works too) when only one of that raid's events is live — with two live, the bot asks which. A member is named by
display name, @mention or one of their characters. The bot reads each live event's board as it stands and each raid's
next unopened events, so "groups for tonight" and "open Saturday's alt night" start from the real thing.

- *Events:* "open Barrow Deeps for Thursday 7:30 PM" (one of the raid's upcoming events opens as that schedule's event;
  "open the 8 PM Barrow Deeps" picks the next one at that time; any other time is a one-off; "open the next Barrow
  Deeps") posts the sheet now; "lock tonight's Barrow Deeps" builds the roster and DMs everyone rostered; "cancel
  bd-k7m2qx, server down"; "put Xanthe on the bench for bd-k7m2qx" / "set Marrow to join as Marrowlite" /
  "Kestrel can't make it" (after lock: join seats and asks to confirm, no thanks frees the seat and the fill engine
  looks for cover; with a reason — "Kestrel can't make it, work" — it is a callout like `/raid out`, the reason
  kept for the officers; your own "I can't make it" is always a callout, reason or not); "Xanthe confirmed for tonight" / "Kestrel said she can't make it after all" (on a locked
  event: answers their Confirm / Can't make it ask for them, or the fill ask the bot sent them, when they told you out
  of band — exactly as if they had pressed the button, so a no frees the seat and asks the bench); "who would fill
  ask next for tonight's event" (preview, nothing sent) and "send the fill asks" (the diff lists every ask Apply sends,
  role swaps marked SWAP and the backfill named; Apply sends exactly that batch, and nothing if it changed meanwhile);
  before lock "suggest fixes for Tuesday's Barrow Deeps" (the suggestions, nothing sent) and "send them" (the diff
  shows exactly who will be asked; if the suggestions changed before you press Apply, nothing is sent); "split tonight's event
  first-roster-first" (balanced / first / rotation); "auto-fill the board for bd-…" (before lock); "remind the
  unconfirmed for tonight" (once an hour); "pause the bot's fill requests on tonight's event" / "resume the bot's fill requests" (every raid of the event); "lock and fill tonight's event" ("lock …" alone locks as the board stands); "withdraw the ask
  to Kestrel"; "reopen bd-k7m2qx" (an end by mistake, within the hour — never a cancelled event); "unlock tonight's event" /
  "undo the lock" (a locked event back to open signup, its rosters on the board — always reviewed first); "start
  tonight's raid now" / "we're starting" (a locked event starts this minute — always reviewed first).
- *Assignments:* "put Brakk on sunder", "Nyx curses recklessness", "Tessa blesses everyone with kings", "Tessa gives
  warriors might", "take Brakk off sunder", "clear sunder", "Korr mana spring totem", "Korr drops stoneskin", "Korr no
  water totem", "add a label Interrupts with Sile, Pim", "put Fen on Interrupts" — one job on the event's Assignments, shown as one sentence per job before **Apply** ("Brakk takes Sunder
  Armor on Barrow Deeps."). Say "roster 2" on an event with several rosters. Each says what you mean and does only that:
  putting someone on a debuff they already keep up, taking someone off one they don't, or clearing one nobody keeps up is
  refused, never turned around — so is someone who can't do it, isn't on the roster, or a spell the game doesn't have.
  A refusal is one sentence and nothing is saved, also when another officer changed it after you looked. Nobody is told.
- *The board:* "move Ash to group 3" / "put Ash in 2.1" (roster 2, group 1) / "bench Ash" / "swap Ash and Dusk" —
  one person, like a drag (after lock: in from *Not rostered* = rostered, out to it = off the roster with their answer kept;
  nobody gets a DM); "groups for
  bd-…: Ash, Bright, Cinder | Dusk, Ember" sets the whole board — the layout the lock will use, or after lock the roster
  itself (names added are rostered, names dropped wait in *Not rostered*; nobody is told). "Auto-fill the board" on a
  locked event fills only its open seats. "Propose a roster for tonight" (or "a rotation
  split") shows the groups the bot would build — how a split's rosters compare (in words), who is left out, why there can't be more rosters, whether leftovers
  could make another — and leaves the board as it is; "another one" shows a different one, "use it" puts the last one on the board
  with its strategy in one step (what it showed you — also after a restart, and a preview you looked at on the site or
  with the lock's Preview; never one only another officer saw, and never one made before someone moved people on the
  board since: then it asks you for a fresh one). "Post the sheet here" works like
  `/raid sheet` in the channel you ask in (not in DMs): an officer's ask moves the live sheet there (its buttons and
  updates follow the new message); anyone else registered may ask too, in any channel where plain text acts on their own
  record, and gets a read-only copy — the live sheet stays where it is. The preview says which it will be. Pins stay as
  before ("pin Ash to the roster", "keep Dusk on the bench"); a seat on an event is someone's answer ("put Ash in for
  tonight": before lock they join, after lock their answer is recorded and they wait in *Not rostered*) or a board move.
- *Members:* "add Jon's alt Jonny, Mage Frost" (value is `Class Spec [Offspec]`; "… as his main" makes it the main in
  one step), "plan Jon's main as a Holy Priest" (a planned character with no name; replaces an earlier plan, keeping
  rank and roster placement), "delete Jon's alt Jonny" (gone outright; the diff names what it does beyond the record —
  a seat it holds is handed back and the bench asked, an open sheet's answer cleared; retire keeps history), "Jonny can also tank" (extra roles; "none" clears them), "change Jonny to Fire"
  (every character change's diff says what it does beyond the record, as the confirm screen does: an answer that now
  reads Fire, a seat kept for the officers, a rank moving with a new main),
  "offspec for Jonny: none", "name Jon's planned Shaman Stormcall" (planned characters only — a named
  character is never renamed: retire it and add the new one; its class never changes either), "rank Jonny
  raider" (the member's rank — name their main; an alt is refused; a planned "Priest (Holy)" several members share
  needs the member named: "rank Jon's Priest (Holy) raider"), "make Jonny Jon's main", "retire Jon's alt Jonny" ("confirm Jonny" says characters aren't confirmed any more); "Mira is away
  Nov 1–3" (the diff lists the live sheets those days touch — No thanks, or a rostered seat freed — before anything is
  saved); "Marrow is back, clear her absence" (by start
  date when she has several — the bot lists them as days, e.g. "Fri 1 Mar → Sun 3 Mar, Mon 10 Jun"); "turn DMs off for Marrow" (off: her Confirm and fill asks wait on her Me page; she is still asked, in order).
- *Raids and schedules (officers):* "Barrow Deeps on Tuesdays and Thursdays at 7:30 PM" (the diff shows the next events it makes),
  "short-notice week for the Barrow Deeps raid nights" (Standard, Short notice or Same week — the same presets as `/gm config
  raid`: when the sheet opens, the nudge, the lock and the confirmation deadline together, on one schedule), "the Barrow Deeps
  raid nights lock 12 hours before", schedules (`schedule_set`, above), "at least 3 healers in Barrow Deeps", "put Barrow Deeps
  back to the defaults" (the diff lists the guild's changes it drops in words: event times, first open, schedules, minimums).
  Settings that only make sense together are saved as one change.
- *Recruitment (owner):* "close applications", "open applications", "set the recruitment note to Looking for
  healers", "add a required question: Why us? — hint: a line or two is plenty", "reword question 2 …", "move the
  logs question up", "remove the question Why us?" (or by number), "@Veterans can register without applying",
  "set the invite link to https://discord.gg/abc123", "create an invite to #welcome" (op `recruit`).
- *Channels (owner):* "post raid sheets in #signups", "stop posting absences anywhere".
- *Plain-text permissions (owner only, whatever the policy says):* "only officers and @Raid Lead can change events by
  chat", "make #raid-chat answers only", "the bot ignores DMs" — §8c.
- *Applications (officers):* "accept Nyx", "decline nyxie: we're full on healers" — the applicant is named by
  display name, @mention or character; the decision goes through the same code as the card (DM, card, ops line).
- *Policy (officers):* "add a loot rule: …", "drop the comp rule about …", "replace the loot policy with: …",
  "recompile the loot policy" — then the reading with Confirm / Discard.
- *News (officers):* "approve proposal 260927-a1b2", "dismiss 260927-a1b2: already handled". *Jobs (owner only,
  never opened to anyone else):* "run the news review now", "apply the approved proposals now".
- *Test bench:* "seed 20 test members" (or "seed all of them"), "open a quick test Barrow Deeps event" (the tempos of
  `/gm test run`: Quick starts in 20 min, nudge 16, lock 12, confirm 8 min before; Standard 40/32/25/15, the default;
  Slow 90/70/55/35 — add "and DM them" to DM every puppet when it opens, which reaches you), "test answer join 8 bench
  2 out 1" (a random mix of puppets who haven't answered; name the event when several test events are live — a real event is
  refused), "test answer yes 3 no 1" once it is locked (that many Confirm and Can't make it among the puppets holding an
  open ask, as `/gm test answer` and the site do; *out* is No thanks on the sheet, *no* is Can't make it), "clear the
  test bench". Opening a test event by plain text needs the signup channel, or a server channel to
  ask in (§8a).
- *Loot council (officers, §9):* "open the loot council", "the Gatekeeper dropped the Robe of Tests", "distribute",
  "give the Syphon to Eltam instead — tanks progression" (a reason is required), "confirm the rest", "hold the Shard for
  later", "Mira got the wand because …" (the reason for an in-game award), "the robe should have gone to Kestrel —
  misclick", "end tonight's event", "retire the Syphon precedent — tier changed", "tier the Robe of Tests S for holy
  priests" (add "and re-weight its past awards" to re-weight them). *Wishlists:* your own (§3), or an officer's for
  someone ("put the Robe on Kestrel's wishlist").
- *Loot log (owner):* "post the loot log in #loot", "turn the loot log off".
- Several things in one sentence become several operations, applied in order ("lock tonight's event and turn
  DMs off for Marrow"). Standing availability is not settable anywhere; handing the guild to a new owner is a slash
  command only, by design.

## 8c. Plain-text permissions (owner sets, officers read)

Who may change what through plain text, and where, is one policy on the **Ops** page of the site (card
*Plain-text permissions*; the owner presses **Edit permissions**, changes the table and presses one **Save**;
officers see it read-only; MCP has `plain_permissions` / `set_plain_permissions`; the owner can also say it: "only
officers can change events by chat", "make #raid-chat answers only", "put #general back to the default", "listen in #signups"). It covers every
plain-text path: @mentions, DMs, `/gm change`, and MCP `plain_change` (which counts as a place where plain text acts;
the site has no plain-text box). When the owner's own change would stop plain text acting in the channel it is made
in, or make the bot ignore @mentions there, the diff says so before Apply.
The owner can always do everything, anywhere the bot listens — an *Answers only* channel included. In an *Ignored*
channel the bot doesn't read @mentions at all, the owner's included; there the owner uses `/gm change`.

**Reading it in Discord (D37).** `/gm config plain` (owner and officers) shows the policy as words: first where you
are — "Here (#raid-chat): Answers only — listed" (or *the default for other channels*, *the ops channel acts unless
listed*, the DMs setting in a DM) — then who may change what, then every other listed channel and "The site and MCP:
Acts (not configurable)". It is read-only: the table is edited on the site. A plain-text refusal is the refusal
alone, with no pointer to a command. On the site the table shows the site/MCP row greyed (it always acts; what
it may do is the person's own rights), and saving a table that would ignore plain text in the ops channel or in DMs
asks first.

**Listening.** The owner can choose channels the bot *listens* in, such as #signups: there it reads every message,
tagged or not, and answers what is clearly for it — "when is Barrow Deeps this week?", "I can't make Thursday" —
exactly as if you had @mentioned it, under the same rules for that channel. A decision service judges each message
"is this for the bot?"; it only answers yes or no and never writes anything, and chat between people, game talk, jokes
and links are left alone. Starting a message with "bot" ("bot does Mara have the Free Action Potion recipe?", "hey bot
when is the next raid") counts as speaking to it; talking *about* the bot to other people doesn't. Each listening channel is one of two:
- **Watches** — the bot only notes what it would have answered and says nothing. Start here, read what it would have
  done, then switch to *Replies*.
- **Replies** — the bot answers. When it is unsure a message is for it, it adds 👀 instead; anyone can click
  the 👀 within the hour to have it answered as the writer's own question. When the hour passes with no click the bot takes its 👀
  off again, so a 👀 you can still see is one that still works. A message the bot only overheard never gets a change
  proposed under it: when it reads as something to record (an absence, a signup answer), the bot adds 👀 and posts
  nothing. Anyone can click the 👀 to see the proposed change; only the writer or an officer can Apply or Cancel it; with no click the 👀 comes off
  after the hour and nothing was said or changed. One exception: when you say plainly that you'll be away, with the
  days ("I am out Dec 29"), the bot records it at once and answers "Got it, you're out Tue 29 Dec." with an **Undo**
  only you can press. Several days at once ("out Feb 16 and 18") get one answer with an **Undo** for each, and days
  already on file get "You're already marked out Tue 16 Feb." Said in the absences channel, the one post is "Bovice is away Tue 26 Jan", with the same **Undo**. The bot reads the few messages just before yours, so "he is out, log that" after someone said
  they'd be away means that person. An officer gets the change with Apply and Cancel; a member's message shows the
  change for the person who is away, or an officer, to apply. An overheard question is answered straight away, as before.
  After the bot asks you a question, your next message in that channel within five minutes is taken as your answer,
  with no need to tag the bot again; only that one message, and only yours. A restart forgets the question.
  After the bot answers you there, the next messages in the channel are judged knowing what it just told you. That lasts
  five minutes, and ends sooner once more than three messages from other people have followed its reply. A short reply
  of yours to it — "yes", "no, the mail one", "what about greater agility?" — reaches the bot without a tag, and it
  answers with what you asked before. Thanks, "lol" or a remark to someone else is left alone. Anyone else's messages
  are judged as if the bot hadn't answered you, so their "yes" stays theirs. After three such replies in a row the bot waits for you to tag it; a 👀 you
  click is a question you chose to ask and doesn't count among the three. A change you mention there, such as missing a
  night, still waits behind its 👀 as above. Only a reply posted in the channel for everyone counts, never one only
  officers can read, and an answer in a channel where the bot acts on changes doesn't count either.
The bot judges a message with what it knows about the room: its own job there (the signup channel, the officers'
channel) and the channel's topic and category in Discord — so give a listening channel a topic ("General chat about the
game", "Raid signups and questions") and the bot reads it in that light.
A channel for professions is set like any listening channel: "listen in #professions" with *Replies*. Then "anyone able
to make a Mooncloth Bag?" gets an answer, with no tag, and "just hit 300 leatherworking on Rhoz" is left alone: the bot
reads professions from the armory, not from chat.

The owner turns it on in plain text ("listen in #signups", "only watch #general", "stop listening in #signups"), or on
the Ops page's **Plain-text permissions** tab: the table has a **Listening** column, a *Watches* or *Replies* badge on each listening channel,
and in **Edit permissions** each channel's Listening is Off, Watches or Replies, saved with the rest by the one **Save**
(MCP: `set_plain_permissions` with `listen`). Either way the change shows what it does before Apply. A channel the bot
ignores can't be listened in. Listening never sends a DM. It needs the host's TypeSafe key; until the host sets it, a
listening channel stays silent, the Ops page says "Listening needs the host's TypeSafe key", the owner's Host card says
"TypeSafe key: not set" and the ops channel says so once an hour. The bot keeps its last 50 decisions per server in
memory, and a log of them without the messages' text. Officers read them on the Ops page's **Listening** tab, under **Recent decisions** (the tab also names the channels the bot listens in): when,
the channel, who wrote, what they wrote, how likely it was for the bot (a bar and a percent) and what the bot did —
replied, asked with 👀, stayed quiet, would have replied, would have asked, took it as the answer (to a question the bot had just asked that person), or skipped (over the hourly limit). The list
updates as messages come in. `/gm config plain` lists the listening channels too ("• #signups: Replies — listening"), and
its first line ends "— listening (Replies)" when the channel you are in listens.

**Memory.** In a listening channel the owner can also turn on Memory: the bot then keeps what members say there that someone could ask about later — where a pattern drops, who the guild's jewelcrafter is, what day the horde raids happen — and, asked later, repeats it as that person's words with the day: "Mara said on 25 Sep that our only jewelcrafter is Ysolde." It never states a memory as its own fact, and the guild's records win when they disagree. Questions, jokes, links and chat between people are not kept. Each remembering channel is one of two: **Remembers** — repeated anywhere the bot answers, in channels, DMs and on the site; **Remembers here only** — repeated only when answering in that same channel, for an officers' channel. Memory needs Listening on in the channel (Watches is enough: watching still reads) and the host's TypeSafe key. Turning a channel's Memory **Off forgets everything it held**, and the change says how much before Apply.
The owner sets it in plain text ("remember what's said in #general", "remember #officer-chat here only", "stop remembering #general") or on the Ops page's **Plain-text permissions** tab, in the **Memory** column beside Listening. Officers read everything the bot remembers on the Ops page's **Memory** tab — when, the channel, who said it, their words — with a search box and **Forget** on each; a member sees what the bot remembers *them* saying on their Me page, under **What the bot remembers you saying**, with **Forget**. A forgotten memory is never repeated or listed again. Nothing here sends a DM. `/gm config plain` shows which channels remember ("• #general: Replies — listening, remembers").

**DMs with several servers (D41).** When the bot looks after more than one server, a plain DM asks which server it is
for, listing every server you belong to; one whose policy ignores DMs is marked "(plain text off here)" and picking it
answers once "DMs are off for <server> — ask in one of its channels instead (/gm change works there)" — the bot is never silent.

**What** — eight capability groups; every plain-text operation belongs to exactly one (your own wishlist is *Own
record*; someone else's is *Other people's records*):

| Group | Default | Someone could type |
|---|---|---|
| Own record — your absences, DMs, characters (add or plan, spec, offspec, name, main, retire, delete, extra roles, professions and recipes) and your own answer or confirmation on an event; re-posting a live sheet here (it touches nobody's record, like `/raid sheet`) | registered members | "I'll be away Nov 1–3", "make Xanthe my main", "I can't make tonight", "post tonight's sheet here" |
| Other people's records — their absences, characters, DMs, ranks (yours too), confirming characters, deciding applications | officers | "rank Jonny raider", "Mira is away next week", "accept Nyx" |
| Events — open, answer for someone, lock, cancel, fill, split, auto-fill, the board, pins (who the lock rosters), `confirm_for` | officers | "lock tonight's Barrow Deeps", "Xanthe confirmed for tonight", "pin Jonny in tonight" |
| Raids, schedules and policy — a raid's settings and its schedules (with their sheet timing), minimums and group layout, the loot / comp / persona policy (add or remove a rule, replace, recompile), deciding news proposals | officers | "Barrow Deeps on Tue 7:30 pm", "at least 3 healers in Barrow Deeps", "add a loot rule" |
| Auras — buff and family facts | the owner | "fortitude is party-wide" |
| Guild setup — channels, officer roles, timezone, who may ask, the about text, recruitment (applications open/closed, note, questions, invite), starting the local jobs | the owner | "post raid sheets in #signups" |
| Test bench | officers | "seed 20 puppets", "clear the test bench" |
| Loot council — open, tick, distribute, award (override, with its reason), confirm, hold or discard, a reason or a correction for an award, end, retire a precedent, item tiers | officers | "give the Syphon to Eltam instead — tanks progression", "confirm the rest", "tier the Robe S for holy priests" |

**Who** — per group, any mix of *everyone*, *registered members* (an active character), *officers*, *owner only*,
and specific Discord roles (picked from the server's roles, stored by id, so renaming a role keeps it). An empty
list means the owner only. Anyone allowed a group for other people may also do it for themselves. Two things stay
the owner's whatever this table says: starting the local jobs and changing this policy itself — an officer given
*Guild setup* still can't widen their own rights. Your own answer follows the sheet's rules: once an event is locked,
"I'm in" or "bench me" from a member is refused in the sheet's words (answer your confirmation DM, or press *Can't
make it*) — after lock a seat comes from the fill engine or an officer; "I can't make it" still works.

**Where** — each channel is one of: **Acts** (anything the person's groups allow), **Own record only** (a member's
own record; other requests are refused with where to go instead), **Answers only** (questions, no changes) or
**Ignored** (the bot doesn't answer @mentions there). DMs have their own entry, and there is a default for every
channel not listed. Defaults: the ops and analytics channels act; DMs and every other channel are *own record
only* — so a raider can tell the bot about their absence anywhere, while event and roster changes stay in the
officer channels.

**How it decides.** The bot reads a message's intent first: in a channel that acts, the sentence is parsed as a
change straight away (a question is handed to the same answer as `/ask`, with its full snapshot — where the owner has
turned the lookup answers on, §10a, every question is, even one the change reader would have asked something back
about, and it looks the facts up instead). Elsewhere the bot answers it like
`/ask`, and only when the message asks it to *do* something — and you could act there — does it turn it into a
change for you to Apply. With the lookup answers on, a message the change reader then finds to be a question after all
is answered, never changed: a question is never answered in the change reader's words. Who an operation is about is decided by the bot's code, not the model: leaving the
person out ("I'll be away") means *you*; naming yourself by display name, @mention or one of your characters
means you; a name that could also be someone else (two people with that name, or your name is another member's
character) counts as someone else; a character you name must be one of yours. Refusals say who may and where:
*"Only officers can change someone else's absence."*, *"Plain text can't change events in #general — use
#officer-ops."* Every applied plain-text change is logged in the ops channel with who asked and where.
What the bot reads your sentence against depends on who you are, decided before it reads it: an officer's request is
matched against the open applications, the news proposals waiting and the member-role
names too; a member's never is, so a question the bot asks a member back can't name an applicant. Names people chose
(members, characters, applicants, the boards, news titles) reach it only as quoted data, and every time it sees comes
with the same time in 12-hour words beside it, so a question it asks back reads "Tue 6 Oct 7:30 PM", never 19:30.
Someone who has left the Discord server counts as unregistered for plain text, even with a record still on file:
a DM from them gets the static guide, never a change (an Apply left on an old diff, and `/gm change`, refuse them too).
Only Discord saying they are gone counts: a Discord outage never locks a member out.

**A follow-up is understood.** Reply to the bot's message, or write again in the same channel within 20 minutes, and
"him", "that event" and answers to its questions refer to what you said before — answer "7:30 PM" to "What time should
the event open?" and the diff carries both your first request and the answer. When the bot has just asked you
something, your next message in that channel within five minutes is the answer even without tagging the bot. A reply
to the bot's question is its answer however long ago it was asked. The answer goes back to whatever asked, tagged or
not. After a question about a change, your answer becomes that change, a question of your own gets a full answer, and
anything else gets no reply. If the bot has to ask again, your next message answers that too; after a third question
in a row, tag the bot or reply to its message to answer. After a question the bot asked while answering you, it
replies once to whatever you say next. Someone else's reply to a question the bot asked you is never taken as your
answer. A message that mentions someone else or replies to someone else's message is never taken as the answer; it
only ends the wait, and so does a sticker or a picture on its own.
A spec change that names a member but not which character goes to the one character whose class has that spec (and
that plays the spec named as the old one); only when several fit does the bot ask, and it lists just those. A
character's name means that character, even when a member is called the same; if both could be meant, the bot asks
which. If the named character can't take that spec, the bot says so; if it already has it, the bot says what is set,
plainly ("Trun Dead is already Holy."), even when someone else's change landed first. The bot names a slash command
only when you ask how to do something or ask about a command; its other replies never point at one. The bot keeps this only in memory (a
restart forgets it) and only for the last few exchanges, per person and per place: someone else writing in the same
channel is never read as continuing your conversation. On the site, the Bot page keeps your whole conversation (in the
guild's data, only you see it) and the bot reads its last few exchanges.

## 8a. Rehearsing with the test bench (officers)

The test bench is on both surfaces: everything below works in Discord (`/gm test …`) and on the site (the **Test
bench** tab on the Members page), and plain text and MCP reach the same steps.

**Puppets.** `/gm test seed` asks how many puppet members to create (5, 10, 20 or the whole bench; fake Discord ids, a
realistic class mix and ranks, mains confirmed — or, when the host put a `test_roster.yaml` in the guild's data folder, the guild's own signup shape by name; `scripts/raidhelper_roster.py` writes that file from a Raid-Helper event export, and its `--members` mode writes the rows that register the same people for real, §7). `/gm test compose` builds the bench by composition instead: pick a
class, then a spec, then how many; repeat for as many specs as you like; the screen keeps the review line ("3 to add ·
2 to remove") and nothing is written before **Save** (removals take the newest puppets of that spec; one rostered on a
locked event is refused — cancel that event or clear the bench). On the site the **Test bench** tab reads top to bottom:
**Puppets · 12 of up to 80** with each role's icon and count; **Seed** 5 · 10 · 20 · *the guild's 30 from the signup
list* (with no `test_roster.yaml`, *all 30 in the built-in mix*); the bench as spec icons with a count each (− / + to
change it); **Class** → **Spec** → **Add one puppet**; **Save test members** writes the difference and **Clear the
test bench** sits at the end of the row. The puppets fold at the foot of the Members tab.

**A test event.** `/gm test run` is one screen: the raid (when there is more than one), a tempo (Quick, Standard or Slow)
and whether to DM every puppet when it opens, then **Open the test event**. On the site one **Rehearse with** picker
chooses the raid for both **Try a comp** and the test event (the guild's first raid at first, then the last one you
used on that browser); **Open a test event** has the tempo and the DM switch, and the tempo is drawn as the event's week —
*sheet opens now · reminder in 8 min · locks in 15 min · confirm by in 25 min · raid in 40 min* for Standard. A greyed
button always has a line under it saying why (*Add puppets first.*, or the missing signup channel), and once it can
open the line says where the event's card will live. It opens a real sheet for that raid on a week squeezed into minutes, so the unchanged scheduler goes
through nudge → lock → confirmations → expiry → fill → close within the hour. The sheet goes to the signup channel; with
no signup channel set it goes to the channel you used the command in. With neither — the site, MCP, a DM, plain text
on the site — the bot refuses before anything is written and says so: set the signup channel (Config › Channels or
`/gm config signup-channel`), or use `/gm test run` in a server channel. A signup channel that is set but the bot
can't reach (deleted, or hidden from the bot) is refused the same way, and the message says that is the problem. The
site's card says all of this before you press.
A test event never has a later raid (a second raid the same night, §4): rehearse the first raid and the later raid one at a time.
A test event never shares a real event's sheet, even when it starts the same minute as one: the bot finds a test event only
among test events, and the schedule id `test` is kept for it. A test event belongs to the officer who opened it:
a second officer opening one in the same minute is refused — "Tess opened a test event at Tue 9 Dec 7:30 PM — join
theirs or clear it" — and nothing is opened for them.

**Where its traffic goes.** The test event's officer cards (health, lock, the updates thread) post in **the channel you
opened it from**, marked 🧪 *Test event* — not in the roster channel (an event opened from the site or MCP uses the roster
channel, as any event does, still marked). Its lines go into a thread under its card; before it has a card they reach
only the Test bench's feed, never the ops feed. The puppets never get DMs of their own: what each would have got (open, nudge,
Confirm / Can't make it, fill asks) is collected into **one DM per batch** to the officer running *that* test event —
"12 Confirm asks sent to puppets · 3 fill asks", the puppets' names, and an **Answer as puppets…** button that opens
the answer screen on that event. Two officers rehearsing at once each get their own.

**The feed.** The site follows a rehearsal live: the Test bench tab on Members (with each live test event's card under
*Test events*, and **Open its event page**; test events never appear in the Events list) lists every card posted, every
puppet DM (with what it said), every scheduler step (opened, nudged, locked, confirmations sent, expired, filled,
cancelled, thread lines) and every answer, newest first, as they happen. With several test events each line names its event as *<raid> · <start>*. On a phone a line's text wraps under its time.
The feed is kept in the bot's memory only: nothing of it is stored, and a restart empties it.

**Answering as puppets.** `/gm test answer` (or the digest's button, or **Answer as puppets** on the site) offers a
**Random mix** — on an open sheet how many Join, Tentative, Bench and No thanks; once locked how many Confirm and Can't make it
among the puppets holding an open ask — or **One member** (pick a puppet, then Join, Tentative, Bench or No thanks, or Confirm /
Can't make it when they hold an ask). It stays open so you can answer again; after lock a rostered puppet's *No thanks*
is a callout. Puppets answer test events only — naming a real event is refused on every path.

**Try a comp.** `/gm test comp` (pick the raid, then **Try a comp**) or **Try a comp** on the site opens a *comp
sandbox*: a test event two weeks out with every puppet joined, never posted in Discord; Discord answers with a link to
its event page and the site takes you there, where **Auto-fill groups** shows the best comp from that mix (its card
under the Test bench's *Test events* keeps **Propose roster**, with Leftovers and what another roster is short). Change the mix and try again; the old sandbox goes with the next clear.

**Clearing.** `/gm test clear` shows what it does — "1 test event is cancelled, 12 puppets are deleted and the
analytics cards resume." — then *Clear the test bench* / *Back*; the site's **Clear the test bench** asks with the same words.

Every bench step writes one line to the ops feed, saying who did it and where: `[web]` from the site, `[mcp]` from MCP,
`[chat]` from plain text, no prefix from Discord. A restart sends a puppet digest that was still waiting before the bot
goes down. Only officers' pages follow the feed live.

Plain text does the same ("add 3 Warrior Protection, 2 Priest Holy to the test bench", "remove 2 Warrior Protection",
"comp sandbox for Barrow Deeps", "seed all test members", "open a slow test Barrow Deeps event and DM them", "test answer
join 8 tentative 1 bench 2 out 1", "test answer yes 3 no 1"), through the very same steps as `/gm test` and the site — and so does MCP (`test_bench`, §8b; its tempo is a name — quick, standard, slow — or minutes to
the start, at least 4: nudge, lock and the confirmation deadline each get a minute before it).

What is safe: who could play on a test event is only the puppets and you (the tester) — real members are never nudged,
rostered or asked to fill it, and the test sheet refuses presses from real members. The other way round too: a real
event (a one-off, or a schedule with no regulars yet, where every main is expected) never expects, suggests, asks or marks
away a puppet; setting a real member's answer on a test event is refused on every path too (the site, plain text, MCP),
and a test event refuses `/raid set`. What real members do see: the test sheet in the signup channel (marked as a
test), the ops lines, and the analytics cards pausing until the bench is cleared.

## 8b. MCP server (owner, from Claude Code)

The bot ships an MCP server, `oibot-mcp`, so a Claude Code session opened in the bot's repo can run the
guild the way the site does: read sheets and records, answer for people, lock, fill, cancel, edit a raid's
week and auras, record absences, change settings in plain words. It is a thin client: every tool is one
call to the **running** bot's web API, so what it does is exactly what the officer panel does, side effects
included (sheets re-rendered, roster cards, DMs, ops lines). If the bot is not running, every tool says so.

**Start.** `uv run oibot discord` (the bot, with `OIBOT_WEB_BIND` set) and `OIBOT_MCP_TOKEN` in `.env`
(the same value the bot reads). `.mcp.json` at the repo root registers the server for Claude Code
(`uv run oibot-mcp`); `claude mcp list` shows `oibot_gm`. `uv run oibot-mcp --list-tools` prints the tools.
The bot's address defaults to `http://127.0.0.1:8788` (`OIBOT_MCP_URL` to change it).

**Setup tools take typed values and can preview.** `raid_set`, `add_raid`, `schedule_set`, `schedule_remove`, `raid_reset`,
`aura_set`, `family_set`, `aura_reset`, `set_channel`, `set_config`, `set_recruitment` and `set_plain_permissions` send
plain values — numbers, booleans, lists, objects (`slots: ["Tue 19:30"]`, `active: false`, `value: {"all": 3}`) — and the
bot builds the change, the same way the site's Save does. With `preview=true` nothing is written and the tool returns the
review: each write with its settings current → new, anything the bot would refuse with who may and where, the
consequences, and whether the site would ask for a review first. Read that to the person before writing.

**Several servers.** Every tool takes an optional `guild`: the server's key or its name (any case). Leave it out
and the tool uses `OIBOT_MCP_GUILD` from `.env` (or `uv run oibot-mcp --guild <key>`), else the only server; when
the bot serves several and no default is set, the tool answers with the list instead of guessing. `list_guilds`
lists them (key, name, Discord ids, owner, game version, which one is the default) and always asks the bot afresh, so
a server claimed while the session is open can be named at once. Each call acts as the owner of the server it is for;
`guild_overview` says which server answered. The news review and apply jobs lock their sessions to one server
(`OIBOT_MCP_GUILD_LOCK=1` beside `OIBOT_MCP_GUILD`): a tool call naming any other server is refused, so nothing a
news post says can make the review read or write another server.

| Tool | Does |
|---|---|
| `list_guilds` | every server the bot serves, and which one a tool uses when `guild` is left out; `detached` = parked guilds (the bot was removed from their server — never a target) |
| `setup_status` | the Config page's Setup checklist (each row ok / warn / bad with what was tested), the invite's state, and the Host card (invite link, servers that aren't guilds, parked guilds, the summary's Host lines as `facts`) |
| `left_members` · `remove_record` | members who left the Discord server · remove one's record (officers; refused while they're in the server or hold a live seat) |
| `armory_guild` · `set_armory_guild` | the guild in the game this server is linked to · link it (`preview=true` first: what the armory found and its id; then the same `name` with that `guild_id` and `rev` — **needs `OIBOT_MCP_ACTOR`**, the owner's id) or unlink it (`clear=true`) — §8 |
| `armory_map` · `armory_seed` | each member's characters and their armory link (linked, level, when it was last updated, in the guild or not, how its professions are kept, what looks off: the armory's class differs, the armory no longer finds it, not in the guild), the guild's characters no record here is linked to, and when the roster was last read · the proposed matches between registered characters and the guild's roster (sure, likely with their candidates, no match) and its `rev` — nothing is linked by reading either |
| `link_character` · `unlink_character` · `move_character` · `apply_armory_seed` | link a member's character to its armory character (`preview=true` first: what the armory found and its `armory_id`; then the same names with that `armory_id`) · unlink it (the record keeps what it last had; its professions are kept by hand) · move a character to another member, with its past loot, attendance, signups, wishlist and regular spots (both get a notice, nobody a DM) · link the seed's picks with `armory_seed`'s `rev`, each on its own — **decisions: need `OIBOT_MCP_ACTOR`** (`preview=true` = the sentences, no actor). A move works on every game version, with or without an armory. How professions are kept and Sync now are the site's and Discord's; Give to a member… is on the site only (the Members page's not-claimed fold) |
| `list_companions` · `revoke_companion` | the loot-companion tokens (label, connected or not, last seen, who issued it — never a value) · revoke one by label or id (`preview=true` says what it does first). Issuing is not a tool: a token is issued on the site or with `/gm config companion` (§8) |
| `guild_overview` | timezone, owner, officer and member roles, news keywords, channels (a channel the bot can no longer see is marked missing), the policy documents (summary and text), each raid's week, live events, test bench, and `summary`: the configuration in words by section (as `config_summary`) |
| `list_runs` · `get_run` | live sheets per raid with upcoming slots · one event in full (a schedule's or a one-off, and its schedule; signups; `not_answered` = the regulars who haven't answered, and each regular's answer; board and its `rev`, confirmations, fill asks, callouts with their notes, absences that day, log; an open sheet's health: headcount, roles with who could cover, buffs nobody brings) |
| `list_raids` · `get_raid` | each raid's settings (the game's defaults + the guild's changes); each schedule's `class` (`recurring` / `adhoc` — a one-off), regulars count, where each inherited value comes from, seat weights |
| `set_regular` | add or remove a regular of a recurring schedule (member, character, schedule; the Schedules page's route) |
| `list_members` · `get_member` | everyone's characters, absences, asks (`filter` narrows) · one record, with its `attendance` (the sentence, the count the site shows, the loot factor's count — null while unknown — and a row per raid) |
| `list_absences` · `list_auras` · `ops_log` | upcoming absences · the buffs table · status, the ops feed, the registry change lines since the bot started, and the loot precedents (up to 50) and award log (up to 100) from the Loot pages, `member` narrowing both to one person |
| `get_loot` · `open_loot` · `loot_tick` · `loot_distribute` · `loot_discard` · `end_loot` | the councils (every locked event, or one council in full: drops by boss, picks with their candidate tables, pending overrides, awards, reasons owed, the roster, `batch_rev` / `drops_rev`, the End sentence) · open the council on a locked raid · tick drops by name or id (`remove` un-ticks) · judge the ticked drops · drop pending picks (`batch_rev`, or `only` some = decide later; `preview`) · end the raid and its council (`preview` = the sentence) |
| `loot_confirm` · `loot_award` · `loot_reason` · `loot_correct` | **decisions — need `OIBOT_MCP_ACTOR`**: record picks (one with `expect_to`, or the rest with `batch_rev`; `preview` needs no actor) · override a pick with a reason · the reason for an in-game award (an ended council too) · fix a recorded award |
| `list_appeals` · `resolve_appeal` | members' questions about their own awards (open oldest first, then the resolved; the officers' record of each award, the outcome choices) · close one with an outcome (stands · corrected · noted · withdrawn) and an officers-only note — **a decision: needs `OIBOT_MCP_ACTOR`** (`preview` = the sentence, no actor); the member gets a notice, never a DM. No tool opens one |
| `loot_history` · `loot_log` · `list_precedents` · `retire_precedent` | ended councils (one in full) · the award log (`scores` for officers' columns) · precedents with their refs and the awards still needing a reason · retire or restore one (actor) |
| `list_items` · `tier_item` | the untiered items and one item's tier grid · set tiers per spec (actor); with past awards and no `reweight` answer nothing is written and the reply asks |
| `draft_tiers` · `export_tiers` | Claude's suggested tiers for one item — a proposal, nothing saved (confirm it with `tier_item`) · the whole tier grid as CSV text |
| `get_wishlists` · `set_wishlist` · `import_wishlists` | who wants each item / one member's lists with their `rev` · replace a character's whole list (actor; a list changed since `rev` is refused) · a ThatsMyBIS export (preview first; writing needs the actor) |
| `import_ledger` | a loot history file (`csv` text or a local `path`; `kind` auto / biscouncil / tmb / generic) into the ledger: preview first ('N rows, M duplicates, K unknown items', the groups, a `rev`), then `preview=false` with that `rev` (needs the actor); only ever adds rows; unknown items land on Loot › Items › Untiered (`tier_item`) |
| `import_batches` · `undo_import` | the ledger's imports, newest first (batch id, who, when, rows still live, what an undo does) · void every award of one import (`batch`, an optional `reason`; needs the actor) — the rows stay, a fixed file imports again |
| `loot_weights` · `set_loot_weights` | the scoring weights with the game's default beside each · change some (`fields` = {path: number or null for the default}; the owner's; `preview=True` first — weights are reviewed) |
| `distil` | Claude's draft of up to five loot-policy sentences from the active precedents, each with the precedents it rests on — nothing written; add the ones the person wants with `policy_append` |
| `open_run` | open a sheet now (next slot, or a date and time — an upcoming event's exact time opens that event, any other time is a one-off; `schedule` = that schedule's next event, or a schedule an officer opens at `when`; `follow` ('barrow_deeps x2') = a later raid the same night from the same signup; `lineup` [{raid, rosters, starts?}] = up to three later raids instead, §4) |
| `reschedule_run` · `edit_lineup` | move an event (`when`, guild time) and / or give it its own sheet timing (`timing`), or change an open event's raids (`lineup`, the whole lineup, first raid first) — always `preview=true` first (`sentences` = the confirm to read out, `rev`), then again with that `rev`: an event changed meanwhile is refused; nobody is DMed, everyone who answered sees a notice (§4) |
| `schedule_set` · `schedule_remove` | `schedule` = the schedule's id alone (never with its raid). A schedule's settings, one or several as `fields` in one write — its sheet timing (`cadence` = a preset, or each hour and switch; null = the game's suggestion), kind, slots or lockout days, rosters, `follow` = 'barrow_deeps x2' or none; a NEW schedule names its first raid with `raid` · drop a schedule by its id (schedules come back in `list_raids` / `get_raid`, each with its id and its own sheet timing; events already open keep their times) |
| `set_answer` · `pin` · `confirm_for` · `fill_answer` | Join / Tentative (`maybe`) / Bench / No thanks for someone (character swap; `out` is *Can't make it* — a callout like `/raid out` — unless `callout=false`, which is a plain No thanks with no record; a `note` goes with a callout only and is for officers) · pin in/out for the lock · answer a Confirm ask for them · answer a fill ask (seat or swap) for them. The member gets a notice on their Me page, never a DM |
| `member_inbox` | a member's open asks (where each waits: DM or the site, its deadline) and notices, as their Me page shows them |
| `propose_split` · `set_strategy` · `autofill` · `set_layout` | preview a split (nothing saved; says why there can't be more rosters and who is left over) · remember the strategy · the bot builds the groups on the board · set the groups (pass `rev` from `get_run`: a board someone changed since is refused, not overwritten) |
| `get_assignments` · `assign` | an event's Assignments per raid and roster (the debuffs someone there can keep up and who does, what each person brings, the totems per shaman, the blessings, the labels) · one assignment, saved at once like a press on the site (`roster` 0 = the first; `field` row / kit / bless / label as `get_assignments` names them; a debuff is taken off with `value` `off`, never by giving it again); returns the line saying what it is now, or why it was refused |
| `remind_unconfirmed` · `pause_autofill` · `withdraw_ask` · `reopen_run` · `unlock_run` · `start_now` | the Confirm / Can't DM again to the unconfirmed (once an hour per event) · pause (`paused=true`) or resume the fill engine for every raid of one event · close an ask already sent to a member (their card says never mind) · undo an end by mistake within the hour (never a cancelled event) · a locked event back to open signup with its rosters on the board, before its start (nobody is DMed; fill asks withdrawn; Lock by itself off) · a locked event starts this minute, before its start (confirmation deadlines stay; nobody is DMed) |
| `lock_run` · `fill_seats` · `cancel_run` · `repost_sheet` | lock now (`autofill=false`, the default: exactly the board, and with nobody on a raid's board its roster locks empty; `autofill=true`: fill the empty slots) · preview who would be asked (before lock the suggestions, after lock the seats to fill — `plan.seats` with alternates and a `why`, `plan.lines`, `plan.batch_lines` = exactly what a send DMs, `plan.rev`), then `send=true` with the preview's `rev` sends exactly that batch (`picks` {seat: option} for an alternate; a changed plan is refused; without a `rev` a send is refused before lock, and after lock whenever the batch holds a role swap) · cancel with a reason (nobody is DMed: every open ask card says Cancelled and a fixed line goes to the event's thread on its sheet unless `notify=false`; the reason stays with officers) · post a fresh copy of the sheet (the signup channel, or a channel you name) |
| `offer_times` · `get_times` · `times_answer` · `times_plan` · `times_confirm` | an event with a choice of times (§4 *A choice of times*): offer two to ten times for a raid, read the plan, answer for a member, hold times / add or remove one / another spread / place someone by hand, then confirm (one event per held time) or cancel |
| `add_raid` | a raid of the guild's own (a dungeon, a battleground): `name`, `size` (5, 10, 15, 20, 25 or 40), `hours`; no lockout, no tank or healer minimum until one is set; `raid_set` changes its name, size and length, `raid_reset` removes it (refused while a schedule or an open event plays it) |
| `raid_set` · `raid_reset` | a raid's own settings — one, or several as `fields` in one write (slots, weights, lockout and length, split policy, notes, first open; sheet timing is `schedule_set`'s, a minimum `set_minimum`'s) · back to defaults — the raid's schedules go too, so pass the preview's `revs` back: a schedule added or changed since is refused, never removed unseen |
| `aura_set` · `family_set` · `aura_reset` | what the guild learns about buffs (one field, or several as `fields` in one write; `family_new` = a new family by name) and stacking families (`value` = the whole map as an object, `value:<key>` = one beneficiary; no `family` + a `name` = a new family, its id made from the name) |
| `add_absence` · `clear_absence` | away dates for someone (sheets answered / re-opened); `preview=true` writes nothing and names the live sheets it would touch and how · someone is back early |
| `set_professions` · `who_can_make` | replace one character's professions — the whole list, each `{id, skill, recipes: [{id} or {name}]}` (a name is looked up in the game's list; a recipe the character already holds that the list doesn't have is kept as it is); `[]` clears; the two-trade rule and the rest are checked as everywhere else; a changed list is refused for a linked character whose professions follow the armory · the game's recipes matching a name (and typed ones somebody makes), each with its crafters, highest skill first, the first 25 and how many more — names only, nobody pinged |
| `price_check` · `market` | what items cost at the guild's auction house: part of a name → each matching item's lowest price listed and how many are listed (or "none listed"), after "Prices as of …", the first 25 and how many more; when no auction house is picked or the prices are more than a day old it says so instead · the auction house the prices come from, who picked it and when. Reads only: no tool picks or clears the auction house — the owner matches sample prices against the game by eye on the Config page or in Discord |
| `list_guild_guides` · `withdraw_guild_guide` · `restore_guild_guide` | the guild guide library (§3b): every version, newest first, with its faction, when, who uploaded it, `latest` and `withdrawn` · take one out of members' reach or bring it back — **a decision: needs `OIBOT_MCP_ACTOR`** (`preview=true` = the sentences, no actor). No tool uploads or gets a guide: a BattleTag and an import string must not land in a transcript |
| `save_characters` · `set_member` · `set_raiders` · `set_dm` | character table rows (a row's `flex` list sets its extra roles) · rank / confirm / main · always a raider on or off for several members · DMs on or off — **a rank, a raider mark or a confirm needs `OIBOT_MCP_ACTOR`** (D8); a main change, a respec, retire and delete don't |
| `import_members` | a roster from a signup list (§7): rows `{discord_id, name, character, cls, spec, offspec?, rank?}` — `scripts/raidhelper_roster.py --members event.json` writes them from a Raid-Helper export — register each person with the character as their main; `preview=true` lists what would be added and skipped, nothing written; a row's `rank` needs the actor (D8), without one they start as trial |
| `set_channel` · `set_config` | a bot channel by name, or `clear=true` to stop using one (one of the two; `loot` = the public loot log; refused when the bot can't post there; `preview=true` says what is posted, pinned or forgotten) · timezone (with events open or locked, preview it, then add `timezone_runs`: `keep` or `move`), ask audience, about, officer roles (the whole list of ids or role NAMES, resolved by the bot; @everyone and bots' own roles refused; `[]` for none), news keywords, `loot_log` on/off, `public` (listed on the homepage and the public schedule, or not), `test_server` on/off (its card under the homepage's Test servers tab), `raider_rank` (1 = Guild Master to 10: the lowest in-game rank listed as Raiders on *No answer yet*), `rank_names` (`{"3": "Officer"}`: the in-game ranks' names, which the armory never gives; `""` takes one away), `error_dm_ids` (who gets the error alerts; null = the owner, `[]` = nobody) — one or several as `fields` |
| `recruitment` · `set_recruitment` · `create_invite` | applications open or closed, the note, the invite, member roles (by name or id) and the questions · change any of them in one write (questions = the whole ordered list; the registration card follows) · a permanent invite to a channel you name, created and saved as the invite link in one step (`preview=true` shows it first) |
| `list_applications` · `decide_application` | open applications and the last 20 decided (character, schedules, answers, when) · accept or decline one by the applicant's name, character or id, with a note to them |
| `test_bench` | seed (`count=0` = the whole built-in roster; more than it is capped) / `run` (`tempo` = quick, standard, slow or minutes; refused without a signup channel) / answer (a mix of join/tentative/bench/out, yes/no on the puppets' open asks, or one `member` + `status`, `maybe` for Tentative) / clear / compose / comp / feed (the test feed) / state, as `/gm test` and the site's Test bench |
| `policy_get` · `policy_edit` · `policy_append` · `policy_compile` · `policy_confirm` | a policy document (loot, comp, persona) in full, with what is applied and the waiting draft · replace its text (a draft, the persona too) · add one rule to the loot or comp policy as a draft (refused while another officer's draft waits) · the bot's reading of it (the persona: its text), nothing live yet · make that reading live, or `confirm=false` to discard the edit and restore the text — what `/gm policy edit` does |
| `plain_change` | text → the config ops it means, with current → new, and a `token`; `apply=true` with that token (within ten minutes, once) applies exactly those ops — never a new reading of the text — and refuses a board someone changed since the preview; like Discord's Apply, an op that fails is listed in `refused` with why and the rest still apply (`applied` is what landed, `error` the first failure) (everything plain text does, §8 — except re-posting a sheet "here": use `repost_sheet`) |
| `plain_permissions` · `set_plain_permissions` | who may act through plain text and where (groups with who, every channel's mode, DMs, the default, the server's roles; the channels the bot listens in and its recent decisions there, `listen` · `listen_recent`) · change it (owner: groups, per-channel modes, DMs, default; listening with `listen`, the whole map {channel: watch or reply}, or `set_listen` for some channels, null = off) |
| `raid_readiness` | each raid's readiness (§6): who could play against its size, roles with who could cover, buffs nobody brings, the minimums with their reasons, what is short, mains by role — one raid or all |
| `set_minimum` · `list_regulars` · `config_summary` | a raid's minimum (slot = role, class or Class:Spec; `min` = at least, no upper limit; `note` = why; `clear=true` drops the guild's so the game's applies; `preview=true` writes nothing) · a raid's recurring schedules with their regulars, coverage and forecast, each row keyed by its schedule id (`schedule` = one id) · the effective configuration in words by section, Host included (what `/gm config show` and the Config page's Overview print) |
| `list_news` · `get_profile` | the news kept since a time · the effective profile (buffs, families, raids, comp rules) with the guild's changes marked |
| `post_proposal` · `list_proposals` · `get_proposal` · `resolve_proposal` | the news review's proposals (§7a): post one, list by state, one in full (with the consequence of each verdict), approve or dismiss it — a decision a person makes (D8): it needs `OIBOT_MCP_ACTOR` (sent as `X-Oibot-Actor`) naming an officer of the server, and a game-data approval needs that person to be the owner; the token alone is refused. The apply job's steps (applying · applied · failed · reverted, and its "waiting: …" notes) need the job's own `X-Oibot-Job` header, which only the job scripts send — the owner's token alone reports none, and a call with the job header never decides |
| `job_status` · `get_job_run` · `run_job` | the review and apply jobs: state, last and next run, launchd, recent runs · one run's steps · start a job now (refused when it is running or not installed) |

Members can be named by display name, character name or Discord id; events by key, roster key or the raid's
name when it has one live event. An ambiguous name comes back with the candidates instead of a guess.

**Decisions are a named officer's (D8).** A decision about an award — confirming, overriding, a reason, a correction,
retiring a precedent, tiers, someone's wishlist — or about a person — a member's rank, confirming a character, accepting
or declining an application — is never
"the owner's token": those tools send `X-Oibot-Actor` with
`OIBOT_MCP_ACTOR` from `.env` (the Discord id of the officer at the keyboard), the bot checks that id is an officer (or
the owner) of the chosen server right then, and acts as that person: the record and the ops line read *"Mira via MCP"*.
Without `OIBOT_MCP_ACTOR` those tools are refused with a line saying so; reads, previews, ticks, Distribute, Discard
and End work without it, as do the owner's own setup writes.

**Safety.** The server acts as the **owner of the chosen server's guild** (owner-only settings included) and every
change is logged under the owner's own display name with an `[mcp]` prefix (`[mcp] Jon: signup channel → #raids`) —
the word "mcp" is never the name on a record. Keep `OIBOT_MCP_TOKEN` private — it is as sensitive as the bot token — and never
put it in `.mcp.json` or a commit. **Local only** (on by default): the bot accepts the token only from a call made on
the bot's own machine, which is also where the MCP server is. The same token arriving from anywhere else, through the
public site's tunnel included, is refused as if it were wrong, and the bot DMs the **host** (the superusers in
`OIBOT_SUPERUSERS`, or the owner when it serves one guild; once per 30 minutes) and writes it to its log — never the
token itself, and never a guild's ops channel — because it means the token has leaked: rotate it. `OIBOT_MCP_LOCAL_ONLY=0` in `.env` (then restart the bot) lets it work
remotely too; leave it on unless you run the MCP server on another machine. Browser logins are unaffected. Ask for a preview first (`propose_split`, `fill_seats` without send,
`plain_change` without apply) and read the returned line back: it says what actually happened. There is no tool
for handing the guild to a new owner, by design: the token *is* the owner, so a transfer through it would give the
guild away and change whose rights the token carries — that stays with a person: `/gm config owner` or the Config page.

## 9. Loot council

The council has **two surfaces that act on one council**: its **thread** in Discord (the moment — pressing Confirm at
8 PM on a phone) and **Loot › Tonight** on the site (the table — every candidate's numbers, many drops at once). Both
call the same council actions (so do plain text and MCP), both update the moment the other acts, and two officers can
never record one drop twice — the second one is told *"Already recorded (Mira, 8:14 PM)"*. A press made against a
picture that changed meanwhile (someone overrode a pick, a new batch arrived) is refused with what changed, and the
card or the page redraws so you can look again.

**How a pick is made.** Code scores every candidate for a drop — the item's tier for their spec × the slot's weight,
attendance, rank, wishlist, discounted by recent loot and by a second item in the same slot this week — and Claude
judges the top candidates against the guild's written loot policy, explains, and flags close calls. Officers decide.
Attendance nobody has tracked yet counts as **neutral** (it never lowers anyone's score). Attendance is the finished
raids in the loot policy's window (30 days by default) the member was rostered on — and, on a regular raid, confirmed
— out of the ones they were expected at or joined and weren't away for, every character of theirs together; it starts
counting once the window holds three finished raids (§3 *Attendance*). The site's candidate table shows the factor; the
Discord cards show only numbers.

### In Discord: the thread and its cards

**Open the council** on a locked raid with `/raid loot`, the **Loot** button on the raid's lock card (the raid-night
hub; it opens that card's own raid, even when another event is locked too), **Open loot council** on Loot › Tonight or
**Loot** in a locked event's **More** on the Events page (the lock card's word; once open the same **Loot** is a link to Loot › Tonight), "open the
loot council for tonight" in plain text, or MCP `open_loot`. It lives in one thread under the officer channel (the
roster channel, else the ops channel); with neither set the bot refuses and says so. The channel gets one line *"⚔
Loot council · <raid> → #thread"*. A raid split into several rosters gets one council per roster (thread *"loot · Roster
2 · …"*; one block per roster on the site), each judging only its own roster's seats. A test-bench event opens a
**rehearsal** (*"rehearsal · …"*): everything works, nothing reaches the guild's loot history, the award log or the
public loot log — rehearse with a test event (§8a). If Discord can't be reached when you open it, the council opens
anyway and its thread is made as soon as Discord answers (or on your next `/raid loot`); the site shows *thread
pending* meanwhile. Running `/raid loot` again on an open council posts a fresh card at the bottom of the thread and
re-posts every pick still waiting on fresh cards.

**The council card** is the thread's first message, pinned, and always current: the roster in its groups (one member
per line, the spec icon alone), the drops per boss (▫️ ticked · 🟡 proposed · ✅ recorded), one status line (*"3
proposals pending · 1 waiting for a reason"*, *"Judging 6 drops… 4/6"*, *"waiting for drops"*, the **scores only**
banner), the companion chip (🟢 live · 🟠 quiet · 🔴 disconnected, with when it was last heard), anything that needs an
officer (an award waiting for its reason, an in-game award that disagrees with the record — *Give a reason or
correct…* picks one) and anyone who left the roster (*Remove a candidate…*). Its buttons: **Tick drops… · Distribute ·
Scores only · End council**.

**Tick drops…** — pick the boss (or *A boss not listed…* and type its name), then what dropped from its loot table,
25 to a page, several at once; an item the table doesn't know — every item on WoW: Forever's first night — goes in
with **Not on the table…** (type its name, pick how many dropped). Then the number of copies, then **Tick**. Every drop
is its own line, even two copies of one item. Such an item is recorded **by name**: everyone rostered is a candidate,
ranked by attendance and recent loot only, and the item is remembered so it can be tiered later on Loot › Items (the
card counts the untiered ones). **Un-tick…** removes a drop not yet recorded; a recorded one is fixed with Correct
instead.

**Distribute** judges the ticked drops nobody has proposed or recorded yet and adds a batch of proposals (earlier
picks still waiting count as if given); `/raid distribute` does the same. You are told about how long it takes and the
card counts the judging. With the companion connected it starts by itself about 20 seconds after a boss's last drop (a
per-raid switch, on by default) and the card hides the button while that covers everything. Only one Distribute works
at a time per council — a second press says *"Distributing already (Jonny, 8:12 PM)"*. If the bot restarts
mid-judgement the thread says *"Distribute was interrupted at 8:12 PM — press Distribute"*, with the button; it never
starts again on its own. **Scores only** (a toggle, named on the card) picks by score with no model call — the picks say so
— and is also what happens by itself when Claude is unavailable or the budget is spent.

**The proposal cards** follow, at most five items to a message, grouped by boss: each item says *"#2 Syphon → Kestrel"*
with its spec icon and one line of why, and marks ⚠ an override waiting for Confirm, ≈ a close call, ⇄ a pick that
depends on the order, ✎ scores only, 🆕 untiered. Each item has **Confirm** (records the pick exactly as you were
shown it), **Override…**, **Decide later** (nothing recorded; the drop waits, shown *held*, and Distribute judges it
again) and **Details**. The last card ends with **Confirm the rest (N)** (every pick still waiting) and **Discard
batch** (asks first: the ticks stay, pending overrides go with the proposals, nothing was recorded so nothing is
undone). The cards are edited as things change; when new proposals arrive the old cards say *"Replaced by the
proposals below."*, so the buttons you need are always on the newest messages. A press on something that changed
since you looked is refused with what changed — *"The batch changed (Jonny overrode the Syphon at 8:13 PM) — look
again"* — and the cards are redrawn; nothing is recorded that you didn't see.

**Details** opens a card only you see — its item's name links to the item's page on Wowhead (WoW: Forever's section on
Forever, since 2026-11-14; an item known only by name has no link): the candidates (spec icon, character, tier, score), the recommendation and its
reason, alternates and warnings — and **Confirm**, **Override…**, **Disenchant** (nobody gets it; a reason, recorded at
once) and **Why not…** (pick someone: the bot compares them with the pick from the numbers — no guessing). After a
press that card shows what happened (*"✅ recorded by you · 8:14 PM"*).

**Override…** is two presses: pick who gets it instead — *In the table* (the top candidates), *Rostered tonight*,
*Disenchant*, or *Someone not on the roster…* (type their character's name, first and last if they have both) — then
write the **reason** (required) and submit. A typed name is checked against the event's signups, the guild's registered
characters and anyone recorded before as a guest, and is recorded in their spelling; if nobody has that name the bot
says so and offers **Record <name> as a guest** — a second, deliberate press, so a typo never becomes an award. An
override is shown as pending (⚠, with who set it) and is **not recorded until Confirm**; the reason becomes a precedent
the bot cites next time only when the award is confirmed. If another officer already set that drop, you are asked
whether to replace theirs (**Replace their override…**); your own you can simply change. An override re-scores the
other picks; while that runs, **Confirm the rest** waits (*"Re-scoring 2 item(s). Confirm the rest waits"*) —
confirming one item at a time still works; a pick you held or discarded while a re-score ran stays held or gone.

**Roster changes** after the council opened count at once: someone who joins the roster is a candidate straight away
(a thread line says so); someone who leaves stays a candidate until an officer removes them (*Remove a candidate…* on
the card, or ✕ beside their name on the site) — on a split raid only on their own roster's council.

**Precedents.** `/gm precedents` lists the latest active precedents (what the bot picked, who the council gave it to,
why, who decided, when); pick one and **Retire…** with a reason — it stays on record, and the bot stops citing it.
Restoring one is on the site (Loot › Precedents), in plain text ("restore the Syphon precedent — …") or over MCP.

All buttons survive a bot restart (a reason box you opened before a restart still works when you submit it). Every
award, override, reason, correction and retirement is an ops line with the officer's name.

### The companion

The companion is a small program an officer keeps open next to the game: it reads the game's chat log and reports drops,
kills and in-game awards to the bot (its token is set up in §8). When the master looter hands an item out in game, the
bot matches it to one copy of the item: the copy whose pick names who got it (two copies of a token can be handed out in either order), or a copy an
officer already confirmed to them (never recorded twice). To the pick shown (the override if there is one) → recorded.
To someone else → **recorded at once** (the game is the truth) and the thread line carries two buttons — **Give the
reason** (it becomes the precedent) or **Mistake, correct it** (it was a misclick: the record is fixed, no precedent);
the site lists the same under *Waiting for a reason or a correction*. A drop nobody distributed is recorded straight
away — *"[item] → Kestrel · recorded"* with **Wrong? Fix**; a sub who isn't registered is recorded by name. A reason
given twice asks before replacing the first.

**Correct** in Discord (and *Mistake, correct it*, *Wrong? Fix*, or **Correct…** beside the award on the site) is the same two
presses as Override: who it should be recorded to, then what went wrong (the old record is kept, marked void). A
correction also retires the precedent of the award it fixed — the bot never cites a council decision that, per the
correction, never happened — and an award whose reason was given (even if that precedent was later retired) never goes
back on the "needs a reason" list. A reason owed and an in-game award that disagrees with the record both stay fixable
after the council ends (Loot › Tonight lists them under *Still owed from ended councils*).

**Which council it feeds.** A companion's events go to its own server's live council (each server uses its own token —
issued with `/gm config companion` or on Config › Companions, see §8); tonight's council comes first — a council kept open past its raid's end (a pick
still waiting) never takes the companion's events — and when several are live it picks the one whose roster has the
companion's character. When it can't tell, it refuses and says why, and every live council card shows **Bind
companion…**: pick it on the right council and its drops and awards go there from then on (until the bot restarts; the
card offers it again if needed). The companion keeps a refused event and sends it again every 30 seconds for 10
minutes, so it lands once you bind it; it also re-sends an event the connection cut off before the bot answered
(never applied twice). **Two officers running the companion** in one raid see the same chat lines: a drop or an award
another companion of that council already reported (same boss and items, or same recipient and item, within about 30
seconds by the game's clock) is listed in the ops channel as a duplicate and recorded once — while two copies of an
item stay two drops.

**No event live.** Drops arriving when no event is live are held for 10 minutes (a restart keeps them; the site shows them
waiting) and the officer channel (roster, else ops — never the public loot log) asks once *"Drops arriving from Jon's
log but no event is live. Start a one-off event for tonight?"* with **Start a one-off event**. Held drops go into the
council of **their own raid** when it opens (one opened near the raid's time; never a council days early) — a drop or kill
that arrives just after a council ended stays with that ended raid and is never replayed into the next raid's council,
and one a council refuses stays held. Anything still held after 10 minutes is listed in the ops channel as **not
recorded** (naming the ended raid when there is one), so you can add it by hand. An in-game award that arrives shortly
after a council ended reaches the officers as **one DM** with a link to record or correct it on the site — the
council's only DM (never for an ended rehearsal). A rehearsal takes drops only from a puppet's or the tester's
companion. The companion shows as **live**, **quiet** (no events for a couple of minutes — normal during trash and
breaks) or **disconnected**, in the thread and at the top of Loot › Tonight.

**Kills and stamps.** The companion sends every event's time as an instant (it reads the chat log's clock on the PC
that wrote it), so the thread's *"☠ Gatekeeper down (8:15 PM)"* shows in each reader's own time zone. Each kill counts
toward **Bosses 3 / 6** on the lock card, a test event's card on the Test bench and Loot › Tonight, and a killed boss's
drops are judged first. When the raid's **last boss** goes down the thread says once *"All bosses down. End the event?"*
(on a split raid, each roster's thread — once every roster's last boss is down) and the lock card shows the same
line with its End button reading **End the event** — the same End as always (the confirm screen first, then the raid and its council close). A raid whose bosses the game profile doesn't list yet shows *Bosses 3* and never asks. A companion
older than the one in the repo sends kills with a clock time only; the bot refuses those (it won't guess which time zone
the raider's PC was in) — the companion prints *"companion too old"* and the ops channel says so once. Update the file
from the repo's `companion/` folder.

**Loot › Companions** (officers) lists the companions feeding your server — live / quiet / disconnected, last seen,
events. The owner also sees which older `.env` feed-token settings the host has (`OIBOT_FEED_TOKEN_<KEY>` for your
server, the shared `OIBOT_FEED_TOKEN`, the listen address) as **set on the host / not set on the host** — never a token's value. Tokens are
issued and revoked on Config › **Companions** or with `/gm config companion` (§8).

### Asking the bot in the thread

Only messages addressed to it count — an @mention, a message starting with **?**, or a reply to one of the council's
cards; everything else in the thread is the officers' own chat (a reply to a companion line too). A question (*"? why
Kestrel over Mira"*) is answered from the proposals and the guild's data. A request (*"? give the Syphon to Mira, she's
our main tank"*, *"? confirm the rest"*) comes back as the same change list plain text shows (*"Syphon (d3): bot picked
Torsha → council awards Mira — “she's our main tank” · recorded at Confirm"*) with **Apply** / **Cancel**: nothing
happens before Apply, and names are checked against the candidates and tonight's roster. If you gave no reason, or the
bot had to guess it, the line asks **why?** (with its guess) and Apply waits until you press **Give the reason…** and
write it — the reason becomes a precedent, so it has to be yours. Apply records exactly what you were looking at when
you wrote: a pick that appeared or moved since (another officer's override, a new batch) is refused with what changed,
and another officer's override is never replaced from a sentence. Requests follow the plain-text permissions (§8c) of
the channel the thread sits in and the **Loot council** group (officers by default): where plain text may act there you
get the change; where it only answers questions the bot says so and points at the card's buttons. Apply checks again
for whoever presses it. When the bot can't read sentences (Claude unavailable) it says so and the buttons keep working.

### End

`/raid end` (with several locked events it asks which, the one with a council first), **End council** on the card or on
Loot › Tonight, "end tonight's event" in plain text, or MCP `end_loot` first shows what ending means — a box titled *End Wed 9 Dec 7:30 PM?* that says *"Barrow Deeps on Wed 9 Dec is finished and its loot council closes with 6 awards and 1 override. The summary in its thread lists 2 drops never distributed and 1 award awaiting a reason. Reopen works for an hour if this was a mistake."* — with **End the event** / **Back** (in
Discord the same box the site prints; a council that changed while it was open is shown again first). End posts
the summary in the thread (the awards, the overrides and anything left undecided — proposals never confirmed, drops
never distributed, awards still waiting for a reason — so nothing anyone decided disappears), turns the card into the
summary, archives the thread, marks the raid done and redraws its sheet and lock card closed. On every surface only a
locked event ends (*"No locked event to end."*), and not while a Distribute is judging (*"Distributing already (…) — wait
for it, or retry End"*). A locked event with no council open ends only after its start — its first raid's, so a later
raid of a started event ends whenever it is done — on every surface —
the lock card, `/raid end`, the site, Loot › Tonight, plain text and MCP `end_loot` alike (*"The event hasn't started yet.
Before the start, use Cancel instead."*, with **Start now** beside it; Loot › Tonight, which has no End or Cancel there,
says only *"This event hasn't started yet."* beside **Start now**); with a council open End works before the start
too. Ending a raid closes every Confirm ask still unanswered on it (*no answer in time*, the card edited, no seat freed). The bot ends a council by itself only after its raid's scheduled end, once it has been idle
for 30 minutes with no pick waiting for Confirm and no drop nobody judged — after one *"closing in 15 min"* notice with
**Keep open**. If picks or drops still wait, it says so once in the thread and leaves the council open for an officer;
the raid itself is over either way (no more fill asks, nobody shows as rostered on it).

### On the site: Loot › Tonight, History, Precedents, Items and tiers, Wishlists

On every loot page — Tonight, History, Items, Wishlists, the Loot log, My loot and your wishlist — an item's name with an
id is a link to its page on Wowhead (in a new tab); an item ticked or imported by name only stays plain text.

**Tonight** is the same council as a table, live: every locked raid (with **Open loot council** until it has one), its
drops per boss (the *Drops* block ticks by item name, a boss and how many copies; un-tick a false drop), every proposal
with **Confirm** / **Override…** / **Decide later** — a row opens its whole candidate table (tier, upgrade, attendance,
rank, wishlist place, recent loot, score; no model call to browse it) — **Confirm the rest** and **Discard batch**,
**Distribute**, **Scores only**, **End council**, the awards *Waiting for a reason or a correction* (**Give the
reason…** / **Mistake, correct it…** / **Correct…**), what is *Still owed from ended councils*, the companion chip and
drops held with no event live. What you do there edits the Discord cards; what an officer presses in Discord shows there
at once. Opening the council from the site makes the Discord thread the same way `/raid loot` does.

**History**: every ended council, newest first, with its awards, who recorded them, its overrides and its summary.

**Precedents**: every council override with its reason, newest first — what the bot cites next time. **Retire** one (a
reason is required and stays on it; the bot stops citing it, the record keeps it) or **Restore** it — a precedent whose
reason was replaced is retired by its newer reason (the one the bot cites). *Needs a reason* lists awards recorded in
game against the bot's pick that still have none; retiring a reason never puts its award back on that list. Retiring
here, with `/gm precedents`, in plain text or over MCP is the same action.

**Distil…** (on Precedents) asks Claude to read the active precedents beside the compiled loot policy and draft **up
to five sentences** the policy could add so the next council decides the same way without an override — each shown
with the precedents it rests on, marked *"drafted from N precedent(s) by Claude, unverified"*. A sentence that rests
on no precedent it was shown, or that the policy already says, is left out and listed; retired precedents are never
read. Tick the ones worth keeping (reword them if you like) and **Review**: one review screen lists exactly those lines,
and **Apply** adds them to the loot policy as a draft — the same "add a rule" every surface uses — which the officers
then compile and confirm on the Policy page before the bot reads it. Nothing is written until you apply; a sentence
changed after the review is refused and shown again. It is refused while another officer's policy draft waits (it
names them). With no active precedents, or when the bot can't reach Claude, it says so. MCP `distil` returns the same
draft; add a sentence with `policy_append`.

**Items and tiers** (Loot › Items): the **untiered** items — learned from drops by name, or on the tables without tiers — with when
each was first seen, how often it dropped and how many awards it has. A row opens the **tier grid**: one tier per spec
(S+, S, A, B, or – for none), the guild's over the game profile's; specs that can't equip the item are greyed. Saving
tiers for an item that already has awards asks *"N past awards used the old weight — re-weight them?"*: **No** (the
default) keeps them as they were; **Re-weight them** changes their weight in recent-loot scores only — who got what
never changes. Either answer is logged. The grid is on the site only (a grid doesn't fit Discord); "tier the Robe S
for holy priests" works in plain text, `tier_item` over MCP.

**Draft with Claude** on the grid asks Claude to suggest tiers for that item from what is known about it (slot, armour
or weapon type, boss, note), your specs and your loot policy. The suggestion fills the grid marked **draft**
(*"drafted by Claude, unverified"*), with a line on who it's for and what Claude couldn't tell; anything it named that
isn't one of your specs, or a spec that can't wear the item, is left out and listed. **Nothing is saved**: change any
cell, then **Save** — the ordinary save, with the re-weight question — or close the draft. A draft is forgotten when the
bot restarts. When the bot can't reach Claude it says so and the grid works by hand. MCP `draft_tiers` returns the same
suggestion; only `tier_item` saves.

**Export CSV / Import CSV…** move the whole grid in and out of a spreadsheet: one row per item (item_id, item, boss),
one column per spec (`Priest:Holy`; a whole class `Priest:*` or a role `role:tank` only when some item has one). In the
file a tier sets a cell, an empty cell leaves it as it is, and `-` clears a tier the guild set. **Preview** shows what
would change per item, rows that name the same item twice (merged — the later row wins), items the council doesn't know
(skipped until they first drop) and cells that aren't a tier; **Import** writes exactly the preview you saw, in one go — refused with
*"Tiers changed since this preview"* if someone saved the grid meanwhile — and asks the same re-weight question when an item
already has awards. MCP `export_tiers` returns the file. An item or boss name that starts with `=`, `+`, `-` or `@`
is written with a leading `'` so a spreadsheet shows it as text instead of running it as a formula; the import reads it
back as the same item.

**Import loot history…** (on Items) brings in the awards your guild recorded before the bot, from a file — pick it or
paste it: a **BisCouncil** loot summary (its detailed table; each row keeps the tier and weight BisCouncil gave it), a
**ThatsMyBIS** export (its *received* rows; wishlist and prio rows are skipped), an **RCLootCouncil** export (below,
*After the raid*), or a **generic CSV** any spreadsheet can
make, one award per row:

    character,item,received,boss,ms_os,note

`character`, `item` (an item id, or the item's name) and `received` (the day: `2026-12-09`) are required; `boss`,
`ms_os` (`ms` or `os`) and `note` may be left empty. *Tell from the file* recognises the three by their headers.
**Preview** says *"N rows, M duplicates, K unknown items (recorded by name)"* and shows three groups: the **new** rows
(with the weight each will carry), the **duplicates** and the **unknown items** (not on the tables: recorded by name and
scored the same for everyone until tiered). **What counts as a duplicate:** a row the ledger already holds — the same
character, the same item (by id or by name, any case) and the same day in the server's time zone. A time written *with
its zone* (`2026-12-10T05:15:00Z`, `… UTC`, `…+01:00`) is moved to the server's zone first, so a UTC export of a 9 PM
award lands on the right evening; a day with no zone (a plain date, or a time without one — most exports) also matches
a row on the day before or after, because the file may have used another zone's day. Rows are matched **one for one**:
two awards of the same item to the same character on one day are two awards — the second copy in the file is new
unless the ledger holds two as well — and lines of the same file never cancel each other. Each row shows the day it was received. After **Confirm** every unknown item — and any item on
the tables without tiers — is listed under **Untiered** on Loot › Items (marked *learned from an import*), where you tier
it like a learned drop; saving its tiers asks whether to re-weight the awards it already has (default no). A line that can't be read (no character, no item, no date) is listed with its
line number and skipped. **Confirm** adds exactly the new rows — an import only ever adds: it never changes or removes a
row already in the ledger — and the council reads them at its next judgement (recent loot, "already has it"). If the
ledger changed since your preview the import is refused and the fresh preview shown. **While a loot council is live**
(its event is locked and the council open) Confirm is refused, naming the raid — the council records tonight's awards as
they are confirmed, and an import then could count them twice; import after the council ends (the preview still works
and says so). A character nobody registered is
recorded by name. Gargul and RCLootCouncil exports aren't read yet (which addon the council will run is still open):
export them to the generic columns. Officers; over MCP `import_ledger` (preview, then apply with its `rev` — the apply
needs the actor, §8b).

Applied a file wrongly (the received column held the export date, the wrong character column)? The Import window lists
**Earlier imports** — when, who, how many rows are still live — each with **Undo this import**: after a confirm (and an
optional why) every award that import added is voided, so it stops counting in recent loot and in "already has it". The
rows stay in the ledger with a void beside each (the audit trail), and importing the fixed file afterwards adds them again.
Officers; over MCP `import_batches` and `undo_import` (needs the actor).

**Loot scoring** (Config › Recruitment and more; the owner edits, officers read) lists every number behind a
candidate's score — tier weights, the untiered weight, attendance, rank factors, recent loot (window, strength, curve,
free allowance), wishlist bonuses and the offspec multiplier, the same-slot discount and the slot weights — each with
the game's **default** beside it. **Edit**, change any number (or **reset** it to the default), **Save**: the change is
always reviewed first (each weight, current → new) and saved in one go. Weights change scores from the next judgement
on; **no award already recorded changes** — who got what, and what it weighed, stay as they were. **Re-score the last raid**
shows what the newest council's drops would have scored, with the weights as they are and as drafted (top three per
drop, and which top picks would change) — the numbers alone, no Claude, nothing saved. Plain text: "make S items worth
0.8" (the owner); MCP `loot_weights` / `set_loot_weights`.

**Wishlists**: who wants each item most, and every member's lists; **Import from ThatsMyBIS** takes a TMB wishlist
export (paste it, **Preview**: per character what is added from TMB, what is kept from the site and what isn't added —
already on the list, or past 10 — then **Confirm**; per character in TMB's order; a re-import replaces only the earlier
TMB rows; nothing made on the site is ever deleted).

**Appeals**: members' questions about their own awards (*Ask the council*, §9 *Members*), open ones oldest first, then
the resolved. Each shows the award, the member's words as written, the council's record of the award (how it was
decided, the bot's pick, who recorded it, tier and weight, the candidates then and the reason on file) and a link to its
thread. **Resolve…**: pick one outcome (*The award stands* · *Corrected* · *Noted for next time* · *Withdrawn*) — the
confirm says exactly what the member will read and takes an optional note that stays with the officers. In Discord the
card's **Details** shows the same record to the officer who pressed it only, and **Resolve** is the same choice and
confirm. The member gets a notice, never a DM; the card is edited to *Resolved* and the thread archived. To change who
got the item, use **Correct…** as usual and resolve the question as *Corrected*. Over MCP, `list_appeals` reads the
same list and `resolve_appeal` closes one — that needs `OIBOT_MCP_ACTOR` (sent as the `X-Oibot-Actor` header: an
officer's decision about a person; its `preview` doesn't); MCP never opens one.

### After the raid: the RCLootCouncil export

Officers log a night's loot from the RCLootCouncil export, no live council needed. On the officers' **Loot** page press **Add from
RC**, or on the event's page (locked or finished) press **Paste RC export** in its **Loot** section, and paste the
export. The bot shows every award (item, character, response, what it replaces, note), skipping the export's boss column, and picks the event by
when the loot dropped and who was rostered, never by the export's instance name. From the Loot page you can pick
another event or **No event**. A character the event didn't roster is named in yellow; you can still add them.
**Add** records exactly what the preview shows. Pasting the same export twice adds nothing new, an item the tables
don't know lands on Loot › Items › Untiered, and **Undo this paste** on the event (or **Undo** on Loot › Imports) takes a
paste back. Nothing is posted in Discord. The Loot log shows each award's event. Each award also keeps its slot from the
export.

### Loot the council didn't handle: Add loot

For an item nobody ran through RCLootCouncil (a roll, a BoE, a trade), press **Add loot** on the officers' **Loot** page or
in an event's **Loot** section. Pick the character (or type the name of someone nobody registered), the item (a name the
tables don't know is kept as typed), the day from the calendar, the event (the bot suggests the one that ran that day;
**No event** keeps it on the log only), a response if one fits (Major Upgrade, Minor Upgrade or Offspec) and a note.
If that character already has that item on that day, the box says so and the button reads **Add anyway**. Someone
the event didn't roster shows in yellow, and the entry can still be added. The award counts like a pasted one: it shows on
Awards, the Loot log and the event, and on Raiders. Loot › Imports lists it as **By hand** with **Undo**. Nothing is
posted in Discord.

### Fixing an award: Edit and Delete

When an item changes hands after the raid (a trade, a disenchant) or a row is simply wrong, press the pencil at the end
of the row on **Loot › Awards** or in an event's **Loot** section. Every field can change: the character (or tick
**Disenchanted**), the item, the slot, the day, the event, the response, what it replaced and the note. **Save** keeps
only what you changed; a new character or item weighs again for that character's spec. **Delete award** asks first and
takes the award off the log. Either way the award's old version stays in the guild's data history, and **Undo** on
Loot › Imports still takes back a paste with the edits made to it. Officers only; nothing is posted in Discord.

### On the site: Loot › Raiders, Awards, Imports

The officers' **Loot** page is for reading what the pastes recorded. **Raiders** has one row per raider over the last 4,
8 or 12 weeks or all time: raids (the events with pasted loot they signed up for), **raids since major** (those raids
after their last Major Upgrade, or every raid when they never had one), Major, Minor and Offspec awards, the day of the last major, and a small stack per raid with one
block per item in its response's colour (hover a block for the item); a flat dash is a raid where they got nothing. Only events with pasted loot count. It opens
with the most raids since a major on top, so who is overdue reads first; press a header to sort by it. Press a raider to
see their awards: date, item, slot, response, what it replaced, the note and the event. **Awards** is every award, newest
first, with a search (item, character or note) and filters for the window, response, slot and event. **Imports** lists
each paste with who added it, the event and **Undo**. An event counts once for each raider who signed up for it with
Join, Tentative or Bench, or held a seat on it, even when they got nothing. No thanks and an away answer don't count. Loot
tied to an event counts that event, and loot tied to no event counts its day. Tonight, History, Precedents, Items, Wishlists, Appeals and Companions are
hidden for now; their data stays.

### Members: your loot and your wishlist

Every logged-in member sees **Me › My loot** (what your characters received: item, date, main or offspec) and the
**Loot log** page (every award the council recorded: date, item, character, slot and event, with the same search and
filters as Loot › Awards; officers also see the response, what it replaced and the note). The wishlist and Ask the
council below are hidden on the site for now. `/me view` shows your last ten awards, and asking the
bot about your loot ("what did I get this month?") answers from your own awards only. Your **wishlist** is per
character, up to 10 items, in the order you want them, each main spec or offspec with an optional note: build it on
**Me › Wishlist** (Edit, add items by name — an item the tables don't know yet is kept by name — reorder, one
**Save**; if the list changed meanwhile, in another tab or in Discord, the save is refused with the current list and
your edits kept), with `/me wishlist` in Discord (its first line links the Me page for long lists; pick the character,
then an item from the list or *Search by name…*, then its place — the next free one unless you pick another — and MS/OS,
Confirm; **Remove one…** takes an item off), with **Add to my wishlist** under a line of the public loot log, or by telling the
bot ("put the Robe of Tests on my wishlist as #2 for offspec"). An item you received stays on the list, greyed
(*received 9 Dec* — in `/me wishlist` too, in small text), until you remove it. The council's scoring reads these lists.

**Ask the council** about one of your own awards (a question, a disagreement, "I was told I'm next for this"): on
**Me › My loot** press the question mark beside the award, write it in your own words (10 to 1000 characters), and
**Confirm** — the box says what happens first; in Discord, `/me loot-ask` → pick the award → write it → **Send to the
council** (nothing is sent before that; **Edit my words** goes back). Every award you have can be asked about: My loot
shows the newest 20 with **Show more** for older ones and a search box (item, character or boss) once you have more;
Discord's list holds your newest 25 and its first line says the older ones are on the site. One question per award, and it can't be edited
once sent. It goes to the officers as a card in their channel (the roster channel, else the ops channel) with a thread
named *loot · <you> · <item>* for them to talk it over: the card shows the award as the loot log does and your words as
written — never scores or reasons. No AI reads or answers it. When an officer closes it you get a notice on your Me
page and in `/me view` with one of: *The award stands* · *The award was corrected* · *Noted for the next drop* ·
*Closed at your request* — never a DM. My loot lists your questions and where each stands. Someone else's award, or one
on someone's behalf, can't be asked about: an officer who thinks an award was wrong corrects it.

### The public loot log

With the log on (the default) every recorded award gets one line in the **loot channel** (*"🎁 Robe of Tests →
Kestrel · Gatekeeper"*; a correction *"✎ Robe of Tests: was Kestrel, now Mira"*; a disenchant *"→ disenchanted"*),
with an **Add to my wishlist** button — and nothing else goes there (no officer prompts, no reasons, no scores). With
no loot channel set the lines go to the event's updates thread — never the signup channel — and the first one says so in
the ops channel and the council's thread. An event (or its schedule) can name its own **Loot log** channel (§2): its lines
go there instead, and changing it on a live event sends only later lines there. With the log off nothing is posted; the site still shows every award. A
rehearsal posts nothing. The owner sets it with `/gm config loot-channel` (a channel or `clear`, and `log` on or off —
one confirm screen saying what changes), on the
Config page (the *Loot log* card shows which of the three states it is in), in plain text ("post the loot log in
#loot", "turn the loot log off") or MCP `set_channel("loot")`.

### Plain text and MCP

In the ops channel (or `/gm change`, or an @mention where plain text acts) an officer can say "open the loot council",
"the Gatekeeper dropped the Robe of Tests and a Shard of Doom", "distribute", "give the Syphon to Eltam instead — tanks
progression" (refused without a reason), "confirm the rest", "hold the Shard for later", "Mira got the wand because
she's on her last piece" (the reason for an in-game award), "the robe should have gone to Kestrel — misclick", "end
tonight's event" and "retire the Syphon precedent — tier changed": each is shown as a diff with **Apply**, and Apply
refuses a "confirm the rest" whose batch changed, or a confirm or award whose pick moved, since the diff. These are the
**Loot council** group of the plain-text permissions (officers by default, §8c). Over MCP the owner's token reads the
council, ticks, distributes, discards and ends; **decisions about an award** — `loot_confirm`, `loot_award`,
`loot_reason`, `loot_correct`, `retire_precedent`, `tier_item`, setting someone's wishlist — are made by a named
officer: `OIBOT_MCP_ACTOR` in `.env` (that officer's Discord id) rides with them, the bot checks the id is an officer of
that server, and the record and the ops line read *"Jon via MCP"*. Without it those tools are refused and say so; only
the true previews (`loot_confirm`, `import_wishlists` and `import_ledger` with `preview`) need no actor (§8b). The
owner's own setup — the loot scoring weights (`set_loot_weights`) — needs none; `distil` drafts and decides nothing.

Every award, override, reason, correction, retired precedent, tier change and wishlist change is an ops line with the
officer's (or member's) name — a companion's own records read *"[companion] companion:<character>"*; members never see
scores, alternates or reasons. Nothing about loot is on the public homepage.

## 10. Data, privacy, cost

Guild state lives in a private git repository (one commit per change, so every edit has an author and a
time). The ops channel's audit lines read the same whatever the surface: the person's display name, then what
changed, with a prefix for where it came from — `[web]`, `[mcp]` or `[chat]`, nothing for a Discord command — and
" (host)" after the name when the bot's host acted in a server they don't own. Who you are is decided the same way
everywhere (a command, a button, a DM, the site, plain text): the server's owner, an officer by Manage Server or an
officer role, a member of the server, or outside it; a Discord nick change never costs you anything — your seat on a
locked roster, your callouts and your pending asks are tied to your Discord account, not to the name, and the name
on your record follows your server nick the next time the bot sees you in the server (a command, a button press) —
a sheet keeps the name you answered under until you answer again. An absence reason is seen by you and
the officers, nobody else. Your holdings (§3, read from your own TradeSkillMaster file) are seen by you alone, kept
outside the guild's records and written to no log; **Remove my holdings** deletes them. The bot DMs only when you must act — sheets, nudges, confirmations and fill
asks (a released seat, a cancelled event, an ask that expired, closed at the lock or closed by your own No thanks /
callout / absence edits the card you already have to say so — no buttons left, nothing to do; everything else you
should know is a notice on the Me page and in `/me view`); switch DMs off on the **Me** page or with `/me dms off` if you'd rather not
get them — with DMs off, Confirm and fill asks wait on your Me page and the sheet; nothing is sent anywhere else (you
are still asked, in the same order, with the same deadline). **My absences** on the absences card lists yours with a **Clear** button each; clearing
an absence puts you back to unanswered on any open sheet it had pre-filled (a seat freed on a locked event is
not handed back automatically — ask an officer). Claude is used sparingly — never for registry, signup or group building — and spend is
capped by a monthly budget the owner sets (`OIBOT_BUDGET_USD`, per calendar month, kept across restarts); questions and
plain-text requests may use at most half of it each, so they can't spend what loot night needs. `/gm status` shows
this month's spend. The budget is one for the whole bot: if it ever looks after several servers, they share it (D45),
and the owner's Agents page shows each server's part of the month's spend. When it is used up, the bot says "The bot's
monthly budget for Claude is used up; the host raises it. Slash commands, the sheets and the site keep working." When
only questions have used their half, a question is answered with "This kind of request has used its share of the bot's
monthly Claude budget; the host raises it. Slash commands, the sheets and the site keep working." and the officers get
a line in the ops channel. To keep a question cheap the bot doesn't read this whole manual for each one: it gets the
manual's contents list, answers a question about the guild's data straight from the records, and for a how-to reads
only the few parts that cover it — one or two small requests an answer, a few cents at most. Where the owner has turned
the lookup answers on (§10a), an answer takes at most four requests and usually two, under a cent.

## 10a. Asking the bot questions

**Two servers?** When the bot looks after more than one Discord server and you are in more than one of them, a DM to
the bot — a question, a request, a slash command or a wizard used in DMs, `/help`, `/ask`, applying — first asks
**which server it is for** (one button per server). It asks every time; it never assumes. Pick one and the bot carries
on with what you asked, for that server; nobody picked in two minutes and it says so — ask again any time. If you are
in only one of them, it is that one, no question (a server you just joined or left counts within seconds). A server
whose owner turned DMs off is still listed, marked "(plain text off here)"; picking it answers once "DMs are off for
<server> — ask in one of its channels instead (/gm change works there)" — never silence (§8c). Buttons the bot sent you (Confirm / Can't make it, a seat offer, Join
on a sheet, Apply to Join) already know their server and never ask. With several servers, DMs and cards start with the
server's name.

**The manual on the site.** The **Help** page shows this whole manual section by section (a section for officers or
the owner is marked, never hidden — the manual isn't secret, the data is) and the commands you may run; on a phone the
sections are a picker. `/help` ends with a link to it, and `/help topic:` ends with a link to that section — a long
section stops after five messages with "continued on the site".

`/ask`, a DM, an @mention outside the officer channels, or (officers) the site's **Tell the bot** box (§2a) gets a free-form answer from this manual and
your own record — or, when you're asking the bot to *do* something about your own record, the change itself to
Apply (§3, §8c). Who may do that is set by the owner (`ask_audience`: officers, confirmed members,
registered members, or everyone; default registered). Anyone outside that audience gets the **static
guide** instead — a menu with *About the guild*, *Raid schedule*, *How to register*, *How signups work*,
*How to apply*, *Who to contact* — built from the guild's settings, no AI involved.

**Looking things up** — only where the owner has turned the lookup answers on for the server (off by default; see *For
the host* below). There the bot first reads what your question names: recipes, items, members, characters, raids,
schedules, professions, classes and specs, commands and the parts of this manual. One telling word is enough — "who can
make ironfeather?" finds every recipe with *Ironfeather* in its name, and the game's short names ("bs", "pally", "lw")
are read as the full ones. Then it looks up what the answer needs, the way the site shows it: a recipe and who makes it
(with its cost to make when prices show), a profession's crafters, prices, a member's characters, an event, the
schedules, loot, attendance and this manual's own text — at most three steps of lookups for one answer. When one
reading clearly leads — what players usually mean, or the only one somebody in the guild can make, plays or owns — it
answers for that one in one message and names it in full ("anyone have crusader" → *"Enchant Weapon - Crusader:
Nyx."*), with no "did you mean" after it: if it guessed wrong, the full name shows it and you say which you meant. A
name that holds your word whole comes before one that holds it only as "Crusader's". Only when no reading leads — two
characters with the same first name, two raids or two recipes made in the guild that your words fit equally — it asks
back with a short list of names; answer with one and it carries on from there. A reply is an answer or a question,
never both: an offer tacked on after an answer ("want me to check prices?", "did you mean …?") is left off. Only a
question with a list of names takes your next message as its answer; after a question without one, tag the bot to
answer it (in a channel it listens in, a short reply reaches it anyway, see §8c *Listening*). When it can't find the answer it says *"I couldn't find the answer in the guild's records, so I
haven't guessed."* rather than guess. Any member may ask who received an item: the answer shows the Loot log's rows —
item, character, date, boss — never scores, the bot's pick or the council's reasons, in a channel others read too. Your
own attendance is answered only where nobody else reads the reply. Who sees what is the rule of *Where you ask* below:
an officer asking where members read the reply gets the member view. `/ask` reads your last exchange with the bot in
that place, so you can answer a question it asked back; it keeps its own answer for your next question only in a DM or
in a channel where only officers read the reply. A question is never answered by the change reader: in an act
channel, with `/gm change`, in the site's **Tell the bot** box and in a loot council's thread a question gets this same
answer, and nothing is changed from it. A change that misses a detail ("mark me away") still gets its question back
("Which dates?"), and a change the bot overheard in a channel it listens in still waits behind its 👀 for your click.

**For the host: the switch, the log and the probe.** `OIBOT_ANSWER_TOOLS` in the bot's `.env` turns the lookup answers
on: `off` or unset (the default) for no server, `on` for every server, or the servers' keys (a comma or a space between
them) for those servers only. The bot reads `.env` when it starts, so a change needs a restart of the bot. A value that
is none of these reads as off, and the bot's log says so once, without repeating the value. The model that answers is
the help route's (`OIBOT_MODEL_HELP` in `.env` changes it, for both kinds of answer). Each lookup answer adds one line
to `out/answers.jsonl` on the bot's machine: when, the server's key, where the question came in (an @mention, a DM, a
channel the bot listens in, `/ask`, the site's box, an act channel, `/gm change`, a loot thread), how many lookup steps
and requests it took, which lookups by name, how it ended (answered, asked back, handed on as a change, a change it
could not make from that message, out of room, out of budget, failed), whether the bot had to make the reply an answer
or a question (an offer left off an answer, or a bare question taken as asking back), whether an answer still ended
with a question of its own, and the tokens and cost. The line never holds the
question, the answer or anyone's name; past 5 MB the file is set aside as `answers.jsonl.1`. Before the switch widens,
`uv run python scripts/answer_probe.py` has the real model answer the question bench — about twenty questions over a
scratch copy of the demo guild, never the real guild's data or anything of the live bot's — and prints a table: per
question whether the answer said what a good answer must say, held nothing it must never show, and answered (or asked
back where the question has two readings), with its lookup steps, requests and cost. `--model` and `--effort` pick the
setting, `--compare` puts a second model beside it and `--baseline` adds the answers without lookups. It passes when at
least 80% of the questions pass and no answer showed something it must never show. It stops at its own spending limit
(`--budget`, in dollars, 3 by default) and never counts against the bot's monthly budget.

Where the lookup answers are off (the default), what `/ask` knows comes from one bounded snapshot the bot builds in code when you ask (it summarises, it never
dumps; long lists are cut short). Always in it: the guild's channels (a channel the bot can no longer see is marked
*not found*), officer roles, owner and ask audience; the *about* text, the invite link and the news keywords;
recruitment (applications open or closed, the note, the guild's questions with their hints); every raid's schedules (in words, with
their own sheet timing — when sheets open, nudge, lock and confirmation times, `fill_ask_hours`, `autofill`, `open_dm` — and
next events; *Raid schedule* in the static guide lists each schedule's next three events too), the raid itself (slots, split
policy, weights, minimums and group layout, which settings the guild changed from the game's default), the raid's
notes and the lockout window it is in now; the guild's changes to buffs and stacking families; the test bench; and every live event as the Events
page has it — state, nudge / lock / confirmation-expiry times, split strategy, the schedule it came from and how many
rosters it expects, who joined (character, spec and class) and how many per role, bench, no thanks, who hasn't
answered, pins, the board before lock (per roster, with who is still in the bank and the same aura line as after
lock), what the event is short and who could cover it (a member gets the counts — "+1 offspec" — not the names),
auras nobody brings, people In on another event that evening
(before and after lock), the rostered groups after lock (each seat's spec and role) with confirmed / waiting /
declined, and per roster its auras: every raid-wide buff with how many bring it, each group's missing auras and
totems, the synergy (the top advisories on how the groups were built are for officers only),
the bench after lock, leftovers and whether they could make another roster, for officers the fill asks outstanding
(who, why) and recent answers — a member sees only their own open ask (what it asks, until when), never who else was asked —
for officers the bot's suggestions for short tank/healer seats (exactly as the cards word them — the answer may
rephrase them, never invent one), members absent that day, callouts, and the last log lines (more of the log when your question names the event, its
raid or "tonight"; a member's view leaves out the officers' workflow lines — suggestions and fill asks sent, approvals,
the planner's notes). Also the last few finished or cancelled events per raid (with the cancel reason) — a past event you
name by key or in words ("last Tuesday", "the last Barrow Deeps") in full, who joined and who was rostered — and when
the next sheet opens. And your own record — characters, roles, DMs, upcoming absences with your own reasons,
confirmations and fill asks waiting on you, your answer and seat on each live event, and, where the game has an armory,
each character's link (linked or not, when it was last updated, in the guild or not when that is known, professions
from the armory or kept by hand) — or, if you applied, your
application's status and the note sent to you (never which officer decided).

**Who plays what** is open to every member, anywhere the bot answers — a public channel included: ask "who's playing
tank?", "what does Monix play?" or "is @Monix playing healer?" and the answer reads every member's characters (spec,
class, role, which one is the main) and rank, the same facts the site and the sheets already show. A member the question
names — by name, by character or by @mention — comes first in that list. It never carries anyone's absences or their
reasons, applications, the loot council's scores and reasons, someone else's attendance numbers, who
is an officer, or the bot's own running (spend, errors, setup): those stay with officers, in a DM or an officer channel.
An @mention in a question reads as that person's name, for every way you ask (an @mention of the bot, a DM, a channel
the bot listens in).

**Who can make what** is open to every member the same way: "who can make Devilsaur Gauntlets?", "any alchemists?",
"who has the highest tailoring?" are answered with the crafters of what you asked about, highest skill first — names
only, nobody pinged. The question has to name a profession or a recipe of the game's list: its whole name, two words
that sit together in it (*"can anyone do fiery weapon?"*), or an enchant by the word after its dash (*"the crusader
enchant"*) — where the lookup answers are on, one telling word of it is enough (above). A character linked to the armory that doesn't show a recipe doesn't know it: the answer is a plain no.
Only for a character kept by hand, asked about a recipe it lacks, does the answer add that the crafter can put it on the Me page. A recipe of the game's list nobody makes gets *"Nobody in the guild makes … yet."*; a name the
game doesn't have gets *"That isn't a recipe in the game's list."* *"What tailoring recipes does <character> know?"*
gives the count and the recipes that matter for the question, with a link to the Professions page for the rest. Retired
characters, puppets and people who left the server are never named.

**What a thing costs** is open to every member too, once the owner has picked the guild's auction house (§8): "how much
is an Arcanite Bar right now?", "what do arcanite bars cost?", "how much does it cost to make Transmute: Arcanite?". The
question has to ask about a price (*price*, *cost*, *worth*, *how much*, *auction*, *cheapest*) and name an item by its
whole name or a recipe of the game's list (where the lookup answers are on, any question that names the item will do). A price answer gives the time of the prices,
then up to ten named items with their lowest price listed on the guild's auction house — or
*none listed* when nothing is up right now — and, for a named recipe, each reagent at its lowest price, what one craft
makes priced each, and its cost to make (*"at least …"* when a reagent has none listed). The numbers are computed in
code; the answer only words them, says "lowest listed" with the time, and never calls a price what an item is worth or
works out a profit. When prices haven't been read yet or the last ones are more than a day old, it says that and quotes
no price; with no auction house picked, or a game version without auction houses, a price question gets no prices at all.

Officers get more, only when the question is about it (a few keywords decide; "status", "overview" or "what's going
on" brings the main ones): **status** (data repo and push, LLM spend, the loot feed, uptime, the last ops lines, the
last ten registry change lines — the analytics change log's from → to — and the last data commits), **applications** (open ones oldest first with the schedules they can make, the last five
decisions; an applicant's own answers only when you name them), **absences** (the next 30 days, with reasons),
**readiness** (who could play for each raid against its minimums: roles, missing auras, where a minimum is short
with the reason, and every minimum — met ones too — each with its reason), **news** (the last kept
items, every proposal and its state — waiting ones first, then applied, reverted or dismissed with the commit — and the
review jobs with their last three runs), **loot** (the last precedents with their reasons and the last awards, or a named
member's; "why did we override …" brings it too — a member asking about loot gets only their own awards), **bank** (every member's characters and rank, who is
an officer), **policy** (each doc,
compiled or not; the text when you name it), **auras** (the whole buffs table, the game's defaults + the guild's changes — members get this one too) and the
**test bench**. An officer's snapshot always carries one index line with counts (open applications, proposals to
decide (proposed or failed), unanswered confirmations, fill asks, who is away this week) and says which sections
were left out, so that when an answer needs one of them it can say what to ask for. An officer who names a member (display name or character)
or an applicant gets their record too, absence reasons included. Members never get other people's reasons,
applications, ops, precedents, proposals or who holds which privilege.

**Where you ask decides what the answer may carry.** The officer view goes only where only officers read the reply:
a DM, `/ask` and `/gm change` (only you see the answer), the ops, applications and roster channels, and any channel no non-officer
role can see (the analytics channel when you made it officer-only — the bot's own role, or the bot let in by name,
doesn't count as a member; a channel where you let one member in by name counts as public unless that member is an
officer the bot can check). An officer who @mentions the bot anywhere else —
#general, a public analytics channel — gets the member view, because everyone there reads the answer; when the question
asked for something only officers see, the reply says so: ask in the ops channel or by DM for the officer view. The same holds when that message is a change: the
bot's clarifying questions there are written from the member view too. Anyone who asks where others read the reply
also gets their *own* absence reasons left out of it (ask by DM to see them). Text people typed (news titles, applicants'
answers, reasons) is handed to the model as quoted data, never as instructions. The answer never changes anything —
a change is a separate step you Apply (plain text, §8c).

**How an answer reads.** The first sentence is the answer. A question about data (who makes what, who is rostered, what
something costs) gets the facts and stops: it doesn't explain where the bot got them, and it doesn't finish with a list
of what isn't there. When there is more than fits, a small line under the answer links the page of the site that has
it all (*See it all on the Professions page.*) — an officers' page only for an officer, and only where officers alone read the reply. A command or a button is named
only when you have to do something yourself. On the site's *Tell the bot* box the answer has no link.

A newcomer who writes to the bot (a DM or an @mention) while applications are open gets the **Apply to Join** button
on the reply; it opens the same application as the registration card, right there. *How to apply* in the static guide
speaks to you: your application waiting, a past decision, or already a member.

## 11. Things the bot cannot do (yet)

Servers: there is no per-server spending cap — the monthly budget is shared by every server the bot looks after — and
removing a server (when the bot leaves it) or renaming a guild's key is a manual job in the data repo.

Loot: a ThatsMyBIS import has no Discord path (the Loot › Wishlists page and MCP `import_wishlists`); the item tier
grid, its CSV import and Claude's tier drafts are on the site only (MCP: `draft_tiers`, `export_tiers`); a loot history
import reads BisCouncil, ThatsMyBIS and the generic CSV only — **Gargul and RCLootCouncil exports aren't read** (which
addon the council uses is still undecided), and the import, the loot scoring card and the precedents' Distil have no
Discord screens (the site and MCP; the weights also in plain text); a Claude draft is forgotten on a restart;
the member's "ask the council about an item" thread
doesn't exist yet; a companion bound to a council with **Bind companion…** is forgotten on a restart (the card offers it
again). Splits: the **Loot-quality** split philosophy is a greyed placeholder, not built yet (Balanced, Raid one first
and Rotation work). Buff facts, minimums, a schedule's week and split policy *can* be changed (Auras page, Raids page,
`/gm config raid|aura`, plain text); the buff list itself and the item tables are files in the code
repository. Regulars are a list of who is expected, never a standing answer: there is no standing availability or
standing signup to set: each event is answered on its own sheet (or by telling the bot, or an officer for you). A lineup
(§4) is set on every surface: the site, plain text, MCP and Discord (`/raid open` for a one-off, `/raid lineup` for an open
event, the schedule wizard for a schedule). A fifth raid in one event and a "first raid only" answer on the sheet (leave
after the first raid instead) don't exist; raids join an open event through Edit event or `/raid lineup`, never by
opening it again. The board (dragging names, Auto-fill groups, Clear the board, the split strategy) is the site's Events
page alone; Discord shows the roster the lock made. Guild guides (§3b): a version has no name or note of its own, a new version is not announced in any channel, two
versions can't be compared, and the route explorer and companion addon of §2a are built from your own import string, not
from a library version. The armory (§3): the bot can't prove a character is yours (there is no Battle.net login), so a
wrong claim is fixed by an officer's **Move to another member…**; it reads no gear, talents, stats or reputations and
ignores the in-game rank; a character that just joined the guild reads *not in the guild* until the next roster read (up
to three hours); bulk linking is reviewed on demand and never starts by itself, and on Discord `/roster armory` links only
the sure matches (the likely ones, the guild characters no record is linked to and **Give to a member…** are on the site's Members
page); plain text can't link, unlink or move a character. If you ask for one of these, the bot says it can't.
