"""The browser's TSM reader (frontend/src/tsm/tsmFile.ts) from pytest: its node tests pass, and the body it builds from
the hand-made fixture is one holdings.parse accepts — the contract between the page and the server. Needs `node` (22.18+
strips types from .ts files); every name and number in tests/fixtures/tsm/sample.lua is invented."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from oibot_gm import holdings

ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "frontend" / "src" / "tsm" / "tsmFile.ts"
TESTS = ROOT / "frontend" / "src" / "tsm" / "tsmFile.test.ts"
SAMPLE = ROOT / "tests" / "fixtures" / "tsm" / "sample.lua"

BODY_OF = """
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
const [reader, sample] = process.argv.slice(1);
const { worldsIn, bodyFor } = await import(pathToFileURL(reader).href);
const text = readFileSync(sample, "utf8");
const read = worldsIn(text);
if (!read.ok) throw new Error(read.error);
process.stdout.write(JSON.stringify(bodyFor(text, read.worlds[0])));
"""


def node() -> str:
    exe = shutil.which("node")
    assert exe, "node is not on PATH: the TSM reader's tests need Node 22.18 or later"
    return exe


def test_node_tests_pass():
    r = subprocess.run([node(), "--test", str(TESTS)], cwd=ROOT, capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_server_accepts_the_readers_body():
    r = subprocess.run([node(), "--input-type=module", "-e", BODY_OF, str(READER), str(SAMPLE)],
                       cwd=ROOT, capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    body = json.loads(r.stdout)
    h = holdings.parse(body, read_at=1.0)
    assert h.characters == 2 and h.gold == 1129755
    assert {i.id: i.qty for i in h.items} == {8766: 20, 263439: 18, 3387: 7, 13463: 6, 12384: 1}
    assert len(h.buys) == len(body["buys"]) == 4
    assert holdings.as_json(h)["body"] == body


CAPS = """
import { pathToFileURL } from "node:url";
const { bodyFor } = await import(pathToFileURL(process.argv[1]).href);
const big = (k) => `["s@Ann - Normal@internalData@${k}"] = {\\n` + Array.from({ length: 6000 }, (_, i) =>
  `["i:${9000000 + i}"] = ${9000000 + i},\\n`).join("") + "},\\n";
const rows = ["itemString,stackSize,quantity,price,otherPlayer,player,time,source"];
for (let i = 0; i < 25000; i++) rows.push(`i:${9001000 + (i % 5000)},1,9999999,999999999999,Xa,Ann,${8000000000 + i},Auction`);
const text = `TradeSkillMasterDB = {\\n${big("bagQuantity")}${big("bankQuantity")}["r@Normal@internalData@csvBuys"] = "${rows.join("\\\\n")}",\\n}`;
process.stdout.write(JSON.stringify(bodyFor(text, "Normal")));
"""


def test_a_body_at_the_caps_is_small_enough_for_the_server():
    r = subprocess.run([node(), "--input-type=module", "-e", CAPS, str(READER)], cwd=ROOT, capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(r.stdout.encode()) <= holdings.MAX_BODY
    h = holdings.parse(json.loads(r.stdout), read_at=1.0)
    assert len(h.items) == holdings.MAX_ITEMS and 0 < len(h.buys) < holdings.MAX_BUYS


def test_the_readers_caps_are_the_servers():
    """The browser's reader keeps the body inside holdings.py's caps: every MAX_* in tsmFile.ts equals the server's."""
    import re

    text = (ROOT / "frontend" / "src" / "tsm" / "tsmFile.ts").read_text()
    found = {}
    for name, expr in re.findall(r"^(?:export )?const (MAX_[A-Z_]+) = ([0-9_ *]+);", text, re.M):
        found[name] = eval(expr, {"__builtins__": {}})  # digits, _, spaces and * only (the regex lets nothing else in)
    pairs = {"MAX_ITEMS": "MAX_ITEMS", "MAX_BUYS": "MAX_BUYS", "MAX_ID": "MAX_ID", "MAX_QTY": "MAX_QTY",
             "MAX_COPPER": "MAX_COPPER", "MAX_CHARACTERS": "MAX_CHARACTERS", "MAX_AT": "MAX_AT", "MAX_BODY_BYTES": "MAX_BODY"}
    assert set(found) == set(pairs), sorted(found)
    for ts, py in pairs.items():
        assert found[ts] == getattr(holdings, py), (ts, found[ts], getattr(holdings, py))
