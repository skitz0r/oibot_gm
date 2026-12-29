"""Edit event as one editor (Jon's pick, 2026-12-29: the timeline forms): the event's start, its raids and its own settings
in ONE draft and one Save. PURE — nothing here writes: `read` sorts a draft into the parts that change (or why it can't be
saved), `draft_view` is what the page shows beside the form, `edit_box` the Save box. The write is RaidMixin.edit_event, the
two verbs it already had (edit_lineup, then reschedule_event), so every rule stays theirs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from . import consequences as cq
from . import raidcycle as rc
from .constants import PAGE_WORDS
from .registry import Registry

_NOTHING = {rc.MOVE_SAME, rc.TIMING_SAME, rc.CHANNELS_SAME, rc.MADE_SAME}  # a draft that changes nothing is not refused
EDIT_SAME = PAGE_WORDS["form"]["no_changes"]


@dataclass
class Edit:
    """A draft's parts that change something: `lineup` / `start` / `timing` are None when they don't; `why` = the refusal."""
    first: "rc.RaidEvent"
    lineup: list[dict] | None = None
    start: datetime | None = None
    timing: dict | None = None
    why: str | None = None

    @property
    def moves(self) -> bool:
        return self.start is not None or bool(self.timing)

    @property
    def nothing(self) -> bool:
        return self.why is None and self.lineup is None and not self.moves


def read(reg: Registry, rs, ev: "rc.RaidEvent", start: datetime | None, timing: dict | None, lineup: list[dict] | None) -> Edit:
    """The draft against the event as it is now. The verbs' own refusals answer (rc.lineup_refusal, rc.reschedule_refusal);
    a split picked for a raid the draft takes out goes with it."""
    out = Edit(rc.first_part(rs, ev))
    first = out.first
    if lineup is not None:
        why = rc.lineup_refusal(reg, rs, first, lineup)
        if why and why != rc.LINEUP_SAME:
            out.why = why
            return out
        out.lineup = None if why else lineup
    timing = dict(rc.named_split(rs, ev, timing) or {})
    if out.lineup is not None and timing.get("split_policy"):
        gone = set(rc.plan_lineup(reg, rs, first, out.lineup).removed)
        kept = {k: v for k, v in timing.pop("split_policy").items() if k not in gone}
        if kept:
            timing["split_policy"] = kept
    start = start if start is not None and start != first.start else None
    if start is not None or timing:
        why = rc.reschedule_refusal(reg, rs, first, start, timing or None)
        if why and why not in _NOTHING:
            out.why = why
        elif not why:
            out.start, out.timing = start, timing or None
    return out


def lines(reg: Registry, rs, e: Edit) -> list[str]:
    """The Save box's "label: old → new" lines: the start and settings (event_edit_lines), then the raids, each later raid's
    start on the day the draft gives it."""
    out = cq.event_edit_lines(reg, rs, e.first, e.start, e.timing) if e.moves else []
    if e.lineup is not None or e.start is not None:
        raids = cq.lineup_diff_lines(reg, rs, e.first, e.lineup or rc.run_lineup(reg, rs, e.first), start=e.start)
        at = 1 if e.start is not None else 0  # under the start, which they follow
        out[at:at] = raids
    return out


def sentences(reg: Registry, rs, e: Edit) -> list[str]:
    """At most three, the Confirm rule's order: one part alone says the verb's own; both together say the move or the
    settings, then what the raids lose (never dropped) and the move's warning, then who is told."""
    if e.lineup is None:
        return cq.reschedule_consequence(reg, rs, e.first, e.start, e.timing)
    if not e.moves:
        return cq.lineup_consequence(reg, rs, e.first, e.lineup)
    move, told, warning = cq.move_parts(reg, rs, e.first, e.start, e.timing)
    change, losses, raids_told = cq.lineup_parts(reg, rs, e.first, e.lineup)
    loss = losses[0] if len(losses) == 1 else "Everything placed on the removed raids and rosters is dropped." if losses else None
    head = [loss, warning] if loss and warning else [move, loss or warning or change]
    return [*head, told or raids_told]


