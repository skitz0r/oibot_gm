import { Fragment, useEffect, useState } from "react";
import { Box, Card, Group, Loader, SegmentedControl, Stack, Table, Text, Title, UnstyledButton } from "@mantine/core";
import { IconChevronDown, IconChevronRight } from "@tabler/icons-react";
import { api, type WeeklyCycle, type WeeklyRow, type WeeklyWeek } from "../api";
import { ItemName } from "../components/ItemName";
import { CardHeader, fail } from "../components/Page";
import { trendOf } from "../components/PriceChart";
import { useLive } from "../hooks/useLive";
import css from "./prices.module.css";

const DASH = "—";  // a week with no figure (the Copy rule's bare dash)
const W = 1000;
const HOURS = 168;
const BUY = "rgba(43, 108, 176, 0.11)";  // the cheapest 24 h of the raid week
const SELL = "rgba(194, 94, 0, 0.11)";  // the dearest
const LINE: Record<string, { stroke: string; width: number; dash?: string }> = {
  consumables: { stroke: "var(--mantine-color-text)", width: 2.6 },
  materials: { stroke: "var(--mantine-color-dimmed)", width: 1.6, dash: "6 4" },
  everything: { stroke: "var(--mantine-color-default-border)", width: 1.6 },
};

/** A week from the reset as lines of % against each item's trend, one value per `bin_hours`, the Buy and Sell bands
 *  behind, each calendar day ruled and named under it, and where the week is now. Drawn by the page from the server's
 *  numbers; no figure is worked out here. */
