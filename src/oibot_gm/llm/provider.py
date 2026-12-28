"""Provider boundary: `complete(system, user, schema) -> schema instance`.

Everything above this line is provider-neutral. Only the Anthropic adapter
exists today; the routing table maps workloads to models so a cheaper model
can be substituted per workload without touching callers."""
from __future__ import annotations

import contextlib
import contextvars
import copy
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

def unfence(text, *tags: str) -> str:
    """THE fence neutraliser (member text is data): text that goes inside a delimited block of a prompt — `<data>`,
    `<member-text>`, distil's `<policy>` / `<rules>` / `<precedents>` — can neither open nor close any of `tags`:
    '<data' and '</data' become '‹data' and '‹/data' (whitespace inside the tag too). configops.data_row, help's
    member-text blocks and loot/distil all go through it."""
    text = str(text or "")
    if not tags:
        return text
    pat = "|".join(re.escape(t) for t in tags)
    return re.sub(rf"<\s*(/?)\s*({pat})", lambda m: "‹" + m.group(1) + m.group(2), text, flags=re.I)


# workload -> (model, effort). Overridable via OIBOT_MODEL_<WORKLOAD>.
ROUTES: dict[str, tuple[str, str]] = {
    "loot_recommend": ("claude-opus-5", "high"),
    "roster_explain": ("claude-sonnet-5-6", "medium"),
    "roster_change": ("claude-opus-5", "medium"),   # NL request -> structured ops
    "loot_feedback": ("claude-opus-5", "medium"),   # NL feedback on a distribution (compact digest)
    "policy_compile": ("claude-opus-5", "high"),    # prose policy -> rules/constraints (rare, must be right)
    "config_change": ("claude-sonnet-5-6", "medium"), # plain-text config -> typed ops (cheap, confirmed by a human)
    "help": ("claude-sonnet-5-6", "low"),             # "how does X work?" from the manual + live state (cached prefix)
    "tier_draft": ("claude-sonnet-5-6", "medium"),    # Loot › Items "Draft with Claude": a tier proposal an officer confirms per item
    "distil": ("claude-sonnet-5-6", "medium"),        # Loot › Precedents "Distil": ≤5 policy sentences drafted from precedents; officers pick
}

# $ per million tokens: (input, output, cache read, cache write)
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5": (5.0, 25.0, 0.5, 6.25),
    "claude-sonnet-5": (2.0, 10.0, 0.2, 2.5),
    "claude-haiku-4-5": (1.0, 5.0, 0.1, 1.25),
    "claude-sonnet-5-5": (2.0, 10.0, 0.1, 2.5),  # cache reads cheaper than claude-sonnet-5's
    "claude-sonnet-5-6": (2.0, 10.0, 0.1, 2.5),
    # TypeSafe's decisions API (llm/decisions.py, design §5.59): input only, output free; "jev" = the family fallback
    "jev-latest": (0.042, 0.0, 0.0, 0.0),
    "jev": (0.042, 0.0, 0.0, 0.0),
}


# A workload's share of the monthly budget when OIBOT_BUDGET_USD_<WORKLOAD> doesn't set its own cap: questions and
# plain-text parsing are open to many people, so a flood of them can't spend the money loot night needs.
SHARES: dict[str, float] = {"help": 0.5, "config_change": 0.5, "listen": 0.2, "memory": 0.1}  # listen: the decisions on listened channels (§5.59); memory: the relevance judge on @mention / DM / site answers (§5.61)

log = logging.getLogger(__name__)

# D45: ONE shared monthly cap, spend shown PER GUILD. The guild a call is for travels in a context variable (asyncio and
# asyncio.to_thread copy it), set by the surfaces that know it (help answers, plain-text parsing, policy compiles); a
# call made outside any guild's context is recorded with guild "" (unattributed).
CURRENT_GUILD: contextvars.ContextVar[str] = contextvars.ContextVar("oibot_llm_guild", default="")


@contextlib.contextmanager
def for_guild(key: str | None):
    """`with for_guild(reg.key): provider.complete(...)` — the usage row is that guild's (nesting restores the outer one)."""
    token = CURRENT_GUILD.set(key or "")
    try:
        yield
    finally:
        CURRENT_GUILD.reset(token)


