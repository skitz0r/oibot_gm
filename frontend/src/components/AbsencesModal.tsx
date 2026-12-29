import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Group, Modal, Select, Stack, Text, TextInput } from "@mantine/core";
import { DatePickerInput } from "@mantine/dates";
import { api, type Absence, type AbsencePreview, type Meta } from "../api";
import { fail, ok } from "./Page";
import css from "../pages/members.module.css";

const FALLBACK = [1, 2, 3, 4, 5, 6, 7, 10, 14, 21, 30].map((d) => ({ days: d, label: d === 1 ? "1 day" : d === 7 ? "a week" : `${d} days` }));

/** Days from `start` to `end`, both ISO and inclusive (an absence on file read back into For how long). */
export function daysOf(start: string, end: string): number {
  return Math.round((Date.parse(`${end}T12:00:00Z`) - Date.parse(`${start}T12:00:00Z`)) / 86400000) + 1;
}

type Who = { uid: string; display_name: string };

/** An absence, the Discord way (design §3.3 cluster B): **From** (a day picked on a calendar — the clock rule: never typed) + **For how long** (the wizard's own list, from
 *  /api/meta `durations`) + an optional reason — so an end before the start, or past the cap, can't be entered. Under the
 *  pickers, above the button, the server's preview (`{preview: true}`) as its `sentences` only
 *  (consequences.absence_consequence, or change_consequence for a change), or the verb's refusal (an overlap with another
 *  absence on file, the reason cap) before anything is pressed.
 *  `who` null and no `officer` = your own (the Me and Absences pages); `who` a member = an officer recording it for them
 *  (Members' ⋮, the Absences page's rows); `officer` with no `who` = the officers' Add an absence, a Member select first.
 *  `edit` = an absence on file: Change absence… (POST …/absence/change with `old`), its days and reason filled in.
 *  `from` = the day pressed on the calendar. */
export function AbsencesModal({ meta, opened, who, officer, edit, from, onClose, onSaved, onRemove }: {
  meta: Meta; opened: boolean; who: Who | null; officer?: boolean; edit?: Absence | null; from?: string | null; onClose: () => void; onSaved: () => void;
  /** Change absence… only: Remove absence (an officer, for someone) or I'm back (your own), asked first (useImBack) */ onRemove?: () => void;
}) {
  const [start, setStart] = useState<string | null>(null);  // "YYYY-MM-DD" from the calendar (picked, never typed)
  const [days, setDays] = useState("1");
  const [reason, setReason] = useState("");
  const [pick, setPick] = useState<string | null>(null);  // the officers' Add an absence: the member's uid
  const [people, setPeople] = useState<Who[]>([]);
  const [preview, setPreview] = useState<AbsencePreview | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const picking = !!officer && !who;
  const target: Who | null = who ?? (picking ? people.find((p) => p.uid === pick) ?? null : null);
  const forSomeone = !!who || picking;
  const base = forSomeone ? "/api/members/absence" : "/api/me/absence";
  const path = edit ? `${base}/change` : base;
  const max = meta.absence_reason_max ?? 200;
  const durations = useMemo(() => {
    const list = meta.durations?.length ? meta.durations : FALLBACK;
    const n = Number(days);
    return list.some((d) => d.days === n) ? list : [...list, { days: n, label: `${n} days` }].sort((a, b) => a.days - b.days);
  }, [meta.durations, days]);
  const same = !!edit && start === edit.start && Number(days) === daysOf(edit.start, edit.end) && reason.trim() === (edit.reason ?? "");  // nothing to save yet
  const body = { ...(forSomeone && target ? { uid: target.uid } : {}), ...(edit ? { old: edit.start } : {}), start, days: Number(days), reason };

  useEffect(() => {  // each opening starts from the absence on file, the pressed day, or nothing
    if (!opened) return;
    setStart(edit?.start ?? from ?? null);
    setDays(edit ? String(daysOf(edit.start, edit.end)) : "1");
    setReason(edit?.reason ?? "");
    setPick(null);
  }, [opened, edit, from]);
  useEffect(() => {
    if (!opened || !picking || people.length) return;
    api.get<{ rows: Who[] }>("/api/members").then((d) => setPeople(d.rows.map((r) => ({ uid: r.uid, display_name: r.display_name })))).catch(fail);
  }, [opened, picking, people.length]);
  useEffect(() => {
    if (!opened || !start || same || (forSomeone && !target)) { setPreview(null); setRefusal(null); return; }
    let live = true;
    const t = setTimeout(() => {
      api.post<AbsencePreview>(path, { ...body, preview: true })
        .then((p) => { if (live) { setPreview(p); setRefusal(null); } })
        .catch((e) => { if (live) { setPreview(null); setRefusal((e as Error).message); } });
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [opened, start, days, reason, path, target?.uid]);  // eslint-disable-line react-hooks/exhaustive-deps

  function reset() { setStart(null); setDays("1"); setReason(""); setPick(null); setPreview(null); setRefusal(null); }
  async function save() {
    setBusy(true);
    try { const r = await api.post<{ message: string }>(path, body); ok(r.message); reset(); onSaved(); } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const name = target?.display_name;
  const title = edit ? (name ? `Change ${name}'s absence` : "Change your absence")
    : who ? `Record an absence for ${who.display_name}` : picking ? "Add an absence" : "Record an absence";
  return (
    <Modal opened={opened} onClose={() => { reset(); onClose(); }} title={title} centered>
      <Stack className={css.touch}>
        {picking && (
          <Select label="Member" value={pick} onChange={setPick} searchable required placeholder="pick a member" nothingFoundMessage="Nobody by that name"
            data={people.map((p) => ({ value: p.uid, label: p.display_name }))} comboboxProps={{ withinPortal: false }} />
        )}
        <Group grow align="flex-start">
          <DatePickerInput label="From" value={start} onChange={(v) => setStart(v ? String(v).slice(0, 10) : null)} required valueFormat="ddd D MMM YYYY"
            placeholder="pick a day" popoverProps={{ withinPortal: false }} />
          <Select label="For how long" value={days} onChange={(v) => setDays(v || "1")} allowDeselect={false}
            data={durations.map((d) => ({ value: String(d.days), label: d.label }))} description="counted from the first day" />
        </Group>
        <TextInput label="Reason (optional)" description={`only ${forSomeone ? "they" : "you"} and the officers see it · ${reason.length}/${max}`} value={reason} maxLength={max}
          onChange={(e) => setReason(e.currentTarget.value)} />
        {preview && <Stack gap={4}>{(preview.sentences || []).map((l, i) => <Text key={i} size="sm">{l}</Text>)}</Stack>}
        {refusal && <Alert color="red" variant="light" p="xs"><Text size="sm">{refusal}</Text></Alert>}
        <Group justify="flex-end">
          {edit && onRemove && <Button variant="subtle" color={forSomeone ? "red" : undefined} mr="auto" onClick={onRemove}>{forSomeone ? "Remove absence" : "I'm back"}</Button>}
          <Button variant="default" onClick={() => { reset(); onClose(); }}>Cancel</Button>
          <Button disabled={!start || same || !!refusal || (forSomeone && !target)} loading={busy} onClick={save}>{edit ? "Save the absence" : "Add the absence"}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
