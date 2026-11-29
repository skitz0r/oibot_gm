import { useCallback, useEffect, useRef } from "react";
import { Box, Group, Text, Tooltip } from "@mantine/core";
import { IconHelpCircle, IconPin, IconPinnedOff } from "@tabler/icons-react";
import type { Board, BoardRoster, Meta, Seat, Sheet, Signup, SplitReason } from "../../api";
import { GameIcon } from "../Icons";
import { classColour } from "../../theme";

export type Act = (k: string, p: string, b?: unknown) => Promise<void>;
export type OnBoard = (key: string, board: Board, needs?: Sheet["needs"], rev?: string) => void;
/** Shared between the board and the page: a refresh must not re-render the board under a drag in progress. */
export const live = { dragging: false };
/** `const afterDrag = useAfterDrag(); afterDrag(() => draw(answer))`: runs now, or once the drag in progress ends (a drop
 *  or a drag let go anywhere — window dragend). ONE pending slot per component: a later call replaces the one waiting,
 *  so the newest answer is the one drawn after the drop, never an older one that happened to finish last; ONE watcher,
 *  cleared on unmount (nothing runs for a page that is gone). */
export function useAfterDrag(): (fn: () => void) => void {
  const pending = useRef<(() => void) | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  useEffect(() => () => { if (timer.current) clearInterval(timer.current); timer.current = null; pending.current = null; }, []);
  return useCallback((fn: () => void) => {
    if (!live.dragging && !timer.current) { fn(); return; }
    pending.current = fn;  // the latest wins
    if (timer.current) return;
    timer.current = setInterval(() => {
      if (live.dragging) return;
      clearInterval(timer.current!); timer.current = null;
      const run = pending.current; pending.current = null;
      run?.();
    }, 150);
  }, []);
}

/** How one night's several rosters are made (the split strategies), in the board's words (moved here from the old Raids page). */
export const SPLIT_LABEL: Record<string, string> = { balanced: "Balanced", first: "Raid one first", rotation: "Rotation" };
export const SPLIT_BLURB: Record<string, string> = { balanced: "both made equally strong", first: "raid one is made as strong as it can be; raid two takes the rest", rotation: "whoever joined last lockout but wasn't in raid one moves into raid one" };

/** A sentence from the server (ev_json.consequences: the board's move / roster / swap / substitute / release_named) with
 *  the names put where the server left its tokens — the ONLY thing the page does to it: it never composes a word. */
export function fillNames(sentence: string | undefined, names: { name: string; other?: string; to?: string }): string {
  return (sentence || "").split("{name}").join(names.name).split("{other}").join(names.other ?? "").split("{to}").join(names.to ?? "");
}

/** A confirmation's mark and its words — the Discord card's own (constants.MARK / MARK_WORDS through /api/meta.marks):
 *  `answer` null = still waiting. The words are the tooltip; the page never draws a mark of its own. */
export function markOf(meta: Meta, answer: string | null | undefined) {
  return meta.marks[answer || "waiting"] || meta.marks.waiting;
}

/** One member line: spec icon (role + spec) + character + display name; an optional confirmation mark on the left. */
export function SeatLine({ meta, s, right, mark }: { meta: Meta; s: Seat | Signup; right?: React.ReactNode; mark?: string | null }) {
  const m = mark !== undefined ? markOf(meta, mark) : null;
  return (
    <Group gap={6} wrap="nowrap" style={{ lineHeight: 1.8, minWidth: 0 }}>
      {m && <Tooltip label={m.words}><Text span size="xs" style={{ width: 18, textAlign: "center" }} aria-label={m.words}>{m.mark}</Text></Tooltip>}
      <GameIcon meta={meta} kind="spec" id={`${s.cls}:${s.spec}`} size={18} title={`${s.cls} ${s.spec} · ${s.role}`} />
      <Text size="sm" fw={600} c={classColour(meta, s.cls)} truncate>{s.character}</Text>
      {s.character !== s.display_name && <Text size="xs" c="dimmed" truncate>{s.display_name}</Text>}
      {right}
    </Group>
  );
}

/** An officer's pin on a joiner, as an icon alone (the server's words in its tooltip, meta.run_words.pins): pinned (the
 *  lock keeps them where they were put) or kept off (the lock leaves them off the roster). Never a "bench" badge. */
export function PinMark({ meta, pin }: { meta: Meta; pin: "in" | "out" | null | undefined }) {
  if (!pin) return null;
  const words = meta.run_words.pins[pin];
  return <Tooltip label={words}><Box component="span" aria-label={words} style={{ display: "inline-flex", color: pin === "in" ? "var(--mantine-color-teal-4)" : "var(--mantine-color-red-5)" }}>{pin === "in" ? <IconPin size={14} /> : <IconPinnedOff size={14} />}</Box></Tooltip>;
}

/** A Tentative answer's mark on a member line (2026-11-28): an icon alone, the server's words in its tooltip — an officer
 *  placed them by hand; the bot never rosters or asks them. */
export function TentativeMark({ meta, on }: { meta: Meta; on: boolean }) {
  if (!on) return null;
  const words = meta.page_words.tentative_mark;
  return <Tooltip label={words}><Box component="span" aria-label={words} style={{ display: "inline-flex", color: "var(--mantine-color-yellow-4)" }}><IconHelpCircle size={14} /></Box></Tooltip>;
}

