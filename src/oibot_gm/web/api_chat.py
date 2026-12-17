"""The Bot page (design §5.51b): an officer's one kept conversation with the bot (bot_chat.py holds the rows).

- `GET /api/chat` → `{rows}`: the thread, oldest first; a pending preview this process still holds carries
  `token_ok: true` and `expires_in`, one it no longer holds reads `state: "expired"`.
- `POST /api/chat {text}` → `{rows}` after the exchange: the message is kept, then the help answer (ask_core) answers
  it, or, for a request to act, the plain-text preview (the same lines and refusals as `/gm change` and the Tell the
  bot box) is kept as a `preview` row. The model reads the last exchanges from the kept thread, not from the browser.
- `POST /api/chat/apply {id}` → `{rows, result}`: applies that preview's ops (never a re-parse); a token that is gone
  marks the row expired and answers 409 with the sentence the page shows.
- `POST /api/chat/cancel {id}` → `{rows}`: the preview is set aside and its token dropped.
- `POST /api/chat/again {id}` → `{rows}`: a stale preview is read again from its message, as a new preview row.

Every write (a git commit) goes through asyncio.to_thread: the loop is the Discord client's. Officers only, like the box (never on the Me page — owner decision D40)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .. import bot_chat

GONE = "This preview is no longer held. Preview the change again to apply it."


def install_chat_api(app: FastAPI, bot, *, who, body, ask) -> None:
    def rows_for(v) -> list[dict]:
        out = []
        for r in bot_chat.thread(v.reg, v.uid):
            r = {k: x for k, x in r.items() if k != "token"}
            if r.get("kind") == "preview" and r.get("state") == "pending":
                held = bot_chat.token_for(v.reg.key, v.uid, r["id"])
                if held:
                    r.update(token_ok=True, expires_in=held[1])
                else:
                    r["state"] = "expired"
            out.append(r)
        return out

    async def preview(v, text: str, convo: str):
        fn = getattr(app.state, "text_preview", None)
        p = await fn(v, {"text": text, "_convo": convo})
        if isinstance(p, JSONResponse):
            err = json.loads(p.body or b"{}").get("error") or "The bot couldn't read your message."
            await asyncio.to_thread(bot_chat.add, v.reg, v.uid, "bot", "error", err)
            return
        has_token = bool(p.get("token"))
        row = await asyncio.to_thread(bot_chat.add, v.reg, v.uid, "bot", "preview", reply=p.get("reply") or "", questions=p.get("questions") or [],
                           describe=p.get("describe") or [], refused=p.get("refused") or [], described=p.get("described"),
                           warn=bool((p.get("described") or {}).get("warn")) or None, state="pending" if has_token else "none",
                           count=len([ln for ln in (p.get("described") or {}).get("lines", []) if not ln.get("error")]) if p.get("described") else len(p.get("ops") or []))
        if has_token:
            bot_chat.remember_token(v.reg.key, v.uid, row["id"], p["token"], p.get("expires_in") or 600)

    def message_before(v, row_id: str) -> str:
        text = ""
        for r in bot_chat.thread(v.reg, v.uid, limit=10_000):
            if r.get("id") == row_id:
                return text
            if r.get("who") == "me":
                text = r.get("text") or ""
        return ""

    @app.get("/api/chat")
    async def chat_get(request: Request):
        v = await who(request, officer=True)
        return {"rows": rows_for(v)}

    @app.post("/api/chat")
    async def chat_send(request: Request):
        v, d = await body(request, officer=True)
        text = str(d.get("text") or "").strip()
        if not text:
            return JSONResponse({"error": "Type a message first."}, status_code=400)
        if len(text) > 1500:
            return JSONResponse({"error": f"Your message has {len(text)} characters. A message holds 1500."}, status_code=400)
        convo = bot_chat.context(v.reg, v.uid)  # before this message is kept: the block holds what it follows
        await asyncio.to_thread(bot_chat.add, v.reg, v.uid, "me", "message", text)
        r = await ask(v, text, convo)
        if isinstance(r, JSONResponse):
            await asyncio.to_thread(bot_chat.add, v.reg, v.uid, "bot", "error", json.loads(r.body or b"{}").get("error") or "The bot couldn't answer.")
        elif r.get("act"):
            await preview(v, text, convo)
        else:
            await asyncio.to_thread(bot_chat.add, v.reg, v.uid, "bot", "answer", r.get("answer") or r.get("message") or "The bot found no answer to your message.")
        return {"rows": rows_for(v)}

    @app.post("/api/chat/apply")
    async def chat_apply(request: Request):
        v, d = await body(request, officer=True)
        rid = str(d.get("id") or "")
        held = bot_chat.token_for(v.reg.key, v.uid, rid)
        res = await app.state.apply_text_token(v, held[0]) if held else None
        bot_chat.drop_token(v.reg.key, v.uid, rid)
        if res is None:
            await asyncio.to_thread(bot_chat.update, v.reg, v.uid, rid, state="expired")
            return JSONResponse({"error": GONE, "rows": rows_for(v)}, status_code=409)
        applied, refused = list(res.get("applied") or []), list(res.get("refused") or [])
        bits = [f"{len(applied)} saved" if applied else "", f"{len(refused)} refused" if refused else ""]
        summary = ", ".join(b for b in bits if b) or "Nothing changed."
        await asyncio.to_thread(bot_chat.update, v.reg, v.uid, rid, state="applied", applied=applied, refused_after=refused, summary=summary,
                        applied_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return {"rows": rows_for(v), "result": {"applied": applied, "refused": refused, "summary": summary}}

    @app.post("/api/chat/cancel")
    async def chat_cancel(request: Request):
        v, d = await body(request, officer=True)
        rid = str(d.get("id") or "")
        tok = bot_chat.drop_token(v.reg.key, v.uid, rid)
        if tok:
            getattr(app.state, "ops_previews", {}).pop(tok, None)
        await asyncio.to_thread(bot_chat.update, v.reg, v.uid, rid, state="cancelled")
        return {"rows": rows_for(v)}

    @app.post("/api/chat/again")
    async def chat_again(request: Request):
        v, d = await body(request, officer=True)
        rid = str(d.get("id") or "")
        text = message_before(v, rid)
        if not text:
            return JSONResponse({"error": "The message for this preview is no longer in the conversation."}, status_code=404)
        tok = bot_chat.drop_token(v.reg.key, v.uid, rid)
        if tok:
            getattr(app.state, "ops_previews", {}).pop(tok, None)
        await asyncio.to_thread(bot_chat.update, v.reg, v.uid, rid, state="expired")
        await preview(v, text, bot_chat.context(v.reg, v.uid))
        return {"rows": rows_for(v)}
