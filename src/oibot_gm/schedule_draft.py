"""What the schedule form's draft makes, before anything is saved (Jon's pick, 2026-12-29: option A, the timeline): the
draft applied to a throw-away registry (Registry.shadow, the same ops its Save sends), then read by the page's own
readers — the next event's date for every step of the timeline, the summary beside the form, and what the folded Channels
and Priority lines say. Nothing here writes; a draft the registry refuses answers with the refusal alone."""
from __future__ import annotations

from datetime import timedelta

from . import consequences as cq
from . import raidcycle as rc
from . import standing, teamrun
from .constants import PAGE_WORDS
from .registry import (
    GUILD_CHANNEL_OF,
    SCHEDULE_CHANNELS,
    Registry,
    RegistryError,
    made_posts,
    made_then,
    new_channel_args,
    new_channel_name_for,
    row_lineup,
    schedule_name,
)


def _applied(reg: Registry, sid: str, fields: dict, edit: bool) -> Registry:
    """The registry as the draft would leave it: the live one when nothing differs, else a shadow with the draft's ops."""
    from . import configops

    revs = {f"{configops.CONFIG_REV}schedule:{sid}": reg.config_rev(f"schedule:{sid}")} if edit else None
    ops = configops.coalesce(configops.ops_from_fields(reg, "schedule", sid, fields, revs=revs))
    if not ops:
        return reg
    sh = reg.shadow()
    for op in ops:
        configops.apply(sh, op, "preview", True)
    return sh


def _posts_in(reg: Registry, sd: dict, entry: dict, place: str, start, names: dict | None) -> str | None:
    """Where the next event's `place` (sheet_channel | board_channel) posts, '#raid-signups'; a channel made for the
    event by the name it will take; None with no channel anywhere (Board posts fall back to the sheet's)."""
    from .event_view import channel_label

    ask = new_channel_args({f: entry.get(f) for f in entry})
    if ask and place in made_posts(ask):
        base = ask.get("new_channel_name") or reg.raid_def(entry["raid"]).get("name", entry["raid"])
        return f"#{new_channel_name_for(base, start.astimezone(reg.tz), made_then(ask))}" if start else PAGE_WORDS["schedule_fields"]["new_channel"]
    cid = sd.get(place) or getattr(reg.config, GUILD_CHANNEL_OF[place], None)
    if cid:
        return channel_label(names, cid)
    return _posts_in(reg, sd, entry, "sheet_channel", start, names) if place != "sheet_channel" else None


def _channels_line(reg: Registry, entry: dict, squad: bool, names: dict | None) -> str:
    """The folded Channels line: a new channel for each event, the places that differ from the guild's, else the guild's."""
    from .event_view import channel_facts

    said = [PAGE_WORDS["schedule_fields"]["new_channel"]] if new_channel_args({f: entry.get(f) for f in entry}) else []
    said += [f"{f['label']} {f['value']}" for f in channel_facts(reg, {f: entry.get(f) for f in SCHEDULE_CHANNELS if not (squad and f == "sheet_channel")}, names)]
    return ", ".join(said) or PAGE_WORDS["form"]["guild_channels"]


def _dms(reg: Registry, sid: str, sd: dict, pickup: bool) -> str:
    """Who gets a DM about an event of this schedule, by the switches that are on (registry.TEAM_TIMING: a Raid team none).
    While no guild roster is read the sheet's DM and the reminder go to every member (dm_on_open, post_health); a pickup sends
    neither. One audience per line."""
    W = PAGE_WORDS["form"]
    who = W["dm_raiders"] if standing.raiders_known(reg) else W["dm_everyone"]
    said = [W[f"dm_{k}"].format(who=who) for k in (("confirm", "autofill") if pickup else ("open_dm", "nudge", "confirm", "autofill")) if sd.get(k)]
    return "\n".join(said) or W["dm_none"]


def event_view(reg: Registry, rid: str, start, steps: list[dict], sd: dict, *, team: dict | None, lock_hours: float, auto_lock: bool,
               where: str | None, priority: str) -> dict:
    """The New event form's timeline dates and summary for a one-off (event_view.new_event_view): {steps, summary}, the
    shapes of draft_view. `where`: '#channel' the sheet or the roster posts in. The lock is squeezed into the hours left
    as ensure_run does."""
    from .event_view import seats_words

    W, F = PAGE_WORDS["form"], PAGE_WORDS["schedule_fields"]
    lock_h = rc.fit_cutoffs((start - reg.now_local()).total_seconds() / 3600, lock_hours, lock_hours, 0.0)[1]
    at = lambda hours: reg.local12(start - timedelta(hours=float(hours)))  # noqa: E731
    remind = team.get("confirm_remind_hours") if team and team.get("confirm_buttons") else None
    note = W["in_channel"].format(channel=where) if where else None
    facts = [(F["time"], reg.local12(start), None), (W["raids"], rc.lineup_words(reg, steps), W["seats"].format(seats=seats_words(reg, steps)))]
    opens, step = (W["now"], W["now"]) if team or where else (W["waits"], W["waits_step"])
    if team:
        facts += [(PAGE_WORDS["expected"], teamrun.EXPECTED, None), (PAGE_WORDS["roster_post"], W["officer_posts"], note)]
    else:
        facts += [(F["sheet_channel"], opens, note),
                  (F["lock_hours_before"], at(lock_h) if auto_lock else PAGE_WORDS["officer_locks"].rstrip("."), None)]
    facts += [(F["weights"], priority, None), (W["dms"], W["dm_none"] if team else _dms(reg, "", sd, True), None)]
    return {"steps": {"opens": step, "reminder": at(remind) if remind else None, "locks": None if team else at(lock_h), "confirm": None, "starts": reg.local12(start),
                      "lock_note": W["lock_late"] if not team and float(lock_h) < float(lock_hours) else None},
            "summary": [{"label": a, "value": b, "note": c} for a, b, c in facts]}


