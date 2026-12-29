"""The Events page's read model (design §7a, phase 4): the list (Open · Coming up · History), one event in sections, and
a coming-up event — pure builders over the existing readers (rc.event_parts, run_lineup, needs, fill_state_text,
occurrences, open_row_refusal, log_rows, Registry.local12, the confirmation boxes). Nothing here solves, writes or
composes a fact of its own: it picks the readers' answers and the words of constants.PAGE_WORDS. An "event" is a first
part and its chain; a later part is never a row of its own and a dropped part is no part. Test runs are never listed. A
run key travels only as an id (`key`), never inside a word. The routes (web/api_events.py) run these in a thread."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable

from . import assignments
from . import consequences as cq
from . import raidcycle as rc
from . import standing
from . import teamrun
from .constants import MARK_WORDS, PAGE_WORDS, field_help, switch_words
from .registry import LINEUP_MAX, LINEUP_MAX_WORDS, Registry, RegistryError, schedule_name

CLOSED = ("done", "cancelled")
HISTORY_PAGE = 20  # history rows per page, newest first
COMING_PER_SCHEDULE = 3  # each active schedule's next three nights with no event yet
# a coming-up night that is not one any more: off its schedule (edited, paused or removed), or opened since
COMING_GONE = "The schedule no longer has an event on that night."
COMING_OPENED = "That night has its own event now."


# ---------------------------------------------------------------- shared pieces

def listed(reg: Registry, e: "rc.RaidEvent") -> bool:
    """Does `e` head an event the page lists: a first raid (rc._first_part, the predicate the night finder uses too),
    not taken out of a lineup, never a rehearsal (rc.rehearsal_run: an old finished one without its flag too)."""
    return rc._first_part(e) and not e.dropped and not rc.rehearsal_run(reg, e)


def coming_nights(reg: Registry, rs: "rc.RaidStore", now: datetime, find=None, sid: str | None = None) -> list[tuple[dict, datetime, str]]:
    """(schedule, start, occurrence) of each active schedule's next COMING_PER_SCHEDULE nights with no event (no run at
    all, nor one standing for it), soonest first, read through rc.next_runs_of, so a schedule whose raid first opens
    months ahead shows its first nights. Asks for three plus the nights already taken, until three are free. The list
    and a coming-up event both read it, so a listed night always opens. `find` = an rc.occurrence_index; `sid` = one
    schedule only."""
    find = find or rc.occurrence_index(reg, rs)
    out = []
    for s in reg.all_schedules():
        if (sid and s["id"] != sid) or not s.get("active", True) or s["kind"] == "pickup" or rc.gone_raids(reg, s["raid"], s):
            continue
        n, free = COMING_PER_SCHEDULE, []
        for _ in range(12):  # each round asks for as many more as it found taken; a schedule has few taken nights
            starts = rc.next_runs_of(reg, s["raid"], s, n, now)
            free = [(t, occ) for t in starts if find(s["id"], occ := rc.occurrence_stamp(reg, t)) is None]
            if len(free) >= COMING_PER_SCHEDULE or len(starts) < n:
                break
            n = COMING_PER_SCHEDULE + len(starts) - len(free)
        out += [(s, t, occ) for t, occ in free[:COMING_PER_SCHEDULE]]
    return sorted(out, key=lambda x: (x[1], x[0]["id"]))


def _state(parts: list) -> str:
    """An event's state from its parts: live while any part is (locked when one is), else finished when one played."""
    live = [p for p in parts if p.state not in CLOSED]
    if live:
        return "locked" if any(p.state == "locked" for p in live) else "open"
    return "done" if any(p.state == "done" for p in parts) else "cancelled"


def _schedule_of(reg: Registry, first: "rc.RaidEvent") -> tuple[str | None, str | None, bool]:
    """(schedule id, its name, still a schedule?) of an event's first part; (None, None, False) for a one-off. A
    removed schedule keeps its id and reads by Registry.series_label ('A removed Barrow Deeps schedule')."""
    sid = rc.schedule_stamp(rc.run_schedule_id(reg, first))
    if not sid:
        return None, None, False
    try:
        entry = reg.schedule_entry(sid)
    except RegistryError:
        return sid, reg.series_label(sid), False
    return sid, entry.get("name") or reg.series_label(sid), True


def _lineup(reg: Registry, rs, first, parts: list) -> list[dict]:
    """The raids an event plays: rc.run_lineup while it is live (the run files of its live raids), else every part it
    had (a closed event's run dicts are gone, so each part's rosters are the ones it locked)."""
    if _state(parts) not in CLOSED:
        return rc.run_lineup(reg, rs, first)
    return [{"raid": p.instance, "rosters": len(p.all_rosters) or rc.run_rosters(reg, p),
             "starts": 0 if p is first else (p.starts or round((p.start - first.start).total_seconds() / 60))} for p in parts]


def _raids_words(reg: Registry, lineup: list[dict]) -> str:
    """'Hyjal Summit, then Barrow Deeps' — a list row's raids (rc.lineup_words without the roster counts)."""
    return rc.lineup_words(reg, [{"raid": e["raid"]} for e in lineup])


def _fact(label: str, value: str, href: str | None = None, *, hint: str | None = None) -> dict:
    """A Details row; `hint` = the setting the editors put a (?) beside (constants.field_help: the same sentence here)."""
    h = field_help(hint, label) if hint else None
    return {"label": label, "value": value, **({"href": href} if href else {}), **({"help": h} if h else {})}


F = PAGE_WORDS["schedule_fields"]  # a Details row naming an editor's setting reads the editor's label (the owner, 2026-11-25)
SCHEDULE = PAGE_WORDS["schedule_label"]


def _confirm_fact(confirm: bool) -> dict:
    return _fact(F["confirm"], rc.confirmation_words(confirm), hint="confirm")


def _autofill_fact(on: bool) -> dict:
    return _fact(F["autofill"], switch_words("autofill", on), hint="autofill")


def channel_label(names: dict | None, cid) -> str:
    """'#alt-signups' for a channel id (`names` = id → name, from the bot's guild_channels), else the words for a channel
    the bot can't see (deleted, hidden, or Discord unreachable)."""
    name = (names or {}).get(str(cid)) if cid else None
    return f"#{name}" if name else PAGE_WORDS["channel_gone"]


def channel_section(reg: Registry, values: dict, names: dict | None, *, back: dict | None = None, back_words: str = "channel_schedules", made: bool = True,
                    name_default: str | None = None) -> dict:
    """The Channels section of the schedule editor, New event and Edit event (design 2026-11-27-event-channels): {title,
    fields [{key, label, help, value (its own channel id | null), empty (the empty option: the channel it falls back to —
    "#raid-signups (the guild's)", or "(the schedule's)" when `back` names one)}], options [{value, label, group}] (the
    server's text channels, as the Config page's pickers list them; never filtered by who can see them)}. `values` =
    {field: own id | None}; `back` = what an empty value goes back to before the guild's (an event's schedule's; a time's plan's, with
    `back_words` "channel_plans")."""
    from .registry import GUILD_CHANNEL_OF, SCHEDULE_CHANNELS

    fields = []
    for f in SCHEDULE_CHANNELS:
        if back and back.get(f):
            empty = PAGE_WORDS[back_words].format(channel=channel_label(names, back[f]))
        elif g := getattr(reg.config, GUILD_CHANNEL_OF[f], None):
            empty = PAGE_WORDS["channel_guilds"].format(channel=channel_label(names, g))
        elif f == "officers_channel" and reg.config.ops_channel_id:  # the officers' cards fall back to ops as today
            empty = PAGE_WORDS["channel_guilds"].format(channel=channel_label(names, reg.config.ops_channel_id))
        elif f == "board_channel":  # no guild board posts channel: the event's signup sheet channel (rc.channel_of)
            empty = PAGE_WORDS["channel_sheets"]
        else:
            empty = PAGE_WORDS["channel_guild_unset"]
        fields.append({"key": f, "label": F[f], "help": field_help(f, F[f]), "value": values.get(f) or None, "empty": empty})
    opts = [{"value": str(cid), "label": f"#{name}", "group": None} for cid, name in (names or {}).items()]
    # which places a Raid team's form treats apart: it has no signup sheet, and its roster post goes where board posts go
    out = {"title": PAGE_WORDS["channels"], "fields": fields, "options": opts, "team": {"sheet": "sheet_channel", "roster": "board_channel"}}
    if made:
        out["new_channel"] = made_channel_block(reg, name_default)
    return out


