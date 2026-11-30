# The bot in a public channel: confident answers and follow-ups that get through — design

Status: approved to build by the owner, 2026-11-30 (item 1 answered; the calls stand unless corrected). Marks: **[owner]** = the owner's words or answer.
**[call]** = the designer's call, open to correction. **[decide]** = needs the owner before the build.

## 1. Why
On 2026-11-30 a member asked "bot can anyone do agi to boots" and was told to rephrase. Three things were found:
- The guild was on the old answer path, where a keyword check decides whether the crafters list reaches the model.
  Fixed the same day by turning the lookup path on for that guild (`OIBOT_ANSWER_TOOLS`); no code changed.
- On the lookup path, "anyone have crusader" was answered with a hedge: the crafter, then "Do you mean…?", then
  other readings. **[owner]** "the user clarifying would be the same number of turns if it's incorrect."
- A bare "yes" after such a reply would most likely be ignored: the listening classifier never sees the bot's own
  replies, and only a formal ask with choices keeps the next message open.

**[owner]** the frame: the bot lurks like a knowledgeable officer who is half-listening — silent during chat, quick
when asked something it knows, easy to correct.

## 2. Goals, non-goals, anti-goals
- Goals: (a) one message answers a question whose likeliest reading clearly leads; (b) a reply is an answer OR a
  formal question, never both; (c) after the bot replied to someone, their short follow-up or correction reaches the
  bot without "bot" or a Discord reply; (d) the real phrasings are in the benches, measured before and after.
- Non-goals: new recipe-matching rules for filler words (**[owner]** dropped: the model is invoked anyway); an alias
  table for shorthand (**[owner]**, 2026-11-25); moving the `oi` guild (a later switch, §8); retiring the old path.
- Anti-goals: the bot replying to chatter after an exchange ("good bot", "lol", "thanks"); a bystander's "yes" taken
  as the asker's; lower listening thresholds; an endless back-and-forth; a confident answer where two readings are
  truly close.

## 3. Part A — commit to the likeliest reading (the lookup path)
- **The rule (system text).** When one reading clearly leads — it is what players usually mean, or the only one
  somebody in the guild can make / plays / owns — answer for it and name the thing in full ("Enchant Weapon -
  Crusader: Nyx."). Nothing after it: no "did you mean", no list of other readings, no offer to check
  something else. The full name is how the asker sees a wrong guess.
- **When to ask instead.** Only when no reading leads after looking: two members with the same first name, two raids
  the words fit equally, two recipes both made in the guild that the words fit equally. Then a formal question with
  choices (§4).
- **Help from code [call].** The name matcher's order already reaches the model. It gains: a whole-word hit ranks above
  a partial or possessive one ("Crusader" above "Crusader's"); and the first match is marked as leading when it is
  alone in its tier. The model may still overrule it from a lookup (the leading recipe has no crafter, the second has).
- **Replaces** the two lines that push toward asking: "ask which one only when two readings are both plausible after
  looking" and "When several things match and the question doesn't say which, call reply with choices".

## 4. Part B — answer or ask, never both
- A reply with no choices is an answer and holds no question to the asker. A reply with choices is a question: its
  text is the short question, the choices are rendered as today, and the asker's next message is taken as today.
- **Enforced in code [coordinator's rulings R1, fix rounds 1 and 3]** (`answer_loop._answer_or_ask`, run in `_checked` on a
  reply with no choices kept and no act, and on the written text of a last turn that still looked something up):
  a. no "?" ending the reply (trailing emphasis and closing quotes or brackets ignored) → untouched;
  b. questions only — several sentences or lines each ending "?", or ONE sentence that starts as a question (`_ASKS`:
     which / what / who / whose / whom / when / where / why / how / do / does / did / is / are / was / were / can /
     could / should / shall / would / will / have / has) → ending "asked" with no choices, text whole, counted in
     `repairs`. It never opens the classifier-free follow-up: `discord_help.Asked` is made only for a question WITH
     choices (fix round 3). In a listened channel the exchange's `asked` lets the classifier carry the follow-up;
     elsewhere the person tags the bot;
  c. content before a trailing OFFER-shaped question (`_OFFER`, one small compiled pattern: want / need / should I /
     shall I / would you like / do you want / do you need / anything else / did you mean / or did you mean / is that
     what you meant / let me know if) → that question dropped, ending "answered", counted in `repairs`; content counts
     whatever ends it (a period, a line break, a list item), and a dash clause ("Nyx makes it — want the mats?") drops
     from the dash (an em or en dash or "--", never the " - " inside the game's names). In a ONE-sentence reply an offer
     after its last comma, spaced hyphen or dash is dropped from there ("Nyx (Kestrel, 300) can make it, want me to
     check the mats?" → "Nyx (Kestrel, 300) can make it."), unless the words before it start as a question;
  d. content before a trailing question that is not offer-shaped (a real clarification: "I found two characters
     called Mara. Which one do you mean?") → kept WHOLE, ending "answered", counted in the answers log as `mixed` (an
     int, no text); so is one sentence that only ends in "?" ("Nyx makes it — which one?"). It is not an Asked: in a listened channel the exchange's `asked` lets the classifier carry the
     follow-up.
- The bench gets a case that fails on the mix.

## 5. Part C — the exchange reaches the listening classifier
- **What is added to the classifier's state**: one field, `exchange`, present only while it is live AND only for a
  message from the person the bot's reply went to (coordinator's ruling, fix round 2):

  | key | meaning |
  |---|---|
  | `bot_said` | the bot's last reply in this channel, trimmed (160 characters, as `replying_to`) |
  | `seconds_ago` | its age |
  | `others_since` | messages from other people in the channel since (every one: tagged, wordless or unscored, the current one included) |
  | `asked` | the reply ended as a question (choices, a bare question, or a "mixed" answer ending in "?") |
  | `turns` | replies the bot has made to this writer in this exchange |

- **Live** = the bot's last reply in the channel is at most 5 minutes old **[call: LISTEN_FOLLOWUP_S, as the formal
  ask]** and at most 3 messages from other people followed it **[call]** (the 4th ends it). Otherwise the field is
  absent and the channel is judged exactly as today; the bot's own lines leave `recent` with it (and are never shown
  to anyone but that person) (built: a stale bot
  question in `recent` made a late "yes" score about 90 %).
