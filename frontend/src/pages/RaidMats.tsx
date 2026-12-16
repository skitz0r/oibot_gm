import { Fragment, useEffect, useState } from "react";
import { Card, CloseButton, Group, SegmentedControl, Stack, Table, Text, TextInput, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconSearch } from "@tabler/icons-react";
import { api, type RaidMatRow, type RaidMats } from "../api";
import { ItemName } from "../components/ItemName";
import { fail } from "../components/Page";
import { Sparkline, trendOf } from "../components/PriceChart";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

/** The columns a member can sort by; null = the file's order inside each group. */
type SortKey = "name" | "low" | "change" | "qty" | "qty_change";
type Sort = { key: SortKey; down: boolean } | null;
const DASH = "—";  // a missing figure (the Copy rule's bare dash)
const COLS = 7;

/** A change as a number for sorting: the server's words ('+12%', '−8%') read back; null = no figure. */
const pct = (w: string): number | null => (w ? Number(w.replace("−", "-").replace("%", "")) : null);
const value = (r: RaidMatRow, k: SortKey): number | string | null =>
  k === "name" ? r.name.toLowerCase() : k === "low" ? r.low : k === "qty" ? (r.low === null ? null : r.qty)
    : k === "change" ? pct(r.change_words) : pct(r.qty_change_words);
const sorted = (rows: RaidMatRow[], s: Sort): RaidMatRow[] => {
  if (!s) return rows;
  return rows.map((r, i) => ({ r, i, v: value(r, s.key) })).sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === b.v ? a.i - b.i : a.v === null ? 1 : -1;
    const c = typeof a.v === "string" ? a.v.localeCompare(b.v as string) : a.v - (b.v as number);
    return c === 0 ? a.i - b.i : s.down ? -c : c;
  }).map((x) => x.r);
};

/** A change in the server's words, coloured like its line; a bare dash without one. */
function Change({ words, up }: { words: string; up: boolean | null }) {
  if (!words) return <Text size="sm" c="dimmed" className={css.num}>{DASH}</Text>;
  return <Text size="sm" fw={700} className={css.num} style={{ color: trendOf(up) }}>{words}</Text>;
}

/** The Prices page's Raid mats pane (the owner, 2026-12-15): every material raid consumables are made from (GET
 *  /api/prices/raid-mats, the version's raid_mats.yaml), under its group — its lowest price now against the usual over
 *  the last 30 days and the line of it, how many are listed against the usual and the line of that, and what it goes
 *  into under its name. One group or all, a name filter, and a sort by any figure inside each group. Every figure is the
 *  server's words; the page composes none. The `prices` topic reloads it. */
export function RaidMatsView() {
  const [d, setD] = useState<RaidMats | null>(null);
  const [sort, setSort] = useState<Sort>(null);
  const [q, setQ] = useState("");
  const [group, setGroup] = useState("all");
  const load = () => api.get<RaidMats>("/api/prices/raid-mats").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null || !d.ready) return null;

  const sortBy = (key: SortKey) => setSort(sort?.key !== key ? { key, down: false } : !sort.down ? { key, down: true } : null);
  const head = (key: SortKey, label: string, aria?: string) => (
    <Table.Th ta={key === "name" ? undefined : "right"} aria-sort={sort?.key === key ? (sort.down ? "descending" : "ascending") : "none"}>
      <UnstyledButton className={css.sortHead} onClick={() => sortBy(key)} aria-label={aria}>
        {label}{sort?.key === key ? (sort.down ? <IconArrowDown size={12} aria-hidden /> : <IconArrowUp size={12} aria-hidden />) : null}
      </UnstyledButton>
    </Table.Th>
  );
  const wanted = q.trim().toLowerCase();
  const shown = d.groups
    .filter((g) => group === "all" || g.name === group)
    .map((g) => ({ name: g.name, rows: sorted(wanted ? g.rows.filter((r) => r.name.toLowerCase().includes(wanted) || r.uses_words.toLowerCase().includes(wanted)) : g.rows, sort) }))
    .filter((g) => g.rows.length > 0);
  const line = (r: RaidMatRow) => (
    <Table.Tr key={r.id}>
      <Table.Td>
        <Text size="sm" fw={600} className={css.itemName}><ItemName id={r.id} name={r.name} /></Text>
        {r.uses_words && <Text size="xs" c="dimmed">{r.uses_words}</Text>}
      </Table.Td>
      <Table.Td ta="right"><Text size="sm" className={css.num} c={r.low_words ? undefined : "dimmed"}>{r.low_words || DASH}</Text></Table.Td>
      <Table.Td ta="right">
        <Change words={r.change_words} up={r.up} />
        {r.usual_words && <Text size="xs" c="dimmed" className={css.num}>{r.usual_words}</Text>}
      </Table.Td>
      <Table.Td>{r.price && <Sparkline data={r.price} label={`${r.name}: lowest price over 30 days`} />}</Table.Td>
      <Table.Td ta="right"><Text size="sm" className={css.num} c={r.low === null ? "dimmed" : undefined}>{r.low === null ? DASH : r.qty}</Text></Table.Td>
      <Table.Td ta="right">
        <Change words={r.qty_change_words} up={r.qty_up} />
        {r.usual_qty !== null && <Text size="xs" c="dimmed" className={css.num}>{r.usual_qty}</Text>}
      </Table.Td>
      <Table.Td>{r.listed && <Sparkline data={r.listed} label={`${r.name}: how many were listed over 30 days`} />}</Table.Td>
    </Table.Tr>
  );

  return (
    <Card p={0}>
      {d.groups.length === 0 ? <Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text> : (
        <Stack gap={0}>
          <Group px="md" pt="sm" pb="xs" gap="md">
            <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder="part of a material's or a consumable's name" value={q}
              aria-label="Find a material by its name or what it goes into" onChange={(e) => setQ(e.currentTarget.value)} w={320}
              rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
            <SegmentedControl size="sm" value={group} onChange={setGroup} aria-label="Which group"
              data={[{ value: "all", label: "All" }, ...d.groups.map((g) => ({ value: g.name, label: g.name }))]} />
          </Group>
          <Table.ScrollContainer minWidth={900}>
            <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {head("name", "Material")}
                  {head("low", "Lowest")}
                  {head("change", "Usual", "Lowest against the usual")}
                  <Table.Th>30 days</Table.Th>
                  {head("qty", "Listed")}
                  {head("qty_change", "Usual", "Listed against the usual")}
                  <Table.Th>30 days</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {shown.length === 0 && (
                  <Table.Tr><Table.Td colSpan={COLS}><Text size="sm" c="dimmed">No material matches that name. Clear the filter to see them all.</Text></Table.Td></Table.Tr>
                )}
                {shown.map((g) => (
                  <Fragment key={g.name}>
                    <Table.Tr className={css.zoneRow}><Table.Td colSpan={COLS}><Text size="sm" fw={700}>{g.name}</Text></Table.Td></Table.Tr>
                    {g.rows.map(line)}
                  </Fragment>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Stack>
      )}
    </Card>
  );
}
