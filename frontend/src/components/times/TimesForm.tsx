import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Group, Select, Stack, Text } from "@mantine/core";
import dayjs from "dayjs";
import { api, type PageWords, type TimesNew } from "../../api";
import { fail, ok } from "../Page";
import { ViewSection } from "../Facts";
import { FormShell } from "../form/FormShell";
import { guardNav } from "../LeaveGuard";
import { clock12, FIRST_START, minutesOf, WhenPicker, wallTime } from "../WhenPicker";
import { clearDirty } from "../../hooks/useDirty";
import css from "../../pages/listpage.module.css";
import { ClosesFields, closesOf, closesWhen, type Closes } from "./ClosesFields";

/** A choice of times as New event holds it: the raid, the times added so far, the one being picked, when answers close. */
export type TimesDraft = { raid: string | null; times: string[]; day: string | null; time: string | null; closes: Closes };
export const NO_TIMES: TimesDraft = { raid: null, times: [], day: null, time: FIRST_START, closes: closesOf(null) };
/** Its edits, for the leave guard. */
export const timesEdits = (d: TimesDraft): number => d.times.length + [d.raid !== null, d.day !== null, d.time !== FIRST_START, d.closes.at].filter(Boolean).length;

/** A picked wall time 'YYYY-MM-DD HH:MM' as a person reads it ('Wed 9 Dec 7:30 PM', the Clock rule). */
const label = (when: string) => `${dayjs(when.slice(0, 10)).format("ddd D MMM")} ${clock12(minutesOf(when.slice(11)))}`;

/** New event's third kind, a choice of times (design §5.71): the raid, two or more times each picked from a calendar and
 *  a quarter hour, and when answers close (left empty they stay open until the plan is confirmed). Post offers them and
 *  opens the choice. */
export function TimesForm({ words, value: d, onChange, kinds, back }: { words: PageWords; value: TimesDraft; onChange: (d: TimesDraft) => void; kinds: React.ReactNode; back: string }) {
  const navigate = useNavigate();
  const [opts, setOpts] = useState<TimesNew | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get<TimesNew>("/api/times-new").then(setOpts).catch(fail); }, []);
  if (!opts) return <Text c="dimmed">Loading…</Text>;

  const P = words.form;
  const raid = d.raid ?? opts.raids[0]?.id ?? null;
  const picked = d.day && d.time ? wallTime(d.day, d.time) : null;
  // a day and time picked but not added yet are offered too: nothing on the screen is dropped
  const times = [...new Set([...d.times, ...(picked && d.times.length < opts.max_times ? [picked] : [])])].sort();
  const set = (x: Partial<TimesDraft>) => onChange({ ...d, ...x });
  const closes = closesWhen(d.closes);
  async function post() {
    if (!raid || times.length < 2 || busy) return;
    setBusy(true);
    try {
      const x = await api.post<{ key: string; message: string }>("/api/times", { raid, starts: times, closes: closes || null });
      clearDirty();
      ok(x.message);
      navigate(`/events/times/${encodeURIComponent(x.key)}`);
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const facts = [
    { label: P.raid, value: opts.raids.find((r) => r.id === raid)?.name ?? "" },
    ...(times.length ? [{ label: P.times, value: times.map(label).join("\n") }] : []),
    ...(closes !== null ? [{ label: "Answers close", value: closes ? label(closes) : "When the plan is confirmed" }] : []),
  ];
  return (
    <FormShell title={P.this_event} facts={facts} next={times[0] && label(times[0])}
      notes={times.length < 2 && <Text size="sm">Add at least two times.</Text>}
      buttons={<>
        <Button variant="default" onClick={() => guardNav(back)}>Back</Button>
        <Button disabled={!raid || times.length < 2 || closes === null} loading={busy} onClick={post}>{P.post_times}</Button>
      </>}>
      <div className={css.view}>
        {kinds}
        <ViewSection title={P.raid}>
          <Select aria-label={P.raid} data={opts.raids.map((r) => ({ value: r.id, label: r.name }))} value={raid} onChange={(v) => set({ raid: v })}
            allowDeselect={false} w={280} maw="100%" comboboxProps={{ withinPortal: true }} />
        </ViewSection>
        <ViewSection title={P.times}>
          <Stack gap={6}>
            {d.times.map((w) => (
              <Group key={w} justify="space-between" wrap="nowrap" maw={360}>
                <Text size="sm" fw={600}>{label(w)}</Text>
                <Button variant="subtle" color="gray" size="xs" onClick={() => set({ times: d.times.filter((x) => x !== w) })}>Remove</Button>
              </Group>
            ))}
            {d.times.length < opts.max_times && (
              <WhenPicker label="A time to offer" day={d.day} time={d.time} onDay={(day) => set({ day })} onTime={(time) => set({ time })} minDate={opts.today}>
                <Button variant="default" disabled={!picked || d.times.includes(picked)} onClick={() => picked && set({ times: [...d.times, picked].sort(), day: null })}>Add a time</Button>
              </WhenPicker>
            )}
          </Stack>
        </ViewSection>
        <ViewSection title="Answers">
          <ClosesFields value={d.closes} onChange={(x) => set({ closes: x })} today={opts.today} />
        </ViewSection>
      </div>
    </FormShell>
  );
}
