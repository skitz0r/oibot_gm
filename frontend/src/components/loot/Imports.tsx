import { useCallback, useEffect, useState } from "react";
import { Anchor, Button, Card, Table, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import { api, type Box } from "../../api";
import { fail, ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { useLive } from "../../hooks/useLive";

/** GET /api/loot/imports: one paste (or loot history file), newest first, with the event it was tied to and its Undo box. */
interface Batch { batch: string; kind: string | null; at_label: string; by: string | null; rows: number; live: number; event: string | null; event_label: string | null; box: Box }

/** How the loot came in: an RC paste, a hand entry (§5.74), else a loot history file. */
const FROM: Record<string, string> = { rclc: "RC paste", manual: "By hand" };

/** Loot › Imports: every paste, newest first: when, who, the event, how many awards still count, and Undo (a void row per
 *  award, never a delete; Registry.undo_import). The event page's Loot section undoes the same pastes. */
export function Imports() {
  const [rows, setRows] = useState<Batch[] | null>(null);
  const [ask, dialog] = useConfirmBox(["loot:"]);
  const load = useCallback(() => { api.get<{ batches: Batch[] }>("/api/loot/imports?limit=100").then((d) => setRows(d.batches)).catch(fail); }, []);
  useEffect(load, [load]);
  useLive(load, ["loot:"]);
  async function undo(b: Batch) {
    const said = { text: "" };
    const act = async () => { said.text = (await api.post<{ message: string }>("/api/loot/import/undo", { batch: b.batch, reason: "undone on Loot › Imports" })).message; return null; };
    if (await ask({ box: b.box, act })) { if (said.text) ok(said.text); load(); }
  }
  return (
    <Card>
      <Table.ScrollContainer minWidth={680}>
        <Table verticalSpacing={6}>
          <Table.Thead><Table.Tr><Table.Th>Added</Table.Th><Table.Th>From</Table.Th><Table.Th>By</Table.Th><Table.Th>Event</Table.Th><Table.Th ta="right">Awards</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows === null && <Table.Tr><Table.Td colSpan={6}><Text size="sm" c="dimmed">Loading…</Text></Table.Td></Table.Tr>}
            {rows?.length === 0 && <Table.Tr><Table.Td colSpan={6}><Text size="sm" c="dimmed">No loot added yet. Paste a night's RCLootCouncil export or add loot by hand.</Text></Table.Td></Table.Tr>}
            {rows?.map((b) => (
              <Table.Tr key={b.batch} style={{ opacity: b.live === 0 ? 0.55 : 1 }}>
                <Table.Td><Text size="sm" style={{ whiteSpace: "nowrap" }}>{b.at_label}</Text></Table.Td>
                <Table.Td><Text size="sm">{FROM[b.kind || ""] || "File"}</Text></Table.Td>
                <Table.Td><Text size="sm">{b.by || "an officer"}</Text></Table.Td>
                <Table.Td>{b.event_label && b.event
                  ? <Anchor component={Link} to={`/events/${encodeURIComponent(b.event)}`} size="sm">{b.event_label}</Anchor>
                  : <Text size="sm" c="dimmed">-</Text>}</Table.Td>
                <Table.Td ta="right"><Text size="sm">{b.live === b.rows ? b.rows : `${b.live} of ${b.rows}`}</Text></Table.Td>
                <Table.Td ta="right">{b.live > 0
                  ? <Button size="compact-xs" variant="subtle" color="red" onClick={() => undo(b)}>Undo</Button>
                  : <Text size="xs" c="dimmed">Undone</Text>}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {dialog}
    </Card>
  );
}
