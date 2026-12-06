"""A member's holdings (spec 2026-12-05-holdings-design.md): the strict body the browser posts after reading the
member's TradeSkillMaster file (numbers only — no name, realm or account), what they paid for what they hold, the rows
and totals priced from the guild's price table (discord_auctions.price_of), and the one file per member that keeps the
last read (out/holdings/<guild key>/<uid>.json, owner-only). Nothing here reads the network or a model, and nothing
logs, prints or writes to an ops line a count, an id, gold or a uid."""
from __future__ import annotations

import json
import math
import os
import tempfile
import threading
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import discord_auctions, prices
from .auctions import money
from .registry import RegistryError

DEFAULT_CUT = 0.05  # the auction house's share of a sale when the profile names none (integrations.yaml `auctions.cut`)
MAX_BODY = 1_000_000  # bytes of JSON a read may post (the route checks it)
MAX_ITEMS = 5_000
MAX_BUYS = 20_000
MAX_ID = 10_000_000
MAX_QTY = 10_000_000
MAX_COPPER = 10**12
MAX_CHARACTERS = 200
MAX_AT = 2**33  # epoch seconds: a purchase time past this is not a real one
WORTH_STEPS = (10_000, 100_000, 500_000)  # copper: the page's "worth at least" choices after Any worth
BAD_BODY = "The site couldn't read those holdings. Read your TSM file again from the Prices page."
READ_EVERY = 60  # seconds between reads per member: any attempt, accepted or refused (attempt)
TOO_SOON = "Your TSM file was tried less than a minute ago. Try again in a minute."
# what a holdings route says when something unexpected breaks (never the exception's text; the read reaches no log or DM)
NOT_KEPT = "Something went wrong and this read of your TSM file was not kept. Your holdings are as they were before."
KEPT_NOT_SHOWN = "Your TSM file was read and kept. Your holdings can't be shown right now."
NOT_SHOWN = "Something went wrong and your holdings can't be shown right now. Nothing was changed."
NOT_REMOVED = "Something went wrong and your holdings were not removed. They are kept as they were."
REMOVED_NOT_SHOWN = "Your holdings were removed. The page can't show the change right now."
EMPTY = "No TSM file has been read yet. Drop TradeSkillMaster.lua here to list what you hold."
REMOVED = "Your holdings were removed."
REGISTER_FIRST = "Register first with /register to keep your holdings."
OWN_HOLDINGS = "A member's holdings are their own."  # every holdings route refuses an MCP caller, as the watch list does

_KEYS = {"v", "gold", "characters", "items", "buys"}
_PLACES = ("bags", "bank", "mail", "auctions")
_ITEM_KEYS = {"id", *_PLACES}
_BUY_KEYS = {"id", "qty", "price", "at"}


@dataclass(frozen=True)
class Held:
    id: int
    bags: int
    bank: int
    mail: int
    auctions: int

    @property
    def qty(self) -> int:
        return self.bags + self.bank + self.mail + self.auctions


@dataclass(frozen=True)
class Buy:
    id: int
    qty: int
    price: int  # copper for one
    at: int  # epoch seconds


@dataclass(frozen=True)
class Holdings:
    gold: int  # copper, summed over the member's characters
    characters: int
    items: tuple[Held, ...]
    buys: tuple[Buy, ...]  # only for ids in `items`
    read_at: float  # when the server accepted the read


def _num(v: object, low: int, high: int) -> int:
    if type(v) is not int or not low <= v <= high:  # a bool is not a number here
        raise RegistryError(BAD_BODY)
    return v


def _obj(v: object, keys: set[str]) -> dict:
    if not isinstance(v, dict) or set(v) != keys:
        raise RegistryError(BAD_BODY)
    return v


def _list(v: object, cap: int) -> list:
    if not isinstance(v, list) or len(v) > cap:
        raise RegistryError(BAD_BODY)
    return v


