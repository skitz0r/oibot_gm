import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Anchor, Button, Card, Group, Select, Stack, Text, Title } from "@mantine/core";
import dayjs from "dayjs";
import { api, type TimesNew } from "../../api";
import { fail, ok } from "../Page";
import { clock12, minutesOf, WhenPicker, wallTime } from "../WhenPicker";
import css from "../../pages/listpage.module.css";
import { ClosesFields, closesOf, closesWhen, type Closes } from "./ClosesFields";

/** A picked wall time 'YYYY-MM-DD HH:MM' as a person reads it ('Wed 9 Dec 7:30 PM', the Clock rule). */
const label = (when: string) => `${dayjs(when.slice(0, 10)).format("ddd D MMM")} ${clock12(minutesOf(when.slice(11)))}`;

/** /events/times/new (design §5.71): the raid, two or more times each picked from a calendar and a quarter hour, and
 *  when answers close (left empty they stay open until the plan is confirmed). Post offers them and opens the choice. */
export function NewTimes() {
  const navigate = useNavigate();
  const [opts, setOpts] = useState<TimesNew | null>(null);
  const [raid, setRaid] = useState<string | null>(null);
  const [times, setTimes] = useState<string[]>([]);
  const [day, setDay] = useState<string | null>(null);
  const [time, setTime] = useState<string | null>(null);
  const [closes, setCloses] = useState<Closes>(closesOf(null));
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get<TimesNew>("/api/times-new").then((x) => { setOpts(x); setRaid((r) => r ?? x.raids[0]?.id ?? null); }).catch(fail); }, []);
  if (!opts) return <Text c="dimmed">Loading…</Text>;

  const add = () => {
    if (!day || !time) return;
    const w = wallTime(day, time);
    setTimes((ts) => Array.from(new Set([...ts, w])).sort());
    setDay(null); setTime(null);
  };
  const full = times.length >= opts.max_times;
  async function post() {
    if (!raid || times.length < 2 || busy) return;
    setBusy(true);
    try {
      const x = await api.post<{ key: string; message: string }>("/api/times", { raid, starts: times, closes: closesWhen(closes) || null });
      ok(x.message);
      navigate(`/events/times/${encodeURIComponent(x.key)}`);
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  return (
    <Stack gap="md" className={css.touch} maw={720}>
      <Anchor component={Link} to="/events" size="sm">Back to Events</Anchor>
      <Title order={1} size="h2">Choice of times</Title>
      <Card withBorder p="md">
        <Stack gap="lg">
          <Select label="Raid" data={opts.raids.map((r) => ({ value: r.id, label: r.name }))} value={raid} onChange={setRaid}
            allowDeselect={false} w={280} comboboxProps={{ withinPortal: true }} />
          <Stack gap={6}>
            <Text size="sm" fw={500}>Times</Text>
            {times.length === 0 && <Text size="sm" c="dimmed">No time is offered. Pick a day and a time, then press Add a time.</Text>}
            {times.map((w) => (
              <Group key={w} justify="space-between" wrap="nowrap" maw={360}>
                <Text size="sm" fw={600}>{label(w)}</Text>
                <Button variant="subtle" color="gray" size="xs" onClick={() => setTimes((ts) => ts.filter((x) => x !== w))}>Remove</Button>
              </Group>
            ))}
            {!full && (
              <WhenPicker label="A time to offer" day={day} time={time} onDay={setDay} onTime={setTime} minDate={opts.today}>
                <Button variant="default" disabled={!day || !time || times.includes(wallTime(day, time))} onClick={add}>Add a time</Button>
              </WhenPicker>
            )}
          </Stack>
          <ClosesFields value={closes} onChange={setCloses} today={opts.today} />
          <Group justify="flex-end">
            <Button disabled={!raid || times.length < 2 || closesWhen(closes) === null} loading={busy} onClick={post}>Post</Button>
          </Group>
        </Stack>
      </Card>
    </Stack>
  );
}
