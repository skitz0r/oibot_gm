import { Fragment, useEffect, useRef, useState } from "react";
import { Badge, Button, Group, Modal, Select, Stack, Table, Text, Textarea } from "@mantine/core";
import { api, type Meta } from "../../api";
import { ItemName } from "../ItemName";
import { fail, ok } from "../Page";
import { Who } from "./shared";

/** One row of the paste's preview (Registry.import_awards' `groups.new`, with the RC fields). */
export interface RcRow {
  line: number; character: string; item: string; item_id: number; boss: string | null; offspec: boolean; known_character: boolean;
  cls: string | null; spec: string | null; response: string | null; replaces: string | null; note: string | null;
}
interface RcPreview {
  kind: string; new: number; duplicates: number; rev: string; errors: string[]; live_council?: string;
  groups: { new: RcRow[] }; event: string | null; events: { key: string; label: string }[]; suggested: string | null; not_rostered: string[];
}

/** RCLootCouncil's buttons as a colour: Major / Minor upgrade, Offspec, Pass; anything else (a guild's own button) grey. */
function responseColour(r: string | null | undefined): string {
  const t = (r || "").toLowerCase();
  if (t.includes("major") || t.includes("bis")) return "teal";
  if (t.includes("minor")) return "blue";
  if (t.includes("off") || t.includes("pvp")) return "yellow";
  if (t.includes("pass")) return "red";
  return "gray";
}

/** The awards grouped by boss, in the export's order: [boss, rows]. */
function byBoss<T extends { boss: string | null }>(rows: T[]): [string, T[]][] {
  const out = new Map<string, T[]>();
  for (const r of rows) {
    const b = r.boss || "Boss not named";
    out.set(b, [...(out.get(b) || []), r]);
  }
  return [...out];
}

/** "Brugnar was not rostered for this event." — the warning beside Add; the add still goes (warn, don't refuse). */
function notRosteredLine(names: string[]): string {
  if (names.length === 0) return "";
  const who = names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `${who} ${names.length === 1 ? "was" : "were"} not rostered for this event.`;
}

/** Add from RC (design §5.72): the officer pastes an RCLootCouncil export; the server reads it (ledger_csv `rclc`),
 *  suggests the event by the awards' times (rc_loot.event_choices) and says who it did not roster. `fixed`: the event
 *  page's paste — the event is that one and no menu shows. Add appends exactly the previewed rows (the import's rev), tied
 *  to the event; nothing is written before it. */
