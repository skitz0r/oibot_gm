import { useEffect, useMemo, useState } from "react";
import { ActionIcon, Box, Card, Group, Text, Tooltip, UnstyledButton } from "@mantine/core";
import { IconChevronLeft, IconChevronRight } from "@tabler/icons-react";
import { Link } from "react-router-dom";
import { api, type AbsenceNight, type AbsenceRow, type AbsencesAnswer } from "../api";
import { fail } from "./Page";
import { useLive } from "../hooks/useLive";
import css from "./absences.module.css";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** ISO day arithmetic at noon UTC (no browser zone, no clock: the server's `today` is the guild's). */
const iso = (d: Date) => d.toISOString().slice(0, 10);
const at = (day: string) => new Date(`${day}T12:00:00Z`);
const plus = (day: string, n: number) => iso(new Date(at(day).getTime() + n * 86400000));
const dow = (day: string) => (at(day).getUTCDay() + 6) % 7;  // Monday = 0

/** The weeks a month's grid shows: Monday of the week holding the 1st to Sunday of the week holding the last day. */
function weeksOf(year: number, month: number): string[][] {
  const first = iso(new Date(Date.UTC(year, month, 1, 12)));
  const last = iso(new Date(Date.UTC(year, month + 1, 0, 12)));
  let d = plus(first, -dow(first));
  const end = plus(last, 6 - dow(last));
  const weeks: string[][] = [];
  while (d <= end) { weeks.push(Array.from({ length: 7 }, (_, i) => plus(d, i))); d = plus(d, 7); }
  return weeks;
}

/** One week's absences in lanes: each absence takes the first lane free on its days (soonest first), so bars never cross. */
function lanesOf(week: string[], rows: AbsenceRow[]): AbsenceRow[][] {
  const lanes: AbsenceRow[][] = [];
  const ends: string[] = [];
  for (const r of rows.filter((x) => x.start <= week[6] && x.end >= week[0])) {
    const i = ends.findIndex((e) => e < r.start);
    if (i >= 0) { lanes[i].push(r); ends[i] = r.end; } else { lanes.push([r]); ends.push(r.end); }
  }
  return lanes;
}

/** The Absences page's Calendar (Jon, 2026-12-17: option A, the month grid): a week per row, each absence a bar across its
 *  days with the member's name, each raid night in teal on its day (event_view.nights_between: its time and raids, an
 *  event's links to it). A bar opens Change absence… (`onPick`, with whether it is over already), an empty part of a day Add with that day (`onDay`).
 *  `mine` = the member's own (GET /api/me/absences, no names on the bars). The month is kept in the address (?month=). */
export function AbsenceCalendar({ mine, reloadKey, onPick, onDay, month, onMonth }: {
  mine?: boolean; reloadKey?: number; onPick: (r: AbsenceRow, past: boolean) => void; onDay: (day: string) => void;
  month: string | null; onMonth: (m: string) => void;
}) {
  const [data, setData] = useState<AbsencesAnswer | null>(null);
  const today = data?.today;
  const shown = month || today?.slice(0, 7) || null;  // "YYYY-MM"; the guild's month until one is picked
  const [year, mon] = shown ? [Number(shown.slice(0, 4)), Number(shown.slice(5, 7)) - 1] : [0, 0];
  const weeks = useMemo(() => (shown ? weeksOf(year, mon) : []), [shown, year, mon]);
  const from = weeks[0]?.[0], to = weeks[weeks.length - 1]?.[6];
  const path = mine ? "/api/me/absences" : "/api/absences";
  const load = () => {
    const q = from && to ? `?from=${from}&to=${to}` : "";
    return api.get<AbsencesAnswer>(path + q).then(setData).catch(fail);
  };
  useEffect(() => { load(); }, [from, to, reloadKey]);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["member", "run:"]);
  const rows = data && from ? data.rows : [];
  const nights = (data?.nights || []).reduce<Record<string, AbsenceNight[]>>((m, n) => { (m[n.day] ||= []).push(n); return m; }, {});
  const step = (n: number) => {
    const d = new Date(Date.UTC(year, mon + n, 1, 12));
    onMonth(iso(d).slice(0, 7));
  };
  return (
    <Card p={0} className={css.cal}>
      <Group justify="space-between" px="md" py="sm" className={css.calBar}>
        <Text fw={700} size="lg">{shown ? `${MONTHS[mon]} ${year}` : "Loading…"}</Text>
        <Group gap={6}>
          <ActionIcon variant="default" size="lg" aria-label="Previous month" onClick={() => step(-1)} disabled={!shown}><IconChevronLeft size={18} /></ActionIcon>
          <ActionIcon variant="default" size="lg" aria-label="Next month" onClick={() => step(1)} disabled={!shown}><IconChevronRight size={18} /></ActionIcon>
        </Group>
      </Group>
      <div className={css.head}>{DAYS.map((d) => <Text key={d} size="xs" fw={700} c="dimmed">{d}</Text>)}</div>
      {weeks.map((week) => {
        const lanes = lanesOf(week, rows);
        return (
          <div key={week[0]} className={css.week} style={{ gridTemplateRows: `auto auto${lanes.length ? ` repeat(${lanes.length}, 24px)` : ""} 1fr` }}>
            {week.map((day, i) => {
              const out = Number(day.slice(5, 7)) - 1 !== mon;
              return (
                <UnstyledButton key={day} className={css.day} data-out={out || undefined} data-night={nights[day] ? true : undefined}
                  style={{ gridColumn: i + 1 }} aria-label={`Add an absence from ${day}`} onClick={() => onDay(day)} />
              );
            })}
            {week.map((day, i) => (
              <Box key={`n${day}`} className={css.num} style={{ gridColumn: i + 1 }} data-out={Number(day.slice(5, 7)) - 1 !== mon || undefined}>
                <span data-today={day === today || undefined}>{day.endsWith("-01") ? `1 ${MONTHS[Number(day.slice(5, 7)) - 1].slice(0, 3)}` : Number(day.slice(8))}</span>
              </Box>
            ))}
            {week.map((day, i) => (
              <Box key={`r${day}`} className={css.nights} style={{ gridColumn: i + 1 }}>
                {(nights[day] || []).map((n) => {
                  const line = <><b>{n.time}</b> {n.title}</>;
                  return n.key
                    ? <Link key={n.at + n.title} to={`/events/${n.key}`} className={css.night} title={`${n.time} ${n.title}`}>{line}</Link>
                    : <span key={n.at + n.title} className={css.night} title={`${n.time} ${n.title}`}>{line}</span>;
                })}
              </Box>
            ))}
            {lanes.flatMap((lane, li) => lane.map((r) => {
              const a = Math.max(0, week.indexOf(r.start < week[0] ? week[0] : r.start));
              const b = week.indexOf(r.end > week[6] ? week[6] : r.end);
              const label = mine ? (r.reason || r.span) : r.display_name;
              return (
                <Tooltip key={`${r.uid}${r.start}${week[0]}`} label={mine ? r.span : `${r.display_name} · ${r.span}${r.reason ? ` · ${r.reason}` : ""}`} openDelay={300}>
                  <UnstyledButton className={css.bar} data-s={r.start >= week[0] || undefined} data-e={r.end <= week[6] || undefined}
                    style={{ gridColumn: `${a + 1} / ${b + 2}`, gridRow: li + 3 }} onClick={() => onPick(r, !!today && r.end < today)}>
                    {label}
                  </UnstyledButton>
                </Tooltip>
              );
            }))}
          </div>
        );
      })}
    </Card>
  );
}
