import { Fragment, useEffect, useState, type ReactNode } from "react";
import { ActionIcon, Card, CloseButton, CopyButton, Group, SegmentedControl, Stack, Table, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconCheck, IconCircleCheck, IconCopy, IconSearch } from "@tabler/icons-react";
import { api, type WritRow, type Writs } from "../api";
import { ItemName } from "../components/ItemName";
import { PriceStatus } from "../components/PriceStatus";
import { PageTitle, fail } from "../components/Page";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

/** The table's columns a member can sort by; null = the server's order (the cheapest writ and item together first). */
type SortKey = "name" | "tier" | "zone" | "writ_low" | "item_low" | "total" | "profit";
type Sort = { key: SortKey; down: boolean } | null;
const DASH = "—";  // a missing figure (the Copy rule's bare dash)
const GROUP_KEPT = "oibot.writs.group";  // One list, By level or By zone, remembered in this browser only
type GroupBy = "list" | "tier" | "zone";

const value = (r: WritRow, k: SortKey): number | string | null =>
  k === "name" ? r.name.toLowerCase() : k === "zone" ? (r.zone ? r.zone.toLowerCase() : null) : k === "tier" ? r.tier_rank : r[k];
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

/** The Writs page (a pane of Prices until 2026-12-16, now its own place in the rail's Tools) (the owner, 2026-12-09): every Craftsman's Writ (GET /api/prices/writs) — the item it
 *  asks for, where it is turned in (the version's writs.yaml, UNVERIFIED: the heading carries a "!" whose tooltip names
 *  the source), the writ's lowest price, the item's, and both together — in a table sorted by any column (a press:
 *  lowest / A to Z first, then the other way, then the server's order) and, By zone, grouped under each turn-in zone
 *  (A to Z, the unplaced last, the server's no_zone_words); Level = the order's level (the server's `tiers` lowest first,
 *  sorted by tier_rank), and By level groups under each, lowest first. The last column copies the row's `check` — a /run line
 *  that asks the game whether the writ's quest is done (CopyButton; the tooltip is the server's check_words). Every price is the server's words; the page composes none.
 *  Expected profit = the level's average Coin Pouch less writ and item (its "!" names the averages and their source);
 *  its first press sorts highest first. The `prices` topic reloads it. */
