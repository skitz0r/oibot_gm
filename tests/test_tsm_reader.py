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
