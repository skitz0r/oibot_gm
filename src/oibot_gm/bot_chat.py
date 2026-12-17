"""THE site's Bot page conversation (design §5.51b): one kept thread per officer per guild.

Rows live in the data repo at `<guild>/chats/<uid>.jsonl`, append-only (a commit each, like memory.jsonl), so the
thread survives a reload, another browser and a restart. A row is either a message —
`{id, at, who: "me"|"bot", kind, text, ...}` — or a later change to one: `{id, set: {...}}` (a preview applied,
cancelled or gone stale). `thread()` folds the changes in.

Kinds: `message` (what the officer typed), `answer` (the help answer), `preview` (a change read from the message:
`reply`, `questions`, `describe`, `described`, `refused`, `state` pending|applied|cancelled|expired, and after Apply
`applied` / `refused_after` / `summary`), `error` (the sentence the site showed when the bot could not answer).

The preview's apply token is NEVER written here: it lives in this process only (`TOKENS`), so a row from before a
restart reads as expired and the page offers to preview it again. The model sees the last exchanges as one fenced
conversation block (conversation.context_block), never the raw rows."""
from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timezone

from . import conversation

SHOWN = 200  # the newest rows the page gets
TEXT_CAP = 4000
_lock = threading.Lock()
TOKENS: dict[tuple[str, str, str], tuple[str, float]] = {}  # (guild, uid, row id) -> (apply token, monotonic expiry)


def rel(guild: str, uid) -> str:
    return f"{guild}/chats/{int(uid)}.jsonl"


def _id() -> str:
    return f"{int(time.time() * 1000):x}{secrets.token_hex(3)}"


def add(reg, uid, who: str, kind: str, text: str = "", **extra) -> dict:
    """Append one row and commit it; returns the row (with its id and UTC `at`)."""
    row = {"id": _id(), "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "who": who, "kind": kind,
           "text": str(text or "")[:TEXT_CAP], **{k: v for k, v in extra.items() if v is not None}}
    with _lock:
        reg.store.append_jsonl(rel(reg.key, uid), row)
        reg.store.commit(f"{reg.key}: chat: {who} {kind}")
    return row


def update(reg, uid, row_id: str, **fields) -> None:
    with _lock:
        reg.store.append_jsonl(rel(reg.key, uid), {"id": row_id, "set": fields})
        reg.store.commit(f"{reg.key}: chat: {fields.get('state', 'update')}")


def thread(reg, uid, limit: int = SHOWN) -> list[dict]:
    """The folded rows, oldest first (the newest `limit`)."""
    rows: list[dict] = []
    by_id: dict[str, dict] = {}
    for r in reg.store.read_jsonl(rel(reg.key, uid)):
        if "set" in r and "who" not in r:
            if r.get("id") in by_id:
                by_id[r["id"]].update(r["set"] or {})
            continue
        r = dict(r)
        by_id[r.get("id")] = r
        rows.append(r)
    return rows[-limit:]


def remember_token(guild: str, uid, row_id: str, token: str, ttl: float) -> None:
    now = time.monotonic()
    for k in [k for k, (_, exp) in TOKENS.items() if exp < now]:
        TOKENS.pop(k, None)
    TOKENS[(guild, str(uid), row_id)] = (token, now + ttl)


def token_for(guild: str, uid, row_id: str) -> tuple[str, int] | None:
    """(token, seconds left) for a pending preview this process still holds."""
    hit = TOKENS.get((guild, str(uid), row_id))
    if not hit:
        return None
    left = int(hit[1] - time.monotonic())
    return (hit[0], left) if left > 0 else None


def row_for_token(guild: str, uid, token: str) -> str | None:
    for (g, u, rid), (tok, _) in TOKENS.items():
        if g == guild and u == str(uid) and tok == token:
            return rid
    return None


def drop_token(guild: str, uid, row_id: str) -> str | None:
    hit = TOKENS.pop((guild, str(uid), row_id), None)
    return hit[0] if hit else None


def bot_words(row: dict) -> str:
    """What the bot said in a row, as plain lines for the conversation block."""
    if row.get("kind") == "preview":
        lines = [row.get("reply") or "", *(row.get("describe") or []), *(row.get("refused") or [])]
        state = row.get("state")
        if state == "applied":
            lines.append("Applied.")
        elif state in ("cancelled", "expired"):
            lines.append("Not applied.")
        return "\n".join(x for x in lines if x)
    return row.get("text") or ""


def exchanges(reg, uid) -> list:
    """The last exchanges (a message and the bot's row after it) as conversation.Exchange, for context_block."""
    items, req = [], None
    for r in thread(reg, uid, limit=4 * conversation.N + 4):
        if r.get("who") == "me":
            req = r.get("text") or ""
        elif req is not None:
            items.append({"request": req, "reply": bot_words(r), "questions": r.get("questions") or []})
            req = None
    return conversation.exchanges_from_client(items, int(uid))


def context(reg, uid) -> str:
    return conversation.context_block(exchanges(reg, uid))
