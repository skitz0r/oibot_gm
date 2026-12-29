"""Shared literal values: one place for the role tuple, answer marks, level colours and the brand colour.
Values are copied from where they used to live (raidcycle / discord_raid / discord_pool / comp); don't change them
here without checking every site that renders them."""
from __future__ import annotations

ROLES = ("tank", "healer", "melee", "ranged")
RANK_ORDER = {"core": 0, "raider": 1, "trial": 2, "member": 2, "guest": 3, "social": 3, "alt": 4, "pug": 5}  # lower = seated first; a pug is last (Jon, 2026-12-08)


def rank_order(rank: str | None, missing: float = 9) -> float:
    """THE seat order of a rank (lower = seated first). The in-game rank (Jon, 2026-12-14: standing.seat_rank) reads
    'g<index>': the guild master 0, the lowest of the ten ranks 2 (where trial stood); a member whose index isn't known
    'member' (2), 'guest' 3, an alt 4, a pug 5. The officer's own ranks (core / raider / trial / social) stay for a guild
    with no armory roster read."""
    if rank in RANK_ORDER:
        return RANK_ORDER[rank]
    if rank and rank[0] == "g" and rank[1:].isdigit():
        return min(int(rank[1:]), 9) * 2 / 9
    return missing

# confirmation / fill-ask answer marks (None = still waiting)
MARK = {"yes": "✅", "no": "❌", "expired": "⌛", None: "⏳"}
# what each mark means, in the glossary's words — the site's tooltips and the confirmation tally (design §5.56 phase 2);
# /api/meta carries both maps ("waiting" = the None key), so the site draws the Discord card's marks, never its own
MARK_WORDS = {"yes": "confirmed", "no": "can't make it", "expired": "no answer in time", None: "waiting"}

# a raid's (or a schedule's raiders') coverage level as a word about the guild, never a colour alone: the Readiness and
# Rosters chips (meta.level_words)
LEVEL_WORDS = {"green": "ready", "amber": "thin", "red": "short"}

# health levels → embed / container accent colours and the dot used in text
LEVEL_COLOUR = {"green": 0x2E9E6B, "amber": 0xE0A448, "red": 0xC0392B}
LEVEL_DOT = {"green": "🟢", "amber": "🟡", "red": "🔴"}

TEAL = 0x2B7A78  # the bot's embed colour

# the one human-facing clock (the clock rule): 12-hour, no leading zero. Registry.local12 converts to the guild zone and
# formats with this; `fmt12` is the same formatting for a datetime already in the zone it should read in.
CLOCK12 = "%a %d %b %I:%M %p"


FIRST_START = "18:30"  # where a new event's or schedule's start time opens (Jon, 2026-12-29); the site's WhenPicker.FIRST_START
YOUR_TIME = "(your time)"  # right after an event's native <t:…> stamp: Discord drew it in the reader's own zone (Jon, 2026-12-15)
LOCAL_NOTE = "Event time is shown in your local timezone."  # a card's footer, beside Discord's native <t:…> stamps (Jon, 2026-12-15)


def fmt12(dt, fmt: str = CLOCK12) -> str:
    """'Tue 22 Sep 7:30 PM' / 'Wed 9 Dec 3:00 PM' for a datetime in its own zone: the hour's AND the day's leading zero
    stripped (a person says "the 9th", never "oh-nine"). The single implementation behind wizard.fmt12,
    raid_views.clock12, flows_config.fmt12, agents.clock12 and Registry.day_label; never `%H:%M` where a person reads."""
    import re

    return re.sub(r"\b0(\d) ([A-Z][a-z]{2})\b", r"\1 \2", re.sub(r"\b0(\d:\d\d [AP]M)", r"\1", dt.strftime(fmt)))


def hours_words(h) -> str:
    """48 → '2 days', 168 → 'a week', 24 → '24 hours', 1 → '1 hour' (flows_config re-exports it; registry's lift words)."""
    h = float(h)
    if h == 168:
        return "a week"
    if h >= 48 and h % 24 == 0:
        return f"{int(h // 24)} days"
    return f"{h:g} hour{'' if h == 1 else 's'}"


# the one line every prompt a person's words reach carries (phase 6, event words): people still say "run", "ad hoc" and
# "follow-on"; the model understands them and answers in the glossary's words (configops.SCHEMA_TEXT, help.SYSTEM, the
# listening gate's state in discord_bot)
OLD_WORDS_PROMPT = ("run, ad hoc, follow-on, pickup template and Who gets a seat are older words for event, one-off, a later raid, "
                    "a schedule an officer opens and Priority; answer in the new words.")