def draft_view(reg: Registry, rs: "rc.RaidStore", sid: str, fields: dict, *, edit: bool, names: dict | None = None) -> dict:
    """{refusal (why the draft can't be saved, a sentence) | null, steps {opens, reminder, locks, confirm, starts, lock_note (why the lock is later than picked)} (the next
    event's own dates in guild time, null for a step that is off or a schedule with no date), facts [{label, value, note}]
    (the summary beside the form), priority, channels (the two folded lines)}. `edit`: the schedule `sid` as `fields`
    change it, its next event the first with no sheet yet (the one the Save box names); else a new schedule."""
    from . import configops
    from .event_view import TEAM_WEIGHTS, seats_words
    from .schedule_view import repeats_words

    try:
        sh = _applied(reg, sid, fields, edit)
        entry = sh.schedule_entry(sid)
    except (RegistryError, ValueError) as e:
        named = str(fields.get("name") or (schedule_name(reg.schedule_entry(sid)) if edit else sid))
        return {"refusal": configops._once_named(named, str(e)), "steps": None, "facts": [], "priority": None, "channels": None}
    W, F = PAGE_WORDS["form"], PAGE_WORDS["schedule_fields"]
    sd = sh.schedule_def(entry["raid"], sid)
    squad, pickup = bool(sd.get("raid_team")), (entry.get("kind") or "weekly") == "pickup"
    start = None if pickup else cq._next_unopened(sh, rs, entry, sid)

    def at(hours) -> str | None:
        return sh.local12(start - timedelta(hours=float(hours))) if start is not None else None

    opens, nudge_h, lock_h, confirm_h = at(sd["signup_lead_hours"]), sd["nudge_hours_before"], sd["lock_hours_before"], sd["confirm_hours_before"]
    where = _posts_in(sh, sd, entry, "board_channel" if squad else "sheet_channel", start, names)
    if start is not None and entry.get("active", True) and start - timedelta(hours=float(sd["signup_lead_hours"])) <= sh.now_local():
        opens = W["at_once"] if squad or where else W["waits_step"]  # it opens late: its own cutoffs are squeezed into the hours left, as ensure_run does
        nudge_h, lock_h, confirm_h = rc.fit_cutoffs((start - sh.now_local()).total_seconds() / 3600, float(nudge_h), float(lock_h), float(confirm_h))
    remind = (sd.get("confirm_remind_hours") if sd.get("confirm_buttons") else None) if squad else (nudge_h if sd.get("nudge") and not pickup else None)
    steps = {"opens": None if pickup else opens, "reminder": at(remind) if remind else None, "locks": None if squad else at(lock_h),
             "confirm": at(confirm_h) if sd.get("confirm") and not squad else None, "starts": sh.local12(start) if start else None,
             "lock_note": W["lock_late"] if not squad and float(lock_h) < float(sd["lock_hours_before"]) else None}

    def fact(label: str, value: str, note: str | None = None) -> dict:
        return {"label": label, "value": value, "note": note}

    lineup = row_lineup(entry["raid"], entry)
    repeats = repeats_words(sh, entry)
    facts = [fact(F["time"], steps["starts"], repeats) if start else fact(F["time"], repeats),
             fact(W["raids"], rc.lineup_words(sh, lineup), W["seats"].format(seats=seats_words(sh, lineup)))]
    if squad:
        facts += [fact(PAGE_WORDS["expected"], teamrun.EXPECTED),
                  fact(PAGE_WORDS["roster_post"], W["officer_posts"], where and W["in_channel"].format(channel=where))]
    else:
        waits = opens == W["waits_step"]  # it would open now, and has nowhere to post
        note = W["in_channel"].format(channel=where) if where else None if waits else W["no_channel"]
        facts.append(fact(F["sheet_channel"], W["waits"] if waits else steps["opens"] or W["officer_opens"], note))
        by_clock = bool(sd.get("auto_lock", True))
        before = PAGE_WORDS["officer_locks"].rstrip(".") if not by_clock else steps["locks"] or configops._value_words("lock_hours_before", sd["lock_hours_before"])
        facts.append(fact(F["lock_hours_before"], before))
    facts.append(fact(W["dms"], _dms(sh, sid, sd, pickup)))
    weights = {k: v for k, v in (sd.get("weights") or {}).items() if not squad or k in TEAM_WEIGHTS}
    return {"refusal": None, "steps": steps, "facts": facts,
            "priority": rc.priority_words(sh, {"kind": entry.get("kind"), "weights": weights}),
            "channels": _channels_line(sh, entry, squad, names)}
