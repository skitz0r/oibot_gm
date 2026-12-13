import { useEffect, useState } from "react";
import { Anchor, Button, Card, Group, Stack, Switch, Table, Text, TextInput } from "@mantine/core";
import { Link } from "react-router-dom";
import { api, type LogRow, type Meta } from "../api";
import { CardHeader, PageTitle, fail } from "../components/Page";
import { useLive } from "../hooks/useLive";
import { usePoll } from "../hooks/usePoll";
import { SourceBadge, Who } from "../components/loot/shared";
import { ItemName } from "../components/ItemName";
import { RcImport } from "../components/loot/RcImport";

/** The guild's award log, for everyone logged in to this guild (D2; nothing of it is public). Officers can switch on
 *  the scores — tier, source, the bot's pick, who recorded it, the precedent's reason — which the server sends only to
 *  them (never hidden in the browser). Officers add a night's loot with Add from RC (design §5.72): an RCLootCouncil
 *  export, tied to an event or to no event. */
export function LootLogPage({ meta }: { meta: Meta }) {
  const officer = meta.viewer.officer;
  const [scores, setScores] = useState(false);
  const [mine, setMine] = useState(false);
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<LogRow[] | null>(null);
  const [adding, setAdding] = useState(false);
  const load = () => api.get<{ rows: LogRow[]; scores: boolean }>(`/api/loot/log?limit=500${scores ? "&scores=true" : ""}`).then((d) => setRows(d.rows)).catch(fail);
  useEffect(() => { load(); }, [scores]);
  usePoll(load);
  useLive(load, ["loot:"]);
  const shown = (rows || []).filter((r) => (!mine || r.mine) && (!q.trim() || `${r.item} ${r.character} ${r.boss} ${r.event_label || ""}`.toLowerCase().includes(q.trim().toLowerCase())));
  const events = shown.some((r) => r.event_label);
  return (
    <Stack gap="lg">
      <PageTitle title="Loot log" intro="Every award the council recorded, newest first." right={officer && <Button onClick={() => setAdding(true)}>Add from RC</Button>} />
      {adding && <RcImport meta={meta} onClose={() => setAdding(false)} onDone={load} />}
      <Card>
        <CardHeader title={`${shown.length} award${shown.length === 1 ? "" : "s"}`} action={
          <Group gap="md">
            <TextInput size="xs" placeholder="item, character or boss" value={q} onChange={(e) => setQ(e.currentTarget.value)} w={200} />
            <Switch size="xs" label="Mine" checked={mine} onChange={(e) => setMine(e.currentTarget.checked)} />
            {officer && <Switch size="xs" label="Scores" checked={scores} onChange={(e) => setScores(e.currentTarget.checked)} />}
          </Group>} />
        <Table.ScrollContainer minWidth={scores ? 860 : 560}>
          <Table>
            <Table.Thead><Table.Tr><Table.Th>Date</Table.Th><Table.Th>Item</Table.Th><Table.Th>Character</Table.Th><Table.Th>Boss</Table.Th>{events && <Table.Th>Event</Table.Th>}
              {scores && <><Table.Th>Tier</Table.Th><Table.Th>Source</Table.Th><Table.Th>Bot picked</Table.Th><Table.Th>Recorded by</Table.Th><Table.Th>Reason</Table.Th></>}</Table.Tr></Table.Thead>
            <Table.Tbody>
              {rows === null && <Table.Tr><Table.Td colSpan={10}><Text size="sm" c="dimmed">Loading…</Text></Table.Td></Table.Tr>}
              {rows !== null && shown.length === 0 && <Table.Tr><Table.Td colSpan={10}><Text size="sm" c="dimmed">No awards yet.</Text></Table.Td></Table.Tr>}
              {shown.map((r, i) => (
                <Table.Tr key={i} style={{ background: r.mine ? "var(--mantine-color-slate-6)" : undefined }}>
                  <Table.Td><Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>{r.date_label}</Text></Table.Td>
                  <Table.Td><Text size="sm"><ItemName id={r.item_id} name={r.item} /></Text></Table.Td>
                  <Table.Td><Group gap={4} wrap="nowrap"><Who meta={meta} name={r.character} cls={r.cls} spec={r.spec} />{r.offspec && <Text size="xs" c="dimmed">OS</Text>}</Group></Table.Td>
                  <Table.Td><Text size="xs" c="dimmed">{r.boss}</Text></Table.Td>
                  {events && <Table.Td>{r.event_label ? (officer && r.event
                    ? <Anchor component={Link} to={`/events/${encodeURIComponent(r.event)}`} size="xs">{r.event_label}</Anchor>
                    : <Text size="xs">{r.event_label}</Text>) : <Text size="xs" c="dimmed">-</Text>}</Table.Td>}
                  {scores && <>
                    <Table.Td><Text size="xs">{r.tier} · {r.weight?.toFixed(2)}</Text></Table.Td>
                    <Table.Td><SourceBadge source={r.source} /></Table.Td>
                    <Table.Td><Text size="xs">{r.bot || "—"}</Text></Table.Td>
                    <Table.Td><Text size="xs" c="dimmed">{r.by || "—"}</Text></Table.Td>
                    <Table.Td><Text size="xs">{r.reason || ""}</Text></Table.Td>
                  </>}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
    </Stack>
  );
}