function WeekChart({ week, series, height, label }: { week: WeeklyWeek; series: { key: string; values: (number | null)[] }[]; height: number; label: string }) {
  const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  const top = Math.max(4, ...all.map((v) => Math.abs(v))) * 1.15;
  const x = (h: number) => (h / HOURS) * W;
  const y = (v: number) => 8 + ((top - v) / (2 * top)) * (height - 16);
  const path = (vals: (number | null)[]) => {
    let d = "";
    let pen = false;
    vals.forEach((v, b) => {
      if (v === null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(b * week.bin_hours + week.bin_hours / 2).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return d;
  };
  const nowBin = Math.min(series[0].values.length - 1, Math.floor(week.now_hours / week.bin_hours));
  const nowV = series[0].values[nowBin];
  const band = (b: { from_hours: number; to_hours: number } | null, fill: string, word: string) => b && (
    <g>
      <rect x={x(b.from_hours)} y={0} width={x(b.to_hours) - x(b.from_hours)} height={height} fill={fill} />
      <text x={(x(b.from_hours) + x(b.to_hours)) / 2} y={16} textAnchor="middle" fontSize={12} letterSpacing="0.14em" fill="var(--mantine-color-dimmed)">{word}</text>
    </g>
  );
  return (
    <svg viewBox={`0 0 ${W} ${height + 24}`} width="100%" role="img" aria-label={label} style={{ display: "block" }}>
      {band(week.buy, BUY, "BUY")}
      {band(week.sell, SELL, "SELL")}
      {week.days.slice(1).map((d) => <line key={d.from_hours} x1={x(d.from_hours)} x2={x(d.from_hours)} y1={0} y2={height} stroke="var(--mantine-color-default-border)" />)}
      <line x1={0} x2={W} y1={y(0)} y2={y(0)} stroke="var(--mantine-color-dimmed)" strokeDasharray="3 4" />
      {series.map((s) => {
        const l = LINE[s.key] || LINE.consumables;
        return <path key={s.key} d={path(s.values)} fill="none" stroke={l.stroke} strokeWidth={l.width} strokeDasharray={l.dash} strokeLinejoin="round" />;
      }).reverse()}
      <line x1={x(week.now_hours)} x2={x(week.now_hours)} y1={0} y2={height} stroke="var(--mantine-color-text)" />
      {nowV !== null && <circle cx={x(week.now_hours)} cy={y(nowV)} r={5.5} fill="var(--mark, var(--mantine-color-yellow-4))" stroke="var(--mantine-color-text)" strokeWidth={2} />}
      <text x={x(week.now_hours) + 7} y={height - 6} fontSize={12} letterSpacing="0.14em" fill="var(--mantine-color-text)">NOW</text>
      {week.days.map((d) => (
        <text key={d.from_hours} x={(x(d.from_hours) + x(d.to_hours)) / 2} y={height + 17} textAnchor="middle" fontSize={13} fill="var(--mantine-color-dimmed)">{d.label}</text>
      ))}
    </svg>
  );
}

/** One tile of the week: its name, the time it is next, its % against the usual. */
function Tile({ name, t, strong }: { name: string; t: { when_words: string; change_words: string; up: boolean | null } | null; strong?: boolean }) {
  if (!t) return null;
  return (
    <div style={{ flex: "1 1 200px", border: `1px solid var(${strong ? "--mantine-color-text" : "--mantine-color-default-border"})`, padding: "10px 14px" }}>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600} style={{ letterSpacing: ".12em" }}>{name}</Text>
      <Text fw={600} size="lg">{t.when_words}</Text>
      <Text size="sm" fw={600} className={css.num} style={{ color: trendOf(t.up) }}>{t.change_words}</Text>
    </div>
  );
}

/** What a reset made after the cut: the server's words, coloured by its `up`; a bare dash without a figure. */
function Made({ m }: { m: { change_words: string; up: boolean | null } | null }) {
  if (!m) return <Text size="sm" c="dimmed" className={css.num}>{DASH}</Text>;
  return <Text size="sm" fw={700} className={css.num} style={{ color: trendOf(m.up) }}>{m.change_words}</Text>;
}

/** The Prices page's Weekly cycle pane (the owner, 2026-12-17; GET /api/prices/weekly = price_cycle.view): the raid week
 *  for raid consumables, their materials and everything listed — the next cheapest and dearest times, now, and the chart
 *  with its Buy and Sell bands — then the raid consumables and materials whose every judged reset paid after the cut (a
 *  column per reset, the newest 'so far' while its sell window runs), then those that lost after the cut some weeks
 *  (folded). A row opens to its own week, what each reset bought and sold at, and its own cheapest and dearest times.
 *  Every figure is the server's; the `prices` topic reloads it. */
export function WeeklyCycleView() {
  const [d, setD] = useState<WeeklyCycle | null>(null);
  const [kind, setKind] = useState("all");
  const [open, setOpen] = useState<number | null>(null);
  const [some, setSome] = useState(false);
  const load = () => api.get<WeeklyCycle>("/api/prices/weekly").then(setD).catch(fail);
  useEffect(() => { load(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["prices"]);
  if (d === null) return <Card><Group justify="center" py="xl"><Loader size="sm" aria-label="Loading the weekly cycle" /></Group></Card>;
  if (!d.ready) return null;
  if (!d.week) return <Card><Text size="sm" c="dimmed" px="md" py="sm">{d.none_words}</Text></Card>;
  const week = d.week;
  const cols = d.columns;
  const span = 4 + cols.length;
  const pick = (rows: WeeklyRow[]) => rows.filter((r) => kind === "all" || r.kind === kind);

  const line = (r: WeeklyRow, at: string) => {
    const isOpen = open === r.id;
    return (
      <Fragment key={`${at}-${r.id}`}>
        <Table.Tr className={css.opens} onClick={() => setOpen(isOpen ? null : r.id)} aria-expanded={isOpen}>
          <Table.Td w={28} c="dimmed">{isOpen ? <IconChevronDown size={14} aria-hidden /> : <IconChevronRight size={14} aria-hidden />}</Table.Td>
          <Table.Td><Text size="sm" fw={600} className={css.itemName}><ItemName id={r.id} name={r.name} /></Text></Table.Td>
          <Table.Td ta="right"><Text size="sm" className={css.num} c={r.low_words ? undefined : "dimmed"}>{r.low_words || DASH}</Text></Table.Td>
          <Table.Td ta="right"><Text size="sm" c="dimmed" className={css.num}>{r.low_words ? r.qty : DASH}</Text></Table.Td>
          {r.made.map((m, i) => <Table.Td key={cols[i].at} ta="right"><Made m={m} /></Table.Td>)}
        </Table.Tr>
        {isOpen && (
          <Table.Tr>
            <Table.Td />
            <Table.Td colSpan={span - 1}>
              <Group align="flex-start" gap="xl" wrap="wrap" py="xs">
                <div style={{ flex: "2 1 420px", minWidth: 0 }}>
                  <WeekChart week={week} series={[{ key: "consumables", values: r.week }]} height={130} label={`${r.name}: its raid week`} />
                </div>
                <Stack gap="xs" style={{ flex: "1 1 280px" }}>
                  <Table className={css.holdTable} verticalSpacing={4}>
                    <Table.Thead><Table.Tr><Table.Th>Week</Table.Th><Table.Th ta="right">Bought</Table.Th><Table.Th ta="right">Sold</Table.Th><Table.Th ta="right">Made</Table.Th></Table.Tr></Table.Thead>
                    <Table.Tbody>
                      {r.trades.map((t) => (
                        <Table.Tr key={t.label}>
                          <Table.Td><Text size="sm">{t.so_far ? `${t.label}, so far` : t.label}</Text></Table.Td>
                          <Table.Td ta="right"><Text size="sm" className={css.num}>{t.bought_words}</Text></Table.Td>
                          <Table.Td ta="right"><Text size="sm" className={css.num}>{t.sold_words}</Text></Table.Td>
                          <Table.Td ta="right"><Made m={t} /></Table.Td>
                        </Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                  {r.cheapest_words && <Text size="sm"><Text span size="xs" c="dimmed" tt="uppercase" fw={600}>Its cheapest </Text>{r.cheapest_words}</Text>}
                  {r.dearest_words && <Text size="sm"><Text span size="xs" c="dimmed" tt="uppercase" fw={600}>Its dearest </Text>{r.dearest_words}</Text>}
                </Stack>
              </Group>
            </Table.Td>
          </Table.Tr>
        )}
      </Fragment>
    );
  };

  const table = (rows: WeeklyRow[], at: string, empty: string) => (
    <Table.ScrollContainer minWidth={760}>
      <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th colSpan={4} />
            <Table.Th colSpan={cols.length} ta="center" style={{ borderBottom: "1px solid var(--mantine-color-dimmed)" }}>Made after the cut</Table.Th>
          </Table.Tr>
          <Table.Tr>
            <Table.Th />
            <Table.Th>Item</Table.Th>
            <Table.Th ta="right">Now</Table.Th>
            <Table.Th ta="right">Listed</Table.Th>
            {cols.map((c) => <Table.Th key={c.at} ta="right">{c.so_far ? `${c.label}, so far` : c.label}</Table.Th>)}
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.length === 0 && <Table.Tr><Table.Td colSpan={span}><Text size="sm" c="dimmed">{empty}</Text></Table.Td></Table.Tr>}
          {rows.map((r) => line(r, at))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
  const what = kind === "consumable" ? "raid consumable" : kind === "material" ? "material" : "raid consumable or material";
  const every = pick(d.every);
  const lost = pick(d.some);

  return (
    <Stack gap="lg">
      <Card>
        <CardHeader title="The raid week" hint={week.resets_words} />
        <Box p="md">
          <Group gap="sm" mb="xs" align="stretch">
            <Tile name="Cheapest" t={week.cheapest} />
            <Tile name="Dearest" t={week.dearest} />
            <Tile name="Now" t={week.now} strong />
          </Group>
          <WeekChart week={week} series={week.series} height={230} label="The raid week from the reset" />
          <Group gap="lg" mt={4}>
            {week.series.map((s) => {
              const l = LINE[s.key] || LINE.consumables;
              return (
                <Group key={s.key} gap={6}>
                  <svg width={22} height={6} aria-hidden><line x1={0} x2={22} y1={3} y2={3} stroke={l.stroke} strokeWidth={l.width} strokeDasharray={l.dash} /></svg>
                  <Text size="sm" c="dimmed">{s.label}</Text>
                </Group>
              );
            })}
          </Group>
        </Box>
      </Card>
      <Card>
        <CardHeader title="Made money every week" hint={String(every.length)}
          action={<SegmentedControl size="sm" value={kind} onChange={setKind} aria-label="Which items"
            data={[{ value: "all", label: "All" }, { value: "consumable", label: "Consumables" }, { value: "material", label: "Materials" }]} />} />
        {table(every, "every", `No ${what} made money every week yet.`)}
      </Card>
      <Card>
        <UnstyledButton onClick={() => setSome(!some)} aria-expanded={some} px="md" py="sm" w="100%">
          <Group gap="sm">
            {some ? <IconChevronDown size={14} aria-hidden /> : <IconChevronRight size={14} aria-hidden />}
            <Title order={2} size="h5">Lost money some weeks</Title>
            <Text size="xs" c="dimmed">{lost.length}</Text>
          </Group>
        </UnstyledButton>
        {some && table(lost, "some", `No ${what} swings every week and lost some weeks.`)}
      </Card>
    </Stack>
  );
}
