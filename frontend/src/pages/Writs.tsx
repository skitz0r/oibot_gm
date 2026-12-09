import { Fragment, useEffect, useState, type ReactNode } from "react";
import { ActionIcon, Card, CloseButton, CopyButton, Group, SegmentedControl, Stack, Table, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconCheck, IconCopy, IconSearch } from "@tabler/icons-react";
import { api, type WritRow, type Writs } from "../api";
import { ItemName } from "../components/ItemName";
import { fail } from "../components/Page";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

/** The table's columns a member can sort by; null = the server's order (the cheapest writ and item together first). */
type SortKey = "name" | "zone" | "writ_low" | "item_low" | "total";
type Sort = { key: SortKey; down: boolean } | null;
const DASH = "—";  // a missing figure (the Copy rule's bare dash)
const GROUP_KEPT = "oibot.writs.group";  // One list or By zone, remembered in this browser only

const value = (r: WritRow, k: SortKey): number | string | null =>
  k === "name" ? r.name.toLowerCase() : k === "zone" ? (r.zone ? r.zone.toLowerCase() : null) : r[k];
/** The rows in the chosen order: a row with no figure in that column always last, ties in the server's order. */
const sorted = (rows: WritRow[], s: Sort): WritRow[] => {
  if (!s) return rows;
  return rows.map((r, i) => ({ r, i, v: value(r, s.key) })).sort((a, b) => {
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
 *  asks for, where it is turned in (the version's writs.yaml, UNVERIFIED: the heading carries a "!" whose tooltip names
 *  the source), the writ's lowest price, the item's, and both together — in a table sorted by any column (a press:
 *  lowest / A to Z first, then the other way, then the server's order) and, By zone, grouped under each turn-in zone
 *  (A to Z, the unplaced last, the server's no_zone_words). The last column copies the row's `check` — a /run line
 *  that asks the game whether the writ's quest is done (CopyButton; the tooltip is the server's check_words). Every price is the server's words; the page composes none.
 *  The `prices` topic reloads it. */
export function WritsView() {
  const [d, setD] = useState<Writs | null>(null);
  const [sort, setSort] = useState<Sort>(null);
  const [q, setQ] = useState("");
  const [byZone, setByZone] = useState(() => { try { return localStorage.getItem(GROUP_KEPT) === "zone"; } catch { return false; } });
  const load = () => api.get<Writs>("/api/prices/writs").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null || !d.ready) return null;

  const chooseGroup = (v: string) => {
    setByZone(v === "zone");
    try { localStorage.setItem(GROUP_KEPT, v); } catch { /* the choice just isn't kept */ }
  };
  const sortBy = (key: SortKey) => {
    const next: Sort = sort?.key !== key ? { key, down: false } : !sort.down ? { key, down: true } : null;
    setSort(next);
  };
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
  const places = d.places;
  const checks = !!d.check_words;  // the version knows the writs' quests: a copy button per row
  const cols = (places ? 5 : 4) + (checks ? 1 : 0);
  const wanted = q.trim().toLowerCase();
  const rows = sorted(wanted ? d.rows.filter((r) => r.name.toLowerCase().includes(wanted) || r.zone.toLowerCase().includes(wanted)) : d.rows, sort);
  // By zone: one group per turn-in zone, A to Z, the writs with none on record last; each group keeps the table's order
  const groups: [string, WritRow[]][] = [];
  if (places && byZone) {
    const at = new Map<string, WritRow[]>();
    for (const r of rows) { const k = r.zone; if (!at.has(k)) at.set(k, []); at.get(k)!.push(r); }
    groups.push(...[...at.entries()].sort(([a], [b]) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b))));
  }
  const unverified = (
    <Tooltip multiline w={280} label={d.places_words}>
      <Text component="span" size="sm" fw={800} c="yellow.5" aria-label={d.places_words} className={css.unverified}>!</Text>
    </Tooltip>
  );
  const line = (r: WritRow) => (
    <Table.Tr key={r.id}>
      <Table.Td><Text size="sm" fw={600} className={css.itemName}><ItemName id={r.item_id ?? r.id} name={r.name} /></Text></Table.Td>
      {places && (
        <Table.Td>
          {r.zone ? (
            <>
              <Text size="sm">{r.zone}</Text>
              {r.customer && <Text size="xs" c="dimmed">{r.customer}{r.at ? ` · ${r.at}` : ""}</Text>}
            </>
          ) : <Text size="sm" c="dimmed">{DASH}</Text>}
        </Table.Td>
      )}
      <Table.Td ta="right"><Priced words={r.writ_words} qty={r.writ_qty} /></Table.Td>
      <Table.Td ta="right"><Priced words={r.item_words} qty={r.item_qty} /></Table.Td>
      <Table.Td ta="right"><Text size="sm" fw={700} className={css.num} c={r.total_words ? undefined : "dimmed"}>{r.total_words || DASH}</Text></Table.Td>
      {checks && (
        <Table.Td ta="right">
          {r.check && (
            <CopyButton value={r.check} timeout={1500}>
              {({ copied, copy }) => (
                <Tooltip multiline w={260} label={copied ? "Copied" : d.check_words}>
                  <ActionIcon variant="subtle" color={copied ? "teal" : "gray"} onClick={copy} aria-label={`Copy the check for the ${r.name} writ`}>
                    {copied ? <IconCheck size={16} /> : <IconCopy size={16} />}
                  </ActionIcon>
                </Tooltip>
              )}
            </CopyButton>
          )}
        </Table.Td>
      )}
    </Table.Tr>
  );

  return (
    <Card p={0}>
      {d.rows.length === 0 ? <Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text> : (
        <Stack gap={0}>
          <Group px="md" pt="sm" pb="xs" gap="md">
            <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder={places ? "part of an item's or a zone's name" : "part of an item's name"} value={q}
              aria-label="Find a writ by its item or zone" onChange={(e) => setQ(e.currentTarget.value)} w={300}
              rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
            {places && (
              <SegmentedControl size="sm" value={byZone ? "zone" : "list"} onChange={chooseGroup} aria-label="Group the writs"
                data={[{ value: "list", label: "One list" }, { value: "zone", label: "By zone" }]} />
            )}
          </Group>
          <Table.ScrollContainer minWidth={(places ? 820 : 620) + (checks ? 50 : 0)}>
            <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {head("name", "Writ for", false)}
                  {places && head("zone", "Turn in", false, unverified)}
                  {head("writ_low", "Writ")}
                  {head("item_low", "Item")}
                  {head("total", "Writ + item")}
                  {checks && <Table.Th aria-label="Done yet" />}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.length === 0 && (
                  <Table.Tr><Table.Td colSpan={cols}><Text size="sm" c="dimmed">No writ matches that name. Clear the filter to see them all.</Text></Table.Td></Table.Tr>
                )}
                {groups.length > 0 ? groups.map(([zone, inZone]) => (
                  <Fragment key={zone || "-"}>
                    <Table.Tr className={css.zoneRow}>
                      <Table.Td colSpan={cols}><Text size="sm" fw={700}>{zone || d.no_zone_words} · {inZone.length}</Text></Table.Td>
                    </Table.Tr>
                    {inZone.map(line)}
                  </Fragment>
                )) : rows.map(line)}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Stack>
      )}
    </Card>
  );
}
