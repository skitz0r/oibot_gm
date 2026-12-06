"""A member's holdings (spec 2026-12-05-holdings-design.md), PURE: the strict body the browser posts after reading the
member's TradeSkillMaster file (numbers only — no name, realm or account), what they paid for what they hold, and the
rows and totals priced from the guild's price table (discord_auctions.price_of). Nothing here reads a file, the network
or a model, and nothing logs a count, an id or a uid."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

from . import discord_auctions, prices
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
BAD_BODY = "The site couldn't read those holdings. Read your TSM file again from the Prices page."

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


def paid(buys: Iterable[Buy], held: int) -> tuple[int, int] | None:
    """(bought, paid each) for `held` units: the newest purchases first, a part-used last one counting only the units
    needed; paid each = the copper for those units ÷ bought, rounded. Older purchases were sold or used. None = no buys."""
    w = _walk(buys, held)
    return None if w is None else (w[0], round(w[1] / w[0]))


def cut(reg) -> float:
    """The auction house's share of a sale (game data: integrations.yaml `auctions.cut`), else DEFAULT_CUT."""
    a = reg.profile.auctions or {}
    return float(a.get("cut", DEFAULT_CUT))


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
    paid_total: int | None  # copper paid for the bought units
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


def rows(reg, h: Holdings) -> list[Row]:
    """A row per held item, the most worth first, then the rows without a worth by name. While prices don't show
    (prices._shown) a row carries quantities and paid only."""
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
        paid_each = round(paid_total / bought) if w else None
        p = discord_auctions.price_of(reg, it.id) if shown else None
        low = p.low if p else None
        worth = it.qty * low if low is not None else None
        gain = pct = None
        if low is not None and paid_total:
            gain = round(bought * low * share) - paid_total
            pct = round(100 * gain / paid_total)
        out.append(Row(id=it.id, name=named.get(it.id) or prices.UNNAMED, qty=it.qty, bags=it.bags, bank=it.bank, mail=it.mail,
                       auctions=it.auctions, bought=bought, paid_each=paid_each, paid_total=paid_total, low=low,
                       listed=p.qty if p else 0, worth=worth, gain=gain, pct=pct))
    out.sort(key=lambda r: (r.worth is None, -(r.worth or 0), r.name, r.id))
    return out


def totals(reg, h: Holdings, rs: list[Row]) -> Totals:
    """Net worth = gold + the rows' worth (None while prices are hidden); the return summed over the rows that have one,
    its percent over what those rows cost."""
    items = sum(r.worth or 0 for r in rs) if prices._shown(reg) else None
    gained = [r for r in rs if r.gain is not None]
    gain = sum(r.gain for r in gained) if gained else None
    cost = sum(r.paid_total for r in gained)
    pct = round(100 * gain / cost) if gained and cost else None
    return Totals(gold=h.gold, characters=h.characters, items=items, net=None if items is None else h.gold + items,
                  gain=gain, pct=pct)