def category_options(reg: Registry) -> list[dict]:
    """The server's categories [{value, label}] in Discord's order, read from the running client (perms.CLIENT); [] when
    the bot is not connected (a test, Discord unreachable)."""
    from . import perms

    client = perms.CLIENT
    guild = client.get_guild(int(reg.config.discord_guild_id)) if client is not None and hasattr(client, "get_guild") else None
    cats = sorted(getattr(guild, "categories", None) or [], key=lambda c: c.position)
    return [{"value": str(c.id), "label": c.name} for c in cats]


def made_channel_block(reg: Registry, name_default: str | None = None) -> dict:
    """The words and choices of "A new channel for this event" (registry.NEW_CHANNEL_FIELDS), beside a Channels
    section: which selects offer it, the extra keys the form sends back, the name's default, the server's categories
    with the guild's named in the empty choice, and the Archive tick with its day presets. ChannelFields draws it."""
    from .registry import ARCHIVE_DAYS, NEW_CHANNEL_FIELDS

    from .registry import MADE_PLACES, MADE_POSTS_DEFAULT, MADE_THEN

    cats = category_options(reg)
    g = reg.config.event_category_id
    gname = next((c["label"] for c in cats if c["value"] == str(g)), None) if g else None
    W, F = PAGE_WORDS, PAGE_WORDS["schedule_fields"]
    gdel = reg.config.archive_delete_days
    help_ = {k: field_help(k, F[k]) for k in ("new_channel", "new_channel_name", "new_channel_then", "new_channel_category",
                                              "new_channel_posts", "new_channel_topic", "new_channel_role", "archive_days", "delete_days")}
    help_["new_channel_base"] = field_help("new_channel_base", F["new_channel_name"])  # the schedule's Name: what Then follows
    return {"label": W["made_channel"], "fields": list(MADE_PLACES), "keys": list(NEW_CHANNEL_FIELDS),
            "title": W["made_section"], "switch_label": F["new_channel"], "help": help_,
            "name_label": W["made_name"], "name_default": name_default, "category_label": W["made_category"],
            "category_empty": W["made_category_guilds"].format(category=gname) if gname else W["made_category_unset"],
            "categories": cats, "archive_label": W["made_archive"], "after": W["made_after"],
            "days": [{"value": str(d), "label": W["made_days"][str(d)]} for d in ARCHIVE_DAYS], "days_default": "2",
            "then_label": W["made_then_label"], "then": [{"value": t, "label": W["made_then"][t]} for t in MADE_THEN],
            "posts_label": F["new_channel_posts"], "posts": [{"value": p, "label": F[p]} for p in MADE_PLACES],
            "posts_default": list(MADE_POSTS_DEFAULT),
            "topic_label": F["new_channel_topic"], "role_label": F["new_channel_role"],
            "role_empty": W["made_role_category"].format(category=gname) if gname else W["made_role_unset"],
            "roles": role_options(reg),
            "delete_label": W["made_delete"], "delete_after": W["made_delete_after"],
            "delete_guild": W["made_delete_guilds"].format(days=W["made_days"][str(gdel)]) if gdel else None,
            "delete_default": "14"}


def role_options(reg: Registry) -> list[dict]:
    """The server's roles [{value, label}] a made channel can be limited to, highest first: never @everyone nor a role
    an integration manages (a bot's own). [] when the bot is not connected."""
    from . import perms

    client = perms.CLIENT
    guild = client.get_guild(int(reg.config.discord_guild_id)) if client is not None and hasattr(client, "get_guild") else None
    roles = [r for r in getattr(guild, "roles", None) or [] if not r.is_default() and not getattr(r, "managed", False)]
    return [{"value": str(r.id), "label": r.name} for r in sorted(roles, key=lambda r: -r.position)]


def channel_facts(reg: Registry, own: dict, names: dict | None, *, schedule: dict | None = None) -> list[dict]:
    """Details rows for the channels that differ from the guild's (none when every place uses the guild's): the editor's
    label, the channel, and where it comes from — "the schedule's" when `schedule` (its schedule's own now) names the same,
    else "this event's own". `schedule` None = a schedule's own Details (the value alone)."""
    from .registry import GUILD_CHANNEL_OF, SCHEDULE_CHANNELS

    out = []
    for f in SCHEDULE_CHANNELS:
        v = own.get(f)
        g = getattr(reg.config, GUILD_CHANNEL_OF[f], None)
        if not v or (g and str(g) == str(v)):
            continue
        label = channel_label(names, v)
        if schedule is not None:
            label = PAGE_WORDS["channel_from_schedule" if schedule.get(f) == v else "channel_from_event"].format(channel=label)
        out.append(_fact(F[f], label, hint=f))
    return out


def auto_lock_facts(auto: bool, fill: bool) -> list[dict]:
    """The Auto Lock row and, while it is On, its Auto-fill on Auto Lock row (issue 14): the editors' labels, On / Off
    and their (?) — an event's, a coming-up night's and a schedule's Details alike."""
    out = [_fact(F["auto_lock"], switch_words("auto_lock", auto), hint="auto_lock")]
    if auto:
        out.append(_fact(F["auto_lock_fill"], switch_words("auto_lock_fill", fill), hint="auto_lock_fill"))
    return out


def reminder_value(hours) -> str:
    """A Raid team's Confirmation reminder as a Details row says it: '24 hours before', or 'Off'."""
    from .constants import hours_words

    return f"{hours_words(hours)} before" if hours else PAGE_WORDS["reminder_off"]


def team_facts(reg: Registry, sid: str | None, d: dict) -> list[dict]:
    """The Details rows of a Raid team, a schedule's (`d` = its schedule_def) and an event's (its run_timing) alike: who
    is expected, and what its roster post does (the reminder only while the buttons are on)."""
    on = bool(d.get("confirm_buttons"))
    return [_fact(PAGE_WORDS["expected"], teamrun.expected_words(reg, sid)), _fact(F["confirm_buttons"], switch_words("confirm_buttons", on), hint="confirm_buttons"),
            *([_fact(F["confirm_remind_hours"], reminder_value(d.get("confirm_remind_hours")), hint="confirm_remind_hours")] if on else []),
            _fact(F["roster_ping"], switch_words("roster_ping", bool(d.get("roster_ping"))), hint="roster_ping")]


def _roster_url(reg: Registry, ev: "rc.RaidEvent") -> str | None:
    """The first message of the event's roster post in Discord, None while none is up."""
    if not (ev.board_channel_id and ev.board_posts):
        return None
    return f"https://discord.com/channels/{reg.config.discord_guild_id}/{ev.board_channel_id}/{ev.board_posts[0]}"


def locks_value(reg: Registry, at, auto: bool) -> str:
    """The Details Locks row's value: its time, or with Auto Lock off the server's sentence that an officer locks it."""
    return reg.local12(at) if auto else PAGE_WORDS["officer_locks"]


def _sheet_url(reg: Registry, ev: "rc.RaidEvent") -> str | None:
    if not (ev.channel_id and ev.message_id):
        return None
    return f"https://discord.com/channels/{reg.config.discord_guild_id}/{ev.channel_id}/{ev.message_id}"


