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

/** Each member once, by their main, in the five columns; `alts` = their other characters in the same five, never one below the raid level (Jon, 2026-12-29), `altTotal` = how many. Sorted by class, then name. */
export function byRole(rows: MemberRow[], classes: string[]): { columns: RoleColumn[]; alts: RoleColumn[]; total: number; altTotal: number } {
  const order = (a: RoleSpot, b: RoleSpot) => classes.indexOf(a.c.cls) - classes.indexOf(b.c.cls) || a.r.display_name.localeCompare(b.r.display_name);
  const mains: RoleSpot[] = [], alts: RoleSpot[] = [];
  for (const r of rows) {
    const main = r.characters.find((c) => c.is_main) ?? r.characters[0];
    for (const c of r.characters) {
      if (c === main) mains.push({ r, c });
      else if (c.can_raid !== false) alts.push({ r, c });
    }
  }
  mains.sort(order); alts.sort(order);
  const split = (spots: RoleSpot[]) => TITLES.map(([key, title]) => ({ key, title, spots: spots.filter((s) => columnOf(s.c) === key) }));
  return { columns: split(mains), alts: split(alts), total: mains.length, altTotal: alts.length };
}