export function WritsView() {
  const [d, setD] = useState<Writs | null>(null);
  const [sort, setSort] = useState<Sort>(null);
  const [q, setQ] = useState("");
  const [groupBy, setGroupBy] = useState<GroupBy>(() => { try { const g = localStorage.getItem(GROUP_KEPT); return g === "zone" || g === "tier" ? g : "list"; } catch { return "list"; } });
  const load = () => api.get<Writs>("/api/prices/writs").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null) return null;
  // prices hidden, off or out of date: the server's sentence saying why stands in for the table
  if (!d.ready) return <PriceStatus words={d.words} />;

  const chooseGroup = (v: string) => {
    setGroupBy(v as GroupBy);
    try { localStorage.setItem(GROUP_KEPT, v); } catch { /* the choice just isn't kept */ }
  };
  const sortBy = (key: SortKey) => {
    const first = key === "profit";  // the best profit comes first, so it starts highest first
    const next: Sort = sort?.key !== key ? { key, down: first } : sort.down === first ? { key, down: !first } : null;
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
  const tiers = d.tiers.length > 0;  // the version knows the orders' levels: a Level column
  const byZone = places && groupBy === "zone";
  const byTier = tiers && groupBy === "tier";
  const profits = !!d.pays_words;  // the version knows what a turn-in pays: an Expected profit column
  const cols = (places ? 5 : 4) + (profits ? 1 : 0) + (checks ? 1 : 0) + (tiers ? 1 : 0);
  const wanted = q.trim().toLowerCase();
  const rows = sorted(wanted ? d.rows.filter((r) => r.name.toLowerCase().includes(wanted) || r.zone.toLowerCase().includes(wanted) || r.place.toLowerCase().includes(wanted)) : d.rows, sort);
  // By zone: one group per turn-in zone, A to Z; By level: one per level, lowest first; the rows with none on record
  // last; each group keeps the table's order
  const groups: [string, WritRow[]][] = [];
  if (byZone || byTier) {
    const at = new Map<string, WritRow[]>();
    for (const r of rows) { const k = byZone ? r.zone : r.tier; if (!at.has(k)) at.set(k, []); at.get(k)!.push(r); }
    const rank = (k: string) => (k === "" ? 1e9 : byTier ? d.tiers.indexOf(k) : 0);
    groups.push(...[...at.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b)));
  }
  const noGroup = byZone ? d.no_zone_words : d.no_tier_words;
  const mark = (words: string) => (
    <Tooltip multiline w={280} label={words}>
      <Text component="span" size="sm" fw={800} c="yellow.5" aria-label={words} className={css.unverified}>!</Text>
    </Tooltip>
  );
  const unverified = mark(d.places_words);
  const line = (r: WritRow) => (
    <Table.Tr key={r.id}>
      <Table.Td><Text size="sm" fw={600} className={css.itemName}><ItemName id={r.item_id ?? r.id} name={r.name} />{r.need > 1 ? ` ×${r.need}` : ""}</Text></Table.Td>
      {tiers && <Table.Td><Text size="sm" c={r.tier ? undefined : "dimmed"}>{r.tier || DASH}</Text></Table.Td>}
      {places && (
        <Table.Td>
          {r.zone ? (
            <>
              <Group gap={4} wrap="nowrap">
                <Text size="sm">{r.zone}</Text>
                {r.verified && (
                  <Tooltip label={d.verified_words}>
                    <IconCircleCheck size={14} color="var(--mantine-color-teal-4)" aria-label={d.verified_words} />
                  </Tooltip>
                )}
              </Group>
              {(r.place || r.customer) && <Text size="xs" c="dimmed">{[r.place, r.customer, r.at].filter(Boolean).join(" · ")}</Text>}
            </>
          ) : <Text size="sm" c="dimmed">{DASH}</Text>}
        </Table.Td>
      )}
      <Table.Td ta="right"><Priced words={r.writ_words} qty={r.writ_qty} /></Table.Td>
      <Table.Td ta="right"><Priced words={r.item_words} qty={r.item_qty} /></Table.Td>
      <Table.Td ta="right"><Text size="sm" fw={700} className={css.num} c={r.total_words ? undefined : "dimmed"}>{r.total_words || DASH}</Text></Table.Td>
      {profits && <Table.Td ta="right"><Text size="sm" fw={700} className={css.num} c={!r.profit_words ? "dimmed" : r.profit! > 0 ? "teal.4" : undefined}>{r.profit_words || DASH}</Text></Table.Td>}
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
    <>
    <PriceStatus words={d.words} />
    <Card p={0}>
      {d.rows.length === 0 ? <Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text> : (
        <Stack gap={0}>
          <Group px="md" pt="sm" pb="xs" gap="md">
            <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder={places ? "part of an item's or a zone's name" : "part of an item's name"} value={q}
              aria-label="Find a writ by its item or zone" onChange={(e) => setQ(e.currentTarget.value)} w={300}
              rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
            {(places || tiers) && (
              <SegmentedControl size="sm" value={byZone ? "zone" : byTier ? "tier" : "list"} onChange={chooseGroup} aria-label="Group the writs"
                data={[{ value: "list", label: "One list" }, ...(tiers ? [{ value: "tier", label: "By level" }] : []),
                  ...(places ? [{ value: "zone", label: "By zone" }] : [])]} />
            )}
          </Group>
          <Table.ScrollContainer minWidth={(places ? 820 : 620) + (checks ? 50 : 0) + (tiers ? 110 : 0) + (profits ? 110 : 0)}>
            <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {head("name", "Writ for", false)}
                  {tiers && head("tier", "Level", false)}
                  {places && head("zone", "Turn in", false, unverified)}
                  {head("writ_low", "Writ")}
                  {head("item_low", "Item")}
                  {head("total", "Writ + item")}
                  {profits && head("profit", "Expected profit", true, mark(d.pays_words))}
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
                      <Table.Td colSpan={cols}><Text size="sm" fw={700}>{zone || noGroup} · {inZone.length}</Text></Table.Td>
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
    </>
  );
}

/** /writs: the rail's Tools entry — the title, then the view (an old /prices/writs address lands here). */
export function WritsPage() {
  return (
    <Stack gap="lg" className={css.touch}>
      <PageTitle title="Writs" />
      <WritsView />
    </Stack>
  );
}
