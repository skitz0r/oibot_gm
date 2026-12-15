"""An officer's OK before the bot DMs anyone about an event (Jon, 2026-12-14, after a forgotten test schedule DMed 26
people). Every DM the bot would send ON ITS OWN — the sheet's opening DMs, the signup reminder, an automatic fill ask, the
lock's Confirm asks — becomes a DmHold on the event instead, shown on the event page (the amber bar, the DMs tab) and as
a card in the officers' channel with Send / Choose who / Don't send. Nothing goes out until an officer presses Send, and
then only to the people they kept. An officer's own Ask (send_plan) and Remind press ARE the OK and send at once.

THE reader and writer of RaidEvent.dm_holds. Nothing here sends: the bot's DmOkMixin (dm_ok_post.py) does, through the
same send paths, with `only` set to the approved people. A hold lapses when it can no longer be sent (lapse()): the sheet
locked before anyone sent its opening DMs or reminder, the ask's deadline passed, the event ended. The caller saves."""
from __future__ import annotations

import secrets
from datetime import datetime

from . import raidcycle as rc
from .registry import Registry

KINDS = ("open", "reminder", "fill", "confirm")
# the kind's name, the word the Bot activity tab already uses for the same DM (event_activity.KIND_WORDS)
KIND_WORDS = {"open": "Sheet opening DM", "reminder": "Signup reminder", "fill": "Open seat", "confirm": "Confirm"}
# the state a hold of each kind can still be sent in
LIVE_STATE = {"open": "open", "reminder": "open", "fill": "locked", "confirm": "locked"}
LAPSE_WORDS = {"locked": "The event locked before anyone sent it.", "unlocked": "The event went back to open signup before anyone sent it.",
               "deadline": "The deadline passed before anyone sent it.", "cancelled": "The event was cancelled.",
               "ended": "The event ended before anyone sent it.", "nobody": "Nobody it was for still needs it."}
WORDS = {
    "bar_one": "1 DM waits for your OK", "bar_many": "{n} DMs wait for your OK",
    "waiting_title": "Waiting for your OK", "people_title": "Each person",
    "empty_waiting": "No DMs wait for your OK.",
    "send": "Send…", "drop": "Don't send", "send_to": "Send to {n}",
    "sent_by": "{by} sent it to {n}.", "dropped_by": "{by} chose not to send it.",
    "waits": "Waits for your OK", "not_sent": "Not sent",
    "choose_title": "Who gets it",
}


def _people(n: int) -> str:
    return "1 person" if n == 1 else f"{n} people"


def new_id() -> str:
    return secrets.token_hex(4)


def waiting(ev: rc.RaidEvent) -> list[rc.DmHold]:
    return [h for h in ev.dm_holds if h.state == "waiting"]


def find(ev: rc.RaidEvent, hold_id: str) -> rc.DmHold | None:
    return next((h for h in ev.dm_holds if h.id == hold_id), None)


def hold(ev: rc.RaidEvent, kind: str, uids, *, lapse_at: str | None = None, need: str | None = None) -> tuple[rc.DmHold | None, bool]:
    """Hold a batch of `kind` for `uids` instead of sending it. A waiting hold of the same kind takes the new people in
    (one card per kind, never a second); returns (the hold, whether it is new). Nobody to send to = (None, False)."""
    if kind not in KINDS:
        raise ValueError(f"unknown DM kind {kind}")
    uids = [int(u) for u in uids]
    if not uids:
        return None, False
    same = next((h for h in waiting(ev) if h.kind == kind), None)
    if same is not None:
        grew = [u for u in uids if u not in same.uids]
        same.uids += grew
        if lapse_at and (not same.lapse_at or lapse_at > same.lapse_at):
            same.lapse_at = lapse_at
        return same, False
    h = rc.DmHold(id=new_id(), kind=kind, uids=list(dict.fromkeys(uids)), lapse_at=lapse_at, need=need)
    ev.dm_holds.append(h)
    return h, True


def need_fp(nd: dict) -> str:
    """What a fill batch was for (rc.needs: the headcount short and each role short), as one string."""
    roles = nd.get("roles") or {}
    return f"{nd.get('headcount') or 0}|" + ",".join(f"{k}:{v}" for k, v in sorted(dict(roles).items()))


def closed_for(ev: rc.RaidEvent, kind: str, need: str) -> bool:
    """The newest batch of `kind` was not sent (Don't send, or it lapsed) and was held for the same need: holding it
    again would put the same question back in front of the officers every minute. A seat freed or filled since changes
    the need, and a new batch is held then."""
    last = next((h for h in reversed(ev.dm_holds) if h.kind == kind), None)
    return last is not None and last.state in ("dropped", "lapsed") and last.need == need