# ---------------------------------------------------------------- the list

def _row(reg: Registry, rs, first, *, history: bool) -> dict:
    parts = rc.event_parts(rs, first)
    state = _state(parts)
    sid, name, _ = _schedule_of(reg, first)
    raids = _raids_words(reg, _lineup(reg, rs, first, parts))
    if history:
        subtitle = f"{raids} · {rc.state_word(reg, first, state)}"
    else:
        subtitle = name if sid else raids
    return {"key": first.key, "title": reg.local12(first.start), "subtitle": subtitle, "state": state, "chip": rc.state_word(reg, first, state),
            "at": first.start.isoformat()}  # ISO: Events › History sorts past choices of times among these


def event_list(reg: Registry, rs: "rc.RaidStore", now: datetime, offset: int = 0) -> dict:
    """{open: [Row], coming: [ComingRow], history: [Row], history_more, tz_words}. Row = {key (part 0's), title (its start),
    subtitle, state, chip}; open = live events (open and locked) soonest first; history = HISTORY_PAGE finished or
    cancelled events from `offset`, newest first. ComingRow = {schedule, occurrence, title, subtitle} = each active
    schedule's next COMING_PER_SCHEDULE nights with no event (coming_nights). Never solves; the run store is read once
    (rc.occurrence_index, one event_id pass)."""
    events = [e for e in rs.events.values() if not e.dropped]
    live_ids = {rc.event_id(e) for e in events if e.state not in CLOSED}
    firsts = [e for e in events if listed(reg, e)]
    live = sorted((e for e in firsts if rc.event_id(e) in live_ids), key=lambda e: e.start)
    closed = sorted((e for e in firsts if rc.event_id(e) not in live_ids), key=lambda e: e.start, reverse=True)
    offset = max(0, int(offset or 0))
    page = closed[offset:offset + HISTORY_PAGE]
    coming = [{"schedule": s["id"], "occurrence": occ, "title": reg.local12(t), "subtitle": f"{_raids_words(reg, s['lineup'])} · {schedule_name(s)}"}
              for s, t, occ in coming_nights(reg, rs, now, rc.occurrence_index(reg, rs))]
    return {"open": [_row(reg, rs, e, history=False) for e in live], "coming": coming,
            "history": [_row(reg, rs, e, history=True) for e in page], "history_more": offset + HISTORY_PAGE < len(closed),
            "tz_words": tz_words(reg)}


NIGHTS_MAX_DAYS = 62  # the Absences calendar asks for one month (with its spill weeks) at a time


def nights_between(reg: Registry, rs: "rc.RaidStore", now: datetime, first_day: str, last_day: str) -> list[dict]:
    """The raid nights the Absences calendar marks between two ISO days (inclusive), soonest first: every listed event
    that is not cancelled, then each active schedule's nights with no event yet (rc.next_runs_of, from now on). A row =
    {day (ISO), time ('8:00 PM'), title (its raids, or its schedule's name), key (an event's) | schedule + occurrence}.
    A span past NIGHTS_MAX_DAYS is cut there."""
    from datetime import date as _d

    lo = _d.fromisoformat(first_day)
    hi = min(_d.fromisoformat(last_day), lo + timedelta(days=NIGHTS_MAX_DAYS))
    out = []
    for e in rs.events.values():
        if e.dropped or not listed(reg, e):
            continue
        t = e.start.astimezone(reg.tz)
        if not (lo <= t.date() <= hi):
            continue
        parts = rc.event_parts(rs, e)
        state = _state(parts)
        if state == "cancelled":
            continue
        sid, name, _ = _schedule_of(reg, e)
        out.append({"day": t.date().isoformat(), "time": reg.local12(t, "%I:%M %p"), "at": t.isoformat(), "key": e.key,
                    "title": name if sid else _raids_words(reg, _lineup(reg, rs, e, parts))})
    if hi >= now.date():
        find = rc.occurrence_index(reg, rs)
        for sch in reg.all_schedules():
            if not sch.get("active", True) or sch["kind"] == "pickup" or rc.gone_raids(reg, sch["raid"], sch):
                continue
            for t in rc.next_runs_of(reg, sch["raid"], sch, 64, now, min_days=(hi - now.date()).days + 1):
                t = t.astimezone(reg.tz)
                if not (lo <= t.date() <= hi) or find(sch["id"], occ := rc.occurrence_stamp(reg, t)) is not None:
                    continue
                out.append({"day": t.date().isoformat(), "time": reg.local12(t, "%I:%M %p"), "at": t.isoformat(),
                            "schedule": sch["id"], "occurrence": occ, "title": schedule_name(sch)})
    return sorted(out, key=lambda r: r["at"])


def tz_words(reg: Registry) -> str:
    """'Times in Berlin.' — the guild's time zone once on the Events page (every time it prints is the guild's)."""
    from .flows_config import city_words

    return PAGE_WORDS["times_in"].format(zone=city_words(str(reg.config.timezone or reg.tz)))


# ---------------------------------------------------------------- one event

def plays_of(reg: Registry, c) -> list[str]:
    """The specs character `c` may answer as (its spec first, then its offspec, then the rest of its class — rc.spec_role's
    rule, so a pick from this list is never refused for the spec)."""
    return rc.specs_of(reg, c)


def character_rows(reg: Registry, m) -> list[dict]:
    """A member's characters an event may offer (Registry.raid_characters: never one below the raid level) as an answer
    box offers them, the main first: {label, cls, spec, role, is_main, plays}."""
    return [{"label": c.label, "cls": c.cls, "spec": c.spec, "role": reg.profile.spec(c.cls, c.spec).role, "is_main": c.is_main,
             "plays": plays_of(reg, c)} for c in sorted(reg.raid_characters(m), key=lambda c: (not c.is_main, c.label.lower()))]


def _who(s) -> dict:
    return {"uid": str(s.discord_id), "display_name": s.display_name, "character": s.character, "cls": s.cls, "spec": s.spec}


def _confirmed_words(reg: Registry, ev: "rc.RaidEvent") -> str:
    """The confirmations tally in the marks' words ('12 confirmed · 3 waiting · 1 can't make it'), as the lock card
    counts them (rc.confirmations' answers)."""
    answers = [c["answer"] for c in rc.confirmations(reg, ev)]
    parts = [f"{n} {MARK_WORDS[k]}" for k in ("yes", None, "no", "expired") if (n := sum(1 for a in answers if a == k))]
    return " · ".join(parts) if parts else rc.NO_CONFIRMATIONS


