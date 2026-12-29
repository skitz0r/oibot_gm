import { clock12, minutesOf } from "../WhenPicker";

/** One step of a lineup: a raid, its rosters (1–4), its start in minutes after the first step's (step 1 = 0). */
export type LineupEntry = { raid: string; rosters: number; starts: number };
/** A raid the palette offers: its id, name, size (seats of one roster) and length in hours (the next step's default start). */
export type PaletteRaid = { id: string; name: string; size: number; hours: number };
export const MAX_ROSTERS = 4;

/** Each step from `from` on starts when the step before it ends (C12: the previous start + the previous raid's length);
 *  the first step starts at 0. */
export function chain(list: LineupEntry[], raids: PaletteRaid[], from: number): LineupEntry[] {
  const len = (rid: string) => Math.round((raids.find((r) => r.id === rid)?.hours || 0) * 60) || 60;
  const out = list.map((e) => ({ ...e }));
  for (let i = Math.max(0, from); i < out.length; i++) out[i].starts = i === 0 ? 0 : out[i - 1].starts + len(out[i - 1].raid);
  return out;
}

/** The starts step `i` can pick: every 15 minutes in the 12 hours after the step before it, and the one it holds. */
export function startOffsets(value: LineupEntry[], i: number): number[] {
  const lo = value[i - 1].starts + 15, hi = value[i - 1].starts + 12 * 60;
  const offs = new Set<number>([value[i].starts]);
  for (let m = Math.ceil(lo / 15) * 15; m <= hi; m += 15) offs.add(m);
  return [...offs].sort((a, b) => a - b);
}

/** A step's start as a person reads it: the clock, or '3.5 hours after the start' when the lineup has no clock yet. */
export function startWords(min: number, startClock: string | null): string {
  if (startClock) return clock12(minutesOf(startClock) + min);
  const h = Math.round((min / 60) * 100) / 100;
  return `${h} hour${h === 1 ? "" : "s"} after the start`;
}