def parse(d: object, *, read_at: float) -> Holdings:
    """The body version 1, strictly: exactly its keys, whole non-negative numbers within their ceilings, ids unique.
    Anything else → RegistryError(BAD_BODY), which never echoes the input. Buys for ids not held are dropped."""
    d = _obj(d, _KEYS)
    if type(d["v"]) is not int or d["v"] != 1:
        raise RegistryError(BAD_BODY)
    gold = _num(d["gold"], 0, MAX_COPPER)
    characters = _num(d["characters"], 0, MAX_CHARACTERS)
    items: list[Held] = []
    for raw in _list(d["items"], MAX_ITEMS):
        it = _obj(raw, _ITEM_KEYS)
        held = Held(_num(it["id"], 1, MAX_ID), *(_num(it[p], 0, MAX_QTY) for p in _PLACES))
        if held.qty < 1:
            raise RegistryError(BAD_BODY)
        items.append(held)
    ids = {h.id for h in items}
    if len(ids) != len(items):
        raise RegistryError(BAD_BODY)
    buys: list[Buy] = []
    for raw in _list(d["buys"], MAX_BUYS):
        b = _obj(raw, _BUY_KEYS)
        buy = Buy(_num(b["id"], 1, MAX_ID), _num(b["qty"], 1, MAX_QTY), _num(b["price"], 0, MAX_COPPER), _num(b["at"], 0, MAX_AT))
        if buy.id in ids:
            buys.append(buy)
    return Holdings(gold=gold, characters=characters, items=tuple(items), buys=tuple(buys), read_at=float(read_at))


def as_json(h: Holdings) -> dict:
    """The stored form: the body as accepted plus when it arrived; parse(stored["body"], read_at=stored["read_at"]) == h."""
    return {"body": {"v": 1, "gold": h.gold, "characters": h.characters,
                     "items": [asdict(i) for i in h.items], "buys": [asdict(b) for b in h.buys]},
            "read_at": h.read_at}


def _walk(buys: Iterable[Buy], held: int) -> tuple[int, int] | None:
    """(units covered, copper paid for them), newest purchase first, until `held` units are covered; None = no buys."""
    bought = copper = 0
    seen = False
    for b in sorted(buys, key=lambda b: b.at, reverse=True):
        seen = True
        if bought >= held:
            break
        n = min(b.qty, held - bought)
        bought += n
        copper += n * b.price
    return (bought, copper) if seen and bought else None


def paid_each(bought: int, copper: int) -> int:
    """THE paid-each rule: the copper paid for the bought units ÷ how many, rounded to a copper."""
    return round(copper / bought)


def paid(buys: Iterable[Buy], held: int) -> tuple[int, int] | None:
    """(bought, paid each) for `held` units: the newest purchases first, a part-used last one counting only the units
    needed (paid_each). Older purchases were sold or used. None = no buys."""
    w = _walk(buys, held)
    return None if w is None else (w[0], paid_each(*w))


def cut(reg) -> float:
    """The auction house's share of a sale (game data: integrations.yaml `auctions.cut`), else DEFAULT_CUT."""
    a = reg.profile.auctions or {}
    v = a.get("cut", DEFAULT_CUT)
    if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v < 1:  # a bool or a string is not a share
        return DEFAULT_CUT
    return float(v)


@dataclass(frozen=True)
class Row:
    id: int
    name: str
    qty: int
    bags: int
    bank: int
    mail: int
    auctions: int
    bought: int  # units covered by purchases (≤ qty); 0 = none on record
    paid_each: int | None
    paid_total: int | None  # copper paid for the bought units; None with none on record or a total of 0
    low: int | None  # the lowest price listed; None = none listed or prices hidden
    listed: int
    worth: int | None  # qty × low, before the cut
    gain: int | None  # bought units sold at low after the cut, less what they cost
    pct: int | None


@dataclass(frozen=True)
class Totals:
    gold: int
    characters: int
    items: int | None  # the rows' worth summed; None while prices are hidden
    net: int | None  # gold + items
    gain: int | None  # None when no row has one
    pct: int | None


def only(h: Holdings, ids: Iterable[int]) -> Holdings:
    """The read cut down to the held items among `ids` and their buys (a watch list prices only what it shows)."""
    keep = set(ids)
    return Holdings(gold=h.gold, characters=h.characters, items=tuple(i for i in h.items if i.id in keep),
                    buys=tuple(b for b in h.buys if b.id in keep), read_at=h.read_at)


def view(reg, h: Holdings) -> tuple[list[Row], Totals]:
    """The rows and their totals from ONE read of whether prices show, so the two never disagree (what a route calls)."""
    shown = prices._shown(reg)
    rs = rows(reg, h, shown=shown)
    return rs, totals(reg, h, rs, shown=shown)