export function RcImport({ meta, fixed, onClose, onDone }: {
  meta: Meta; fixed?: { key: string; label: string }; onClose: () => void; onDone: () => void;
}) {
  const [csv, setCsv] = useState("");
  const [pv, setPv] = useState<RcPreview | null>(null);
  const [event, setEvent] = useState<string | null | undefined>(fixed ? fixed.key : undefined);  // undefined: the server suggests
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  async function preview(text: string, ev: string | null | undefined) {
    if (!text.trim()) { setPv(null); return; }
    const n = ++seq.current;
    setBusy(true);
    try {
      const body = ev === undefined ? { csv: text } : { csv: text, event: ev || "" };
      const p = (await api.post<{ preview: RcPreview }>("/api/loot/import", body)).preview;
      if (n !== seq.current) return;
      setPv(p);
      if (ev === undefined) setEvent(p.event);
    } catch (e) { if (n === seq.current) { fail(e); setPv(null); } } finally { if (n === seq.current) setBusy(false); }
  }
  useEffect(() => {
    const t = setTimeout(() => preview(csv, event), 350);
    return () => clearTimeout(t);
  }, [csv]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function add() {
    if (!pv) return;
    setBusy(true);
    try {
      await api.post("/api/loot/import", { csv, preview: false, rev: pv.rev, event: event || "" });
      const label = fixed?.label || pv.events.find((e) => e.key === event)?.label;
      ok(`Added ${pv.new} award${pv.new === 1 ? "" : "s"}${label ? ` to ${label}` : " to the loot log"}.`);
      onDone();
      onClose();
    } catch (e) { fail(e); preview(csv, event); } finally { setBusy(false); }
  }
  const options = [{ value: "", label: "No event" }, ...(pv?.events || []).map((e) => ({ value: e.key, label: e.label }))];
  const rows = pv?.groups.new || [];
  const bosses = byBoss(rows);
  const warn = notRosteredLine(pv?.not_rostered || []);
  return (
    <Modal opened onClose={onClose} title="Add loot from RCLootCouncil" size="xl">
      <Stack gap="sm">
        <Textarea label="Export" autosize minRows={3} maxRows={6} value={csv} onChange={(e) => setCsv(e.currentTarget.value)}
          placeholder="player,date,time,id,item,itemID,…" styles={{ input: { fontFamily: "monospace", fontSize: 11 } }} data-autofocus />
        {pv && (
          <>
            {!fixed && (
              <Select label="Event" w={360} data={options} value={event ?? ""} allowDeselect={false}
                onChange={(v) => { const k = v || null; setEvent(k); preview(csv, k); }} />
            )}
            <Text size="sm" c="dimmed">
              {pv.new} award{pv.new === 1 ? "" : "s"} · {bosses.length} boss{bosses.length === 1 ? "" : "es"}
              {pv.duplicates ? ` · ${pv.duplicates} already in the loot log` : ""}
            </Text>
            {pv.errors.map((x) => <Text key={x} size="xs" c="red">{x}</Text>)}
            {pv.live_council && <Text size="sm" c="yellow">{pv.live_council}</Text>}
            {rows.length > 0 && <RcTable meta={meta} rows={rows} withReplaces />}
          </>
        )}
        <Group justify="flex-end" gap="sm">
          {warn && <Text size="sm" c="yellow" mr="auto">⚠ {warn}</Text>}
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button disabled={!pv || pv.new === 0 || !!pv.live_council} loading={busy && !!pv} onClick={add}>
            Add {pv?.new ?? 0} award{pv?.new === 1 ? "" : "s"}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** The awards of a paste or of an event, grouped by boss: item, character, response, (replaces), note. */
export function RcTable({ meta, rows, withReplaces }: {
  meta: Meta; withReplaces?: boolean;
  rows: { item: string; item_id: number; character: string; cls: string | null; spec: string | null; boss: string | null; response?: string | null; replaces?: string | null; note?: string | null }[];
}) {
  const cols = withReplaces ? 5 : 4;
  return (
    <Table.ScrollContainer minWidth={620}>
      <Table verticalSpacing={4}>
        <Table.Thead><Table.Tr><Table.Th>Item</Table.Th><Table.Th>Character</Table.Th><Table.Th>Response</Table.Th>{withReplaces && <Table.Th>Replaces</Table.Th>}<Table.Th>Note</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {byBoss(rows).map(([boss, rs]) => (
            <Fragment key={boss}>
              <Table.Tr><Table.Td colSpan={cols}><Text size="xs" fw={700} c="dimmed" tt="uppercase">{boss} · {rs.length}</Text></Table.Td></Table.Tr>
              {rs.map((r, i) => (
                <Table.Tr key={`${boss}-${i}`}>
                  <Table.Td><Text size="sm"><ItemName id={r.item_id} name={r.item} /></Text></Table.Td>
                  <Table.Td><Who meta={meta} name={r.character} cls={r.cls} spec={r.spec} /></Table.Td>
                  <Table.Td style={{ whiteSpace: "nowrap" }}>{r.response ? <Badge size="sm" variant="light" color={responseColour(r.response)} tt="none" styles={{ root: { maxWidth: "none" }, label: { overflow: "visible" } }}>{r.response}</Badge> : <Text size="xs" c="dimmed">-</Text>}</Table.Td>
                  {withReplaces && <Table.Td><Text size="xs" c="dimmed">{r.replaces || "-"}</Text></Table.Td>}
                  <Table.Td><Text size="xs" style={{ overflowWrap: "anywhere" }}>{r.note || ""}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Fragment>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}
