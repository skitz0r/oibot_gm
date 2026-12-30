import { useEffect, useMemo, useState } from "react";
import { Anchor, Card, Group, Select, Switch, Table, Text, TextInput } from "@mantine/core";
import { IconSearch } from "@tabler/icons-react";
import { Link } from "react-router-dom";
import { api, type LogRow, type Meta } from "../../api";
import { CardHeader, fail } from "../Page";
import { ItemName } from "../ItemName";
import { useLive } from "../../hooks/useLive";
import { usePoll } from "../../hooks/usePoll";
import { EditButton, ResponseBadge, SLOT_WORDS, WINDOWS, Who, windowStart } from "./shared";
import { AwardEdit } from "./AwardEdit";
import css from "./loot.module.css";

const KEPT = "kept";  // the response filter as the page opens: every award somebody kept
const KINDS = [{ value: KEPT, label: "All but disenchanted" }, { value: "major", label: "Major" }, { value: "minor", label: "Minor" }, { value: "offspec", label: "Offspec" }, { value: "pass", label: "Pass" }, { value: "disenchant", label: "Disenchanted" }, { value: "other", label: "Other" }];

/** The award rows as a table: date, item, (character), slot, then the officers' response, replaces and note, then the
 *  event. `officer`: the RC fields show (the server sends them only to officers). `who`: the character column.
 *  `onEdit`: a pencil per row (officers' Loot › Awards), kept at the right edge however wide the table is. */
