// The TradeSkillMaster file reader (spec 2026-12-05-holdings-design.md, "What the TSM file looks like"): finds the few
// keys holdings need in TradeSkillMaster.lua and builds the body POST /api/prices/holdings accepts (holdings.parse).
// Numbers only: no character, world or player name ever reaches the body. Not a Lua parser and never evaluates the
// text — it walks the keys with indexOf. No imports and no DOM, so the worker and `node --test` both load it.

export type HoldingsBody = { v: 1; gold: number; characters: number;
  items: { id: number; bags: number; bank: number; mail: number; auctions: number }[];
  buys: { id: number; qty: number; price: number; at: number }[] };
export type TsmRead = { ok: true; worlds: string[] } | { ok: false; error: string };
/** Which character holds each item: item id → [character name, how many] with the most first. Stays in the member's
 * browser (the page keeps it in localStorage); never part of the body. */
export type HeldBy = Record<number, [string, number][]>;
export const NOT_TSM = "That file isn't a TradeSkillMaster file. Pick TradeSkillMaster.lua from the game's SavedVariables folder.";

// holdings.py's ceilings: a body past them is refused whole, so the reader stays inside them.
export const MAX_BODY_BYTES = 1_000_000;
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
const NAME_SPAN = 64; // nor `"]` further on than this its end (bounded, so the scan stays linear on any text)
const ITEM_SPAN = 128; // the longest item string a quantity table's key may be
const FIT_BYTES = 950_000; // what bodyFor stays under, leaving room below MAX_BODY_BYTES

type Buy = { id: number; qty: number; price: number; at: number };
// per character: each place's table as last read (raw item string → count) and their money; Lua keeps a repeated key's
// last value, so a later table or money replaces the earlier one
type Char = { places: (Map<string, number> | undefined)[]; money?: number };
type World = { chars: Map<string, Char>; buys: Buy[] };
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

function character(scan: Scan, world: string, name: string): Char {
  let w = scan.get(world);
  if (!w) scan.set(world, (w = { chars: new Map(), buys: [] }));
  let c = w.chars.get(name);
  if (!c) w.chars.set(name, (c = { places: [undefined, undefined, undefined, undefined] }));
  return c;
}

/** The index of `needle` within `span` characters from `i`, or -1 — never a search to the end of the text. */
function near(text: string, needle: string, i: number, span: number): number {
  const k = text.slice(i, i + span + needle.length).indexOf(needle);
  return k < 0 ? -1 : i + k;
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

/** A quantity table `{ ["i:1"] = 2, … }` starting at `{` → its readable entries (raw key → count, the last of a repeated
 * key) and where it ended. An entry whose value is not a whole number is skipped alone; a shape that is not an entry,
 * or a value that is a string or a table, ends the table there. */
function readTable(text: string, i: number): { rows: Map<string, number>; end: number } {
  const rows = new Map<string, number>();
  i++;
  for (;;) {
    i = skipSpace(text, i);
    if (text[i] === ",") { i++; continue; }
    if (i >= text.length || text[i] === "}") return { rows, end: i + 1 };
    if (text[i] !== "[" || text[i + 1] !== '"') return { rows, end: i };
    const keyEnd = near(text, '"', i + 2, ITEM_SPAN);
    if (keyEnd < 0 || text[keyEnd + 1] !== "]") return { rows, end: i };
    const key = text.slice(i + 2, keyEnd);
    i = skipSpace(text, keyEnd + 2);
    if (text[i] !== "=") return { rows, end: i };
    i = skipSpace(text, i + 1);
    // a string or table value (a quote, a long bracket, a brace) may hold commas: skipping past it to the next comma
    // could read its inside as later entries, so it ends the table, as an unreadable key shape does
    if (text[i] === "'" || text[i] === '"' || text[i] === "[" || text[i] === "{") return { rows, end: i };
    const n = numberAt(text, i, MAX_QTY);
    if (n !== null) rows.set(key, n);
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
    const close = near(text, '"]', from, NAME_SPAN);
    if (close < 0) continue;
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
      const worldName = rest.slice(dash + 3);
      if (place >= 0) {
        if (text[i] !== "{") continue;
        const t = readTable(text, i);
        character(out, worldName, char).places[place] = t.rows;
        from = Math.max(from, t.end);
      } else {
        const n = numberAt(text, i, MAX_COPPER);
        if (n !== null) character(out, worldName, char).money = n;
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

/** Drop the one text the reader remembers between worldsIn and bodyFor (the worker calls it once it has answered). */
export function forgetText(): void {
  last = null;
}

export function worldsIn(text: string): TsmRead {
  const worlds = [...scanned(text).keys()].sort();
  return worlds.length ? { ok: true, worlds } : { ok: false, error: NOT_TSM };
}

type Row = HoldingsBody["items"][number];
const total = (r: Row) => r.bags + r.bank + r.mail + r.auctions;

export function bodyFor(text: string, worldName: string): HoldingsBody {
  const w = scanned(text).get(worldName);
  if (!w) return { v: 1, gold: 0, characters: 0, items: [], buys: [] };
  const byId = new Map<number, Row>();
  let gold = 0;
  for (const c of w.chars.values()) {
    gold += c.money ?? 0;
    c.places.forEach((rows, place) => {
      for (const [key, n] of rows ?? []) {
        const id = itemId(key);
        if (id === null || n < 1) continue;
        let r = byId.get(id);
        if (!r) byId.set(id, (r = { id, bags: 0, bank: 0, mail: 0, auctions: 0 }));
        const k = (["bags", "bank", "mail", "auctions"] as const)[place];
        r[k] = Math.min(MAX_QTY, r[k] + n);
      }
    });
  }
  const items = [...byId.values()].sort((a, b) => total(b) - total(a) || a.id - b.id).slice(0, MAX_ITEMS);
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
  const body: HoldingsBody = { v: 1, gold: Math.min(MAX_COPPER, gold), characters: Math.min(MAX_CHARACTERS, w.chars.size), items, buys };
  return fit(body);
}

/** Which of the world's characters hold each item, and how many (bags, bank, mail and auctions together). For the page
 * only: the names never go into the body. */
export function heldBy(text: string, worldName: string): HeldBy {
  const w = scanned(text).get(worldName);
  const out: HeldBy = {};
  if (!w) return out;
  for (const [name, c] of w.chars) {
    const mine = new Map<number, number>();
    for (const rows of c.places) {
      for (const [key, n] of rows ?? []) {
        const id = itemId(key);
        if (id === null || n < 1) continue;
        mine.set(id, Math.min(MAX_QTY, (mine.get(id) ?? 0) + n));
      }
    }
    for (const [id, n] of mine) (out[id] ??= []).push([name, n]);
  }
  for (const list of Object.values(out)) list.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  return out;
}

/** Under FIT_BYTES of JSON (the server refuses a body over MAX_BODY_BYTES whole): the oldest buys go first, then the
 * smallest holdings with any buys left for them. Lists are newest first and largest first, so both drop from the end. */
function fit(body: HoldingsBody): HoldingsBody {
  const len = (o: object) => JSON.stringify(o).length;
  let size = len(body);
  if (size <= FIT_BYTES) return body;
  const buys = body.buys.slice();
  const items = body.items.slice();
  while (size > FIT_BYTES && buys.length) size -= len(buys.pop()!) + 1;
  while (size > FIT_BYTES && items.length) size -= len(items.pop()!) + 1;
  return { ...body, items, buys };
}