/** Role counts for a roster: role icon + number, nothing else. */
export function RosterHeader({ meta, r, title }: { meta: Meta; r: BoardRoster; title?: string }) {
  const counts = Object.fromEntries(meta.roles.map((role) => [role, 0])) as Record<string, number>;
  r.groups.flat().forEach((s) => { counts[s.role] = (counts[s.role] || 0) + 1; });
  return (
    <Group justify="space-between" mb={4} wrap="wrap">
      <Text size="sm" fw={700}>{title || `Roster ${r.n}`}</Text>
      <RoleCounts meta={meta} counts={counts} size={16} />
    </Group>
  );
}

/** Role icon + count per role (never "3 tank"). With `need`, a role that has a minimum reads count/minimum, red when short. */
export function RoleCounts({ meta, counts, size = 16, need }: { meta: Meta; counts: Record<string, number>; size?: number; need?: Record<string, number> }) {
  return (
    <Group gap="md">{meta.roles.map((role) => {
      const n = counts[role] || 0, min = need?.[role] || 0;
      return <Group key={role} gap={4} wrap="nowrap"><GameIcon meta={meta} kind="role" id={role} size={size} title={role} /><Text size={size > 16 ? "sm" : "xs"} c={min && n < min ? "red" : undefined} fw={min && n < min ? 700 : undefined} style={{ fontVariantNumeric: "tabular-nums" }}>{min ? `${n}/${min}` : n}</Text></Group>;
    })}</Group>
  );
}

export function Aura({ a, missing, who }: { a: { abbr: string; colour: string; art: string | null; name: string; in_run?: boolean; covered?: boolean }; missing?: boolean; who?: string }) {
  const fixable = missing && a.in_run;  // a provider is rostered in another group: regrouping can fix it
  const tip = `${a.name}${missing ? (fixable ? " — wanted here; the provider is in another group" : " — wanted here; nobody in this raid brings it") : who ? ` — ${who}` : ""}`;
  const edge = fixable ? "var(--mantine-color-red-5)" : a.covered ? "var(--mantine-color-teal-4)" : "transparent";
  return (
    <Tooltip label={tip}>
      {a.art ? <Box component="img" src={`/img/icon/${a.art}.jpg`} alt={a.abbr} style={{ width: 26, height: 26, borderRadius: 5, border: `2px solid ${edge}`, opacity: missing ? 0.35 : a.covered ? 0.75 : 1, filter: missing ? "grayscale(1)" : undefined }} />
        : <Box style={{ minWidth: 30, textAlign: "center", padding: "2px 5px", borderRadius: 6, fontSize: 11, fontWeight: 700, color: missing ? (fixable ? "var(--mantine-color-red-5)" : "var(--mantine-color-slate-3)") : "#14181F", background: missing ? "transparent" : a.colour, border: `2px solid ${missing ? (fixable ? "var(--mantine-color-red-5)" : "var(--mantine-color-slate-5)") : "transparent"}` }}>{a.abbr}</Box>}
    </Tooltip>
  );
}

export type BankSort = "signup" | "spec" | "role";
/** The bank in the order the officer asked for: who answered first, by class + spec, or by role (the profile's role order). */
export function sortBank(bank: Seat[], by: BankSort, roleOrder: string[]): Seat[] {
  const rows = [...bank];
  const rank = (role: string) => { const i = roleOrder.indexOf(role); return i < 0 ? 9 : i; };
  if (by === "signup") return rows.sort((a, b) => (a.signed_at || "").localeCompare(b.signed_at || "") || a.character.localeCompare(b.character));
  if (by === "spec") return rows.sort((a, b) => a.cls.localeCompare(b.cls) || a.spec.localeCompare(b.spec) || a.character.localeCompare(b.character));
  return rows.sort((a, b) => rank(a.role) - rank(b.role) || a.cls.localeCompare(b.cls) || a.character.localeCompare(b.character));
}

export function chunk(flat: string[][], n: number): string[][][] {
  const out: string[][][] = [];
  for (let i = 0; i < flat.length; i += n) out.push(flat.slice(i, i + n));
  return out;
}

/** "{raid} · {when}" — how a run is named to people (never its key). */
export const runName = (e: { raid: string; when: string }) => `${e.raid} · ${e.when}`;

const NTH = ["first", "second", "third", "fourth", "fifth"];
/** Why the joiners make fewer runs than the headcount allows (computed server-side, raidcycle.split_reason): the
 *  shortfall is role icon + number, never "2 tank". */
export function SplitReasonLine({ meta, r }: { meta: Meta; r: SplitReason }) {
  const lead = r.roles_allow === 0
    ? (r.bodies_allow <= 1 ? "1 roster is short" : `Enough people for ${r.bodies_allow} rosters — even one is short`)
    : `Enough people for ${r.bodies_allow} rosters — a ${NTH[r.run - 1] || `roster ${r.run}`} is short`;
  return (
    <Group gap={6} wrap="wrap">
      <Text size="xs" c={r.roles_allow === 0 ? "red.5" : "dimmed"}>{lead}</Text>
      {Object.entries(r.short).map(([role, n]) => (
        <Group key={role} gap={3} wrap="nowrap"><GameIcon meta={meta} kind="role" id={role} size={14} title={role} /><Text size="xs" style={{ fontVariantNumeric: "tabular-nums" }}>{n}</Text></Group>
      ))}
    </Group>
  );
}

/** The bank split for display: joiners the full roster(s) left out first ("Leftovers"), then everyone else. */
export function splitBank(board: Board, bank: Seat[]): { left: Seat[]; rest: Seat[] } {
  const names = new Set(board.leftovers || []);
  return { left: bank.filter((s) => names.has(s.display_name)), rest: bank.filter((s) => !names.has(s.display_name)) };
}
