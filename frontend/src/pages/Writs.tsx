import { useEffect, useState } from "react";
import { Card, CloseButton, Group, Stack, Table, Text, TextInput, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconSearch } from "@tabler/icons-react";
import { api, type WritRow, type Writs } from "../api";
import { ItemName } from "../components/ItemName";
import { fail } from "../components/Page";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

/** The table's columns a member can sort by; null = the server's order (the cheapest writ and item together first). */
type SortKey = "name" | "writ_low" | "item_low" | "total";
type Sort = { key: SortKey; down: boolean } | null;
const DASH = "—";  // a missing figure (the Copy rule's bare dash)

/** The rows in the chosen order: a row with no figure in that column always last, ties in the server's order. */
const sorted = (rows: WritRow[], s: Sort): WritRow[] => {
  if (!s) return rows;
  return rows.map((r, i) => ({ r, i, v: s.key === "name" ? r.name.toLowerCase() : r[s.key] })).sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === b.v ? a.i - b.i : a.v === null ? 1 : -1;
    const c = typeof a.v === "string" ? a.v.localeCompare(b.v as string) : a.v - (b.v as number);
    return c === 0 ? a.i - b.i : s.down ? -c : c;
  }).map((x) => x.r);
};

/** A price in the server's words with how many are listed under it, or a bare dash. */
function Priced({ words, qty }: { words: string; qty: number }) {
  if (!words) return <Text size="sm" c="dimmed" className={css.num}>{DASH}</Text>;
  return (
    <>
      <Text size="sm" className={css.num}>{words}</Text>
      <Text size="xs" c="dimmed" className={css.num}>{qty} listed</Text>
    </>
  );
}

/** The Prices page's Writs pane (the owner, 2026-12-09): every Craftsman's Writ (GET /api/prices/writs) — the item it
 *  asks for, the writ's lowest price, the item's, and both together — in a table sorted by any column (a press: lowest
 *  first, then highest, then the server's order; a name A to Z first). Every price is the server's words; the page
 *  composes none. The `prices` topic reloads it. */
export function WritsView() {
  const [d, setD] = useState<Writs | null>(null);
  const [sort, setSort] = useState<Sort>(null);
  const [q, setQ] = useState("");
  const load = () => api.get<Writs>("/api/prices/writs").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null || !d.ready) return null;

  const sortBy = (key: SortKey) => {
    const next: Sort = sort?.key !== key ? { key, down: false } : !sort.down ? { key, down: true } : null;
    setSort(next);
  };
  const head = (key: SortKey, label: string, right = true) => (
    <Table.Th ta={right ? "right" : undefined} aria-sort={sort?.key === key ? (sort.down ? "descending" : "ascending") : "none"}>
      <UnstyledButton className={css.sortHead} onClick={() => sortBy(key)}>
        {label}{sort?.key === key ? (sort.down ? <IconArrowDown size={12} aria-hidden /> : <IconArrowUp size={12} aria-hidden />) : null}
      </UnstyledButton>
    </Table.Th>
  );
  const wanted = q.trim().toLowerCase();
  const rows = sorted(wanted ? d.rows.filter((r) => r.name.toLowerCase().includes(wanted)) : d.rows, sort);

  return (
    <Card p={0}>
      {d.rows.length === 0 ? <Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text> : (
        <Stack gap={0}>
          <Group px="md" pt="sm" pb="xs">
            <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder="part of an item's name" value={q} aria-label="Find a writ by its item's name"
              onChange={(e) => setQ(e.currentTarget.value)} w={280}
              rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
          </Group>
          <Table.ScrollContainer minWidth={620}>
            <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {head("name", "Writ for", false)}
                  {head("writ_low", "Writ")}
                  {head("item_low", "Item")}
                  {head("total", "Writ + item")}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.length === 0 && (
                  <Table.Tr><Table.Td colSpan={4}><Text size="sm" c="dimmed">No writ asks for an item with that name. Clear the filter to see them all.</Text></Table.Td></Table.Tr>
                )}
                {rows.map((r) => (
                  <Table.Tr key={r.id}>
                    <Table.Td><Text size="sm" fw={600} className={css.itemName}><ItemName id={r.item_id ?? r.id} name={r.name} /></Text></Table.Td>
                    <Table.Td ta="right"><Priced words={r.writ_words} qty={r.writ_qty} /></Table.Td>
                    <Table.Td ta="right"><Priced words={r.item_words} qty={r.item_qty} /></Table.Td>
                    <Table.Td ta="right"><Text size="sm" fw={700} className={css.num} c={r.total_words ? undefined : "dimmed"}>{r.total_words || DASH}</Text></Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Stack>
      )}
    </Card>
  );
}