def _close(h: rc.DmHold, state: str, *, by: str | None = None, why: str | None = None, sent=()) -> None:
    h.state, h.by, h.why, h.done_at = state, by, why, rc.now()
    h.sent = [int(u) for u in sent]


def mark_sent(h: rc.DmHold, by: str, sent) -> None:
    _close(h, "sent", by=by, sent=sent)


def mark_dropped(h: rc.DmHold, by: str) -> None:
    _close(h, "dropped", by=by)


def lapse_reason(ev: rc.RaidEvent, h: rc.DmHold, now: datetime | None = None) -> str | None:
    """Why `h` can no longer be sent (a LAPSE_WORDS key), None while it still can."""
    if ev.state == "cancelled":
        return "cancelled"
    if ev.state == "done":
        return "ended"
    want = LIVE_STATE[h.kind]
    if ev.state != want:
        return "locked" if want == "open" else "unlocked"
    if h.lapse_at:
        now = now or datetime.now(ev.start.tzinfo)
        try:
            t = datetime.fromisoformat(h.lapse_at)
        except ValueError:
            t = None
        if t is not None and (t if t.tzinfo else t.replace(tzinfo=now.tzinfo)) <= now:
            return "deadline"
    return None


def lapse(ev: rc.RaidEvent, now: datetime | None = None) -> list[rc.DmHold]:
    """Close every waiting hold that can no longer be sent; returns them (their officers' cards need their final words)."""
    out = []
    for h in waiting(ev):
        why = lapse_reason(ev, h, now)
        if why:
            _close(h, "lapsed", why=why)
            out.append(h)
    return out


def check(ev: rc.RaidEvent, hold_id: str, ids=None) -> tuple[rc.DmHold, list[int]]:
    """The hold an officer's Send / Don't send names, still waiting and still sendable, and the people they kept (a subset
    of the hold's; None = everyone on it). Raises RegistryError with the sentence to show."""
    from .registry import RegistryError

    h = find(ev, hold_id)
    if h is None:
        raise RegistryError("Those DMs are no longer on this event.")
    if h.state != "waiting":
        raise RegistryError(done_line(h) or "Those DMs were already dealt with.")
    if why := lapse_reason(ev, h):
        _close(h, "lapsed", why=why)
        raise RegistryError(LAPSE_WORDS[why])
    keep = list(h.uids) if ids is None else [u for u in h.uids if u in {int(x) for x in ids}]
    return h, keep


def done_line(h: rc.DmHold) -> str | None:
    """A closed hold's one sentence (the officers' card's last words, the tab's row)."""
    if h.state == "sent" and not h.sent:
        return LAPSE_WORDS["nobody"]
    if h.state == "sent":
        return WORDS["sent_by"].format(by=h.by or "An officer", n=_people(len(h.sent)))
    if h.state == "dropped":
        return WORDS["dropped_by"].format(by=h.by or "An officer")
    if h.state == "lapsed":
        return LAPSE_WORDS.get(h.why or "", LAPSE_WORDS["ended"])
    return None


def bar_words(n: int) -> str | None:
    if not n:
        return None
    return WORDS["bar_one"] if n == 1 else WORDS["bar_many"].format(n=n)


def card_text(reg: Registry, ev: rc.RaidEvent, h: rc.DmHold, label: str) -> str:
    """The officers' card in Discord: what waits, for which event, and who it is for; its final words once closed."""
    names = [reg.members[u].display_name if u in reg.members else str(u) for u in h.uids]
    head = f"**{KIND_WORDS[h.kind]}** for {label}"
    if h.state == "waiting":
        shown = ", ".join(names[:40]) + (f" and {len(names) - 40} more" if len(names) > 40 else "")
        return f"{head} waits for your OK.\n{_people(len(names)).capitalize()}: {shown}"
    return f"{head}\n{done_line(h)}"


def hold_json(reg: Registry, ev: rc.RaidEvent, h: rc.DmHold, person, where: str | None) -> dict:
    """One hold as the DMs tab draws it (`person` = event_activity._person)."""
    return {"id": h.id, "key": ev.key, "kind": h.kind, "kind_label": KIND_WORDS[h.kind], "where": where,
            "people": [person(reg, u) for u in h.uids], "count": len(h.uids), "state": h.state,
            "since": f"Since {reg.local12(h.at)}", "at": reg.local12(h.at), "done": done_line(h),
            "send_to": WORDS["send_to"], "count_words": _people(len(h.uids)),
            # the confirm before Send, for one person kept and for several ("{n}" = how many)
            "confirm": {"one": cq().dm_hold_consequence(KIND_WORDS[h.kind], 1),
                        "many": [x.replace("0 people", "{n} people") for x in cq().dm_hold_consequence(KIND_WORDS[h.kind], 0)]}}


def cq():
    from . import consequences

    return consequences
