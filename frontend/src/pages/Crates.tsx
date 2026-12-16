import { useEffect, useState, type ReactNode } from "react";
import { Card, CloseButton, Group, SegmentedControl, Stack, Table, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconSearch } from "@tabler/icons-react";
import { api, type CrateRow, type Crates } from "../api";
import { ItemName } from "../components/ItemName";
import { fail } from "../components/Page";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

/** The columns a member can sort by; null = the server's order (the cheapest Favor first). */
type SortKey = "name" | "tier" | "crate_low" | "fill_low" | "favor" | "total" | "per_favor";
type Sort = { key: SortKey; down: boolean } | null;
const DASH = "—";  // a missing figure (the Copy rule's bare dash)
const COLS = 7;

const value = (r: CrateRow, k: SortKey): number | string | null =>
  k === "name" ? r.name.toLowerCase() : k === "tier" ? r.tier_rank : r[k];
/** The rows in the chosen order: a row with no figure in that column always last, ties in the server's order. */
const sorted = (rows: CrateRow[], s: Sort): CrateRow[] => {
  if (!s) return rows;
  return rows.map((r, i) => ({ r, i, v: value(r, s.key) })).sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === b.v ? a.i - b.i : a.v === null ? 1 : -1;
    const c = typeof a.v === "string" ? a.v.localeCompare(b.v as string) : a.v - (b.v as number);
    return c === 0 ? a.i - b.i : s.down ? -c : c;
  }).map((x) => x.r);
};

/** The Prices page's Crates pane (the owner, 2026-12-16): every Waylaid Crate (GET /api/prices/crates, the version's
 *  crates.yaml, UNVERIFIED: the Reward heading carries a "!" whose tooltip names the source) — the crate's lowest price,
 *  each way to fill it at today's prices (the cheapest with enough listed in bold, one with too few listed dimmed), the
 *  Favor and silver it pays, crate and fill together, and what one Favor costs through it. A level filter, a name filter
 *  (a crate's or a fill's), and a sort by any column. Every figure is the server's words; the page composes none. The
 *  `prices` topic reloads it. */
export function CratesView() {
  const [d, setD] = useState<Crates | null>(null);
  const [sort, setSort] = useState<Sort>(null);
  const [q, setQ] = useState("");
  const [tier, setTier] = useState("all");
  const load = () => api.get<Crates>("/api/prices/crates").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null || !d.ready) return null;

  const sortBy = (key: SortKey) => setSort(sort?.key !== key ? { key, down: false } : !sort.down ? { key, down: true } : null);
  const head = (key: SortKey, label: string, right = true, mark?: ReactNode) => (
    <Table.Th ta={right ? "right" : undefined} aria-sort={sort?.key === key ? (sort.down ? "descending" : "ascending") : "none"}>
      <Group gap={4} wrap="nowrap" justify={right ? "flex-end" : undefined}>
        <UnstyledButton className={css.sortHead} onClick={() => sortBy(key)}>
          {label}{sort?.key === key ? (sort.down ? <IconArrowDown size={12} aria-hidden /> : <IconArrowUp size={12} aria-hidden />) : null}
        </UnstyledButton>
        {mark}
      </Group>
    </Table.Th>
  );
  const unverified = d.source_words ? (
    <Tooltip multiline w={280} label={d.source_words}>
      <Text component="span" size="sm" fw={800} c="yellow.5" aria-label={d.source_words} className={css.unverified}>!</Text>
    </Tooltip>
  ) : undefined;
  const wanted = q.trim().toLowerCase();
  const rows = sorted(d.rows.filter((r) => (tier === "all" || r.tier === tier)
    && (!wanted || r.name.toLowerCase().includes(wanted) || r.fills.some((f) => f.name.toLowerCase().includes(wanted)))), sort);
  const figure = (words: string, strong = false) => (
    <Text size="sm" fw={strong ? 700 : undefined} className={css.num} c={words ? undefined : "dimmed"}>{words || DASH}</Text>
  );
  const line = (r: CrateRow) => (
    <Table.Tr key={r.id}>
      <Table.Td><Text size="sm" fw={600} className={css.itemName}><ItemName id={r.id} name={r.name} /></Text></Table.Td>
      <Table.Td><Text size="sm">{r.tier || DASH}</Text></Table.Td>
      <Table.Td ta="right">
        {figure(r.crate_words)}
        {r.crate_words && <Text size="xs" c="dimmed" className={css.num}>{r.crate_qty} listed</Text>}
      </Table.Td>
      <Table.Td>
        <Stack gap={2}>
          {r.fills.map((f) => (
            <Group key={f.id} gap="xs" wrap="nowrap" justify="space-between">
              <Text size="xs" fw={f.id === r.best_id ? 700 : undefined} c={f.short ? "dimmed" : undefined} className={css.itemName}>
                {f.qty} × <ItemName id={f.id} name={f.name} />
              </Text>
              <Text size="xs" fw={f.id === r.best_id ? 700 : undefined} c={f.short ? "dimmed" : undefined} className={css.num}>
                {f.cost_words || DASH}
              </Text>
            </Group>
          ))}
        </Stack>
      </Table.Td>
      <Table.Td ta="right">{figure(r.reward_words)}</Table.Td>
      <Table.Td ta="right">{figure(r.total_words)}</Table.Td>
      <Table.Td ta="right">{figure(r.per_favor_words, true)}</Table.Td>
    </Table.Tr>
  );

  return (
    <Card p={0}>
      {d.rows.length === 0 ? <Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text> : (
        <Stack gap={0}>
          <Group px="md" pt="sm" pb="xs" gap="md">
            <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder="part of a crate's or a material's name" value={q}
              aria-label="Find a crate by its name or what fills it" onChange={(e) => setQ(e.currentTarget.value)} w={300}
              rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
            <SegmentedControl size="sm" value={tier} onChange={setTier} aria-label="Which level"
              data={[{ value: "all", label: "All" }, ...d.tiers.map((t) => ({ value: t, label: t }))]} />
          </Group>
          <Table.ScrollContainer minWidth={980}>
            <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {head("name", "Crate", false)}
                  {head("tier", "Level", false)}
                  {head("crate_low", "Price")}
                  {head("fill_low", "Fill", false)}
                  {head("favor", "Reward", true, unverified)}
                  {head("total", "Crate + fill")}
                  {head("per_favor", "Per Favor")}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.length === 0 && (
                  <Table.Tr><Table.Td colSpan={COLS}><Text size="sm" c="dimmed">No crate matches that name. Clear the filter to see them all.</Text></Table.Td></Table.Tr>
                )}
                {rows.map(line)}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Stack>
      )}
    </Card>
  );
}
