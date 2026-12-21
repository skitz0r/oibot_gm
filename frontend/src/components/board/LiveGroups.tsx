import { useLayoutEffect, useRef } from "react";
import { Box, Group, Text } from "@mantine/core";
import type { Board, Meta, Seat } from "../../api";
import { SeatLine } from "./shared";
import css from "./board.module.css";

/** One better board an Auto-fill preview's search found on the way (GET /api/run/{key}/autofill/steps): who sits in which
 *  group (flat over the rosters), each group's plan name, the share of the work spent and the seconds since the press. */
export interface AutofillStep { layout: string[][]; names: string[]; done: number; at: number }

/** Everyone the board before the press shows, by name: the groups, then Not placed, the Bench and Tentative. */
export function seatsOf(board: Board): Map<string, Seat> {
  const m = new Map<string, Seat>();
  board.rosters.forEach((r) => r.groups.forEach((g) => g.forEach((s) => m.set(s.display_name, s))));
  [...board.bank, ...(board.bench || []), ...(board.tentative || [])].forEach((s) => { if (!m.has(s.display_name)) m.set(s.display_name, s); });
  return m;
}

/** Who sits in a different group on `now` than on `was` (a name new to the groups counts). */
export function movedBetween(was: string[][] | null, now: string[][]): Set<string> {
  const at = new Map<string, number>();
  was?.forEach((g, i) => g.forEach((n) => at.set(n, i)));
  const out = new Set<string>();
  now.forEach((g, i) => g.forEach((n) => { if (at.get(n) !== i) out.add(n); }));
  return out;
}

const reduced = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** The groups of one step of the preview's search, drawn like the preview's board (BoardPreview's group boxes and
 *  member lines, without the auras: those are worked out for the answer only). Between steps each name slides from
 *  where it was to its new group (a FLIP: the line is drawn in its new place, put back where it was, then let go), and
 *  the ones that moved are tinted. */
export function LiveGroups({ meta, before, step, moved }: { meta: Meta; before: Board; step: AutofillStep; moved: Set<string> }) {
  const seats = seatsOf(before);
  const k = Math.max(1, before.rosters[0]?.groups.length || step.layout.length);
  const rosters: string[][][] = [];
  for (let i = 0; i < step.layout.length; i += k) rosters.push(step.layout.slice(i, i + k));
  const box = useRef<HTMLDivElement>(null);
  const last = useRef(new Map<string, DOMRect>());

  useLayoutEffect(() => {
    const root = box.current;
    if (!root) return;
    const now = new Map<string, DOMRect>();
    const lines = Array.from(root.querySelectorAll<HTMLElement>("[data-name]"));
    lines.forEach((el) => now.set(el.dataset.name || "", el.getBoundingClientRect()));
    if (!reduced()) {
      lines.forEach((el) => {
        const a = last.current.get(el.dataset.name || ""), b = now.get(el.dataset.name || "");
        if (!a || !b || (a.left === b.left && a.top === b.top)) return;
        el.style.transition = "none";
        el.style.transform = `translate(${a.left - b.left}px, ${a.top - b.top}px)`;
        el.getBoundingClientRect();  // the browser takes the start position before the slide begins
        el.style.transition = "transform 550ms cubic-bezier(.3,.7,.2,1)";
        el.style.transform = "";
        el.style.zIndex = "1";  // a sliding name passes over the ones standing still
        el.addEventListener("transitionend", () => { el.style.zIndex = ""; }, { once: true });
      });
    }
    last.current = now;
  }, [step]);

  return (
    <Box ref={box}>
      {rosters.map((groups, ri) => (
        <Box key={ri} mb={ri < rosters.length - 1 ? "md" : 0}>
          {rosters.length > 1 && <Text size="sm" fw={700} mb={4}>Roster {ri + 1}</Text>}
          <Box className={css.groups}>
            {groups.map((g, gi) => {
              const name = step.names[ri * k + gi];
              return (
                <Box key={gi} p="sm" style={{ background: "var(--mantine-color-slate-6)", border: "1px solid var(--mantine-color-slate-5)", borderRadius: 8, minWidth: 0 }}>
                  <Group justify="space-between" mb={4}><Text size="sm" fw={700}>Group {gi + 1}{name && <Text span size="xs" c="dimmed" fw={600} ml={6}>{name}</Text>}</Text><Text size="xs" c="dimmed">{g.length}/{before.group_size}</Text></Group>
                  {g.map((n) => {
                    const s = seats.get(n) || { display_name: n, character: n, cls: "", spec: "", role: "" };
                    return (
                      <Box key={n} data-name={n} px={4} style={{ position: "relative", borderRadius: 4, background: moved.has(n) ? "rgba(56,178,160,.14)" : undefined, transition: "background-color 400ms" }}>
                        <SeatLine meta={meta} s={s} />
                      </Box>
                    );
                  })}
                </Box>
              );
            })}
          </Box>
        </Box>
      ))}
    </Box>
  );
}