def model_id(model: str) -> str:
    """THE model id normaliser (price_of and forced_tool_ok read it): a platform prefix ('us.anthropic.'), a bracketed
    option ('[1m]'), an '@' version, a dated snapshot ('-20251001') and a Bedrock version ('-v1:0') come off, so
    'us.anthropic.claude-opus-5-5-20261001-v1:0[1m]' reads as 'claude-opus-5-5'. Any other id is returned as is."""
    m = model.strip()
    if "claude-" in m:
        m = "claude-" + m.split("claude-", 1)[1]
    m = re.sub(r"\[[^\]]*\]$", "", m)
    m = m.split("@", 1)[0]
    m = re.sub(r"-v\d+(:\d+)?$", "", m)
    return re.sub(r"-\d{8}$", "", m)


def price_of(model: str) -> tuple[float, float, float, float]:
    """Exact id (after model_id), else the model's family (claude-opus-5-5 → claude-opus-5); an unknown family is
    priced like the dearest one and logged, so the cap errs towards stopping early rather than overspending."""
    if model in PRICES:
        return PRICES[model]
    model = model_id(model)
    if model in PRICES:
        return PRICES[model]
    family = next((k for k in sorted(PRICES, key=len, reverse=True) if model.startswith(k.rsplit("-", 1)[0] + "-")), None)
    if family:
        return PRICES[family]
    log.warning("no price for model %s; counting it at the dearest known rate", model)
    return max(PRICES.values())


class BudgetExceeded(RuntimeError):
    pass


class Refused(RuntimeError):
    """complete / converse: the model declined the request (stop_reason "refusal"). `category` = the API's stop_details category
    when it gave one (e.g. "cyber"), else None — for logs and code, never for a person to read."""

    def __init__(self, category: str | None = None):
        super().__init__("the model refused the request")
        self.category = category


class CutShort(RuntimeError):
    """complete / converse: the response hit max_tokens — a tool input or a sentence may be cut off, so nothing in it is used."""

    def __init__(self) -> None:
        super().__init__("the model's response was cut off at max_tokens")


class SchemaMissed(RuntimeError):
    """complete / converse: the response never matched its schema (stop_reason "schema_enforcement_failed", Sonnet 5.6 and
    Opus 5.6). Its JSON or tool call may be half written, so nothing in it is used."""

    def __init__(self) -> None:
        super().__init__("the model's response never matched its schema")


def _stopped(resp) -> None:
    """Raise what an unusable response stands for, before anything in it is read; the caller has written its usage row."""
    if resp.stop_reason == "refusal":
        details = getattr(resp, "stop_details", None)
        raise Refused(getattr(details, "category", None) if details is not None else None)
    if resp.stop_reason == "max_tokens":
        raise CutShort()
    if resp.stop_reason == "schema_enforcement_failed":
        raise SchemaMissed()


MAX_TOKENS = 16_000  # one response's ceiling, thinking included (it counts even when it isn't returned)


# Models that answer a forced tool_choice ({"type": "tool"} / {"type": "any"}) with a 400: converse asks them with
# {"type": "auto"} and the prompt names the tool instead.
NO_FORCED_TOOL: frozenset[str] = frozenset({"claude-fable-5-1", "claude-fable-5-2", "claude-mythos-5-1", "claude-mythos-5-2", "claude-opus-5-5", "claude-opus-5-6",
                                      "claude-sonnet-5-5", "claude-sonnet-5-6"})


def forced_tool_ok(model: str) -> bool:
    """Whether the model takes a forced tool_choice: its id read through model_id (so 'claude-opus-5-5[1m]', a dated
    or a platform-prefixed id counts as its model) is not in NO_FORCED_TOOL."""
    return model_id(model) not in NO_FORCED_TOOL


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class Turn:
    """One response of a multi-turn tool-use conversation. `content` = every response block as a dict, in order, to
    append back verbatim as the assistant message (thinking blocks and their signatures included); `calls` = the
    tool_use blocks; `text` = the text blocks joined; `usage` = the ledger row written for this request."""
    content: list[dict]
    calls: list[ToolCall]
    text: str
    stop_reason: str
    usage: dict


