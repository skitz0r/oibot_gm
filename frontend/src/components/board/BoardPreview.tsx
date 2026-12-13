import { Box, Group, Stack, Text } from "@mantine/core";
import type { Board, Meta, SplitReason } from "../../api";
import { RaidWide } from "../GroupsBlock";
import { Aura, RosterHeader, SeatLine, SplitReasonLine, splitBank } from "./shared";
import css from "./board.module.css";

/** Read-only rendering of a board (the split preview, Auto-fill groups' preview): the same groups, badges and raid-wide
 *  row as the board. `names` = each group's plan name, flat over the rosters (Auto-fill's preview); `changed` = the
 *  people it places or moves, drawn on a tinted line. */
export function BoardPreview({ meta, board, reason, names, changed }: { meta: Meta; board: Board; reason?: SplitReason | null; names?: string[]; changed?: Set<string> }) {
  const { left, rest } = splitBank(board, board.bank);
  return (
    <Stack gap="md">
      {board.rosters.map((r, ri) => (
        <Box key={r.n}>
          <RosterHeader meta={meta} r={r} />
          <Box className={css.groups}>
            {r.groups.map((g, gi) => {
              const sm = r.summary.groups[gi];
              return (
                <Box key={gi} p="sm" style={{ background: "var(--mantine-color-slate-6)", border: "1px solid var(--mantine-color-slate-5)", borderRadius: 8, minWidth: 0 }}>
                  <Group justify="space-between" mb={4}><Text size="sm" fw={700}>Group {gi + 1}{names?.[ri * r.groups.length + gi] && <Text span size="xs" c="dimmed" fw={600} ml={6}>{names[ri * r.groups.length + gi]}</Text>}</Text><Text size="xs" c="dimmed">{g.length}/{board.group_size}</Text></Group>
                  {g.map((s) => changed?.has(s.display_name)
                    ? <Box key={s.display_name} px={4} style={{ background: "rgba(56,178,160,.14)", borderRadius: 4 }}><SeatLine meta={meta} s={s} /></Box>
                    : <SeatLine key={s.display_name} meta={meta} s={s} />)}
                  {sm && <Group gap={4} mt={8}>{sm.present.map((a) => <Aura key={a.abbr} a={a} who={a.who} />)}{sm.missing.map((a) => <Aura key={`m${a.abbr}`} a={a} missing />)}</Group>}
                </Box>
              );
            })}
          </Box>
          <RaidWide sm={r.summary} />
        </Box>
      ))}
      {left.length > 0 && (
        <Box p="sm" style={{ border: "1px dashed var(--mantine-color-slate-5)", borderRadius: 8 }}>
          <Text size="sm" fw={700} mb={4}>{meta.run_words.leftovers} ({left.length})</Text>
          {left.map((s) => <SeatLine key={s.display_name} meta={meta} s={s} />)}
          {reason && <Box mt={6}><SplitReasonLine meta={meta} r={reason} /></Box>}
          {board.another && <Text size="xs" c="dimmed" mt={4}>{board.another}</Text>}
        </Box>
      )}
      {rest.length > 0 && <Text size="xs" c="dimmed">Bench: {rest.map((b) => b.character).join(", ")}</Text>}
    </Stack>
  );
}
