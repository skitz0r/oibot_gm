// Who stands in which column of the Members page's Roles tab. Plain functions, no React: roles.test.ts runs them in node.
import type { Character, MemberRow } from "../../api";

export interface RoleSpot { r: MemberRow; c: Character }
export interface RoleColumn { key: string; title: string; spots: RoleSpot[] }

const TITLES: [string, string][] = [["tank", "Tank"], ["dps_tank", "DPS with tank offspec"], ["healer", "Healer"], ["dps_healer", "DPS with healer offspec"], ["dps", "DPS only"]];

/** A character's one column: its spec's role, and for a DPS its offspec before the extra roles an officer gave it. */
export function columnOf(c: Pick<Character, "role" | "off_role" | "flex">): string {
  if (c.role === "tank" || c.role === "healer") return c.role;
  const second = [c.off_role, ...(c.flex || [])].find((x) => x === "tank" || x === "healer");
  return second ? `dps_${second}` : "dps";
}

/** Each member once in the five columns, by their main or, when that is below the raid level, their first character that reaches it (as
 *  standing.raiders picks); someone with none is left out (Jon, 2026-12-29). `alts` = their other characters at the level in the same five, `altTotal` = how many. Sorted by class, then name. */
export function byRole(rows: MemberRow[], classes: string[]): { columns: RoleColumn[]; alts: RoleColumn[]; total: number; altTotal: number } {
  const order = (a: RoleSpot, b: RoleSpot) => classes.indexOf(a.c.cls) - classes.indexOf(b.c.cls) || a.r.display_name.localeCompare(b.r.display_name);
  const mains: RoleSpot[] = [], alts: RoleSpot[] = [];
  for (const r of rows) {
    const able = r.characters.filter((c) => c.can_raid !== false);
    const main = able.find((c) => c.is_main) ?? able[0];
    for (const c of able) (c === main ? mains : alts).push({ r, c });
  }
  mains.sort(order); alts.sort(order);
  const split = (spots: RoleSpot[]) => TITLES.map(([key, title]) => ({ key, title, spots: spots.filter((s) => columnOf(s.c) === key) }));
  return { columns: split(mains), alts: split(alts), total: mains.length, altTotal: alts.length };
}
