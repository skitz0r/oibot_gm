import { Fragment, useEffect, useState, type ReactNode } from "react";
import { ActionIcon, Card, CloseButton, Group, SegmentedControl, Stack, Table, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconChevronDown, IconChevronRight, IconSearch } from "@tabler/icons-react";
import { api, type CrateRow, type Crates } from "../api";
import { ItemName } from "../components/ItemName";
import { PriceStatus } from "../components/PriceStatus";
import { PageTitle, fail } from "../components/Page";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

/** The columns a member can sort by; null = the server's order (the cheapest per Favor first). */
type SortKey = "name" | "tier" | "favor" | "crate_low" | "fill" | "pays" | "net" | "per_favor";
type Sort = { key: SortKey; down: boolean } | null;
const DASH = "—";  // a missing figure (the Copy rule's bare dash)
const GROUP_KEPT = "oibot.crates.group";  // One list or By level, remembered in this browser only
const COLS = 9;

const value = (r: CrateRow, k: SortKey): number | string | null =>
  k === "name" ? r.name.toLowerCase() : k === "tier" ? r.tier_rank : k === "fill" ? (r.fill ? r.fill.cost : null) : r[k];
/** The rows in the chosen order: a row with no figure in that column always last, ties in the server's order. */
const sorted = (rows: CrateRow[], s: Sort): CrateRow[] => {
  if (!s) return rows;
  return rows.map((r, i) => ({ r, i, v: value(r, s.key) })).sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === b.v ? a.i - b.i : a.v === null ? 1 : -1;
    const c = typeof a.v === "string" ? a.v.localeCompare(b.v as string) : a.v - (b.v as number);
    return c === 0 ? a.i - b.i : s.down ? -c : c;
  }).map((x) => x.r);
};

/** A figure in the server's words, or a bare dash. */
const Money = ({ words, strong, gain }: { words: string; strong?: boolean; gain?: boolean }) => (
  <Text size="sm" fw={strong ? 700 : undefined} className={css.num} c={!words ? "dimmed" : gain ? "teal.4" : undefined}>{words || DASH}</Text>
);

/** The Crates page (a pane of Prices until 2026-12-16, now its own place in the rail's Tools) (the owner, 2026-12-16): every Merchant's Favor crate (GET /api/prices/crates, the
 *  version's crates.yaml, UNVERIFIED: the Favor heading carries a "!" whose tooltip names the source) — the crate's lowest
 *  price, the cheapest way to fill it, the money it pays back, what that leaves it costing and that cost per Favor. A row's
 *  arrow opens every way to fill it, each stack priced. Sorted by any column, grouped By level, filtered by a crate's or a
 *  fill's name. Every price is the server's words; the page composes none. The `prices` topic reloads it. */