def rows(reg, h: Holdings, *, shown: bool | None = None) -> list[Row]:
    """A row per held item, the most worth first, then the rows without a worth by name. While prices don't show
    (`shown`, else prices._shown) a row carries quantities and paid only."""
    if shown is None:
        shown = prices._shown(reg)
    named = prices.names(reg)
    share = 1 - cut(reg)
    by_id: dict[int, list[Buy]] = {}
    for b in h.buys:
        by_id.setdefault(b.id, []).append(b)
    out: list[Row] = []
    for it in h.items:
        w = _walk(by_id.get(it.id, ()), it.qty)
        bought, paid_total = w if w else (0, None)
        if not paid_total:  # nothing bought, or bought for nothing: no paid figure (a dash, as the return is)
            paid_total = None
        each = paid_each(bought, paid_total) if paid_total else None
        p = discord_auctions.price_of(reg, it.id) if shown else None
        low = p.low if p else None
        worth = it.qty * low if low is not None else None
        gain = pct = None
        if low is not None and paid_total:
            gain = round(bought * low * share) - paid_total
            pct = round(100 * gain / paid_total)
        out.append(Row(id=it.id, name=named.get(it.id) or prices.UNNAMED, qty=it.qty, bags=it.bags, bank=it.bank, mail=it.mail,
                       auctions=it.auctions, bought=bought, paid_each=each, paid_total=paid_total, low=low,
                       listed=p.qty if p else 0, worth=worth, gain=gain, pct=pct))
    out.sort(key=lambda r: (r.worth is None, -(r.worth or 0), r.name, r.id))
    return out


def totals(reg, h: Holdings, rs: list[Row], *, shown: bool | None = None) -> Totals:
    """Net worth = gold + the rows' worth (None while prices are hidden: `shown`, else prices._shown — pass the value the
    rows were made with, or call view); the return summed over the rows that have one, its percent over what those cost."""
    if shown is None:
        shown = prices._shown(reg)
    items = sum(r.worth or 0 for r in rs) if shown else None
    gained = [r for r in rs if r.gain is not None]
    gain = sum(r.gain for r in gained) if gained else None
    cost = sum(r.paid_total for r in gained)
    pct = round(100 * gain / cost) if gained and cost else None
    return Totals(gold=h.gold, characters=h.characters, items=items, net=None if items is None else h.gold + items,
                  gain=gain, pct=pct)


# ------------------------------------------------------------------ the words a page prints


def read_message(n: int) -> str:
    """What an accepted read says: how many held items the file listed."""
    if n == 0:
        return "Read no items from your TSM file."
    return f"Read {n} item{'' if n == 1 else 's'} from your TSM file."


def read_words(reg, h: Holdings) -> str:
    """When the kept read arrived, on the Clock rule's formatter: 'TSM file read Sat 5 Dec 3:25 PM'."""
    return "TSM file read " + reg.local12(datetime.fromtimestamp(h.read_at, tz=timezone.utc))


def heading(reg) -> str:
    """The return column's heading with the game's cut: 'Return after the 5% cut' (no trailing '.0')."""
    return f"Return after the {round(cut(reg) * 100, 2):g}% cut"


def worth_steps() -> list[dict]:
    """The page's choices for hiding rows worth little: [{min (copper), label}], Any worth first, then WORTH_STEPS."""
    return [{"min": 0, "label": "Any worth"}] + [{"min": c, "label": f"{money(c)} or more"} for c in WORTH_STEPS]


def signed_money(copper: int) -> str:
    """A return in money words: '+42s 50c' / '−26g 90s 4c' (U+2212) / '0c'."""
    return f"{'+' if copper > 0 else '−' if copper < 0 else ''}{money(abs(copper))}"


def pct_words(pct: int) -> str:
    """A return's percent: '+42%' / '−22%' / '0%' (the watch list's change words)."""
    return prices._change_words(pct)


# ------------------------------------------------------------------ the kept file (one per member per guild)

_LOCK = threading.Lock()
_LAST: dict[tuple[str, int], float] = {}  # (guild key, uid) → monotonic time of the last read attempted; tests clear it
_HELD: dict[Path, tuple[tuple[int, int], dict[str, frozenset[int]]]] = {}  # folder → ((mtime_ns, files), version → ids held)
_STRANDED = 60  # seconds: a temp file older than this is no save in progress


def reset() -> None:
    """Forget the in-process rate limit and the held-id cache (tests)."""
    with _LOCK:
        _LAST.clear()
        _HELD.clear()