def edit_box(reg: Registry, rs, ev: "rc.RaidEvent", start, timing, lineup) -> dict:
    """The Save box, or the refusal's (Back alone)."""
    e = read(reg, rs, ev, start, timing, lineup)
    title = f"Change {cq.event_title(reg, e.first)}?"
    if e.why or e.nothing:
        return cq.refusal_box(title, e.why or EDIT_SAME)
    return cq.box(title, sentences(reg, rs, e), "Save", diff=lines(reg, rs, e), rev=rc.event_rev(reg, rs, e.first))


def _row(line: str) -> dict:
    """{label, old, new} of one "label: old → new" line."""
    label, _, rest = line.partition(": ")
    old, _, new = rest.partition(" → ")
    return {"label": label, "old": old, "new": new}


def draft_view(reg: Registry, rs, ev: "rc.RaidEvent", start, timing, lineup) -> dict:
    """{refusal (a sentence) | null, steps {opens, reminder, locks, confirm, starts} (the event's dates as the draft makes
    them), times (each raid's start), changes [{label, old, new}], told (who hears of it) | null, warnings, links,
    priority (the folded line)}. Nothing written."""
    e = read(reg, rs, ev, start, timing, lineup)
    first = e.first
    F, W = PAGE_WORDS["schedule_fields"], PAGE_WORDS["form"]
    was = rc.run_timing(reg, first)
    now_ = {**was, **{k: v for k, v in (e.timing or {}).items() if k in was and k != "weights"}}
    weights = {**(was.get("weights") or {}), **((e.timing or {}).get("weights") or {})}
    begins = e.start or first.start
    squad = rc.raid_team(reg, first)

    def at(hours, day=begins) -> str:
        return reg.local12(day - timedelta(hours=float(hours or 0)))

    if squad:
        remind = now_.get("confirm_remind_hours") if now_.get("confirm_buttons") else None
    else:
        remind = now_["nudge_hours_before"] if now_["nudge"] else None
    locked = first.state != "open"
    lock = None if squad else reg.local12(first.locked_at) if locked and first.locked_at else at(now_["lock_hours_before"])
    steps = {"opens": reg.local12(datetime.fromisoformat(first.created_at)), "reminder": at(remind) if remind else None, "locks": lock,
             "confirm": at(now_["confirm_hours_before"]) if not squad and now_.get("confirm") else None, "starts": reg.local12(begins)}
    raids = rc.run_lineup(reg, rs, first)
    if e.lineup is not None:
        full = rc.parse_run_lineup(e.lineup)
        raids = [{**x, "starts": o} for x, o in zip(full, reg.lineup_offsets(full))]
    out = {"refusal": e.why, "steps": steps, "times": [reg.local12(rc.after_minutes(begins, int(x["starts"])), "%I:%M %p") for x in raids],
           "changes": [], "told": None, "warnings": [], "links": [],
           "priority": PAGE_WORDS["first_to_join"] if now_.get("first_come") and not squad
           else rc.priority_words(reg, {"kind": "weekly", "weights": weights})}
    if e.why or e.nothing:
        return out
    rows = [_row(x) for x in lines(reg, rs, e)]
    if not squad and not locked:  # the lock by its date: a moved start moves it too
        old = at(was["lock_hours_before"], first.start)
        rows = [r for r in rows if r["label"] != F["lock_hours_before"]]
        if old != lock:
            after = [i for i, r in enumerate(rows) if r["label"] == F["time"] or r["label"].endswith(" starts")]
            rows.insert(after[-1] + 1 if after else 0, {"label": F["lock_hours_before"], "old": old, "new": lock})
    for r in rows:
        r["label"] = W["raids"] if r["label"] == F["lineup"] else r["label"]
    out["changes"] = rows
    if e.moves:
        _move, told, warning = cq.move_parts(reg, rs, first, e.start, e.timing)
        out["warnings"] = [str(warning)] if warning else []
        out["links"] = cq.links_json([warning]) if warning else []
        out["told"] = told
    if e.lineup is not None:
        _change, losses, raids_told = cq.lineup_parts(reg, rs, first, e.lineup)
        out["warnings"] = [*losses, *out["warnings"]]
        out["told"] = out["told"] or raids_told
    out["told"] = out["told"] or W["dm_none"]
    return out
