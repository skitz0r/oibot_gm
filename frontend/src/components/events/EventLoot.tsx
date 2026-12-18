import { useCallback, useEffect, useState } from "react";
import { Button, Group, Text } from "@mantine/core";
import { api, type Box, type EventView, type LogRow, type Meta } from "../../api";
import { ViewSection } from "../Facts";
import { fail, ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { useLive } from "../../hooks/useLive";
import { RcImport, RcTable } from "../loot/RcImport";
import { ManualAdd } from "../loot/ManualAdd";
import { AwardEdit } from "../loot/AwardEdit";

interface Batch { batch: string; kind: string | null; at_label: string; by: string | null; rows: number; live: number; box: Box }

/** The event's Loot (design §5.72): the awards an RC paste tied to this event, in the export's order, and Paste RC export (the Loot
 *  log's Add from RC with this event fixed) and Add loot (one award by hand, §5.74). Each paste can be undone (Registry.undo_import: void rows, never a delete).
 *  Officers; nothing here posts in Discord. */
export function EventLoot({ ev, meta }: { ev: EventView; meta: Meta }) {
  const [rows, setRows] = useState<LogRow[] | null>(null);
  const [imports, setImports] = useState<Batch[]>([]);
  const [adding, setAdding] = useState(false);
  const [manual, setManual] = useState(false);
  const [award, setAward] = useState<LogRow | null>(null);
  const [ask, dialog] = useConfirmBox(["loot:"]);
  const load = useCallback(() => {
    api.get<{ rows: LogRow[]; imports: Batch[] }>(`/api/loot/event/${encodeURIComponent(ev.key)}`)
      .then((d) => { setRows(d.rows); setImports(d.imports); }).catch(fail);
  }, [ev.key]);
  useEffect(load, [load]);
  useLive(load, ["loot:"]);
  async function undo(b: Batch) {
    const said = { text: "" };
    const act = async () => { said.text = (await api.post<{ message: string }>("/api/loot/import/undo", { batch: b.batch, reason: "undone on the event" })).message; return null; };
    if (await ask({ box: b.box, act })) { if (said.text) ok(said.text); load(); }
  }
  const live = imports.filter((b) => b.live > 0);
  return (
    <ViewSection title={rows && rows.length ? `Loot · ${rows.length}` : "Loot"} action={<Group gap={6}><Button variant="default" size="xs" onClick={() => setManual(true)}>Add loot</Button><Button variant="default" size="xs" onClick={() => setAdding(true)}>Paste RC export</Button></Group>}>
      {rows !== null && rows.length === 0 && <Text size="sm" c="dimmed">No loot recorded for this event. Paste the RCLootCouncil export or add loot by hand.</Text>}
      {rows !== null && rows.length > 0 && <RcTable meta={meta} rows={rows} onEdit={setAward} />}
      {live.map((b) => (
        <Group key={b.batch} gap="xs" mt={6} justify="space-between" wrap="nowrap">
          <Text size="xs" c="dimmed">{b.live} award{b.live === 1 ? "" : "s"} · added by {b.by || "an officer"}, {b.at_label}</Text>
          <Button size="compact-xs" variant="subtle" color="red" onClick={() => undo(b)}>{b.kind === "manual" ? "Undo" : "Undo this paste"}</Button>
        </Group>
      ))}
      {award && <AwardEdit row={award} onClose={() => setAward(null)} onDone={load} />}
      {manual && <ManualAdd fixed={{ key: ev.key, label: ev.title, day: ev.start_day }} onClose={() => setManual(false)} onDone={load} />}
      {adding && <RcImport meta={meta} fixed={{ key: ev.key, label: ev.title }} onClose={() => setAdding(false)} onDone={load} />}
      {dialog}
    </ViewSection>
  );
}