def folder(reg) -> Path:
    """out/holdings/<guild key>: beside out/auctions, read at call time (tests point discord_auctions.OUT elsewhere)."""
    return discord_auctions.OUT.parent / "holdings" / reg.key


def _path(reg, uid: int) -> Path:
    return folder(reg) / f"{int(uid)}.json"


def save(reg, uid: int, h: Holdings) -> None:
    """Keep the member's read, replacing the last one whole (a unique temp name, owner-only, then a rename). The one
    read a minute is attempt's, checked before the body is read. BLOCKS: call it off the loop."""
    text = json.dumps({**as_json(h), "version": reg.profile.name}, separators=(",", ":"))  # the version: held_ids_for_version
    with _LOCK:
        path = _path(reg, uid)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(path.parent, 0o700)
        fd, tmp = tempfile.mkstemp(prefix=".holdings-", suffix=".tmp", dir=path.parent)  # mkstemp opens it 0o600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def attempt(reg, uid: int) -> None:
    """A read is being attempted: inside READ_EVERY seconds of the member's last attempt, accepted or refused →
    RegistryError(TOO_SOON); else the attempt is stamped. The route calls it before reading the body; only
    remove(forget_limit=True) forgets it."""
    key = (reg.key, int(uid))
    with _LOCK:
        last = _LAST.get(key)
        stamp = time.monotonic()
        if last is not None and stamp - last < READ_EVERY:
            raise RegistryError(TOO_SOON)
        _LAST[key] = stamp


def load(reg, uid: int) -> Holdings | None:
    """The member's kept read; None when there is none or the file can't be read back (a damaged or older file). The
    stored `version` is not part of it."""
    try:
        stored = json.loads(_path(reg, uid).read_text(encoding="utf-8"))
        return parse(stored["body"], read_at=float(stored["read_at"]))
    except Exception:  # noqa: BLE001 — nothing kept, or nothing usable: the member reads their file again (logs nothing)
        return None


def remove(reg, uid: int, *, forget_limit: bool = False) -> bool:
    """Delete the member's kept read (Remove my holdings, leaving the server, the record removed); temp files a failed
    save stranded over a minute ago go too. The one read a minute stays — Remove then Read is no way around it — unless
    `forget_limit` (the registry's hooks: the member left, or their record went). False = none kept."""
    d = folder(reg)
    with _LOCK:
        if forget_limit:
            _LAST.pop((reg.key, int(uid)), None)
        try:
            for t in d.glob(".holdings-*.tmp"):
                if time.time() - t.stat().st_mtime > _STRANDED:
                    t.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            _path(reg, uid).unlink()
            return True
        except FileNotFoundError:
            return False


def _ids_by_version(d: Path) -> dict[str, frozenset[int]]:
    """version → every whole item id the folder's kept files hold, read lightly (json, then body.items[*].id; no parse).
    A file without a version, or unreadable, is skipped. Cached until the folder changes (a save or a remove renames or
    unlinks)."""
    try:
        st = d.stat()
        files = sorted(d.glob("*.json"))
    except OSError:
        return {}
    stamp = (st.st_mtime_ns, len(files))
    with _LOCK:
        hit = _HELD.get(d)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    got: dict[str, set[int]] = {}
    for p in files:
        try:
            stored = json.loads(p.read_text(encoding="utf-8"))
            version = stored["version"]
            items = stored["body"]["items"]
            if not isinstance(version, str) or not isinstance(items, list):
                continue
            got.setdefault(version, set()).update(
                it["id"] for it in items if isinstance(it, dict) and type(it.get("id")) is int)
        except Exception:  # noqa: BLE001 — a damaged file names nothing (logs nothing)
            continue
    out = {v: frozenset(ids) for v, ids in got.items()}
    with _LOCK:
        _HELD[d] = (stamp, out)
    return out


def held_ids_for_version(version: str) -> set[int]:
    """Every item id any member of any guild of this game version holds (the hourly name read, once per version, asks
    Blizzard for those nothing names; only ids leave, never who holds them)."""
    root = discord_auctions.OUT.parent / "holdings"
    try:
        folders = [d for d in root.iterdir() if d.is_dir()]
    except OSError:
        return set()
    out: set[int] = set()
    for d in folders:
        out |= _ids_by_version(d).get(version, frozenset())
    return out