# the confirmation box's fixed words (design §7b, D18): the site's ConfirmBox and the leave guard print these, never their own
CONFIRM_WORDS = {"back": "Back", "keep": "Keep editing", "discard": "Discard edits", "leave_title": "Leave without saving?",
                 "changed": "This changed while the box was open. Read it again before you press.",
                 # every box from the first press until the answer comes (F5): the verb greyed, these words under it
                 "working": "Working on it. The box closes by itself when it is done."}

# a priority weight as a short phrase (rc.priority_words: "Raiders first, then rank")
PRIORITY_SHORT = {"regular": "Raiders", "rank": "rank", "main": "main characters", "sat_out": "who sat out last time",
                  "signup_order": "early signups"}  # never "who signed up first first"

# the value words of the Events, New event, Schedules and Raids pages (phase 4, the approved mockups), ONCE here: the read
# models (event_view.py …) print them and /api/meta.page_words carries them, so a page file never holds a value word.
# `{…}` are filled by whoever prints them (the server, or the page with a count it already has).
PAGE_WORDS = {
    # an event's Details (the owner, 2026-11-25): its Schedule row's label, and the value when it has none (a one-off)
    "schedule_label": "Schedule", "one_off": "N/A", "first_to_join": "First to join", "not_asked": "Not asked",
    # an event's raid-night facts (event_view._night_facts) and the page's time zone line (event_list `tz_words`)
    "paused": "Paused", "paused_by": "Paused by {who}", "reminded_by": "{when}, by {who}", "away_reason": "{name} ({reason})",
    "confirm_pending": "Not sent yet. The bot sends them within a minute.", "times_in": "Times in {zone}.", "test_run": "test event",
    # the Lock Confirmation row's values (rc.confirmation_words; the owner's Y/N, 2026-11-25)
    "asked_at_lock": "Yes", "not_asked_at_lock": "No", "no_sheet_yet": "no sheet yet", "not_open_yet": "not open yet", "from": "From {when}",
    "open_in_discord": "Open in Discord", "no_answer_yet": "no answer yet", "answers_one": "One for the whole evening",
    # the Automated Fill Requests row's values: the bot asks people for an open seat after the lock, or an officer does
    "bot_asks": "The bot DMs players", "officer_asks": "An officer", "every_main": "Every main",
    "used_when": "More people join than there are seats", "one_off_rule": "First to join, whatever the priority",
    # the Priority bars, one per seat weight (the weights' keys)
    "priority": {"regular": "Raider", "rank": "Rank", "main": "Main character", "sat_out": "Sat out last time",
                 "signup_order": "Signed up early"},
    "rosters_of": "{n} of {size}", "placed_of": "{n} of {m} joined",
    # Placed when the officers' board also holds Bench answers (b > 0): they are counted apart from the joiners
    "placed_of_bench": "{n} of {m} joined and {b} from the bench",
    # a locked or finished raid's board counts who holds a seat, not who joined (the lock may seat someone from the Bench)
    "seats_of": "{n} of {size} seats",
    # Undo my moves greyed out: the officer has moved nobody on this board (also the route's refusal)
    "no_moves": "You have no moves of your own on this board, so there is nothing to undo.",
    # the Board's Not placed / Not rostered list when it is empty (the Events page)
    "bank_empty": {"nobody": "Nobody has joined yet.", "placed": "Everyone who joined is placed.",
                   "rostered": "Everyone who joined is rostered."},
    # under the Board before the lock (the owner's tweaks C): the board is what the officers placed, the lock places the rest
    "board_footer": "Auto-fill groups fills the open seats now as the lock would, from Not placed first, then the bench.",
    "show_switches": "Show {n} possible switches", "hide_switches": "Hide the {n} switches", "raid_short": "{raid} is short",
    # Role switches: each row's button (rc.event_switches `button`), and why a short raid has no switch to show (`why`)
    "switch_button": "Switch", "answer_button": "Answer for them", "ask_button": "Ask",
    # a Signups row's ⋮ item for that member's Role switches row: the row's own button word and what they would play
    "switch_item": "{button}: {to}",
    "short_cover": "The only switches here need someone to cover the role they leave, so {screen} shows them.",
    "short_asked": "The asks already out cover it until they are answered.",
    "short_counted": "Raiders who haven't answered are counted as coming, so nothing is suggested until they answer.",
    "short_nobody": "Nobody free to come can play this role. A member who adds a character that can will show here.",
    # the Signup sheet fact while the sheet is not in Discord: no signup channel to post to, or not posted yet
    "sheet_waits": "Posts once a signup channel is set on the Config page's Channels tab", "sheet_not_posted": "Not in Discord yet",
    # a locked Board's empty seat a minimum wants (beside its role icon)
    "open_seat": "open seat",
    # the sheet card's Cancel box fields (the box itself is consequences.cancel_box): the reason and the members' line
    "cancel_reason": "Why? (optional)",
    "cancel_reason_hint": "Officers read it in the event's updates thread and the ops feed. Members never see it.",
    "cancel_notify": "Post a line in the thread on the signup sheet, without the reason",
    # the Board's Not placed list before the lock: a name kept off through the ⋮ menu (an "out" pin) carries this word on
    # its line (the list carries no how-to sentence under its heading: issue #12, the owner, 2026-11-25)
    "kept_off": "kept off",
    # a board name's ⋮ menu (the owner, 2026-11-28): Move to… › a group › An open seat, or under Swap with one item per
    # member there — the moves nest so a two-roster event's menu stays short
    "move_to": "Move to…", "move_here": "An open seat", "swap_with": "Swap with",
    # Auto-fill groups (event_board.AutoFill): the button beside Not placed, its working line, what an MCP press that
    # waited is told, and each outcome that writes nothing (shown beside the button while the board is unchanged)
    "autofill_button": "Auto-fill groups",
    "autofill_working": "Filling the groups the way the lock would. The board updates when it is done.",
    "autofill_done": "The groups are filled the way the lock would fill them now.",
    "autofill_changed": "The board or the answers changed while the groups were being filled, so the board stays as it was.",
    "autofill_stopped": "A lock started while the groups were being filled, so the board stays as it was.",
    "autofill_stopped_preview": "A lock preview started on this event while the groups were being filled, so the board stays as it was.",
    "autofill_same": "The groups are already filled the way the lock would fill them, so nothing changed.",
    "autofill_busy": "The bot is building a roster right now, so the groups can't be filled until it is done.",
    "autofill_nobody": "Nobody has joined yet, so there is nobody to place.",
    # Auto-fill groups on a LOCKED roster (2026-11-27): it fills only the open seats, from Not rostered then the Bench
    "autofill_full": "Every seat on the roster is taken, so there is nothing to fill.",
    "autofill_nobody_off": "Everyone who answered Join or Bench is rostered, so there is nobody to place.",
    "autofill_none_fit": "Nobody off the roster fits the open seats, so the roster stays as it was.",
    "board_footer_locked": "Auto-fill groups fills the open seats from Not rostered first, then the bench, and moves nobody already rostered.",
    # Undo greyed out on a locked roster: this officer has no edit of theirs that still stands (also the route's refusal)
    "no_undo_locked": "You have no change of your own on this roster to undo.",
    # Remove roster N greyed out / refused: only a locked event with two or more rosters has one to remove
    "no_roster_to_remove": "Only a locked event with more than one roster can lose its last roster.",
    # Add roster N refused: only a locked event below four rosters can take one more
    "no_roster_to_add": "Only a locked event with fewer than four rosters can take another roster.",
    # Schedules (schedule_view): a pickup's Repeats, a schedule with no run times, no reminder, the raiders' words and
    # the next four weeks, and the empty Next events of a paused schedule
    # what a schedule repeats (the schedule editor's Repeats choice on the site, flows_schedule's select in Discord)
    "kinds": {"weekly": "Weekly", "lockout": "By lockout", "pickup": "Opened by an officer"},
    # the one-off's confirmation heading in /raid open
    "what_this_makes": "What this makes",
    "by_an_officer": "An officer opens each event", "no_times": "No event times yet. Edit the schedule to add them.",
    "no_reminder": "No reminder", "for_seats": "{n} for {seats} seats", "short_every_week": "Short every week",
    "ready_every_week": "Ready every week", "short_weeks": "Short {n} of the next four weeks",
    "paused_next": "Paused, so no event opens. Resume it to open events again.",
    # Raids (raid_page): the First opens value once the raid is open, its make-up with no minimum, a raid no schedule plays
    "open_now": "Open now", "no_minimums": "No minimums set. Edit the raid to add one.",
    "played_nowhere": "No schedule plays this raid yet. Add one on the Schedules page.",
    # Readiness' Standing when it is not "ready": the printed row that makes it so (raid_page.readiness_view)
    "standing_mains": "Fewer mains than seats.", "standing_under": "{slot} are under the minimum.",
    # the sentences the pages wrote themselves until the final review (the Copy rule: an empty list names what is
    # missing and how to fill it) — the Events, Schedules and Raids lists, New event and the schedule editor's hints,
    # an event's empty Activity, Re-post the sheet, a member menu with nothing to do, a priority left to the raid
    "events_empty": "No event yet. Make one with New event, or add a schedule on the Schedules page.",
    "schedules_empty": "No schedule yet. New schedule makes one, with what it repeats, its lineup and its sheet timing.",
    "raids_empty": "This game has no raids yet, so there is nothing to set up here.",
    "raid_missing": "That raid isn't one of the guild's raids. Pick one from the list.",
    "new_event_no_lineup": "Add a raid to the lineup to see what this event makes.",
    "new_event_no_time": "Pick the event's start to see what it makes.",
    "schedule_no_lineup": "Add a raid to make the schedule.",
    # the schedule form (Jon's pick, 2026-12-29, the timeline): its sections, the timeline's steps, the summary beside it
    "form": {"raids": "Raids", "when": "When", "timeline": "From signup to raid", "team_timeline": "From roster to raid",
             "preset": "Preset", "own_timing": "Your own", "copy": "Copy from a schedule", "add_raid": "Add a raid",
             "player": "{n}-player", "one_roster": "1 roster", "n_rosters": "{n} rosters", "then": "Then {time}", "starts": "Starts {time}",
             "sheet_opens": "Sheet opens", "sheet_opened": "Sheet opened", "reminder": "Reminder", "lock": "Lock", "open_seats": "Open seats", "raid_starts": "Raid starts",
             "event_appears": "Event appears", "post_roster": "Post roster", "officer_posts": "An officer posts it",
             "not_sent": "Not sent", "after_lock": "After the lock", "no_set_time": "No set time",
             "officer_fills": "An officer fills them", "bot_asks": "The bot DMs players",
             "change": "Change", "done": "Done", "next_event": "Next event", "seats": "{seats} seats", "dms": "DMs", "guild_channels": "The guild's channels",
             "at_once": "Within a minute", "now": "Now", "waits": "Once a signup channel is set", "waits_step": "No channel set",
             "lock_late": "This event opens close to its start, so the lock comes later than picked.", "this_event": "This event", "your_changes": "Your changes", "no_changes": "Nothing is changed yet.", "people_kept": "People",
             "edit_locked": "The roster is locked, so its raids, lock and priority can't change.",
             "edit_posted": "The roster is posted, so its raids and priority can't change.",
             "edit_started": "This event has started, so only its raids and channels can change.", "raid": "Raid", "times": "Times", "post_times": "Post the times", "in_channel": "In {channel}", "no_channel": "No signup channel is set, so the sheet waits until one is.",
             "officer_opens": "When an officer opens the event",
             "dm_raiders": "Your raiders", "dm_everyone": "Every member", "dm_open_dm": "{who}, when the sheet opens",
             "dm_nudge": "{who} with no answer, at the reminder", "dm_confirm": "Everyone rostered, at the lock",
             "dm_autofill": "Players asked to fill an open seat", "dm_none": "Nobody gets a DM"},
    "activity_empty": "Nothing has happened on this event yet. A line appears here each time someone answers or an officer acts.",
    "repost_sheet": "The live sheet moves to this channel. Its buttons and later updates follow it, and the old message says where it went.",
    "nothing_applies": "Nothing can be done for them on this event.",
    # the event page's two top tabs and the Bot activity tab's two filters (design 2026-11-28-event-activity-tab)
    "tab_event": "Event", "tab_bot_activity": "DMs", "filter_kind": "Show one kind of DM", "filter_person": "Show one person's DMs",
    "weight_same": "Same as the raid ({n})",
    # a schedule's settings by name: the Schedules page's editor labels AND the Save box's "label: old → new" lines
    # (configops._schedule_part) — one word per setting, so the two never drift
    "schedule_fields": {"name": "Name", "kind": "Repeats", "slots": "Event times", "days": "Days of each lockout", "time": "Starts",
                        "lineup": "Lineup", "rosters": "Rosters", "active": "Active", "signup_lead_hours": "Sheet opens",
                        # the four switches read as what they do (the owner, 2026-11-24); each select beside one never
                        # repeats the switch's word ("Signup Reminder" · "Goes out")
                        "nudge": "Signup Reminder", "nudge_hours_before": "Goes out", "lock_hours_before": "Locks",
                        "confirm": "Ask everyone rostered to confirm", "confirm_hours_before": "Confirm by",
                        "autofill": "Who fills open seats", "fill_ask_hours": "Ask the next person after",
                        "open_dm": "DM your raiders when the sheet opens", "split_policy": "Split people between the rosters",
                        # issue 14 (the owner's ruling): whether the clock locks the event, and whether that lock fills
                        "auto_lock": "Lock by itself", "auto_lock_fill": "Fill empty seats from people who joined",
                        # an event's own (the owner, 2026-12-14): the lock may add rosters from extra signups (off by default)
                        "extra_rosters": "Add rosters when more people join than fit",
                        "weights": "Priority",
                        # an event's own (Edit event, the owner's tweaks B): first to join or by priority
                        "first_come": "Seat order",
                        # a schedule's and an event's own channels (design 2026-11-27-event-channels): the Channels section
                        "sheet_channel": "Signup sheet", "officers_channel": "Officers' cards", "loot_log_channel": "Loot log",
                        # the fourth (design 2026-11-27-post-board): where Post board on the event page posts
                        "board_channel": "Board posts",
                        # a channel the bot makes for each event (the owner, 2026-12-15): Channels section's extra fields
                        "new_channel": "A new channel for each event", "new_channel_name": "Channel name",
                        "new_channel_category": "Channel goes in", "archive_days": "Move the event's channel to Archive",
                        # the rest of a made channel's setup (the owner, 2026-12-16): the schedule's own section
                        "new_channel_then": "After the channel name", "new_channel_posts": "Posts in the event's channel",
                        "new_channel_topic": "Channel topic", "new_channel_role": "Who can see the channel",
                        "delete_days": "Delete the event's channel from Archive",
                        # a Raid team schedule or event (Jon, 2026-12-28): its kind, and what its roster post does
                        "raid_team": "How people join", "confirm_buttons": "Confirmation buttons",
                        "confirm_remind_hours": "Confirmation reminder", "roster_ping": "Ping the roster"},
    # the (?) beside each switch of Sheet timing (the schedule editor and Edit event): exactly who gets what, when and
    # where — read from discord_raid.post_health / dm_on_open / lock_run / confirm_one / run_fill, raidcycle.fill_batch
    # (FILL_OVERASK one more than the shortfall, FILL_MAX_OPEN asks out at once) and expire_confirmation_asks
    "schedule_field_help": {
        "nudge": "When the reminder goes out, each raider with no answer gets a DM with Join, Bench and No thanks. "
                 "Nobody with DMs off is sent one. "
                 "One-off events remind nobody, and the officers' health card goes out then either way.",
        "confirm": "At the lock, everyone rostered on the event's first raid gets a DM to Confirm or say Can't make it. "
                   "With DMs off the ask waits on their Me page, and a seat unanswered by Confirm by is freed. "
                   "Someone who takes a seat by confirming a fill request isn't asked again. "
                   "With this off, the roster stands as locked and nobody is asked.",
        "autofill": "After the lock, the bot DMs players of each open seat's role, the bench first, then anyone with no answer. "
                    "It asks one more person than there are open seats, up to three at once, and the first Confirm wins. "
                    "Can't make it, or no answer in time, asks the next person, and a role switch waits for an officer. "
                    "Otherwise, officers fill open seats with More › Fill seats.",
        "open_dm": "When the sheet opens, each raider gets a DM with their answer so far and the sheet's buttons. "
                   "The DM also says when the roster locks. "
                   "Nobody with DMs off is sent one.",
        # read from raid_scheduler (the lock step skips an event with Auto Lock off) and the lock's fill choice (issue 14)
        "auto_lock": "At the lock time, the bot locks the roster by itself. "
                     "With Lock by itself off, the sheet stays open until an officer locks it. "
                     "Asks an officer sends while the sheet is open then stay open until the event starts.",
        "auto_lock_fill": "When the bot locks the roster, it fills its open seats from those who joined. "
                          "Everyone on the board keeps their place. "
                          "Otherwise, that lock rosters exactly the names on the board.",
        # read from raidcycle.extra_roster_count / lock_rosters_want (the owner, 2026-12-14)
        "extra_rosters": "When more people join than the event's rosters seat, the lock builds another full roster from them. "
                         "A character already rostered for this raid on another event in the same lockout isn't counted. "
                         "Otherwise, the extra people wait in Not rostered.",
        # the Channels section (the schedule editor, New event, Edit event): where each place posts and what a change moves
        "sheet_channel": "The signup sheet posts here, with its thread for the lock and cancel lines. "
                         "Changing it on a live event moves the sheet with every answer.",
        "officers_channel": "The health card, the lock cards, the event's updates thread and a loot council's thread post here. "
                            "Pick a channel only officers can see.",
        "loot_log_channel": "During a loot council, one public line per confirmed award posts here. "
                            "Lines already posted stay where they are.",
        "board_channel": "Post board on the event page posts each raid's groups here and keeps them current. "
                         "Changing it on a live event moves the post.",
        # a channel the bot makes for each event (the owner, 2026-12-16: a (?) on every control saying exactly what it
        # does), read from RaidMixin.make_event_channel / made_channels_tick and raidcycle.set_made_channel
        "new_channel": "When this schedule opens an event, the bot makes a Discord text channel just for that event. "
                       "Each event gets its own channel once, when it opens. Events already open keep their channels.",
        "new_channel_name": "The channel's name. Left empty, it is the raid's name and the event's day. "
                            "Discord keeps lower case letters, digits and hyphens, so the bot changes the rest.",
        "new_channel_base": "The start of each channel's name. Left empty, it is the raid's name. "
                            "Discord keeps lower case letters, digits and hyphens, so the bot changes the rest.",
        "new_channel_then": "What the bot adds after the name, from each event's own day. "
                            "With nothing, every event's channel gets the same name.",
        "new_channel_category": "The Discord category the bot makes the channel in. "
                                "Left on the guild's, it is the one set on the Config page. The bot needs Manage Channels there.",
        "new_channel_posts": "Which of the event's posts go in its channel. Board posts bring the roster's assignments thread with them. "
                             "Each post left unticked goes to its channel under Channels.",
        "new_channel_topic": "The line Discord shows at the top of the channel. The bot sets it when it makes the channel, and Edit event can change it.",
        "new_channel_role": "With Whoever sees the category, the channel copies the category's permissions. "
                            "A role limits the channel to that role, the officers and the bot. "
                            "The bot needs Manage Permissions in the category to limit it.",
        "archive_days": "That many days after the event ends, the bot moves the channel into Archive, the category on the Config page. "
                        "There it takes Archive's permissions, unless a role limits who sees it. Unticked, the channel stays where it is.",
        "delete_days": "That many days after the channel moves to Archive, the bot deletes the channel and its messages. "
                       "A deleted channel can't be brought back. Unticked, the channel stays in Archive.",
        # a Raid team's roster post (Jon, 2026-12-28), read from board_post / discord_team.TeamMixin
        "confirm_buttons": "The roster post gets I'll be there and Can't make it for everyone rostered. "
                           "I'll be there puts a check beside their name, and no answer keeps the seat. "
                           "Can't make it opens the seat and tells the officers in the event's updates thread.",
        "confirm_remind_hours": "The bot posts one message under the roster this many hours before the raid. "
                                "It pings only the rostered people who haven't answered. "
                                "No reminder goes out when the roster is posted after that hour.",
        "roster_ping": "The first roster post pings everyone on it. The officer who posts it can untick this.",
    },
    # the Channels section: its title, the empty option of each select (the channel it falls back to), and a Details
    # row's value when an event's or a schedule's own channel differs from the guild's (where it comes from)
    "channels": "Channels",
    "channel_guilds": "{channel} (the guild's)", "channel_schedules": "{channel} (the schedule's)",
    # Edit plan of a choice of times: the card's own channel, and the channels of every event the plan opens
    "channel_plans": "{channel} (the plan's)", "plan_channels": "Channels for the events this plan opens", "times_card": "Where members pick times",
    "times_card_help": "The Discord channel with the post that lists the times and has the Pick my times button. "
                       "If you pick another channel, the bot moves the post there. Answers already given stay.",
    "times_card_none": "not posted in Discord",
    "channel_guild_unset": "The guild's, once one is set on the Config page",
    # Board posts with no guild channel of its own: the event's signup sheet channel (raidcycle.channel_of)
    "channel_sheets": "The signup sheet's channel",
    "channel_from_schedule": "{channel}, the schedule's", "channel_from_event": "{channel}, this event's own",
    "channel_gone": "a channel the bot can't see", "role_gone": "a role the bot can't see",
    # a channel the bot makes for one event (the owner, 2026-12-15): the choice in Signup sheet and Board posts, the
    # name and category beside it, the move to Archive with its days, and Config's Event channels card
    "made_channel": "A new channel for this event", "made_name": "Name", "made_category": "In",
    "made_category_guilds": "{category} (the guild's)", "made_category_unset": "Pick a category",
    "made_archive": "Move the event's channel to Archive", "made_after": "after the event",
    "made_section": "Each event's channel", "made_event": "The channel made for this event", "made_then_label": "Then", "made_then": {"day_date": "the day and date", "date": "the date", "name_only": "nothing"},
    "made_role_category": "Whoever sees {category}", "made_role_unset": "Whoever sees the category",
    "made_delete": "Delete the event's channel from Archive", "made_delete_after": "after the move",
    "made_delete_guilds": "{days} (the guild's)",
    "made_days": {"1": "1 day", "2": "2 days", "3": "3 days", "7": "7 days", "14": "14 days", "30": "30 days"},
    "event_channels": "Event channels", "event_category": "New event channels go in", "archive_category": "Archive",
    "archive_delete": "Delete channels in Archive", "archive_delete_after": "after they move there",
    "archive_holds": "Archive holds {n} of Discord's 50.",
    # the (?)'s name for a screen reader: "About Signup Reminder"
    "help_about": "About {name}",
    # Edit event's seating choice beside PAGE_WORDS["first_to_join"], and its one-line states: after the lock, and once the
    # event has started or is over (the page shows nothing to edit)
    "by_priority": "By priority",
    "edit_locked": "The roster is locked, so only who fills open seats and how long the bot waits for each answer can change.",
    "edit_over": "This event is over, so its settings can't change.",
    "edit_started": "This event has started, so only its channels can change.",
    # Auto Lock's and its auto-fill's values (constants.switch_words), and the Details Locks row of an event (or a
    # schedule, or a coming-up night) whose Auto Lock is off: nobody's clock locks it
    "switch_on": "On", "switch_off": "Off", "officer_locks": "An officer locks it.",
    # the lock box's one choice (issue 14, consequences.lock_box `choice`): unticked, the lock rosters the board as it stands
    "lock_fill": "Auto-fill empty roster slots",
    # a raid's settings by name: the Raids page's Details labels and its Save box's lines
    "raid_fields": {"lockout_days": "Lockout", "duration_hours": "Length", "first_open": "First opens", "name": "Name", "size": "Size"},
    # how one night's joiners are split into two rosters (registry.SPLIT_POLICIES)
    "split": {"balanced": "Balanced", "first": "Raid one first", "rotation": "Rotation"},
    "on": "on", "off": "off", "raids_own": "the raid's", "suggested": "the game's suggestion",
    # a Save line's value that is the default (docs/wording.md rule 2): the value, then where it comes from
    "default_mark": "(default)", "raid_default_mark": "(raid default)", "no_time": "No time set", "no_days": "No days set",
    # a schedule's Raiders when its raid left the game (no seats to count against), and a night's absences
    "raiders_one": "1 raider", "raiders_n": "{n} raiders",
    "raiders_none": "Nobody is {rank}, and nobody is marked Always a raider on the Members page.",
    "raiders_unknown": "Link the guild in the armory on the Config page's Settings tab, so the bot can tell who is a raider.", "away_n": "{n} away",
    # the Me page reached from a finished or cancelled event's sheet title (its run hash matches no row)
    "me_event_over": "That event has finished or was cancelled, so it isn't in My raids and absences.",
    "me_event_over_tail": "Your loot and attendance are on this page.",
    # the members' Events page (member_event_view.py, web/api_member_events.py): a key it doesn't list, an empty list,
    # the No thanks mark's tooltip (the sheet's ⚑), and the answer box for someone with no character yet
    "event_over_member": "That event has finished or was cancelled, so it is not on the Events list.",
    "member_events_empty": "No event is open for signup. An event shows here once its sheet opens in Discord.",
    # backlog 9: a load that failed says so instead of leaving "Loading…" up; a locked raid nobody is rostered on
    "events_failed": "The events didn't load. The page tries again by itself, or press Refresh.",
    "event_failed": "This event didn't load. The page tries again by itself, or press Refresh.",
    "roster_none": "This raid locked with nobody on its roster.",
    "called_out": "Called out after answering",
    # a Tentative answer's mark on the board's member line (the officers' Events board): the tooltip, why it is there
    "tentative_mark": "Tentative: interested, not sure yet. The bot never rosters or asks them.",
    "answer_needs_character": "Register a character on the Me page to answer.",
    # the Signups tabs (components/events/SignupTabs.tsx: the officers' Events page and the members' event page), each
    # tab's label and the sentence an empty tab says; "none" is the officers' alone, "away" the members' alone
    "signup_tabs": {"in": {"label": "Joined", "empty": "Nobody has joined yet."},
                    "maybe": {"label": "Tentative", "empty": "Nobody said Tentative."},
                    "sub": {"label": "Bench", "empty": "Nobody is on the bench."},
                    "out": {"label": "No thanks", "empty": "Nobody said No thanks."},
                    "none": {"label": "No answer yet", "empty": "Everyone who can raid has answered."},
                    "away": {"label": "Away", "empty": "Nobody is away that day."}},
    # a Raid team event's tabs (Jon, 2026-12-28): the raiders by whether they can come, and the guests officers added
    "team_tabs": {"in": {"label": "Available", "empty": "No raider is available for this event."},
                  "out": {"label": "Can't make it", "empty": "Nobody said they can't make it."},
                  "away": {"label": "Away", "empty": "Nobody is away that day."},
                  "guests": {"label": "Guests", "empty": "No guest is on this event."}},
    "team_title": "Raiders", "team_add": "Add a guest", "how_people_join": "How people join",
    "who_is_expected": "Who is expected", "expected_n": "{rank}, {n} raiders", "expected_every": "Every member with a main, {n} raiders",
    "unlinked_one": "1 member has no linked character, so they count as a guest", "unlinked_n": "{n} members have no linked character, so they count as guests",
    "unlinked_link": "Open Members", "open_team_now": "Open the event now", "open_event": "Open the event", "open_sheet_now": "Open the sheet now", "roster_channel": "Channel", "team_channels": "Officers' cards and loot log channels",
    "said_yes": "Said they'll be there",
    "join_kinds": {"signups": {"label": "Signups", "note": "People join on a signup sheet"},
              "team": {"label": "Raid team", "note": "Every raider is expected unless absent"},
              "times": {"label": "Choice of times", "note": "People pick from several times first"}},
    "roster_post": "Roster post", "roster_not_posted": "Not posted", "expected": "Expected",
    "team_states": {"open": "roster not posted", "locked": "roster posted"},
    "reminder_off": "Off",
    "available_of": "{n} of {m} available placed", "available_of_bench": "{n} of {m} available placed, and {b} from the Bench",
    # the No answer yet tab's two headings (standing.is_raider), drawn once the guild's roster is read
    "signup_parts": {"raiders": "Raiders", "others": "Non-raiders and guests"},
    # the event card's Assignments section (spec 2026-12-02 §3, §5): headings, button words and aria labels only — a row
    # is its name and its people, so no sentence explains anything here ({label} / {name} are filled by the page)
    # debuffs / blessings / other = the board post's headings (the post prints the custom labels under "Other");
    # everyone / everyone_else = a blessing line's class words (assignments.post_sections)
    "assignments": {"title": "Assignments", "debuffs": "Debuffs", "blessings": "Blessings", "custom": "Custom", "all": "All",
                    "other": "Other", "everyone": "everyone", "everyone_else": "everyone else",
                    "add_label": "Add a label", "label_field": "Label", "add_person": "Add someone to {label}",
                    "remove_person": "Take {name} off {label}", "remove_label": "Remove the label {label}"},
}