def _part_view(reg: Registry, rs, p: "rc.RaidEvent", sheet: Callable | None, viewer: int | None = None,
               autofill: Callable | None = None) -> dict:
    """One raid of an event as the Board section draws it. `sheet(p, rosters=None, open_seats=True)` = ev_json for
    BoardView's input. Before the lock the board is the OFFICERS' layout (the owner's tweaks C): who they placed, and
    everyone else who joined in Not placed — nothing is solved here; `board_state` open, `autofill` = the Auto-fill
    groups line for it (`autofill(p)` = event_board.AutoFill.state: {working, words, failed}). A locked or finished
    raid's board is its roster as it stands (`board_state` locked); open seats are drawn only there. A LOCKED raid keeps
    the officers' tools (2026-11-27): `autofill` (its open seats only), `undo_box` (their one-step Undo) or `undo_why`,
    and `footer` (the sentence under the board); a finished raid has none. `mine` = the names the viewer placed by hand
    before the lock, `undo_box` their Undo my moves box, `layout` the officers' placements."""
    name = reg.raid_def(p.instance).get("name", p.instance) if p.instance in reg.profile.raids else str(p.instance)
    locked = p.state != "open" and bool(p.all_rosters)
    # ended or cancelled before any lock (Jon, 2026-12-13): its board is the officers' layout as it stood — placed counts,
    # no roster, no open seats — never an empty "as it was locked" roster
    never = p.state in CLOSED and not p.all_rosters
    joined = p.by_status("in")
    names = {s.display_name for s in joined}
    state = "locked" if locked or (p.state in CLOSED and not never) else "open"
    on_board = [] if locked else [n for g in rc.board_layout(reg, p) for n in g]
    placed = len(p.seated()) if locked else sum(1 for n in on_board if n in names)
    benched = {s.display_name for s in p.by_status("sub")}
    from_bench = sum(1 for n in on_board if n in benched)  # Bench names on the officers' board: Placed counts them apart
    per = rc.groups_per_roster(reg, rc.run_size(reg, p))
    n = len(p.all_rosters) if locked else max(1, -(-len(rc.board_layout(reg, p)) // per)) if never else rc.run_rosters(reg, p)
    live = p.state == "open"
    squad = rc.raid_team(reg, p)  # a Raid team event: raiders are available, nobody joined, and no lock fills it
    editable = p.state in ("open", "locked")  # the lock closes the sheet to members, not to officers (2026-11-27)
    mine = rc.own_moves(p, viewer) if live else []
    undo = cq.undo_box_for(reg, p, viewer) if (mine or p.state == "locked") else None
    seated = state == "locked"  # the roster stands: count seats (the lock may seat someone from the Bench), not joiners
    return {"key": p.key, "raid": p.instance, "raid_name": name, "label": f"{reg.local12(p.start, '%I:%M %p')} · {name}",
            "rosters_words": PAGE_WORDS["rosters_of"].format(n=n, size=rc.run_size(reg, p)),
            "placed_words": None if seated else (PAGE_WORDS["available_of_bench" if squad else "placed_of_bench"].format(n=placed, m=len(joined), b=from_bench) if from_bench
                                                  else PAGE_WORDS["available_of" if squad else "placed_of"].format(n=placed, m=len(joined))),
            "rostered_words": PAGE_WORDS["seats_of"].format(n=len(p.seated()), size=n * rc.run_size(reg, p)) if seated else None,
            "short": dict(rc.needs(reg, p)["roles"]) if p.state not in CLOSED else {},
            # open seats only on a locked roster: an officers' half-made board's empty places are not seats the lock leaves open
            "sheet": sheet(p, None, seated) if sheet is not None else None,
            "board_state": state, "mine": mine,
            "autofill": (autofill(p) if autofill is not None else {"working": False, "words": None, "failed": False}) if editable else None,
            "undo_box": undo,
            "remove_roster_box": cq.remove_roster_box(reg, p),
            "add_roster_box": cq.add_roster_box(reg, p),  # Add roster N (the owner, 2026-12-14): an empty roster on a locked raid  # Remove roster N (the owner, 2026-12-14): a locked raid's last roster
            "undo_why": None if undo else PAGE_WORDS["no_moves"] if live else PAGE_WORDS["no_undo_locked"] if p.state == "locked" else None,
            # the sentence under the board: what Auto-fill groups does on this raid now
            "footer": (None if squad else PAGE_WORDS["board_footer"]) if live else PAGE_WORDS["board_footer_locked"] if p.state == "locked" else None,
            "layout": rc.board_layout(reg, p) if live else None,
            # More › Split strategy… (before the lock): the strategy this raid splits by now (rc.run_strategy)
            "strategy": rc.run_strategy(reg, p) if p.state == "open" else None,
            # the Assignments section (spec 2026-12-02 §5), one set per roster: this builder is the officers' (the
            # members' event JSON gets a person's own lines elsewhere)
            "assignments": [assignments.view(reg, p, r) for r in range(n)]}


def _night_facts(reg: Registry, parts: list, sheets: list[dict], state: str) -> list[dict]:
    """Raid-night facts from each raid's own run JSON (ev_json, the read model's `part.sheet`) — nothing computed here:
    once locked, the confirmations not yet sent, each raid's open seats (every raid of an evening, the raid named when
    there are several) and its automatic asks while paused (and by whom), the last reminder and who sent it, who is
    double-booked that night and who is away (with the reason the sheet shows)."""
    out: list[dict] = []
    several = len(sheets) > 1
    by_key = {s.get("key"): s for s in sheets}
    first = sheets[0] if sheets else {}
    named = lambda label, s: f"{label} · {s.get('raid')}" if several else label  # noqa: E731
    said: set[str] = set()  # raids whose Open seats sentence already says their automatic asks are paused
    if state == "locked":
        if first.get("confirmations_pending"):
            out.append(_fact("Confirmations", PAGE_WORDS["confirm_pending"]))
        for p in parts:
            s = by_key.get(p.key)
            if s and p.state == "locked":
                text = s.get("fill_state_text") or rc.fill_state_text(reg, p)
                out.append(_fact(named("Open seats", s), text))
                if rc.AUTO_ASKS_PAUSED in text:  # the sentence already says who paused them: one fact, not two
                    said.add(p.key)
        if first.get("reminded_at"):
            out.append(_fact("Reminded", PAGE_WORDS["reminded_by"].format(when=first["reminded_at"], who=first["reminded_by"])
                             if first.get("reminded_by") else first["reminded_at"]))
    for s in sheets:
        if s.get("autofill_paused") and s.get("key") not in said:
            who = s.get("autofill_paused_by")
            out.append(_fact(named(F["autofill"], s), PAGE_WORDS["paused_by"].format(who=who) if who else PAGE_WORDS["paused"]))
    if first.get("double_booked"):
        out.append(_fact("Also on another event", ", ".join(first["double_booked"])))
    away = first.get("absences") or []
    if away:
        out.append(_fact("Away that day", ", ".join(PAGE_WORDS["away_reason"].format(name=a["display_name"], reason=a["reason"]) if a.get("reason")
                                                    else a["display_name"] for a in away)))
    return out


def _discord_links(sheet: dict | None) -> list[dict]:
    """The event's other places in Discord, from its first raid's run JSON (ev_json `links`): the officer card, the
    updates thread, the loot thread — one fact beside the Signup sheet, only the ones that exist."""
    links = (sheet or {}).get("links") or {}
    have = [{"name": name, "href": links[k]} for k, name in (("card", "Officer card"), ("updates", "Updates thread"), ("loot", "Loot thread")) if links.get(k)]
    if not have:
        return []
    fact = _fact("In Discord", have[0]["name"], have[0]["href"])
    if len(have) > 1:
        fact["links"] = have
        fact["value"] = ", ".join(h["name"] for h in have)
    return [fact]


def event_json(reg: Registry, rs: "rc.RaidStore", ev: "rc.RaidEvent", viewer: int, *, sheet: Callable | None = None,
               autofill: Callable | None = None, names: dict | None = None) -> dict:
    """EventView: {key (part 0's), title, state, chip, kind (one_off | scheduled), schedule {id, name} | null, details
    [Fact], signups {joined, tentative, bench, no_thanks, no_answer, rows {in, maybe, sub, out, none}}, parts [PartView], activity [{when,
    line}] (every part's log, newest first), boxes {lock, cancel, reschedule (the pick box)}, actions, lineup, start_iso, timing {setting: value}
    (rc.EVENT_TIMING's settings, what POST /api/run/{key}/reschedule takes back), people (members with no answer:
    Answer for someone), switches (rc.event_switches: the Role switches section; empty `short` = not drawn), sheet_url,
    today (the guild's date: Reschedule's lower bound), locks (Reschedule's Locks choices, the event's own among them)}.
    Any part's key answers as its event. `viewer` = the officer looking (their own board
    moves: each part's `mine` and Undo box). `autofill(part)` = event_board.AutoFill.state for an open raid (its
    Auto-fill groups line); the board itself is the officers' layout — nothing is solved for a view. `actions.clear` =
    More › Clear the board is offered (its box: consequences.clear_board_box through POST /api/event/{key}/clear)."""
    first = rc.first_part(rs, ev)
    parts = rc.event_parts(rs, first)
    state = _state(parts)
    live = state not in CLOSED
    team = rc.run_team(reg, first)
    sid, sname, exists = _schedule_of(reg, first)
    lineup = _lineup(reg, rs, first, parts)
    came = _fact(SCHEDULE, sname, f"/schedules/{sid}" if exists else None) if sid else _fact(SCHEDULE, PAGE_WORDS["one_off"])
    url = _sheet_url(reg, first)
    part_views = [_part_view(reg, rs, p, sheet, viewer, autofill) for p in parts]
    sheets = [pv["sheet"] for pv in part_views if pv.get("sheet")]  # each raid's ev_json: the raid-night facts below read it
    squad = rc.raid_team(reg, first)
    if live and squad:
        details = [_fact("Lineup", rc.lineup_words(reg, lineup)), came, _fact("Priority", rc.priority_words(reg, first)),
                   *team_facts(reg, sid, rc.run_timing(reg, first))]
        if state == "locked" and rc.confirm_buttons(reg, first):
            details.append(_fact("Confirmed", teamrun.tally_words(rs, first)))
        details += _night_facts(reg, parts, sheets, state)
        post = _roster_url(reg, first)
        details.append(_fact(PAGE_WORDS["roster_post"], PAGE_WORDS["open_in_discord"] if post else PAGE_WORDS["roster_not_posted"], post))
        details += _discord_links(sheets[0] if sheets else None)
        details += channel_facts(reg, {k: v for k, v in rc.own_channels(reg, first).items() if k != "sheet_channel"}, names, schedule=rc.schedule_channels(reg, first))
    elif live:
        from .raid_views import run_times

        soft, hard, confirm = run_times(reg, first, team)
        opened = (datetime.fromisoformat(first.created_at) if first.created_at
                  else first.start - timedelta(hours=float(reg.raid_def(first.instance)["signup_lead_hours"])))
        details = [_fact("Lineup", rc.lineup_words(reg, lineup)), came, _fact("Priority", rc.priority_words(reg, first)),
                   _confirm_fact(rc.run_confirms(reg, first)),
                   _fact("Sheet opened", reg.local12(opened))]
        if rc.team_setting(team, "reminders") != "none" and first.state == "open":  # the run's own timing (ev_json's timeline)
            details.append(_fact("Reminder", reg.local12(soft), hint="nudge"))
        auto = first.state != "open" or rc.auto_lock(reg, first)  # a locked event names the time it locked
        details.append(_fact("Locks", locks_value(reg, first.locked_at or hard, auto)))
        if state == "open":  # the event's own (Edit event): whether the clock locks it, and who asks for an open seat once it locks
            details += auto_lock_facts(rc.auto_lock(reg, first), rc.auto_lock_fill(reg, first))
            details.append(_fact(F["extra_rosters"], switch_words("extra_rosters", rc.extra_rosters(reg, first)), hint="extra_rosters"))
            details.append(_autofill_fact(bool(rc.team_setting(team, "autofill"))))
        if rc.run_confirms(reg, first):
            details.append(_fact("Confirm by", reg.local12(confirm)))
            if state == "locked":
                details.append(_fact("Confirmed", _confirmed_words(reg, first)))
        details += _night_facts(reg, parts, sheets, state)
        if url:
            details.append(_fact("Signup sheet", PAGE_WORDS["open_in_discord"], url))
        else:
            details.append(_fact("Signup sheet", PAGE_WORDS["sheet_not_posted"] if rc.channel_of(reg, first, "sheet_channel") else PAGE_WORDS["sheet_waits"]))
        details += _discord_links(sheets[0] if sheets else None)
        details += channel_facts(reg, rc.own_channels(reg, first), names, schedule=rc.schedule_channels(reg, first))
    else:
        rostered = {rc.player_uid(part, p) or p.signup_name for part in parts for p in part.seated()}  # a person once, whatever they played
        if any(part.all_rosters for part in parts):
            details = [_fact("Lineup", rc.lineup_words(reg, lineup)), came, _fact("Rostered", str(len(rostered)))]
        else:  # never locked (Jon, 2026-12-13): nobody was rostered, so it says how many the officers had placed
            placed = {n for part in parts for g in rc.board_layout(reg, part) for n in g if n in rc.board_names(part)}
            details = [_fact("Lineup", rc.lineup_words(reg, lineup)), came, _fact("Placed", str(len(placed)))]
        if first.closed_at:
            details.append(_fact("Ended", reg.local12(first.closed_at)))
    rows = {st: [_who(s) for s in sorted(first.by_status(st), key=lambda s: s.updated_at)] for st in ("in", "maybe", "sub", "out")}
    # the answers live on the first raid: once it has ended (a later raid still to play) nobody answers any more
    answering = live and first.state not in CLOSED
    waiting = rc.pool_unanswered(reg, first) if answering else []
    rows["none"] = [{"uid": str(m.discord_id), "display_name": m.display_name, "character": c.label, "cls": c.cls, "spec": c.spec,
                     "raider": standing.is_raider(reg, m)} for m, c in waiting]
    if squad:  # who isn't available, apart: away that day, and everyone else who can't make it (why, when the bot knows)
        from .raid_views import split_away

        away, declined = split_away(reg, first, first.by_status("out"))
        rows["away"] = [_who(s) for s in away]
        rows["out"] = [{**_who(s), "why": s.note if s.source == "elsewhere" else None} for s in declined]
        guest = {str(s.discord_id) for s in first.by_status("in") if s.source not in rc.TEAM_AUTO and standing.is_raider(reg, reg.members.get(s.discord_id)) is False}
        rows["guests"] = [r for r in rows["in"] if r["uid"] in guest]
        rows["in"] = [r for r in rows["in"] if r["uid"] not in guest]
    activity = []
    for p in parts:
        activity += list(reversed(rc.log_rows(reg, p)))
    activity.sort(key=lambda r: r["at"] or "", reverse=True)
    people = [{"uid": str(m.discord_id), "display_name": m.display_name, "characters": character_rows(reg, m)}
              for m in sorted(reg.members.values(), key=lambda m: m.display_name.lower())
              if not m.test and reg.raid_characters(m) and str(m.discord_id) not in first.signups] if answering else []
    started = first.start <= reg.now_local() or first.state in CLOSED  # an ended first raid: the event has started
    timing = rc.run_timing(reg, first)
    can_move = live and not started
    return {"key": first.key, "title": reg.local12(first.start), "state": state, "chip": rc.state_word(reg, first, state),
            # a rehearsal (the Test bench's run) says so beside its state, in the server's word
            # a Raid team event (Jon, 2026-12-28): no sheet, its own tabs, Post roster in place of Lock now
            "raid_team": squad,
            "test_chip": PAGE_WORDS["test_run"] if rc.rehearsal_run(reg, first) else None,
            "strategies": cq.strategy_choices(),  # More › Split strategy…'s choices, in the Discord wizards' words
            "kind": "scheduled" if sid else "one_off", "schedule": {"id": sid, "name": sname} if sid else None,
            "details": details,
            "signups": {"joined": len(rows["in"]), "tentative": len(rows["maybe"]), "bench": len(rows["sub"]), "no_thanks": len(rows["out"]), "no_answer": len(rows["none"]), "away": len(rows.get("away") or []), "guests": len(rows.get("guests") or []), "rows": rows},
            "parts": part_views,
            "activity": [{"when": r["when"], "line": r["text"]} for r in activity],
            "boxes": {"lock": cq.lock_box(reg, first, rs) if state == "open" and not squad else None, "cancel": cq.cancel_box(reg, first, rs) if live else None,
                      "reschedule": cq.reschedule_pick_box(reg, rs, first) if can_move else None},
            "actions": {"reschedule": can_move, "edit": live and first.state not in CLOSED, "edit_lineup": state == "open" and first.state == "open",
                        "lock": state == "open" and first.state == "open" and not squad, "cancel": live, "open_now": False,
                        # More › Clear the board: while a raid of the event is still open (its box from POST /api/event/{key}/clear)
                        "clear": any(p.state == "open" for p in parts),
                        # More › End the event on an event still open for signup once it has started (nobody locked it):
                        # its box from POST /api/event/{key}/end (consequences.close_open_box) — quiet, nothing posted
                        "end_open": first.state == "open" and rc.close_open_refusal(rs, first) is None,
                        # More › Delete event on an event that is over (finished or cancelled; Jon, 2026-12-13): greyed with
                        # rc.delete_refusal's sentence (`delete_note`) when it must stay; its box from POST /api/event/{key}/delete
                        "delete": not live,
                        "delete_note": rc.delete_refusal(reg, rs, first) if not live else None},
            # Post board (design 2026-11-27-post-board): the button under the board while the event is live — Post board,
            # or Update board post while a post is up (its box: POST /api/event/{key}/board) — and More › Remove board post
            # while a post is up
            "board_post": _board_post_words(reg, first, live),
            "switches": rc.event_switches(reg, rs, first, viewer=viewer) if live else {"short": [], "rows": [], "revs": {}},
            "lineup": lineup, "start_iso": first.start.isoformat(), "timing": timing, "people": people, "sheet_url": url,
            # Reschedule's picker: the Day's lower bound is the GUILD's date; Locks offers the event's own lock among the choices
            "today": reg.now_local().date().isoformat(),
            # the start in the guild's CURRENT zone (Registry.local12's): a stored ISO keeps the offset it was written with
            "start_day": first.start.astimezone(reg.tz).strftime("%Y-%m-%d"), "start_time": first.start.astimezone(reg.tz).strftime("%H:%M"),
            # each answered member's characters (the row ⋮'s answer box, the member fixed)
            "characters": {uid: character_rows(reg, m) for uid in {r["uid"] for rows_ in rows.values() for r in rows_}
                           if (m := reg.members.get(int(uid))) is not None} if answering else {},
            "locks": lock_choices(float(timing["lock_hours_before"])) if can_move and timing.get("lock_hours_before") is not None else [],
            # Edit event: every setting before the start; once started, its channels alone (until it ends or is cancelled)
            "edit": edit_options(reg, rs, first, timing, names=names, started=not can_move) if live and first.state not in CLOSED else None}


def _board_post_words(reg: Registry, first: "rc.RaidEvent", live: bool) -> dict | None:
    """event_json's `board_post`: {button (Post board | Update board post), remove (Remove board post while a post is
    up, else null), message (Message the roster while a post is up, else null — its box: POST
    /api/event/{key}/board/message), remind (Send confirmation reminder on a Raid team event with its buttons on, else null —
    POST /api/event/{key}/board/remind)} on a live event; null once it has ended or is cancelled (a post up keeps its last state: nothing
    could post it again, so it can't be removed either)."""
    from .board_post import ROSTER_MESSAGE, post_words

    if not live:
        return None
    up = bool(first.board_channel_id)
    post, update, remove = post_words(reg, first)
    return {"button": update if up else post, "remove": remove if up else None, "message": ROSTER_MESSAGE if up else None,
            "remind": teamrun.REMIND if up and first.state == "locked" and rc.confirm_buttons(reg, first) else None}


# what Edit event offers once the roster is locked (rc.AFTER_LOCK, in the settings' names): automatic asks and an ask's wait
EDIT_AFTER_LOCK = ("autofill", "fill_ask_hours")
EDIT_FIELDS = ("lock_hours_before", "auto_lock", "auto_lock_fill", "extra_rosters", "nudge", "nudge_hours_before", "confirm", "confirm_hours_before", "autofill",
               "fill_ask_hours", "first_come", "weights", "split_policy")
# a Raid team event's (rc.TEAM_EDIT): its roster post, then who gets a seat; once posted, the roster post alone
TEAM_EDIT_FIELDS = (*rc.TEAM_EDIT, "weights", "split_policy")
TEAM_WEIGHTS = ("rank", "main", "sat_out")  # signup order and regulars mean nothing with no signups


def edit_options(reg: Registry, rs, first: "rc.RaidEvent", timing: dict, *, names: dict | None = None, started: bool = False) -> dict:
    """What the Events page's Edit event starts from and picks from (the owner's tweaks, B): {fields (the settings it
    may change NOW: every one before the lock, EDIT_AFTER_LOCK after it), values (rc.run_timing: the event's own),
    splits [{key, raid, value}] (each live raid's split — rc.run_strategy), hours {setting: [{value, words}]} (the
    schedule editor's choices, the event's own value among them), max_weight, split_policies}. Nothing here writes; the
    Save is POST /api/run/{key}/reschedule with `edit`. `channels` = the Channels section (channel_section: the event's
    own, the empty option its schedule's or the guild's); `started`: the event has started, so `fields` is empty and only
    the channels change (`note` says so)."""
    from .constants import hours_words
    from .registry import SPLIT_POLICIES
    from .schedule_view import MAX_WEIGHT, editor_options, remind_choices

    hours = {**editor_options(reg)["hours"], "confirm_remind_hours": remind_choices()}
    for f in ("lock_hours_before", "nudge_hours_before", "confirm_hours_before", "fill_ask_hours", "confirm_remind_hours"):
        own = timing.get(f)
        if own is not None and all(float(c["value"]) != float(own) for c in hours.get(f, [])):
            h = int(own) if float(own).is_integer() else float(own)
            hours[f] = sorted([*hours.get(f, []), {"value": h, "words": hours_words(h) if f == "fill_ask_hours" else f"{hours_words(h)} before"}],
                              key=lambda c: float(c["value"]))
    parts = [p for p in rc.event_parts(rs, first) if p.state not in CLOSED]
    locked = first.state != "open"
    squad = rc.raid_team(reg, first)
    fields = (rc.TEAM_EDIT if locked else TEAM_EDIT_FIELDS) if squad else EDIT_AFTER_LOCK if locked else EDIT_FIELDS
    return {"fields": [] if started else list(fields), "values": timing, "raid_team": squad,
            "channels": channel_section(reg, rc.own_channels(reg, first), names, back=rc.schedule_channels(reg, first), made=False),
            "made": made_edit(reg, first, names),
            "note": PAGE_WORDS["edit_started"] if started else None,
            "splits": [{"key": p.key, "raid": reg.raid_def(p.instance).get("name", p.instance), "value": rc.run_strategy(reg, p)} for p in parts],
            "hours": {f: hours[f] for f in ("lock_hours_before", "nudge_hours_before", "confirm_hours_before", "fill_ask_hours", "confirm_remind_hours")},
            "max_weight": MAX_WEIGHT, "split_policies": list(SPLIT_POLICIES)}


def made_edit(reg: Registry, first: "rc.RaidEvent", names: dict | None) -> dict | None:
    """Edit event's own section for the channel the bot made for the event: {title, name ("#onyxia-tue-5-jan"), block
    (made_channel_block: the labels, (?) and day choices), values (rc.made_settings as a form holds them: text | null)}.
    None = no made channel."""
    now_ = rc.made_settings(reg, first)
    if now_ is None:
        return None
    return {"title": PAGE_WORDS["made_event"], "name": channel_label(names, first.made_channel_id), "block": made_channel_block(reg),
            "values": {f: None if v is None else str(v) for f, v in now_.items()}}


# ---------------------------------------------------------------- a coming-up event

class ComingGone(RegistryError):
    """The night is not a coming-up one any more: `key` = the event that holds it now (None: off the schedule)."""

    def __init__(self, sentence: str, key: str | None = None):
        super().__init__(sentence)
        self.key = key


def coming_json(reg: Registry, rs: "rc.RaidStore", sid: str, occurrence: str, now: datetime) -> dict:
    """ComingView: {title, chip, schedule {id, name}, details [Lineup, Schedule, Priority, Lock Confirmation, Sheet opens,
    Locks], can_open (no horizon: every listed night opens unless closed), why (rc.open_row_refusal's sentence | None), open {start_iso, schedule,
    occurrence, raid (the first raid: the route's {rid})} (what POST /api/raid/{rid}/open carries back), box (consequences.open_now_box | None, its rev the occurrence as open_box_for's)}. ComingGone when
    the night has an event now (its key) or is not one of coming_nights any more."""
    find = rc.occurrence_index(reg, rs)
    hit = find(sid, occurrence)
    if hit is not None:
        raise ComingGone(COMING_OPENED, rc.first_part(rs, hit).key)
    t = next((t for _s, t, occ in coming_nights(reg, rs, now, find, sid) if occ == occurrence), None)
    if t is None:
        raise ComingGone(COMING_GONE)
    entry = reg.schedule_entry(sid)
    raid = entry["raid"]
    sd = reg.schedule_def(raid, sid)
    lineup = entry.get("lineup") or rc.schedule_lineup(raid, entry)
    opens, lock_at = rc.sheet_times(t, sd)
    name = entry.get("name") or reg.series_label(sid)
    why = rc.open_row_refusal(reg, rs, raid, t, sid, opens, now)
    details = [_fact("Lineup", rc.lineup_words(reg, lineup)), _fact(SCHEDULE, name, f"/schedules/{sid}"),
               _fact("Priority", rc.priority_words(reg, sd)), _confirm_fact(bool(sd.get("confirm"))),
               _fact("Sheet opens", reg.local12(opens)),
               _fact("Locks", locks_value(reg, lock_at, bool(sd.get("auto_lock", True)))),
               *auto_lock_facts(bool(sd.get("auto_lock", True)), bool(sd.get("auto_lock_fill")))]
    if sd.get("raid_team"):
        details = [*details[:3], *team_facts(reg, sid, sd)]
        box = None if why else cq.open_team_box(reg, t, opens, rev=occurrence)
        return {"title": reg.local12(t), "chip": PAGE_WORDS["not_open_yet"], "schedule": {"id": sid, "name": name}, "details": details,
                "can_open": why is None, "open_words": PAGE_WORDS["open_team_now"], "why": why, "open": {"start_iso": t.isoformat(), "schedule": sid, "occurrence": occurrence, "raid": raid}, "box": box}
    box = None if why else cq.open_now_box(reg, t, opens, lock_at, lineup=lineup, channel=bool(rc.schedule_sheet_channel(reg, raid, sid)),
                                           rev=occurrence)  # consequences.open_box_for's rev: the open route's box is this one
    return {"title": reg.local12(t), "chip": PAGE_WORDS["no_sheet_yet"], "schedule": {"id": sid, "name": name}, "details": details,
            "can_open": why is None, "open_words": PAGE_WORDS["open_sheet_now"], "why": why, "open": {"start_iso": t.isoformat(), "schedule": sid, "occurrence": occurrence, "raid": raid},
            "box": box}


# ---------------------------------------------------------------- New event (phase 4, Task 7)

NEW_EVENT_LOCKS = (2, 24)  # the New event page's Locks choice for a one-off: hours before the start
LOCK_CHOICE_REFUSAL = "Pick when the sheet locks from the list."
# the New event page at a schedule's own time: whose it is, and what the two buttons do (nothing picked is dropped)
NIGHT_TITLE = "{name} already has its event at this time"
NIGHT_LINE = "Opening that event early uses the schedule's lineup and settings, not what you picked here."
NIGHT_OPEN, NIGHT_OTHER = "Open that event early", "Pick another time"
SCHEDULED_NIGHT = "That time is an event of {name}, so it opens with that schedule's lineup and timing."


def lock_words(hours: float) -> str:
    """'2 hours before', '1 hour before', '1.5 hours before' — a Locks choice in the words the page prints."""
    h = int(hours) if float(hours).is_integer() else float(hours)
    return f"{h} hour before" if h == 1 else f"{h} hours before"


def lock_choices(own: float | None = None) -> list[dict]:
    """[{hours, words}]: the Locks select ('2 hours before', '24 hours before'), in the words the page prints; `own` =
    an event's own lock (the Events page's Reschedule), added in its place when it is not one of them."""
    hours = sorted({*NEW_EVENT_LOCKS, *([own] if own is not None else [])})
    return [{"hours": int(h) if float(h).is_integer() else h, "words": lock_words(h)} for h in hours]


def new_event_options(reg: Registry, names: dict | None = None) -> dict:
    """What the New event page picks from (GET /api/event-new): {today (the GUILD's date, the Day picker's lower bound —
    never the browser's), raids [{id, name, size, hours}] (the palette), lineups [{id, name, lineup [{raid, rosters,
    starts}]}] (Start from › Copy a lineup: each active schedule — never a pickup template — whose raids are all in the game, starts in minutes after
    the first — Registry.lineup_offsets), locks (lock_choices), lineup_max (registry.LINEUP_MAX: the builder holds no copy), lineup_full (LINEUP_MAX_WORDS: the builder's
    line at a full lineup), channels (channel_section: a one-off's own channels, empty = the guild's)}."""
    from .schedule_view import team_block

    raids = [{"id": rid, "name": reg.raid_def(rid).get("name", rid), "size": int(reg.raid_def(rid).get("size") or 0),
              "hours": float(reg.raid_def(rid).get("duration_hours") or 0)} for rid in reg.profile.raids]
    lineups = []
    for s in reg.all_schedules():
        if not s.get("active", True) or s.get("kind") == "pickup":
            continue  # a pickup template's lineup without its timing would open something else than the template
        lineup = [{"raid": str(e.get("raid") or ""), "rosters": int(e.get("rosters") or 1), **({"starts": e["starts"]} if e.get("starts") is not None else {})}
                  for e in (s.get("lineup") or rc.schedule_lineup(s["raid"], s))]
        if not lineup or any(e["raid"] not in reg.profile.raids for e in lineup):
            continue  # a raid the game no longer has: nothing to copy (the Schedules page says so)
        try:
            offsets = reg.lineup_offsets(lineup)
        except RegistryError:
            continue
        lineups.append({"id": s["id"], "name": s.get("name") or s["id"],
                        "lineup": [{"raid": e["raid"], "rosters": e["rosters"], "starts": off} for e, off in zip(lineup, offsets)]})
    return {"today": reg.now_local().date().isoformat(), "raids": raids, "lineups": lineups, "locks": lock_choices(), "lineup_max": LINEUP_MAX,
            "lineup_full": LINEUP_MAX_WORDS, "channels": channel_section(reg, {}, names),
            "team": team_block(reg)}


def lineup_edit_json(reg: Registry, rs: "rc.RaidStore", ev: "rc.RaidEvent") -> dict:
    """What the Edit lineup page starts from (GET /api/event/{key}/lineup; any raid's key answers as its event): {key
    (part 0's), title (its start in words), start_time ('HH:MM' in the guild's CURRENT zone: the builder's clock),
    lineup (rc.run_lineup: the raids it plays now, minutes after the first), raids / lineup_max / lineup_full (the
    palette and the limit, as New event's), refusal_box (a locked or finished event: the server's LINEUP_LOCKED /
    LINEUP_CLOSED box, Back only — else None)}."""
    first = rc.first_part(rs, ev)
    opts = new_event_options(reg)
    why = rc.lineup_fixed(rs, first)  # THE lock rule lineup_refusal reads first
    return {"key": first.key, "title": reg.local12(first.start), "start_time": first.start.astimezone(reg.tz).strftime("%H:%M"),
            "lineup": rc.run_lineup(reg, rs, first), "raids": opts["raids"], "lineup_max": opts["lineup_max"],
            "lineup_full": opts["lineup_full"], "refusal_box": cq.refusal_box_for(why) if why else None}


def lineup_draft_json(reg: Registry, rs: "rc.RaidStore", ev: "rc.RaidEvent", lineup: list[dict]) -> dict:
    """Edit lineup's "What this makes" for a draft (POST /api/event/{key}/lineup; nothing written): {facts [One signup
    sheet, Seats], lineup [{raid, name, rosters, starts, time_words, seats}] (each step's start as the save would make
    it, in 12-hour words — [] when the draft can't be read), box (consequences.lineup_box: the Save box, or the
    refusal's), same (the draft IS the event's lineup: nothing to save, never drawn as a refusal)}."""
    first = rc.first_part(rs, ev)
    box = cq.lineup_box(reg, rs, first, lineup)
    steps: list[dict] = []
    try:
        full = rc.parse_run_lineup(lineup)
        offsets = reg.lineup_offsets(full) if all(e["raid"] in reg.profile.raids for e in full) else []
    except RegistryError:
        full, offsets = [], []
    for e, off in zip(full, offsets):
        steps.append({"raid": e["raid"], "name": reg.raid_def(e["raid"]).get("name", e["raid"]), "rosters": int(e.get("rosters") or 1),
                      "starts": off, "time_words": reg.local12(rc.after_minutes(first.start, off), "%I:%M %p"),
                      "seats": int(reg.raid_def(e["raid"]).get("size") or 0)})
    facts = [_fact("One signup sheet", rc.lineup_words(reg, steps)), _fact("Seats", seats_words(reg, steps))] if steps else []
    return {"facts": facts, "lineup": steps, "box": box, "same": rc.lineup_refusal(reg, rs, first, lineup) == rc.LINEUP_SAME}


def seats_words(reg: Registry, lineup: list[dict]) -> str:
    """'20, then 10 + 10' — each raid's seats, a roster each, in lineup order."""
    def one(e: dict) -> str:
        size = int(reg.raid_def(e["raid"]).get("size") or 0) if e.get("raid") in reg.profile.raids else 0
        return " + ".join([str(size)] * int(e.get("rosters") or 1))
    return ", then ".join(one(e) for e in lineup)


def schedule_night(name: str) -> dict:
    """What the New event page says at a time that is a schedule's own: {title, line, open, other}."""
    return {"title": NIGHT_TITLE.format(name=name), "line": NIGHT_LINE, "open": NIGHT_OPEN, "other": NIGHT_OTHER}


def new_event_view(reg: Registry, rs: "rc.RaidStore", rid: str, p: dict, first_rosters: int, team: dict | None = None, timing: dict | None = None) -> dict:
    """The New event page's "What this makes" from rc.open_preview's answer `p` (nothing written): {facts [One signup
    sheet, Schedule (a schedule's night), Seats, Priority, Lock Confirmation], lineup [{raid, name, rosters, starts,
    time_words, seats}] (each step as the open would make it — a schedule's night: ITS lineup), notes (the DST line, the
    schedule's night, a raid that first opens later, no signup channel — sentences), warnings (rc.open_beside's: a second
    event of the raid at that minute — the open goes ahead), refusal_box (a closed run at that time, an event already
    open then that no one-off was asked beside, a past time — else None), night (schedule_night at a schedule's own time:
    the page keeps what was picked and asks — else None), steps + summary (a one-off's: schedule_draft.event_view, by the
    form's `timing` {lock_hours_before, auto_lock}; null and [] for a schedule's night or a refusal)}."""
    scheduled = p.get("kind") == "scheduled" or (p.get("schedule") not in (None, rc.ADHOC_SCHEDULE))
    sd = reg.schedule_def(rid, p.get("schedule") if scheduled else None)
    start = datetime.fromisoformat(p["start"])
    live = rc.find_run(reg, rs, rid, start, p.get("schedule")) if p.get("exists") else None
    if live is not None:
        first_n = int((reg.config.team(live.team) or {}).get("rosters") or 1)
    else:
        first_n = int(sd.get("rosters") or 1) if scheduled else int(first_rosters or 1)
    steps = [{"raid": rid, "rosters": first_n, "starts": 0}] + [{"raid": e["raid"], "rosters": int(e.get("rosters") or 1), "starts": int(e.get("starts") or 0)}
                                                                  for e in p.get("later") or []]
    times = [reg.local12(start, "%I:%M %p")] + [e.get("time") or "" for e in p.get("later") or []]
    lineup = [{**e, "name": reg.raid_def(e["raid"]).get("name", e["raid"]), "time_words": t,
               "seats": int(reg.raid_def(e["raid"]).get("size") or 0)} for e, t in zip(steps, times)]
    squad = bool(sd.get("raid_team")) if scheduled else bool(team)  # a Raid team (`team` = the one-off form's TEAM_FIELDS)
    facts = [_fact("Lineup" if squad else "One signup sheet", rc.lineup_words(reg, steps))]
    if scheduled:
        name = p.get("schedule_name") or p.get("schedule")
        facts.append(_fact(SCHEDULE, name, f"/schedules/{p['schedule']}"))
    priority = rc.priority_words(reg, {"kind": (sd.get("schedule") or {}).get("kind"), "weights": sd.get("weights")})  # a one-off: first to join
    if squad and not scheduled:
        priority = rc.priority_words(reg, {"kind": "weekly", "weights": rc.team_weights(reg, rid)})
    facts += [_fact("Seats", seats_words(reg, steps)), _fact("Priority", priority)]
    facts += team_facts(reg, p.get("schedule") if scheduled else None, sd if scheduled else team) if squad else [_confirm_fact(bool(sd.get("confirm")))]  # what ensure_run freezes on the run
    notes = [p.get("when_note") or "", SCHEDULED_NIGHT.format(name=p.get("schedule_name") or "its schedule") if scheduled else "",
             p.get("before_open") or "", "" if p.get("channel") or squad or (timing is not None and not scheduled) else (p.get("posts") or "")]  # the form's summary says it
    refusal = None
    if p.get("refusal"):
        refusal = cq.refusal_box_for(p["refusal"])
    elif live is not None:
        refusal = cq.refusal_box_for(cq.already_open_sentence(reg, live))
    elif p.get("past"):
        refusal = cq.refusal_box_for(cq.new_event_past_sentence(reg, start))
    form = {"steps": None, "summary": []}
    if not scheduled and refusal is None:
        from . import schedule_draft

        t = timing or {}
        where = f"#{p['channel_name']}" if p.get("channel_name") else PAGE_WORDS["channel_gone"] if p.get("channel") and not squad else None
        form = schedule_draft.event_view(reg, rid, start, steps, sd, team=team, lock_hours=float(t.get("lock_hours_before") or sd["lock_hours_before"]),
                                         auto_lock=t.get("auto_lock", True) is not False, where=p.get("posts_in") or where, priority=priority)
    return {**form, "facts": facts, "lineup": lineup, "notes": [n for n in notes if n], "warnings": [p["beside"]] if p.get("beside") and not refusal else [],
            "links": cq.links_json([p["beside"]]) if p.get("beside") and not refusal else [],
            "night": schedule_night(p.get("schedule_name") or "A schedule") if scheduled and not refusal else None,
            "refusal_box": refusal}
