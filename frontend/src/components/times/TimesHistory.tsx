import { useState } from "react";
import { Button, Group, Select, Table, Text } from "@mantine/core";
import type { Meta, TimesHistoryRow } from "../../api";
import { GameIcon } from "../Icons";
import { classColour } from "../../theme";
import { byClass } from "./Answers";

const PAGE = 30;  // lines shown before Show older
const WHAT = [{ value: "", label: "Everything" }, { value: "answer", label: "Answers" }, { value: "plan", label: "Plan changes" }];

/** The plan page's History (the owner, 2026-12-15: "need to see when people answer, change answers, etc"; picked from
 *  mockups: a table with filters): When · Who · What, newest first, filtered to one person or officer and to answers or
 *  plan changes. Who is the person a line is about (spec icon + character), else the officer who did it; a line an
 *  officer did for someone ends "· by <officer>". */
export function TimesHistory({ meta, rows }: { meta: Meta; rows: TimesHistoryRow[] }) {
  const [who, setWho] = useState<string | null>("");
  const [what, setWhat] = useState<string | null>("");
  const [n, setN] = useState(PAGE);
  const people = new Map<string, { cls: string; character: string }>();
  rows.forEach((r) => { if (r.uid && r.who && !people.has(r.uid)) people.set(r.uid, { cls: r.cls || "", character: r.who }); });
  const officers = [...new Set(rows.filter((r) => !r.uid || r.for).map((r) => r.by))].sort((a, b) => a.localeCompare(b));
  const whoData = [
    { value: "", label: "Everyone" },
    ...[...people.entries()].sort((a, b) => byClass(meta)(a[1], b[1])).map(([uid, p]) => ({ value: `u:${uid}`, label: p.character })),
    ...officers.map((o) => ({ value: `o:${o}`, label: o })),
  ];
  const shown = rows.filter((r) => (!what || r.kind === what)
    && (!who || (who.startsWith("u:") ? r.uid === who.slice(2) : r.by === who.slice(2) && (!r.uid || r.for))));
  return (
    <>
      <Group gap="xs" mb="sm">
        <Select size="xs" w={190} aria-label="Who" data={whoData} value={who} onChange={(x) => { setWho(x ?? ""); setN(PAGE); }} allowDeselect={false} searchable />
        <Select size="xs" w={170} aria-label="What" data={WHAT} value={what} onChange={(x) => { setWhat(x ?? ""); setN(PAGE); }} allowDeselect={false} />
      </Group>
      {shown.length === 0 ? (
        <Text size="sm" c="dimmed">{rows.length ? "Nothing in the history matches these choices." : "Nobody has answered and no officer has changed the plan yet."}</Text>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <Table verticalSpacing={4} horizontalSpacing="sm" style={{ minWidth: 560 }}>
            <Table.Thead><Table.Tr><Table.Th>When</Table.Th><Table.Th>Who</Table.Th><Table.Th>What</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {shown.slice(0, n).map((r, i) => (
                <Table.Tr key={i}>
                  <Table.Td style={{ whiteSpace: "nowrap" }}><Text size="sm" c="dimmed">{r.when}</Text></Table.Td>
                  <Table.Td style={{ whiteSpace: "nowrap" }}>
                    {r.who
                      ? <Group gap={6} wrap="nowrap"><GameIcon meta={meta} kind="spec" id={`${r.cls}:${r.spec}`} size={18} title={`${r.cls} ${r.spec}`} /><Text size="sm" fw={600} c={classColour(meta, r.cls || "")}>{r.who}</Text></Group>
                      : <Text size="sm" fw={600}>{r.by}</Text>}
                  </Table.Td>
                  <Table.Td><Text size="sm">{r.for ? `${r.what} · by ${r.by}` : r.what}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </div>
      )}
      {shown.length > n && <Button variant="default" size="xs" mt="sm" onClick={() => setN(n + PAGE)}>Show older</Button>}
    </>
  );
}