class Provider(Protocol):
    name: str

    def complete(self, workload: str, system: str, user: str, schema: type[T]) -> T: ...

    # converse is optional for fakes: callers test hasattr(provider, "converse") before using it.
    def converse(self, workload: str, system: str, tools: list[dict], messages: list[dict], *, force: str | None = None) -> Turn: ...


class AnthropicProvider:
    def __init__(self) -> None:
        import anthropic

        self.client = anthropic.Anthropic()
        self.last_usage: dict[str, int] = {}
        self.name = "claude"
        self.budget_usd = float(os.environ.get("OIBOT_BUDGET_USD", "5"))  # per calendar month (UTC)
        self.ledger = Path(os.environ.get("OIBOT_USAGE_LOG", "out/llm_usage.jsonl"))
        self.log: list[dict] = self._this_month()  # one row per call: workload, model, tokens, cost (survives restarts)

    @staticmethod
    def _month() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def _this_month(self) -> list[dict]:
        """The ledger's rows for the current month: a restart no longer resets the spend."""
        try:
            rows = [json.loads(ln) for ln in self.ledger.read_text().splitlines() if ln.strip()]
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            log.warning("usage ledger unreadable (%s); counting from zero", e)
            return []
        return [r for r in rows if r.get("month") == self._month()]

    def _record(self, row: dict) -> None:
        self.log = [r for r in self.log if r.get("month") == row["month"]] + [row]  # a new month starts from zero
        try:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a") as f:
                f.write(json.dumps(row) + "\n")
        except OSError as e:
            log.warning("usage ledger not written (%s)", e)

    def cap_for(self, workload: str) -> float:
        own = os.environ.get(f"OIBOT_BUDGET_USD_{workload.upper()}")
        return float(own) if own else self.budget_usd * SHARES.get(workload, 1.0)

    def route(self, workload: str) -> tuple[str, str]:
        model, effort = ROUTES[workload]
        return os.environ.get(f"OIBOT_MODEL_{workload.upper()}", model), effort

    @property
    def cost_usd(self) -> float:
        month = self._month()
        return sum(r["cost"] for r in self.log if r.get("month") == month)

    def spent(self, workload: str) -> float:
        month = self._month()
        return sum(r["cost"] for r in self.log if r["workload"] == workload and r.get("month") == month)

    def usage_by_guild(self) -> dict[str, float]:
        """This month's spend per guild key ('' = unattributed: calls made outside a guild's context, and rows from
        before rows carried a guild). The cap stays shared (D45); this is what the Agents page shows the owner."""
        month = self._month()
        out: dict[str, float] = {}
        for r in self.log:
            if r.get("month") == month:
                out[r.get("guild") or ""] = out.get(r.get("guild") or "", 0.0) + float(r.get("cost") or 0.0)
        return out

    def summary(self) -> str:
        by: dict[str, list[dict]] = {}
        for r in self.log:
            by.setdefault(r["workload"], []).append(r)
        parts = [f"{w}: {len(rs)} calls, {sum(r['input']+r['cache_read'] for r in rs)/1000:.0f}K in / {sum(r['output'] for r in rs)/1000:.1f}K out, ${sum(r['cost'] for r in rs):.2f}" for w, rs in by.items()]
        return f"LLM spend this month ${self.cost_usd:.2f} of ${self.budget_usd:.0f} · " + " · ".join(parts) if parts else "no LLM calls this month"

    def _check_budget(self, workload: str) -> None:
        """Before every request: the shared monthly cap, then the workload's share."""
        if self.cost_usd >= self.budget_usd:  # the words a guild's people read: the host raises it, never "set an env var" (§3.5)
            raise BudgetExceeded("The bot's monthly budget for Claude is used up; the host raises it. Slash commands, the sheets and the site keep working.")
        if self.spent(workload) >= self.cap_for(workload):  # the variable is for the host's log, never a guild's reply
            log.warning("LLM workload %s used its share ($%.2f of $%.2f); the host raises OIBOT_BUDGET_USD_%s",
                        workload, self.spent(workload), self.cap_for(workload), workload.upper())
            raise BudgetExceeded("This kind of request has used its share of the bot's monthly Claude budget; the host raises it. "
                                 "Slash commands, the sheets and the site keep working.")

    def _usage_row(self, workload: str, model: str, usage) -> dict:
        """The ledger row of one request (its cost included); the caller records it."""
        row = {
            "month": self._month(),
            "guild": CURRENT_GUILD.get(),
            "workload": workload,
            "model": model,
            "input": usage.input_tokens,
            "output": usage.output_tokens,
            "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        }
        pi, po, pr, pw = price_of(model)
        row["cost"] = (row["input"] * pi + row["output"] * po + row["cache_read"] * pr + row["cache_write"] * pw) / 1e6
        return row

    def complete(self, workload: str, system: str, user: str, schema: type[T]) -> T:
        """One request answered as `schema`. A response that missed the schema is asked for once more (the budget checked
        again); every request writes its usage row before Refused, CutShort or SchemaMissed is raised."""
        try:
            return self._complete_once(workload, system, user, schema)
        except SchemaMissed:
            log.warning("LLM workload %s: the response missed its schema; asking once more", workload)
            return self._complete_once(workload, system, user, schema)

    def _complete_once(self, workload: str, system: str, user: str, schema: type[T]) -> T:
        from anthropic import transform_schema

        self._check_budget(workload)
        model, effort = self.route(workload)
        # messages.create, not messages.parse: parse raises on half-written JSON before the stop reason and the usage are seen
        resp = self.client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": transform_schema(schema)}},
            # the system prompt (policy doc etc.) is the stable prefix
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
        )
        row = self._usage_row(workload, model, resp.usage)
        self._record(row)
        self.last_usage = row
        _stopped(resp)
        text = next((b.text for b in reversed(resp.content) if b.type == "text"), None)
        if text is None:
            raise RuntimeError(f"no parsed output (stop_reason={resp.stop_reason})")
        return schema.model_validate_json(text)

    def converse(self, workload: str, system: str, tools: list[dict], messages: list[dict], *, force: str | None = None) -> Turn:
        """One request of a tool-use conversation: the caller owns the loop and the history. Two cache breakpoints:
        the system block (tools render before it, so it caches tools + system) and the last content block of the newest
        user message — set on a copy, so the caller's history never piles up breakpoints. `force` names a tool the
        model must call, sent only to a model that takes a forced tool_choice (else auto). One usage row per request,
        written before a refusal (Refused), a response cut off at max_tokens (CutShort) or one that missed its schema
        (SchemaMissed) is raised."""
        self._check_budget(workload)
        model, effort = self.route(workload)
        choice = {"type": "tool", "name": force} if force and forced_tool_ok(model) else {"type": "auto"}
        resp = self.client.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            tools=tools,
            tool_choice=choice,
            messages=_cache_last_user(messages),
        )
        row = self._usage_row(workload, model, resp.usage)
        self._record(row)
        self.last_usage = row
        _stopped(resp)  # billed all the same: the row above is written first
        content = [b.model_dump(mode="json", exclude_none=True) for b in resp.content]
        calls = [ToolCall(b.id, b.name, dict(b.input or {})) for b in resp.content if b.type == "tool_use"]
        text = "".join(b.text for b in resp.content if b.type == "text")
        return Turn(content=content, calls=calls, text=text, stop_reason=resp.stop_reason, usage=row)


def _cache_last_user(messages: list[dict]) -> list[dict]:
    """The messages with a cache breakpoint on the last content block of the newest user message — a copy of that
    message only (a string content becomes one text block); every other message is passed as is."""
    out = list(messages)
    for i in range(len(out) - 1, -1, -1):
        if out[i].get("role") != "user":
            continue
        msg = copy.deepcopy(out[i])
        if isinstance(msg.get("content"), str):
            msg["content"] = [{"type": "text", "text": msg["content"]}]
        last = msg["content"][-1] if msg.get("content") else None
        # an empty text block can't carry a breakpoint (the API refuses it): no breakpoint then
        if last is not None and not (last.get("type") == "text" and not last.get("text")):
            last["cache_control"] = {"type": "ephemeral"}
        out[i] = msg
        break
    return out


def get_provider(disabled: bool = False) -> Provider | None:
    if disabled:
        return None
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return None
    return AnthropicProvider()
