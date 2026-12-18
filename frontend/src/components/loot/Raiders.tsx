import { Fragment, useCallback, useEffect, useState } from "react";
import { Box, Card, Group, Select, Table, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { IconChevronDown, IconChevronRight, IconSearch } from "@tabler/icons-react";
import { api, type LogRow, type Meta, type RaiderRow } from "../../api";
import { fail } from "../Page";
import { useLive } from "../../hooks/useLive";
import { AwardTable } from "./Awards";
import { WINDOWS, Who, windowStart } from "./shared";

type SortKey = "name" | "raids" | "since_major" | "major" | "minor" | "offspec" | "last_major";
const COLS: { key: SortKey; label: string; num?: boolean }[] = [
  { key: "raids", label: "Raids", num: true }, { key: "since_major", label: "Raids since major", num: true },
  { key: "major", label: "Major", num: true }, { key: "minor", label: "Minor", num: true }, { key: "offspec", label: "Offspec", num: true },
  { key: "last_major", label: "Last major" },
];
const KIND_ORDER = ["major", "minor", "offspec", "pass", "other"];
const KIND_COLOUR: Record<string, string> = { major: "var(--mantine-color-yellow-6)", minor: "var(--mantine-color-green-6)", offspec: "var(--mantine-color-blue-6)",
  pass: "var(--mantine-color-gray-6)", other: "var(--mantine-color-gray-6)", empty: "var(--mantine-color-dark-3)" };
const KIND_WORD: Record<string, string> = { major: "Major", minor: "Minor", offspec: "Offspec", pass: "Pass", other: "Other" };

/** A short stack per raid that counts, oldest first: one block per item in its response's colour (bottom = the best),
 *  a flat dash for a raid where they got nothing. Hovering a block names the item, the response and the day. */
function RaidStacks({ raids }: { raids: RaiderRow["per_raid"] }) {
  return (
    <Group gap={4} wrap="nowrap" align="flex-end" h={28}>
      {raids.map((r, i) => {
        const items = [...r.items].sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind));
        if (!items.length) return (
          <Tooltip key={i} label={`${r.day_label} · No loot`} withArrow><Box w={12} h={2} style={{ background: KIND_COLOUR.empty, flex: "none" }} /></Tooltip>
        );
        return (
          <Box key={i} style={{ display: "flex", flexDirection: "column-reverse", gap: 2, flex: "none" }}>
            {items.map((x, k) => (
              <Tooltip key={k} label={`${x.item} · ${KIND_WORD[x.kind] || x.kind} · ${r.day_label}`} withArrow>
                <Box w={12} h={8} style={{ borderRadius: 2, background: KIND_COLOUR[x.kind] || KIND_COLOUR.other }} />
              </Tooltip>
            ))}
          </Box>
        );
      })}
    </Group>
  );
}

/** What the blocks' colours mean, once above the table. */
function SquaresKey() {
  return (
    <Group gap="md" ml="auto">
      {[...KIND_ORDER.slice(0, 4), "empty"].map((k) => (
        <Group key={k} gap={5} wrap="nowrap">
          {k === "empty" ? <Box w={12} h={2} style={{ background: KIND_COLOUR.empty }} /> : <Box w={10} h={10} style={{ borderRadius: 2, background: KIND_COLOUR[k] }} />}
          <Text size="xs" c="dimmed">{k === "empty" ? "No loot" : KIND_WORD[k]}</Text>
        </Group>
      ))}
    </Group>
  );
}

/** One raider opened: their awards in the window (GET /api/loot/log by member, or by name for someone nobody
 *  registered), with the RC response, replaces and note. The character column shows only when they won on several. */
function RaiderAwards({ meta, row, from }: { meta: Meta; row: RaiderRow; from: string }) {
  const [rows, setRows] = useState<LogRow[] | null>(null);
  const load = useCallback(() => {
    const who = row.member ? `member=${row.member}` : `raider=${encodeURIComponent(row.name)}`;
    api.get<{ rows: LogRow[] }>(`/api/loot/log?scores=true&limit=1000&${who}`).then((d) => setRows(d.rows)).catch(fail);
  }, [row.member, row.name]);
  useEffect(load, [load]);
  useLive(load, ["loot:"]);
  if (rows === null) return <Text size="sm" c="dimmed">Loading…</Text>;
  const kept = rows.filter((r) => !from || r.received >= from);
  const several = new Set(kept.map((r) => r.character)).size > 1;
  return <AwardTable meta={meta} rows={kept} officer who={several} empty={`${row.name} received nothing in this window.`} />;
}

/** Loot › Raiders (design §5.73): one row per raider over the window: raids, raids since their last major upgrade,
 *  major / minor / offspec awards, the day of the last major and a stack per raid (loot_report.raiders). Opens with the
 *  most raids since a major on top (who is overdue); a header sorts by that column. A row opens to that raider's awards. */
