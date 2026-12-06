// The TradeSkillMaster file reader (spec 2026-12-05-holdings-design.md, "What the TSM file looks like"): finds the few
// keys holdings need in TradeSkillMaster.lua and builds the body POST /api/prices/holdings accepts (holdings.parse).
// Numbers only: no character, world or player name ever reaches the body. Not a Lua parser and never evaluates the
// text — it walks the keys with indexOf. No imports and no DOM, so the worker and `node --test` both load it.

export type HoldingsBody = { v: 1; gold: number; characters: number;
  items: { id: number; bags: number; bank: number; mail: number; auctions: number }[];
  buys: { id: number; qty: number; price: number; at: number }[] };
export type TsmRead = { ok: true; worlds: string[] } | { ok: false; error: string };
export const NOT_TSM = "That file isn't a TradeSkillMaster file. Pick TradeSkillMaster.lua from the game's SavedVariables folder.";

// holdings.py's ceilings: a body past them is refused whole, so the reader stays inside them.
const MAX_ITEMS = 5_000;
const MAX_BUYS = 20_000;
const MAX_ID = 10_000_000;
const MAX_QTY = 10_000_000;
const MAX_COPPER = 10 ** 12;
const MAX_CHARACTERS = 200;
const MAX_AT = 2 ** 33;

const MARK = "@internalData@";
const PLACES = ["bagQuantity", "bankQuantity", "mailQuantity", "auctionQuantity"];
const SOURCES = new Set(["Auction", "Vendor"]);
const KEY_SPAN = 512; // a key is short; `["` further back than this is not its start

type Buy = { id: number; qty: number; price: number; at: number };
type World = { chars: Set<string>; money: Map<string, number>; items: Map<number, number[]>; buys: Buy[] };
type Scan = Map<string, World>;

const DIGITS = /^\d+$/;

function whole(s: string, max: number): number | null {
  if (!DIGITS.test(s)) return null;
  const n = Number(s);
  return n <= max ? n : null;
}

/** `i:<digits>` and any longer form (`i:123:456`) → 123; anything else (a pet, `i:x`) → null. */
function itemId(s: string): number | null {
  if (!s.startsWith("i:")) return null;
  let end = 2;
  while (end < s.length && s.charCodeAt(end) >= 48 && s.charCodeAt(end) <= 57) end++;
  if (end === 2 || (end < s.length && s[end] !== ":")) return null;
  const n = Number(s.slice(2, end));
  return n >= 1 && n <= MAX_ID ? n : null;
}

function world(scan: Scan, name: string): World {
  let w = scan.get(name);
  if (!w) scan.set(name, (w = { chars: new Set(), money: new Map(), items: new Map(), buys: [] }));
  return w;
}

function skipSpace(text: string, i: number): number {
  while (i < text.length) {
    const c = text.charCodeAt(i);
    if (c !== 32 && c !== 9 && c !== 10 && c !== 13) break;
    i++;
  }
  return i;
}

/** The index of the quote that closes the Lua string whose body starts at `i` (a quote after an odd run of
 * backslashes is escaped), or -1. */
function stringEnd(text: string, i: number): number {
  for (;;) {
    const q = text.indexOf('"', i);
    if (q < 0) return -1;
    let b = q - 1;
    while (b >= i && text.charCodeAt(b) === 92) b--;
    if ((q - 1 - b) % 2 === 0) return q;
    i = q + 1;
  }
}

const ESCAPES: Record<string, string> = { n: "\n", r: "\r", t: "\t", "\n": "\n", "\\": "\\", '"': '"', "'": "'" };
function unescape(raw: string): string {
  if (!raw.includes("\\")) return raw;
  return raw.replace(/\\(\d{1,3}|[\s\S])/g, (_, e: string) =>
    DIGITS.test(e) ? String.fromCharCode(Number(e)) : (ESCAPES[e] ?? e));
}

/** A number value after `=` (up to `,`, `}` or a line end). */
function numberAt(text: string, i: number, max: number): number | null {
  let end = i;
  while (end < text.length && end - i < 24) {
    const c = text[end];
    if (c === "," || c === "}" || c === "\n" || c === "\r" || c === " ") break;
    end++;
  }
  return whole(text.slice(i, end), max);
}

/** A quantity table `{ ["i:1"] = 2, … }` starting at `{`; adds into `items[id][place]`; returns where it ended. */
function readTable(text: string, i: number, items: Map<number, number[]>, place: number): number {
  i++;
  for (;;) {
    i = skipSpace(text, i);
    if (text[i] === ",") { i++; continue; }
    if (i >= text.length || text[i] === "}") return i + 1;
    if (text[i] !== "[" || text[i + 1] !== '"') return i; // not this table's shape: stop here, the scan goes on
    const keyEnd = stringEnd(text, i + 2);
    if (keyEnd < 0 || text[keyEnd + 1] !== "]") return i;
    const key = text.slice(i + 2, keyEnd);
    i = skipSpace(text, keyEnd + 2);
    if (text[i] !== "=") return i;
    i = skipSpace(text, i + 1);
    const n = numberAt(text, i, MAX_QTY);
    if (n === null) return i;
    const id = itemId(key);
    if (id !== null && n > 0) {
      let row = items.get(id);
      if (!row) items.set(id, (row = [0, 0, 0, 0]));
      row[place] = Math.min(MAX_QTY, row[place] + n);
    }
    while (i < text.length && text[i] !== "," && text[i] !== "}" && text[i] !== "\n") i++;
  }
}

