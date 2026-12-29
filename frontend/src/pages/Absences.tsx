import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, Group, SegmentedControl, Stack, Switch } from "@mantine/core";
import { IconPlus } from "@tabler/icons-react";
import type { AbsenceRow, Meta } from "../api";
import { PageTitle } from "../components/Page";
import { AbsencesModal } from "../components/AbsencesModal";
import { useImBack } from "../components/AbsencesCard";
import { AbsencesTable } from "../components/AbsencesTable";
import { AbsenceCalendar } from "../components/AbsenceCalendar";

type Open = { edit: AbsenceRow | null; from: string | null; past?: boolean } | null;

/** /absences (Jon, 2026-12-17): an officer gets everyone's absences, a member their own (`mine`). Beside the title
 *  Calendar | List (kept in the address, ?view=list; the month as ?month=YYYY-MM): the Calendar is the month grid
 *  (components/AbsenceCalendar), the List the rows with their ⋮ (components/AbsencesTable). Add an absence on the
 *  right; a day pressed on the calendar opens it from that day, a bar or a row's Change absence… opens the absence
 *  (components/AbsencesModal: an officer picks the member first), with Remove absence (your own: I'm back) at its foot
 *  while the absence isn't over. */
export function AbsencesPage({ meta, mine }: { meta: Meta; mine?: boolean }) {
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "list" ? "list" : "calendar";
  const month = /^\d{4}-\d{2}$/.test(params.get("month") || "") ? params.get("month") : null;
  const [past, setPast] = useState(false);
  const [open, setOpen] = useState<Open>(null);
  const [reload, setReload] = useState(0);
  const set = (k: string, v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n; }, { replace: true });
  const saved = () => { setOpen(null); setReload((k) => k + 1); };
  const [back, backDialog] = useImBack(saved);
  const who = open?.edit && !mine ? { uid: open.edit.uid, display_name: open.edit.display_name } : null;
  return (
    <Stack>
      <PageTitle title="Absences"
        beside={<SegmentedControl value={view} onChange={(v) => set("view", v === "list" ? "list" : null)}
          data={[{ value: "calendar", label: "Calendar" }, { value: "list", label: "List" }]} />}
        right={<Group gap="md">
          {view === "list" && <Switch label="Past absences" checked={past} onChange={(e) => setPast(e.currentTarget.checked)} />}
          <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen({ edit: null, from: null })}>Add an absence</Button>
        </Group>} />
      {view === "calendar"
        ? <AbsenceCalendar mine={mine} reloadKey={reload} month={month} onMonth={(m) => set("month", m)}
            onPick={(r, past) => setOpen({ edit: r, from: null, past })} onDay={(d) => setOpen({ edit: null, from: d })} />
        : <AbsencesTable mine={mine} past={past} reloadKey={reload} onChange={(r) => setOpen({ edit: r, from: null })} />}
      <AbsencesModal meta={meta} opened={!!open} who={who} officer={!mine} edit={open?.edit ?? null} from={open?.from ?? null}
        onClose={() => setOpen(null)} onSaved={saved} onRemove={open?.edit && !open.past ? () => back(open.edit!, who) : undefined} />
      {backDialog}
    </Stack>
  );
}