export function Raiders({ meta }: { meta: Meta }) {
  const [win, setWin] = useState("8");
  const [rows, setRows] = useState<RaiderRow[] | null>(null);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "since_major", desc: true });
  const [open, setOpen] = useState<string | null>(null);
  const load = useCallback(() => { api.get<{ rows: RaiderRow[] }>(`/api/loot/raiders?window=${win}`).then((d) => setRows(d.rows)).catch(fail); }, [win]);
  useEffect(load, [load]);
  useLive(load, ["loot:"]);
  const needle = q.trim().toLowerCase();
  const val = (r: RaiderRow, k: SortKey): number | string => (k === "name" ? r.name.toLowerCase() : k === "last_major" ? r.last_major || "" : (r[k] ?? -1) as number);
  const shown = (rows || []).filter((r) => !needle || r.name.toLowerCase().includes(needle)).slice().sort((a, b) => {
    const x = val(a, sort.key), y = val(b, sort.key);
    const c = x < y ? -1 : x > y ? 1 : 0;
    return (sort.desc ? -c : c) || a.name.localeCompare(b.name);
  });
  const by = (key: SortKey) => setSort((s) => ({ key, desc: s.key === key ? !s.desc : key !== "name" && key !== "last_major" }));
  const head = (key: SortKey, label: string, num?: boolean) => (
    <Table.Th key={key} style={{ textAlign: num ? "right" : undefined, whiteSpace: "nowrap" }}>
      <UnstyledButton onClick={() => by(key)} fz="sm" fw={600}>{label}{sort.key === key ? (sort.desc ? " ▾" : " ▴") : ""}</UnstyledButton>
    </Table.Th>
  );
  const from = windowStart(win);
  return (
    <Card>
      <Group gap="xs" p="md" wrap="wrap">
        <TextInput size="xs" w={220} leftSection={<IconSearch size={14} />} placeholder="Raider" value={q} onChange={(e) => setQ(e.currentTarget.value)} />
        <Select size="xs" w={150} data={WINDOWS} value={win} allowDeselect={false} onChange={(v) => { setWin(v || "8"); }} aria-label="Window" />
        <SquaresKey />
      </Group>
      <Table.ScrollContainer minWidth={860}>
        <Table verticalSpacing={6} highlightOnHover>
          <Table.Thead><Table.Tr>{head("name", "Raider")}{COLS.map((c) => head(c.key, c.label, c.num))}<Table.Th>Each raid</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows === null && <Table.Tr><Table.Td colSpan={8}><Text size="sm" c="dimmed">Loading…</Text></Table.Td></Table.Tr>}
            {rows !== null && shown.length === 0 && <Table.Tr><Table.Td colSpan={8}><Text size="sm" c="dimmed">
              {rows.length === 0 ? "Nobody raided or received loot in this window. Pick a longer window." : "No raider matches that name."}</Text></Table.Td></Table.Tr>}
            {shown.map((r) => {
              const isOpen = open === r.key;
              return (
                <Fragment key={r.key}>
                  <Table.Tr onClick={() => setOpen(isOpen ? null : r.key)} style={{ cursor: "pointer", background: isOpen ? "var(--mantine-color-dark-6)" : undefined }}>
                    <Table.Td><Group gap={6} wrap="nowrap">{isOpen ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}<Who meta={meta} name={r.name} cls={r.cls} spec={r.spec} /></Group></Table.Td>
                    <Table.Td ta="right"><Text size="sm">{r.raids}</Text></Table.Td>
                    <Table.Td ta="right"><Text size="sm" fw={700} c={r.since_major >= 3 ? "yellow" : undefined}>{r.since_major}</Text></Table.Td>
                    <Table.Td ta="right"><Text size="sm">{r.major}</Text></Table.Td>
                    <Table.Td ta="right"><Text size="sm">{r.minor}</Text></Table.Td>
                    <Table.Td ta="right"><Text size="sm">{r.offspec}</Text></Table.Td>
                    <Table.Td><Text size="sm" c={r.last_major ? "dimmed" : "yellow"} style={{ whiteSpace: "nowrap" }}>{r.last_major_label || "Never"}</Text></Table.Td>
                    <Table.Td><RaidStacks raids={r.per_raid} /></Table.Td>
                  </Table.Tr>
                  {isOpen && (
                    <Table.Tr style={{ background: "var(--mantine-color-dark-8)" }}>
                      <Table.Td colSpan={8} px="lg" py="sm"><RaiderAwards meta={meta} row={r} from={from} /></Table.Td>
                    </Table.Tr>
                  )}
                </Fragment>
              );
            })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Card>
  );
}
