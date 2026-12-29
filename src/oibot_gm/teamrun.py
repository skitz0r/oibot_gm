"""Raid team events (Jon, 2026-12-28): the second kind of schedule and one-off (registry.TEAM_FIELDS). There is no signup
sheet. Every raider is expected unless an absence covers the day or they are rostered on another event then; officers
place them on the board as they place joiners, and Post roster locks the board and posts it (board_post.post_board).

The expected are ordinary signup rows with a source of their own (raidcycle.TEAM_AUTO), so the board, Auto-fill groups and
the lock read them like any Join:

- `assumed` (Join): a raider with nothing against them;
- `elsewhere` (No thanks): rostered on another event within the hours, or already rostered for these raids this lockout;
- `absence` (No thanks): away that day.

`fill_in` works the three out again whenever it runs (at open, every scheduler minute before the roster is posted, after an
absence changes) and never touches a row somebody gave: a member's own answer, an officer's, a callout.

`press` is I'll be there / Can't make it on the roster post and on the Me page; the ticks live on the event's first raid
(RaidEvent.confirms). Silence keeps the seat. discord_team.TeamMixin does the posting."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import raidcycle as rc
from . import standing
from .registry import Registry

YES, NO = "I'll be there", "Can't make it"
REMIND = "Send confirmation reminder"
REMIND_LINE = "Please answer the roster above with **I'll be there** or **Can't make it**."
REMIND_NO_POST = "The roster isn't posted yet, so there is nothing to answer."
REMIND_OFF = "Confirmation buttons are off for this event. Turn them on in Edit event first."
REMIND_ALL = "Everyone on the roster has said they'll be there."
REMIND_NOBODY = "Nobody is on the roster, so there is nobody to remind."
REMIND_OVER = "This event is over, so nobody can be reminded."
REMIND_STARTED = "This event has started, so it's too late for a reminder."
NOT_LOCKED = "The roster isn't posted yet, so there is no seat to confirm."
OVER = "This event is over."


# ---------------------------------------------------------------- who is expected

def expected_raiders(reg: Registry, ev: "rc.RaidEvent") -> list[tuple]:
    """Who a Raid team event expects, with the character each brings: its schedule's regulars when it has any, else every
    raider (standing.is_raider — with no guild roster read, every member with a main). The character is the regular's own
    or the main, or, below the raid level, their first that may raid; someone with none is not expected."""
    regs = rc.run_regulars(reg, ev)
    who = regs if regs else [(m, m.main) for m in reg.members.values()
                             if m.main and not m.test and not m.left_at and standing.is_raider(reg, m) is not False]
    out = []
    for m, c in who:
        if c is None or not reg.can_raid(c):
            c = min(reg.raid_characters(m), key=lambda x: (not x.is_main, x.label.lower()), default=None)
        if c is not None:
            out.append((m, c))
    return out


def expected_words(reg: Registry, sid: str | None) -> str:
    """Who a Raid team schedule (or a one-off: None) expects, for its Details: '14 regulars' or 'Every raider'."""
    n = len(reg.regulars(sid)) if sid else 0
    return "Every raider" if not n else "1 regular" if n == 1 else f"{n} regulars"


def busy(reg: Registry, rs: "rc.RaidStore | None", ev: "rc.RaidEvent") -> tuple[dict[int, str], set[str]]:
    """(member id → the other event they are rostered on within CONFLICT_WINDOW_HOURS, the characters already rostered
    this lockout for EVERY raid of `ev`'s event). Only a locked or posted roster counts, never another event's guess."""
    if rs is None:
        return {}, set()
    parts = rc.event_parts(rs, ev) or [ev]
    window = rc.CONFLICT_WINDOW_HOURS * 3600
    held: dict[int, str] = {}
    for o in rs.live():
        if o.state != "locked" or rc.is_test_run(reg, o) or rc.same_event(o, ev):
            continue
        if min(abs((o.start - p.start).total_seconds()) for p in parts) > window:
            continue
        for x in o.seated():
            if (uid := rc.player_uid(o, x)) is not None:
                held.setdefault(uid, rc.run_words(reg, o))
    saved = [rc.saved_this_lockout(reg, rs, p) for p in parts]
    return held, set.intersection(*saved) if saved else set()


def fill_in(reg: Registry, rs: "rc.RaidStore | None", ev: "rc.RaidEvent") -> bool:
    """The bot's own rows of a Raid team event as they should be now (the module's three sources), on its first raid;
    nothing is saved. An answer someone gave stands. → whether a row changed. `rs` None: rows for `elsewhere` stand."""
    if ev.follows or ev.state != "open":
        return False
    day = ev.start.astimezone(reg.tz).date().isoformat()
    held, saved = busy(reg, rs, ev)
    want: dict[str, rc.Signup] = {}
    for m, c in expected_raiders(reg, ev):
        k = str(m.discord_id)
        old = ev.signups.get(k)
        if old is not None and old.source not in rc.TEAM_AUTO:
            continue
        if m.absent_on(day):
            s = rc._signup(reg, m, c, "out", "absence")
        elif rs is None and old is not None and old.source == "elsewhere":
            s = old
        elif m.discord_id in held:
            s = rc._signup(reg, m, c, "out", "elsewhere", f"Rostered on {held[m.discord_id]}")
        elif c.label in saved:
            s = rc._signup(reg, m, c, "out", "elsewhere", "Already rostered for this raid this lockout")
        else:
            s = rc._signup(reg, m, c, "in", "assumed")
        want[k] = s
    changed = False
    for k, old in list(ev.signups.items()):
        if old.source in rc.TEAM_AUTO and k not in want:
            del ev.signups[k]
            changed = True
    for k, s in want.items():
        old = ev.signups.get(k)
        if old is not None and old.model_dump(exclude={"updated_at"}) == s.model_dump(exclude={"updated_at"}):
            continue
        ev.signups[k] = s
        changed = True
    return changed


def sync(reg: Registry, rs: "rc.RaidStore", ev: "rc.RaidEvent") -> bool:
    """fill_in, saved when something changed (rosters, ranks, absences and mains move while an event waits)."""
    if not rc.raid_team(reg, ev) or not fill_in(reg, rs, ev):
        return False
    rs.save(ev, "raiders kept current")
    return True


# ---------------------------------------------------------------- answers on the roster post

def seated_ids(rs: "rc.RaidStore", ev: "rc.RaidEvent") -> list[int]:
    """Everyone holding a seat on any live raid of the event, once each, in lineup order."""
    out: list[int] = []
    for p in rc.event_parts(rs, rc.first_part(rs, ev)):
        if p.state == "cancelled":
            continue
        out += [uid for x in p.seated() if (uid := rc.player_uid(p, x)) is not None and uid not in out]
    return out


def tally(rs: "rc.RaidStore", ev: "rc.RaidEvent") -> tuple[list[int], list[int]]:
    """(who said they'll be there, who has not answered) among the rostered."""
    first = rc.first_part(rs, ev)
    ids = seated_ids(rs, first)
    return [u for u in ids if str(u) in first.confirms], [u for u in ids if str(u) not in first.confirms]


def tally_words(rs: "rc.RaidStore", ev: "rc.RaidEvent") -> str:
    yes, no = tally(rs, ev)
    return f"{len(yes)} of {len(yes) + len(no)} said they'll be there"


def confirm(rs: "rc.RaidStore", ev: "rc.RaidEvent", m) -> None:
    first = rc.first_part(rs, ev)
    if str(m.discord_id) not in first.confirms:
        first.confirms[str(m.discord_id)] = rc.now()
        first.log.append(f"{m.display_name} said they'll be there")
        rs.save(first, f"{m.display_name} will be there")


def note_given_up(rs: "rc.RaidStore", ev: "rc.RaidEvent", m) -> None:
    """Before their seat goes: which roster they leave on each raid, so I'll be there can put them back (come_back)."""
    for p in rc.event_parts(rs, rc.first_part(rs, ev)):
        if p.state == "locked" and (hit := p.seat_of(m)) is not None:
            p.gave_up[str(m.discord_id)] = hit[0]


def come_back(reg: Registry, rs: "rc.RaidStore", ev: "rc.RaidEvent", m) -> bool:
    """I'll be there after Can't make it: available again, and back in the seat they gave up on each raid while that
    roster still has one no officer holds. → whether they hold a seat now."""
    first = rc.first_part(rs, ev)
    k = str(m.discord_id)
    sg = first.signups.get(k)
    rc.set_signup(reg, rs, first, m, sg.character if sg else None, "in")
    back = False
    for p in rc.event_parts(rs, first):
        roster = p.gave_up.pop(k, None)
        if p.state != "locked":
            continue
        if roster is not None and k in {str(u) for u in p.leaving}:
            p.leaving = [u for u in p.leaving if str(u) != k]
            rc.sync_parts(rs, first)
        row = p.signups.get(k)
        if roster is None or row is None or p.seat_of(m) is not None:
            back = back or p.seat_of(m) is not None
            continue
        back = rc.seat_player(reg, p, row, only=roster) is not None or back
        rs.save(p, f"{m.display_name} is back")
    return back


def state_words(reg: Registry, ev: "rc.RaidEvent", m, run: str) -> str:
    """rc.answer_receipt's line on a Raid team event: what they are on it now, in the Me page's words."""
    s = ev.signups.get(str(m.discord_id))
    if ev.state == "locked" and (seat := ev.seat_of(m)) is not None:
        i, p = seat
        where = f", roster {i + 1} of {len(ev.all_rosters)}" if len(ev.all_rosters) > 1 else ""
        head = f"You're **rostered** as {p.character or p.signup_name} ({p.spec}) for {run}{where}."
        return head + (" You said you'll be there." if str(m.discord_id) in ev.confirms else "")
    if s is None:
        return f"You're not expected for {run}."
    if s.status == "out":
        if s.source == "absence":
            return f"You're **away** for {run}."
        if s.source == "elsewhere":
            return f"You're not available for {run}. {s.note}."
        return f"You **can't make it** to {run}."
    if ev.state == "locked":
        return f"You're **available** for {run}, but not on its roster."
    return f"You're **available** as {s.character} ({s.spec}) for {run}."


# ---------------------------------------------------------------- the confirmation reminder

def remind_refusal(reg: Registry, rs: "rc.RaidStore", ev: "rc.RaidEvent", at: datetime | None = None) -> str | None:
    """Why Send confirmation reminder can't go now (one sentence), else None: it asks whoever is on the posted roster and
    has not answered, before the raid starts, at most once an hour (rc.REMIND_EVERY)."""
    first = rc.first_part(rs, ev)
    if first.state in ("done", "cancelled"):
        return REMIND_OVER
    if not rc.confirm_buttons(reg, first):
        return REMIND_OFF
    if first.state != "locked" or not first.board_channel_id or not first.board_posts:
        return REMIND_NO_POST
    t = at or reg.now_local()
    if t >= first.start:
        return REMIND_STARTED
    yes, no = tally(rs, first)
    if not no:
        return REMIND_ALL if yes else REMIND_NOBODY
    if first.confirm_reminded_at and t - datetime.fromisoformat(first.confirm_reminded_at) < rc.REMIND_EVERY:
        nxt = datetime.fromisoformat(first.confirm_reminded_at) + rc.REMIND_EVERY
        return (f"A reminder went out at {reg.local12(first.confirm_reminded_at, '%I:%M %p')}. "
                f"The next one can go out after {reg.local12(nxt, '%I:%M %p')}.")
    return None


def remind_hours(reg: Registry, ev: "rc.RaidEvent") -> float | None:
    v = (reg.config.team(ev.team) or {}).get("confirm_remind_hours")
    return float(v) if v and rc.confirm_buttons(reg, ev) else None


def reminder_due(reg: Registry, ev: "rc.RaidEvent", at: datetime) -> bool:
    """Is it time for the event's one reminder by the clock? Its hour has come, the raid has not started, and the roster
    was posted before that hour (posted later, everyone was only just told)."""
    h = remind_hours(reg, ev)
    if h is None or ev.follows or ev.state != "locked" or ev.confirm_auto_done or not ev.board_channel_id or not ev.locked_at:
        return False
    due = ev.start - timedelta(hours=h)
    return due <= at < ev.start and datetime.fromisoformat(ev.locked_at) <= due