- **The question's added sentence**: a short message that reads as a reply to what the bot just told this writer — a
  yes or no, a pick, a correction ("no, the mail one"), a follow-up question ("what about greater agility?") — is for
  the bot. Thanks, praise, a reaction or a remark to other people about the reply is not. A message from someone the
  bot did not reply to is judged exactly as before this build: no `exchange` field, no bot lines in `recent` (so
  `to_writer` was dropped: it would always be true). It still counts toward the exchange's end. LISTEN_CRITERIA is
  unchanged from 2fdb6a5 (fix round 2: a "false" clause for bystanders cost 3–5 points on messages that speak to the
  bot). LISTEN_QUESTION also says "Without `exchange`, a bare yes, no or pick is not for the bot.": without it the
  asker's "yes" six minutes later scored 21–28 %, with it 7–9 %.
- **The classifier weighs it; code adds no score.** The 0.8 / 0.5 thresholds and the 👀 stay.
- **What the answer then sees.** A follow-up that passes goes to the answer path with the recent exchange
  (`conversation.recall`), so "yes" and "the other one" have something to point at. It keeps the 👀 hold of every
  overheard message (coordinator's ruling R2, the owner's 2026-11-21 rule): a change mentioned in it is never answered
  with a card.
- **Depth [call].** At most 3 untagged follow-ups in a row per exchange; after that the person tags the bot. A tag
  starts the count again; a 👀 click is a deliberate ask and never counts (R5). The formal ask's own limit
  (`FOLLOW_DEPTH = 1`) is unchanged.
- **Known limit.** A help answer from an act channel (handle_change's path) makes no exchange.
- **The bot's replies also join `recent`** as author "bot" **[call]**, so later decisions in the channel read the chat
  as a person would.
- **[owner: approved 2026-11-30 — "character/guild/etc info isn't sensitive"] What leaves the machine.** The bot's reply text (trimmed) goes to the decision service with each
  decision while an exchange is live. It is public in the channel already, as the chat lines sent today are; it can
  hold members' and characters' names. An ephemeral or officer-only reply never enters it (only replies posted in the
  listened channel).

## 6. Measuring
- **Answer bench** (`tests/answer_bench.py`, `scripts/answer_probe.py`), new cases, each run 5 times before and after:
  "can anyone do agi to boots", "who can do +7 agi boots", "anyone have crusader" (must answer, must not ask),
  "can someone ench my weapon", one truly ambiguous question that must end "asked" with choices, and one where the
  leading reading has no crafter. The demo guild gets whatever crafters these need.
- **Listen bench** (`scripts/listen_probe.py`), new cases with an `exchange`: "yes" and "no, the other one" from the
  asker (reply); "what about greater agility?" (reply); "good bot", "lol", "thanks" (quiet); "yes" from a bystander
  (quiet); the asker's "yes" 6 minutes later (quiet, no field); the asker talking to someone else (quiet).
- **Pass marks [call]**: the answer cases 5 of 5 on the ending, the listen cases at the probe's existing mark, and no
  existing case of either bench gets worse.
- **Live**: the answers log gains the repair count (§4); a week after the deploy the owner gets its endings, lookup
  counts and cost per answer.

## 7. Constraints
CLAUDE.md Principles (Copy rule for every sentence the bot can say; member text is data; nothing written from chat);
the manual's listening and asking sections and `docs/layout` in the same commits; the old answer path is not touched;
the listening log still holds no text; no real guild data in tests or benches.

## 8. After this ships
- `oi` moves to the lookup path once the first guild has run on it for a few days without complaints **[owner to say when]**.
- The keyword-gated path is retired in a later change, once no guild uses it.

## 9. Open for the owner
1. **[owner: approved]** The bot's reply text going to the decision service (§5).
2. **[call]** 5 minutes and 3 other messages as the exchange's life; 3 follow-ups in a row.
3. **[call]** Dropping a trailing question in code (§4), rather than only instructing against it.
4. **[call]** "The only reading somebody in the guild can make" counts as leading (§3).
