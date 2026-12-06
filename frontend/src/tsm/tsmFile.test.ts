// The TSM reader (spec 2026-12-05-holdings-design.md, "What the TSM file looks like"). Run: node --test frontend/src/tsm/tsmFile.test.ts
// Every name, id and number here and in tests/fixtures/tsm/sample.lua is invented.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { NOT_TSM, bodyFor, worldsIn } from "./tsmFile.ts";

const SAMPLE = readFileSync(new URL("../../../tests/fixtures/tsm/sample.lua", import.meta.url), "utf8");

const qty = (world: string, char: string, place: string, rows: Record<string, number>) =>
  `["s@${char} - ${world}@internalData@${place}"] = {\n` +
  Object.entries(rows).map(([k, v]) => `["${k}"] = ${v},\n`).join("") + "},\n";
const money = (world: string, char: string, copper: number) => `["s@${char} - ${world}@internalData@money"] = ${copper},\n`;
const HEADER = "itemString,stackSize,quantity,price,otherPlayer,player,time,source";
const buys = (world: string, rows: string[]) =>
  `["r@${world}@internalData@csvBuys"] = "${[HEADER, ...rows].join("\\n")}",\n`;
const file = (...parts: string[]) => `TradeSkillMasterDB = {\n${parts.join("")}["_version"] = 155,\n}\n`;

test("the sample: one world, quantities summed over two characters, buys trimmed to what is held", () => {
  assert.deepEqual(worldsIn(SAMPLE), { ok: true, worlds: ["Normal"] });
  assert.deepEqual(bodyFor(SAMPLE, "Normal"), {
    v: 1, gold: 1129755, characters: 2,
    items: [
      { id: 8766, bags: 20, bank: 0, mail: 0, auctions: 0 },
      { id: 263439, bags: 13, bank: 5, mail: 0, auctions: 0 },
      { id: 3387, bags: 0, bank: 0, mail: 0, auctions: 7 },
      { id: 13463, bags: 4, bank: 0, mail: 2, auctions: 0 },
      { id: 12384, bags: 1, bank: 0, mail: 0, auctions: 0 },
    ],
    buys: [
      { id: 263439, qty: 10, price: 1500, at: 1794750000 },
      { id: 3387, qty: 40, price: 4000, at: 1794740214 },
      { id: 263439, qty: 10, price: 1200, at: 1794740000 },
      { id: 8766, qty: 30, price: 800, at: 1794734319 },
    ],
  });
});

test("no name from the file reaches the body", () => {
  const out = JSON.stringify(bodyFor(SAMPLE, "Normal"));
  for (const name of ["Ann", "Example", "Bo Tester", "Merchant", "Quoted", "Seller", "Backslash", "Trader", "Normal", "Jo Buyer"]) {
    assert.ok(!out.includes(name), name);
  }
  assert.deepEqual(Object.keys(JSON.parse(out)), ["v", "gold", "characters", "items", "buys"]);
});

test("a character named with ' - ' resolves the world after the last one", () => {
  const text = file(qty("Normal", "A - B", "bagQuantity", { "i:5": 2 }), money("Normal", "A - B", 7));
  assert.deepEqual(worldsIn(text), { ok: true, worlds: ["Normal"] });
  const body = bodyFor(text, "Normal");
  assert.equal(body.characters, 1);
  assert.equal(body.gold, 7);
  assert.deepEqual(body.items, [{ id: 5, bags: 2, bank: 0, mail: 0, auctions: 0 }]);
});

test("an item string with more parts collapses to its base id; other kinds are skipped", () => {
  const text = file(qty("Normal", "Ann", "bagQuantity", { "i:123:456": 2, "i:123": 1, "i:77::1:2": 1, "p:9:1": 1, "i:x": 1 }));
  assert.deepEqual(bodyFor(text, "Normal").items, [
    { id: 123, bags: 3, bank: 0, mail: 0, auctions: 0 },
    { id: 77, bags: 1, bank: 0, mail: 0, auctions: 0 },
  ]);
});

test("two worlds: both listed, sorted, and kept apart", () => {
  const text = file(
    qty("Zeta", "Ann", "bagQuantity", { "i:1": 4 }), money("Zeta", "Ann", 100),
    qty("Alpha", "Bo", "bankQuantity", { "i:1": 9, "i:2": 1 }), money("Alpha", "Bo", 50), money("Alpha", "Cy", 25),
    buys("Zeta", ["i:1,1,4,10,Xa,Ann,1000,Auction"]),
    buys("Alpha", ["i:1,1,9,20,Xb,Bo,2000,Vendor"]),
  );
  assert.deepEqual(worldsIn(text), { ok: true, worlds: ["Alpha", "Zeta"] });
  assert.deepEqual(bodyFor(text, "Zeta"), {
    v: 1, gold: 100, characters: 1,
    items: [{ id: 1, bags: 4, bank: 0, mail: 0, auctions: 0 }],
    buys: [{ id: 1, qty: 4, price: 10, at: 1000 }],
  });
  assert.deepEqual(bodyFor(text, "Alpha"), {
    v: 1, gold: 75, characters: 2,
    items: [{ id: 1, bags: 0, bank: 9, mail: 0, auctions: 0 }, { id: 2, bags: 0, bank: 1, mail: 0, auctions: 0 }],
    buys: [{ id: 1, qty: 9, price: 20, at: 2000 }],
  });
});