export function AwardTable({ meta, rows, officer, who = true, event = true, empty, onEdit }: {
  meta: Meta; rows: LogRow[]; officer: boolean; who?: boolean; event?: boolean; empty: string; onEdit?: (r: LogRow) => void;
}) {
  const cols = 3 + (who ? 1 : 0) + (officer ? 3 : 0) + (event ? 1 : 0) + (onEdit ? 1 : 0);
  return (
    <Table.ScrollContainer minWidth={officer ? 980 : 640}>
      <Table verticalSpacing={5}>
        <Table.Thead><Table.Tr>
          <Table.Th>Date</Table.Th><Table.Th>Item</Table.Th>{who && <Table.Th>Character</Table.Th>}<Table.Th>Slot</Table.Th>
          {officer && <><Table.Th>Response</Table.Th><Table.Th>Replaces</Table.Th><Table.Th>Note</Table.Th></>}
          {event && <Table.Th>Event</Table.Th>}
          {onEdit && <Table.Th className={css.pencil} />}
        </Table.Tr></Table.Thead>
        <Table.Tbody>
          {rows.length === 0 && <Table.Tr><Table.Td colSpan={cols}><Text size="sm" c="dimmed">{empty}</Text></Table.Td></Table.Tr>}
          {rows.map((r, i) => (
            <Table.Tr key={i} style={{ background: r.mine && who ? "var(--mantine-color-slate-6)" : undefined }}>
              <Table.Td><Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>{r.date_label}</Text></Table.Td>
              <Table.Td><Text size="sm"><ItemName id={r.item_id} name={r.item} /></Text></Table.Td>
              {who && <Table.Td><Group gap={4} wrap="nowrap"><Who meta={meta} name={r.character} cls={r.cls} spec={r.spec} />{!officer && r.offspec && <Text size="xs" c="dimmed">OS</Text>}</Group></Table.Td>}
              <Table.Td><Text size="xs" c="dimmed">{SLOT_WORDS[r.slot || ""] || "-"}</Text></Table.Td>
              {officer && <>
                <Table.Td>{r.response ? <ResponseBadge response={r.response} /> : <Text size="xs" c="dimmed">-</Text>}</Table.Td>
                <Table.Td className={css.replaces}><Text size="xs" c="dimmed">{r.replaces || "-"}</Text></Table.Td>
                <Table.Td className={r.note ? css.note : undefined}><Text size="xs" style={{ overflowWrap: "anywhere" }}>{r.note || ""}</Text></Table.Td>
              </>}
              {event && <Table.Td className={css.event}>{r.event_label ? (officer && r.event
                ? <Anchor component={Link} to={`/events/${encodeURIComponent(r.event)}`} size="xs" display="block">{r.event_label}</Anchor>
                : <Text size="xs">{r.event_label}</Text>) : <Text size="xs" c="dimmed">-</Text>}</Table.Td>}
              {onEdit && <Table.Td className={css.pencil}>{r.ref && <EditButton onClick={() => onEdit(r)} />}</Table.Td>}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

/** Every award the guild recorded, newest first, with a search and filters: the officers' Loot › Awards and the members'
 *  Loot log. Officers see the RC response, replaces and note (the server sends them only to officers) and filter by
 *  response (it opens without the disenchanted ones); members can keep their own. Filters run in the browser over the newest 1,000 awards. */
export function Awards({ meta }: { meta: Meta }) {
  const officer = meta.viewer.officer;
  const [rows, setRows] = useState<LogRow[] | null>(null);
  const [q, setQ] = useState("");
  const [win, setWin] = useState("8");
  const [kind, setKind] = useState<string | null>(officer ? KEPT : null);
  const [slot, setSlot] = useState<string | null>(null);
  const [ev, setEv] = useState<string | null>(null);
  const [mine, setMine] = useState(false);
  const [award, setAward] = useState<LogRow | null>(null);
  const load = () => api.get<{ rows: LogRow[] }>(`/api/loot/log?limit=1000${officer ? "&scores=true" : ""}`).then((d) => setRows(d.rows)).catch(fail);
  useEffect(() => { load(); }, [officer]);
  usePoll(load);
  useLive(load, ["loot:"]);
  const events = useMemo(() => {
    const seen = new Map<string, string>();
    for (const r of rows || []) if (r.event && r.event_label && !seen.has(r.event)) seen.set(r.event, r.event_label);
    return [...seen].map(([value, label]) => ({ value, label }));
  }, [rows]);
  const slots = useMemo(() => Object.entries(SLOT_WORDS).filter(([k]) => (rows || []).some((r) => r.slot === k)).map(([value, label]) => ({ value, label })), [rows]);
  const from = windowStart(win);
  const needle = q.trim().toLowerCase();
  const shown = (rows || []).filter((r) => (!from || r.received >= from) && (!mine || r.mine) && (!kind || (kind === KEPT ? r.response_kind !== "disenchant" : r.response_kind === kind))
    && (!slot || r.slot === slot) && (!ev || r.event === ev)
    && (!needle || `${r.item} ${r.character} ${r.note || ""} ${r.replaces || ""}`.toLowerCase().includes(needle)));
  return (
    <Card>
      <CardHeader title={`${shown.length} award${shown.length === 1 ? "" : "s"}`} />
      <Group gap="xs" px="md" pb="sm" wrap="wrap">
        <TextInput size="xs" w={240} leftSection={<IconSearch size={14} />} placeholder="Item, character or note" value={q} onChange={(e) => setQ(e.currentTarget.value)} />
        <Select size="xs" w={150} data={WINDOWS} value={win} allowDeselect={false} onChange={(v) => setWin(v || "8")} aria-label="Window" />
        {officer && <Select size="xs" w={190} data={KINDS} value={kind} onChange={setKind} placeholder="Any response" clearable aria-label="Response" />}
        <Select size="xs" w={140} data={slots} value={slot} onChange={setSlot} placeholder="Any slot" clearable aria-label="Slot" />
        <Select size="xs" w={280} data={events} value={ev} onChange={setEv} placeholder="Any event" clearable searchable aria-label="Event" />
        <Switch size="xs" label="Mine" checked={mine} onChange={(e) => setMine(e.currentTarget.checked)} ml="xs" />
      </Group>
      {rows === null ? <Text size="sm" c="dimmed" px="md" pb="md">Loading…</Text>
        : <AwardTable meta={meta} rows={shown} officer={officer} onEdit={officer ? setAward : undefined}
            empty={rows.length === 0 ? (officer ? "No loot recorded yet. Paste a night's RCLootCouncil export or add loot by hand." : "No loot recorded yet.") : "No awards match these filters."} />}
      {award && <AwardEdit row={award} onClose={() => setAward(null)} onDone={load} />}
    </Card>
  );
}