/** The purchases CSV: header skipped; a row needs 8 fields, whole quantity, price and time and a source of Auction or
 * Vendor. The two name fields are read past and never kept. */
function readBuys(csv: string, out: Buy[]): void {
  for (const row of csv.split("\n")) {
    if (!row || row.startsWith("itemString,")) continue;
    const f = row.split(",");
    if (f.length !== 8 || !SOURCES.has(f[7].trim())) continue;
    const id = itemId(f[0]);
    const qty = whole(f[2], MAX_QTY);
    const price = whole(f[3], MAX_COPPER);
    const at = whole(f[6], MAX_AT);
    if (id === null || qty === null || qty < 1 || price === null || at === null) continue;
    out.push({ id, qty, price, at });
  }
}

function scan(text: string): Scan {
  const out: Scan = new Map();
  const bought = new Map<string, Buy[]>();
  let from = 0;
  for (;;) {
    const mark = text.indexOf(MARK, from);
    if (mark < 0) break;
    from = mark + MARK.length;
    // the key's start: the nearest `["` before the mark, on the same line, with no quote between
    const lo = Math.max(0, mark - KEY_SPAN);
    const back = text.slice(lo, mark).lastIndexOf('["');
    if (back < 0) continue;
    const open = lo + back;
    const prefix = text.slice(open + 2, mark);
    if (prefix.includes('"') || prefix.includes("\n")) continue;
    const close = text.indexOf('"]', from);
    if (close < 0 || close - from > 64) continue;
    const name = text.slice(from, close);
    if (name.includes("\n")) continue;
    let i = skipSpace(text, close + 2);
    if (text[i] !== "=") continue;
    i = skipSpace(text, i + 1);
    const at = prefix.indexOf("@");
    if (at < 0) continue; // TSM's own version markers (`s@internalData@money`) have no scope part
    const scope = prefix.slice(0, at);
    const rest = prefix.slice(at + 1);
    if (scope === "s") {
      const dash = rest.lastIndexOf(" - ");
      if (dash <= 0 || dash + 3 >= rest.length) continue;
      const place = PLACES.indexOf(name);
      if (place < 0 && name !== "money") continue;
      const char = rest.slice(0, dash);
      const w = world(out, rest.slice(dash + 3));
      w.chars.add(char);
      if (place >= 0) {
        if (text[i] === "{") from = Math.max(from, readTable(text, i, w.items, place));
      } else {
        const n = numberAt(text, i, MAX_COPPER);
        if (n !== null) w.money.set(char, Math.min(MAX_COPPER, (w.money.get(char) ?? 0) + n));
      }
    } else if (scope === "r" && name === "csvBuys" && rest && text[i] === '"') {
      const end = stringEnd(text, i + 1);
      if (end < 0) continue;
      let list = bought.get(rest);
      if (!list) bought.set(rest, (list = []));
      readBuys(unescape(text.slice(i + 1, end)), list);
      from = end + 1;
    }
  }
  // a world counts only through its characters' holdings keys; purchases of a world without one are dropped
  for (const [name, w] of out) w.buys = bought.get(name) ?? [];
  return out;
}

let last: { text: string; scan: Scan } | null = null; // the worker asks for the worlds and then a body of one text
function scanned(text: string): Scan {
  if (last && last.text === text) return last.scan;
  last = { text, scan: scan(text) };
  return last.scan;
}

export function worldsIn(text: string): TsmRead {
  const worlds = [...scanned(text).keys()].sort();
  return worlds.length ? { ok: true, worlds } : { ok: false, error: NOT_TSM };
}

export function bodyFor(text: string, worldName: string): HoldingsBody {
  const w = scanned(text).get(worldName);
  if (!w) return { v: 1, gold: 0, characters: 0, items: [], buys: [] };
  const held = [...w.items].map(([id, [bags, bank, mail, auctions]]) => ({ id, bags, bank, mail, auctions }))
    .filter((r) => r.bags + r.bank + r.mail + r.auctions > 0);
  const total = (r: (typeof held)[number]) => r.bags + r.bank + r.mail + r.auctions;
  held.sort((a, b) => total(b) - total(a) || a.id - b.id);
  const items = held.slice(0, MAX_ITEMS);
  const want = new Map(items.map((r) => [r.id, total(r)]));
  const newest = [...w.buys].sort((a, b) => b.at - a.at);
  const covered = new Map<number, number>();
  const buys: Buy[] = [];
  for (const b of newest) {
    const need = want.get(b.id);
    if (need === undefined) continue;
    const got = covered.get(b.id) ?? 0;
    if (got >= need) continue;
    covered.set(b.id, got + b.qty);
    buys.push({ id: b.id, qty: b.qty, price: b.price, at: b.at });
    if (buys.length >= MAX_BUYS) break;
  }
  let gold = 0;
  for (const c of w.money.values()) gold += c;
  return { v: 1, gold: Math.min(MAX_COPPER, gold), characters: Math.min(MAX_CHARACTERS, w.chars.size), items, buys };
}
