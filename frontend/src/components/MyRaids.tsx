import { useState } from "react";
import { Button, Card, Group, Text } from "@mantine/core";
import { IconPlus } from "@tabler/icons-react";
import { Link } from "react-router-dom";
import type { Absence, Me, Meta } from "../api";
import { useImBack } from "../hooks/useImBack";
import { AbsencesModal } from "./AbsencesModal";
import { CardHeader } from "./Page";
import css from "../pages/me.module.css";

/** The Me page's My raids and absences (Jon, 2026-12-29): every live raid and every absence still to come in ONE list by
 *  date, so a week away sits between the nights around it. The raid rows are the page's (`row` draws MyAnswer); an absence
 *  has Change absence… and I'm back. Add an absence and Calendar (/absences) stay in the header. `over` = the sentence
 *  for a #run- link whose event has no row. */
export function MyRaids({ me, meta, over, row, onChanged }: {
  me: Me; meta: Meta; over?: React.ReactNode; row: (s: Me["sheets"][number]) => React.ReactNode; onChanged: () => void;
}) {
  const [open, setOpen] = useState<{ edit: Absence | null } | null>(null);
  const [back, dialog, busy] = useImBack(() => { setOpen(null); onChanged(); });
  const rows = [
    ...me.sheets.map((s) => ({ at: s.starts_at, el: row(s) })),
    ...me.absences.map((a) => ({ at: a.start, el: <AwayRow key={`away:${a.start}`} a={a} busy={busy === `me${a.start}`} onChange={() => setOpen({ edit: a })} onBack={() => back(a)} /> })),
  ].sort((x, y) => x.at.localeCompare(y.at));
  return (
    <Card>
      <CardHeader title="My raids and absences" action={
        <Group gap="xs">
          <Button size="xs" variant="subtle" component={Link} to="/absences">Calendar</Button>
          <Button size="xs" variant="default" leftSection={<IconPlus size={13} />} onClick={() => setOpen({ edit: null })}>Add an absence</Button>
        </Group>} />
      {over && <Text size="sm" px="md" pt="md">{over}</Text>}
      {me.sheets.length === 0 && <Text c="dimmed" size="sm" p="md">No event is open for signup.{me.absences.length === 0 ? " Add an absence if you'll miss a raid." : ""}</Text>}
      {rows.map((r) => r.el)}
      <AbsencesModal meta={meta} opened={!!open} who={null} edit={open?.edit ?? null} onClose={() => setOpen(null)}
        onSaved={() => { setOpen(null); onChanged(); }} onRemove={open?.edit ? () => back(open.edit!) : undefined} />
      {dialog}
    </Card>
  );
}

function AwayRow({ a, busy, onChange, onBack }: { a: Absence; busy: boolean; onChange: () => void; onBack: () => void }) {
  return (
    <div className={`${css.row} ${css.away}`}>
      <Text size="sm">{a.span || a.start}</Text>
      <div className={css.what}>
        <Text size="sm" fw={600}>Absent</Text>
        {a.reason && <Text size="xs" c="dimmed" style={{ overflowWrap: "anywhere" }}>{a.reason}</Text>}
      </div>
      <Group gap={6}>
        <Button size="compact-sm" variant="default" onClick={onChange}>Change absence…</Button>
        <Button size="compact-sm" variant="default" loading={busy} onClick={onBack}>I'm back</Button>
      </Group>
    </div>
  );
}