def field_help(setting: str, label: str) -> dict | None:
    """The editor's (?) for a view's Details row that names the same setting (the owner, 2026-11-25): {key, text, about}
    — the sentence is PAGE_WORDS["schedule_field_help"][setting], the one the schedule editor and Edit event show, and
    `about` the screen reader's name for it (help_about). None for a setting the editors have no (?) for."""
    text = PAGE_WORDS["schedule_field_help"].get(setting)
    return {"key": setting, "text": text, "about": PAGE_WORDS["help_about"].format(name=label)} if text else None


def switch_words(setting: str, on) -> str:
    """A switch's value as a person reads it, the same on a Details row and on a Save box's 'label: old → new' line:
    `confirm` Yes / No, `autofill` The bot DMs players / An officer, any other switch On / Off.
    event_view, schedule_view, rc.confirmation_words, consequences.event_value_words, configops and flows_schedule read it."""
    if setting == "confirm":
        return PAGE_WORDS["asked_at_lock" if on else "not_asked_at_lock"]
    if setting == "autofill":
        return PAGE_WORDS["bot_asks" if on else "officer_asks"]
    return PAGE_WORDS["switch_on" if on else "switch_off"]  # Auto Lock On / Off (the owner's ruling, issue 14), and every other


def schedule_line_label(setting: str) -> str | None:
    """A schedule setting's name on a Save / Edit box's 'label: old → new' line: the editor's label, except a select
    whose label leans on the switch beside it — 'Goes out' alone says nothing, so its line reads 'Signup Reminder goes
    out'. configops (the schedule's Save) and consequences.event_edit_lines (Edit event) both read it."""
    F = PAGE_WORDS["schedule_fields"]
    if setting == "nudge_hours_before":
        return f"{F['nudge']} {F['nudge_hours_before'].lower()}"
    return F.get(setting)