test("a short row, a Trade row and a row with a non-number are skipped", () => {
  const text = file(qty("Normal", "Ann", "bagQuantity", { "i:1": 50 }), buys("Normal", [
    "i:1,1,5,300,Xa,Ann,1500",
    "i:1,1,5,300,Xa,Ann,1600,Trade",
    "i:1,1,five,300,Xa,Ann,1700,Auction",
    "i:1,1,5,300,Xa,Ann,1800,Auction",
    "i:1,1,5,300,Xa,Ann,1900,Vendor",
    "",
  ]));
  assert.deepEqual(bodyFor(text, "Normal").buys, [
    { id: 1, qty: 5, price: 300, at: 1900 },
    { id: 1, qty: 5, price: 300, at: 1800 },
  ]);
});

test("buys stop once the held quantity is covered, the covering record kept whole", () => {
  const text = file(qty("Normal", "Ann", "bagQuantity", { "i:1": 12 }), buys("Normal", [
    "i:1,1,5,100,Xa,Ann,100,Auction",
    "i:1,1,10,200,Xa,Ann,300,Auction",
    "i:1,1,5,300,Xa,Ann,200,Auction",
    "i:2,1,5,300,Xa,Ann,400,Auction",
  ]));
  assert.deepEqual(bodyFor(text, "Normal").buys, [
    { id: 1, qty: 10, price: 200, at: 300 },
    { id: 1, qty: 5, price: 300, at: 200 },
  ]);
});

test("escaped quotes and backslashes do not end the purchases early", () => {
  const text = file(qty("Normal", "Ann", "bagQuantity", { "i:1": 9 }),
    `["r@Normal@internalData@csvBuys"] = "${HEADER}\\ni:1,1,3,10,Q \\"x\\" \\\\,Ann,100,Auction\\ni:1,1,3,20,Xa,Ann,200,Auction",\n`,
    `["s@Bo - Normal@internalData@money"] = 5,\n`);
  const body = bodyFor(text, "Normal");
  assert.deepEqual(body.buys, [{ id: 1, qty: 3, price: 20, at: 200 }, { id: 1, qty: 3, price: 10, at: 100 }]);
  assert.equal(body.gold, 5);
  assert.equal(body.characters, 2);
});

test("a file without any holdings key is refused with the sentence", () => {
  assert.deepEqual(worldsIn("hello"), { ok: false, error: NOT_TSM });
  assert.deepEqual(worldsIn(file(`["s@internalData@money"] = 102,\n`, `["c@Ann - Normal@x@y"] = {},\n`)), { ok: false, error: NOT_TSM });
  assert.deepEqual(worldsIn(""), { ok: false, error: NOT_TSM });
});

test("the server's ceilings: 5,000 items by largest quantity, 20,000 buys newest first", () => {
  const rows: Record<string, number> = {};
  for (let i = 1; i <= 6000; i++) rows[`i:${i}`] = i;
  const csv: string[] = [];
  for (let i = 1; i <= 25000; i++) csv.push(`i:${6000 - (i % 4000)},1,1,5,Xa,Ann,${i},Auction`);
  const body = bodyFor(file(qty("Normal", "Ann", "bagQuantity", rows), buys("Normal", csv)), "Normal");
  assert.equal(body.items.length, 5000);
  assert.equal(body.items[0].id, 6000);
  assert.equal(body.items.at(-1)!.id, 1001);
  assert.equal(body.buys.length, 20000);
  for (let i = 1; i < body.buys.length; i++) assert.ok(body.buys[i - 1].at >= body.buys[i].at);
});

test("a 20 MB file is read in under 2 seconds", () => {
  const parts: string[] = [];
  for (let c = 0; c < 40; c++) {
    const rows: Record<string, number> = {};
    for (let i = 0; i < 3000; i++) rows[`i:${100000 + i}`] = (i % 50) + 1;
    parts.push(qty("Normal", `Char ${c}`, "bagQuantity", rows), qty("Normal", `Char ${c}`, "bankQuantity", rows), money("Normal", `Char ${c}`, 1000 + c));
    parts.push(`["s@Char ${c} - Normal@internalData@playerProfessions"] = {\n${'["Alchemy"] = { ["level"] = 300 },\n'.repeat(2000)}},\n`);
  }
  const csv: string[] = [];
  for (let i = 0; i < 150000; i++) csv.push(`i:${100000 + (i % 3000)},1,${(i % 20) + 1},${1000 + i},Some Seller,Char ${i % 40},${1700000000 + i},Auction`);
  parts.push(buys("Normal", csv));
  parts.push(`["r@Normal@internalData@csvSales"] = "${[HEADER, ...csv].join("\\n")}",\n`);
  let text = file(...parts);
  while (text.length < 20_000_000) text += `["g@ @groups@filler"] = "${"x".repeat(100_000)}",\n`;
  const t0 = performance.now();
  const read = worldsIn(text);
  const body = bodyFor(text, "Normal");
  const ms = performance.now() - t0;
  assert.deepEqual(read, { ok: true, worlds: ["Normal"] });
  assert.equal(body.characters, 40);
  assert.equal(body.items.length, 3000);
  console.log(`20 MB read: ${text.length} chars in ${ms.toFixed(0)} ms`);
  assert.ok(ms < 2000, `${ms} ms`);
});