export function CratesView() {
  const [d, setD] = useState<Crates | null>(null);
  const [sort, setSort] = useState<Sort>(null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [byTier, setByTier] = useState<boolean>(() => { try { return localStorage.getItem(GROUP_KEPT) === "tier"; } catch { return false; } });
  const load = () => api.get<Crates>("/api/prices/crates").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null) return null;
  // prices hidden, off or out of date: the server's sentence saying why stands in for the table
  if (!d.ready) return <PriceStatus words={d.words} />;

  const chooseGroup = (v: string) => {
    setByTier(v === "tier");
    try { localStorage.setItem(GROUP_KEPT, v); } catch { /* the choice just isn't kept */ }
  };
  const toggle = (id: number) => setOpen((o) => { const n = new Set(o); if (n.has(id)) n.delete(id); else n.add(id); return n; });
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
  const rows = sorted(wanted ? d.rows.filter((r) => r.name.toLowerCase().includes(wanted) || r.fills.some((f) => f.name.toLowerCase().includes(wanted))) : d.rows, sort);
  const groups: [string, CrateRow[]][] = [];
  if (byTier) {
    const at = new Map<string, CrateRow[]>();
    for (const r of rows) { if (!at.has(r.tier)) at.set(r.tier, []); at.get(r.tier)!.push(r); }
    groups.push(...[...at.entries()].sort(([a], [b]) => d.tiers.indexOf(a) - d.tiers.indexOf(b)));
  }
  const line = (r: CrateRow) => {
    const opened = open.has(r.id);
    return (
      <Fragment key={r.id}>
        <Table.Tr>
          <Table.Td>
            <Group gap={4} wrap="nowrap">
              <ActionIcon variant="subtle" color="gray" size="sm" onClick={() => toggle(r.id)} aria-expanded={opened}
                aria-label={`Every way to fill the ${r.name} crate`}>
                {opened ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
              </ActionIcon>
              <Text size="sm" fw={600} className={css.itemName}><ItemName id={r.id} name={r.name} /></Text>
            </Group>
          </Table.Td>
          <Table.Td><Text size="sm">{r.tier}</Text></Table.Td>
          <Table.Td ta="right"><Text size="sm" className={css.num} c={r.favor === null ? "dimmed" : undefined}>{r.favor ?? DASH}</Text></Table.Td>
          <Table.Td ta="right">
            <Money words={r.crate_words} />
            {r.crate_words && <Text size="xs" c="dimmed" className={css.num}>{r.crate_qty} listed</Text>}
          </Table.Td>
          <Table.Td>
            {r.fill ? (
              <>
                <Text size="sm">{r.fill.qty} × <ItemName id={r.fill.id} name={r.fill.name} /></Text>
                <Text size="xs" c="dimmed" className={css.num}>{r.fill.cost_words} · {r.fill.listed} listed</Text>
              </>
            ) : <Text size="sm" c="dimmed">{DASH}</Text>}
          </Table.Td>
          <Table.Td ta="right"><Money words={r.pays_words} /></Table.Td>
          <Table.Td ta="right"><Money words={r.net_words} gain={r.gain} /></Table.Td>
          <Table.Td ta="right"><Money words={r.per_favor_words} strong gain={r.gain} /></Table.Td>
        </Table.Tr>
        {opened && r.fills.map((f) => (
          <Table.Tr key={`${r.id}-${f.id}`} className={css.zoneRow}>
            <Table.Td colSpan={4} />
            <Table.Td><Text size="sm">{f.qty} × <ItemName id={f.id} name={f.name} /></Text></Table.Td>
            <Table.Td colSpan={3} ta="right">
              <Text size="sm" className={css.num} c={f.cost_words ? undefined : "dimmed"}>{f.cost_words ? `${f.cost_words} · ${f.each_words} each · ${f.listed} listed` : DASH}</Text>
            </Table.Td>
          </Table.Tr>
        ))}
      </Fragment>
    );
  };

  return (
    <>
    <PriceStatus words={d.words} />
    <Card p={0}>
      {d.rows.length === 0 ? <Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text> : (
        <Stack gap={0}>
          <Group px="md" pt="sm" pb="xs" gap="md">
            <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder="part of a crate's or an item's name" value={q}
              aria-label="Find a crate by its name or what fills it" onChange={(e) => setQ(e.currentTarget.value)} w={300}
              rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
            <SegmentedControl size="sm" value={byTier ? "tier" : "list"} onChange={chooseGroup} aria-label="Group the crates"
              data={[{ value: "list", label: "One list" }, { value: "tier", label: "By level" }]} />
          </Group>
          <Table.ScrollContainer minWidth={980}>
            <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  {head("name", "Crate", false)}
                  {head("tier", "Level", false)}
                  {head("favor", "Favor", true, unverified)}
                  {head("crate_low", "Buy crate")}
                  {head("fill", "Cheapest fill", false)}
                  {head("pays", "Pays back")}
                  {head("net", "Cost")}
                  {head("per_favor", "Per Favor")}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.length === 0 && (
                  <Table.Tr><Table.Td colSpan={COLS}><Text size="sm" c="dimmed">No crate matches that name. Clear the filter to see them all.</Text></Table.Td></Table.Tr>
                )}
                {groups.length > 0 ? groups.map(([tier, inTier]) => (
                  <Fragment key={tier}>
                    <Table.Tr className={css.zoneRow}>
                      <Table.Td colSpan={COLS}><Text size="sm" fw={700}>{tier} · {inTier.length}</Text></Table.Td>
                    </Table.Tr>
                    {inTier.map(line)}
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

/** /crates: the rail's Tools entry — the title, then the view (an old /prices/crates address lands here). */
export function CratesPage() {
  return (
    <Stack gap="lg" className={css.touch}>
      <PageTitle title="Crates" />
      <CratesView />
    </Stack>
  );
}
