// The Roles tab's columns. Run: node --test frontend/src/components/members/roles.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { byRole, columnOf } from "./roles.ts";

const ch = (cls: string, role: string, off_role: string | null = null, flex: string[] = [], is_main = true) => ({ label: `${cls}${is_main}`, cls, role, off_role, flex, is_main }) as never;
const row = (display_name: string, ...characters: never[]) => ({ uid: display_name, display_name, characters }) as never;

test("a main stands in one column: its own role first, then what a DPS could tank or heal", () => {
  const at = (role: string, off: string | null = null, flex: string[] = []) => columnOf(ch("X", role, off, flex));
  assert.equal(at("tank", "healer"), "tank");
  assert.equal(at("healer", "tank"), "healer");
  assert.equal(at("melee", "tank"), "dps_tank");
  assert.equal(at("ranged", "healer"), "dps_healer");
  assert.equal(at("melee", "ranged"), "dps");
  assert.equal(at("ranged"), "dps");
  assert.equal(at("melee", null, ["ranged", "tank"]), "dps_tank", "an extra role counts like an offspec");
  assert.equal(at("ranged", "healer", ["tank"]), "dps_healer", "the offspec comes before an extra role");
});

test("an alt below the raid level is left out, a main never is", () => {
  const low = (c: never) => ({ ...(c as object), can_raid: false }) as never;
  const t = byRole([row("Al", low(ch("Rogue", "melee")), low(ch("Mage", "ranged", null, [], false)), ch("Warrior", "tank", null, [], false))], ["Warrior", "Rogue", "Mage"]);
  assert.equal(t.total, 1);
  assert.equal(t.altTotal, 1);
  assert.deepEqual(t.alts[0].spots.map((s) => s.c.cls), ["Warrior"]);
});

test("each member counts once, alts apart, sorted by class then name", () => {
  const t = byRole([row("Zed", ch("Mage", "ranged")), row("Bo", ch("Rogue", "melee")), row("Al", ch("Mage", "ranged", null, [], false), ch("Rogue", "melee")),
    row("Cy", ch("Warrior", "tank"))], ["Warrior", "Rogue", "Mage"]);
  assert.equal(t.total, 4);
  assert.deepEqual(t.columns.map((c) => [c.key, c.spots.map((s) => s.r.display_name)]),
    [["tank", ["Cy"]], ["dps_tank", []], ["healer", []], ["dps_healer", []], ["dps", ["Al", "Bo", "Zed"]]]);
  assert.equal(t.altTotal, 1);
  assert.deepEqual(t.alts.map((c) => [c.key, c.spots.map((s) => [s.r.display_name, s.c.cls])]),
    [["tank", []], ["dps_tank", []], ["healer", []], ["dps_healer", []], ["dps", [["Al", "Mage"]]]], "alts stand in the same columns");
});
