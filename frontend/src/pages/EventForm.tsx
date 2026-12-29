import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Anchor, Button, Group, Stack, Text, Title } from "@mantine/core";
import { api, ApiError, type Box, type ChannelSection, type Fact, type Meta, type TeamBlock, type TextLink } from "../api";
import { fail, ok } from "../components/Page";
import { ViewSection } from "../components/Facts";
import { LinkedText } from "../components/LinkedText";
import { useConfirmBox } from "../components/ConfirmBox";
import { guardNav } from "../components/LeaveGuard";
import { FIRST_START, WhenPicker, wallTime } from "../components/WhenPicker";
import { FoldLine, FormNote, FormShell, type SummaryFact } from "../components/form/FormShell";
import { SignupTimeline, TeamTimeline, type StepDates } from "../components/form/Timeline";
import { KindCards, postsOf, RaidersFacts, TEAM_KEYS, TEAM_OFF, type JoinKind, type TeamDraft } from "../components/schedules/TeamFields";
import type { LineupEntry, PaletteRaid } from "../components/lineup/lineup";
import { CopyLineup, RaidRows } from "../components/lineup/RaidRows";
import type { PictureStep } from "../components/lineup/LineupPicture";
import { ChannelFields, channelsLine } from "../components/ChannelFields";
import type { OpenPreview } from "../components/board/types";
import { NO_TIMES, TimesForm, timesEdits, type TimesDraft } from "../components/times/TimesForm";
import { clearDirty, useDirty } from "../hooks/useDirty";
import { useLive } from "../hooks/useLive";
import css from "./listpage.module.css";

/** GET /api/event-new (event_view.new_event_options): what the page picks from. `today` = the GUILD's date (the Day
 *  picker's lower bound); `lineup_max` = registry.LINEUP_MAX (the builder holds no copy). */
type Options = {
  today: string; raids: PaletteRaid[]; lineups: { id: string; name: string; lineup: LineupEntry[] }[];
  locks: { hours: number; words: string }[]; lineup_max: number; lineup_full: string;
  /** a one-off's own channels (empty = the guild's) */
  channels: ChannelSection; team: TeamBlock;
};
/** POST /api/raid/{rid}/open/preview with the New event fields (event_view.new_event_view): "What this makes" in the
 *  server's words — facts, each step's start, notes, the refusal box (a night already open, a past time) and, for a
 *  schedule's night, the Open the sheet box. */
type Preview = OpenPreview & {
  facts: Fact[]; lineup: (PictureStep & { raid: string; starts: number })[]; notes: string[]; refusal_box: Box | null; box: Box | null;
  /** a one-off's dates and summary (schedule_draft.event_view) */
  steps: StepDates | null; summary: SummaryFact[];
  /** the picked time is a schedule's own (event_view.schedule_night): whose, what opening it early uses, the two buttons */
  night?: { title: string; line: string; open: string; other: string } | null;
  /** another event of the raid at that minute (rc.open_beside): the open goes ahead beside it */
  beside?: string | null; warnings?: string[]; links?: TextLink[];
  /** the name a channel made for it takes until one is typed (registry.new_channel_name_for) */
  new_channel_name?: string | null;
};
type Opened = { message: string; key: string };

const boxOf = (e: unknown): Box | undefined => (e instanceof ApiError ? (e.body as { box?: Box } | undefined)?.box : undefined);
/** Where Back goes: the Events list. */
const EVENTS = "/events";

/** The New event page (Jon's pick, 2026-12-29: the timeline forms): How people join picks one of three kinds — Signups,
 *  Raid team, or a Choice of times (TimesForm; `?kind=times` starts there) —, then When, Raids (rows, the first
 *  schedule's to begin with, Copy from a schedule), From signup to raid and Channels, beside the server's summary of
 *  this event, asked again on every change (the latest answer wins). Open the sheet opens a one-off at once; a time that
 *  is a schedule's night stops there (`night`): the picks stay as they are, and the page says whose time it is with
 *  Open that event early (THAT schedule's event through the server's box, its lineup named) and Pick another time.
 *  Nothing is written before the button; leaving with edits asks first (useDirty + the leave guard). */
export function EventForm({ meta }: { meta: Meta }) {
  const navigate = useNavigate();
  const [opts, setOpts] = useState<Options | null>(null);
  const [params] = useSearchParams();
  const [kind, setKind] = useState<JoinKind>(params.get("kind") === "times" ? "times" : "signups");
  const [times, setTimes] = useState<TimesDraft>(NO_TIMES);
  const [lineup, setLineup] = useState<LineupEntry[]>([]);
  const [day, setDay] = useState<string | null>(null);
  const [time, setTime] = useState<string | null>(FIRST_START);
  const [lock, setLock] = useState<string>("2");
  // a one-off's Auto Lock and its auto-fill (issue 14): Auto Lock On, its auto-fill Off until the officer switches it on
  // (Jon, 2026-12-14: the lock only closes signups unless asked to do more)
  const [auto, setAuto] = useState<{ auto_lock: boolean; auto_lock_fill: boolean; extra_rosters: boolean }>({ auto_lock: true, auto_lock_fill: false, extra_rosters: false });
  // a Raid team's roster post settings (kept while the kind is switched, as the other kinds' picks are)
  const [squad, setSquad] = useState<TeamDraft>(TEAM_OFF);
  const team = kind === "team" ? squad : null;
  // a one-off's own channels by place (null = the guild's); a schedule's night posts where its schedule says
  const [chans, setChans] = useState<Record<string, string | null>>({});
  // what the page started with (the first schedule's lineup, no day, the start time, the first Locks choice): the leave guard
  // counts what differs from it, so an edit undone holds nothing to lose
  const [seed, setSeed] = useState<{ lineup: LineupEntry[]; lock: string } | null>(null);
  const [p, setP] = useState<Preview | null>(null);
  const [refused, setRefused] = useState<Box | null>(null);  // the preview's own refusal (a lineup the server won't open)
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  const [ask, dialog] = useConfirmBox(["run:", "config"]);

  useEffect(() => {
    api.get<Options>("/api/event-new").then((o) => {
      setOpts(o);
      const first = o.lineups[0];  // the first schedule's lineup, else an empty one
      if (first) setLineup(first.lineup.map((e) => ({ ...e })));
      setLock(String(o.locks[0]?.hours ?? 2));
      setSeed({ lineup: (first?.lineup || []).map((e) => ({ ...e })), lock: String(o.locks[0]?.hours ?? 2) });
    }).catch(fail);
  }, []);
  useLive(() => setTick((t) => t + 1), ["run:", "config"]);  // an event opened elsewhere, a schedule edited: ask again
  const channels = Object.fromEntries(Object.entries(chans).filter(([, v]) => v)) as Record<string, string>;
  const changes = !seed ? 0 : kind === "times" ? timesEdits(times) : [day !== null, time !== FIRST_START, ...(team ? [true, ...TEAM_KEYS.map((k) => team[k] !== TEAM_OFF[k])]
    : [lock !== seed.lock, !auto.auto_lock, auto.auto_lock_fill, auto.extra_rosters])].filter(Boolean).length
    + Object.keys(channels).length
    + Array.from({ length: Math.max(lineup.length, seed.lineup.length) }, (_, k) => k)
      .filter((k) => JSON.stringify(lineup[k] ?? null) !== JSON.stringify(seed.lineup[k] ?? null)).length;
  useDirty("lineup:new", changes > 0, { n: changes, name: "New event" });

  const later = lineup.slice(1).map((e) => ({ raid: e.raid, rosters: e.rosters, starts: e.starts }));
  const how = team ? { team: { ...team, confirm_remind_hours: team.confirm_remind_hours || null } } : { timing: { lock_hours_before: Number(lock), ...auto } };
  const body = kind !== "times" && lineup.length && day && time ? { when: wallTime(day, time), schedule: "", rosters: lineup[0].rosters, lineup: later, ...how, channels } : null;
  const asked = JSON.stringify([lineup[0]?.raid, body]);
  useEffect(() => {
    const n = ++seq.current;
    if (!body) { setP(null); setRefused(null); setChecking(false); return; }
    setChecking(true);
    api.post<Preview>(`/api/raid/${encodeURIComponent(lineup[0].raid)}/open/preview`, body)
      .then((x) => { if (n === seq.current) { setP(x); setRefused(null); } })
      .catch((e) => {
        if (n !== seq.current) return;
        setP(null);
        const b = boxOf(e);
        if (b) setRefused(b); else fail(e);
      })
      .finally(() => { if (n === seq.current) setChecking(false); });
  }, [asked, tick]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (!opts) return <Text c="dimmed">Loading…</Text>;
  const scheduled = p?.kind === "scheduled";
  const refusal = refused || (p ? p.refusal_box : null);
  const ready = !!p && !refusal && !checking;
  const night = scheduled && !refusal ? p?.night : null;
  // the server's step times are the builder's only when nothing is refused and the preview's raids ARE the builder's:
  // a taken time answers with the LIVE event's lineup (the refusal box names it), never times to borrow
  const own = !!p && !refusal && !scheduled && !checking && p.lineup.map((s) => s.raid).join() === lineup.map((e) => e.raid).join();

  const opened = (r: Opened) => {
    clearDirty();
    ok(r.message);
    navigate(`/events/${encodeURIComponent(r.key)}`);
  };
  async function open() {
    if (!p || !ready) return;
    const url = `/api/raid/${encodeURIComponent(lineup[0].raid)}/open`;
    const sent = { start: p.start, schedule: p.kind === "scheduled" ? p.schedule : (p.schedule || "adhoc"), occurrence: p.occurrence };
    if (scheduled && p.box) {  // a schedule's night: the Open the sheet box, with `seen` (a box whose facts changed comes back fresh)
      let got: Opened | null = null;
      const done = await ask({ box: p.box, act: async (fp) => {
        try { got = await api.post<Opened>(url, { ...sent, seen: fp }); return null; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      } });
      if (done && got) opened(got);
      return;
    }
    setBusy(true);
    try {
      opened(await api.post<Opened>(url, { ...sent, rosters: lineup[0].rosters, lineup: later, ...how, channels, ...(p.beside ? { beside: true } : {}) }));
    } catch (e) {
      const b = boxOf(e);
      if (b) await ask({ box: b }); else fail(e);
      setTick((t) => t + 1);
    } finally { setBusy(false); }
  }

  const W = meta.page_words;
  const P = W.form;
  const section = team ? postsOf(opts.channels, W, chans) : opts.channels;
  const places = [...section.fields].sort((a, b) => (team ? Number(b.key === section.team.roster) - Number(a.key === section.team.roster) : 0));  // a Raid team: its roster first
  const setChannels = (x: Record<string, string | null>) => setChans((c) => ({ ...c, ...x }));
  const said = p && !refusal && !night ? p.summary : [];
  const kinds = <ViewSection title={W.how_people_join}><KindCards words={W} kind={kind} kinds={["signups", "team", "times"]} onPick={setKind} /></ViewSection>;
  return (
    <Stack gap={0} className={css.touch}>
      <Group justify="space-between" align="center" wrap="wrap" gap="xs">
        <Title order={1} size="h2">New event</Title>
        <Anchor component="button" type="button" onClick={() => guardNav(EVENTS)}>Back to Events</Anchor>
      </Group>
      {kind === "times" ? <TimesForm words={W} value={times} onChange={setTimes} kinds={kinds} back={EVENTS} /> : (
        <FormShell title={P.this_event} facts={said} next={said[0]?.value}
          notes={<>
            {!lineup.length && <Text size="sm">{W.new_event_no_lineup}</Text>}
            {lineup.length > 0 && !body && <Text size="sm">{W.new_event_no_time}</Text>}
            {refusal && <FormNote><b>{refusal.title}</b> {refusal.sentences.join(" ")}</FormNote>}
            {night && <FormNote>{night.title}</FormNote>}
            {p && !refusal && !night && p.notes.filter((s) => !said.some((f) => f.note === s)).map((s) => <Text key={s} size="sm">{s}</Text>)}
            {p && !refusal && (p.warnings || []).map((s) => <FormNote key={s}><LinkedText text={s} links={p.links} /></FormNote>)}
          </>}
          buttons={<>
            <Button variant="default" onClick={() => guardNav(EVENTS)}>Back</Button>
            <Button disabled={!ready || scheduled} loading={busy} onClick={open}>{team ? W.open_event : "Open the sheet"}</Button>
          </>}>
          <div className={css.view}>
            {kinds}
            <ViewSection title={P.when}>
              <WhenPicker label="When the event starts" day={day} time={time} minDate={opts.today} onDay={setDay} onTime={setTime} />
              {night && p && (  /* a schedule's own time: nothing picked here is dropped, and nothing opens until the officer says which */
                <div style={{ marginTop: 14 }}>
                  <FormNote action={<Group gap="sm" mt={8}>
                    <Button onClick={() => setTime(null)}>{night.other}</Button>
                    <Button variant="default" disabled={!ready} onClick={open}>{night.open}</Button>
                  </Group>}><b>{night.title}</b><br />{p.facts[0]?.value}<br />{night.line}</FormNote>
                </div>
              )}
            </ViewSection>
            {team && <ViewSection title={W.who_is_expected}><RaidersFacts words={W} plain team={opts.team} /></ViewSection>}
            <ViewSection title={P.raids} action={<CopyLineup words={W} lineups={opts.lineups} onPick={setLineup} />}>
              <RaidRows words={W} raids={opts.raids} value={lineup} max={opts.lineup_max} fullWords={opts.lineup_full} startClock={time}
                times={own ? p.lineup.map((s) => s.time_words) : undefined} onChange={setLineup} />
            </ViewSection>
            {team ? (
              <ViewSection title={P.team_timeline}>
                <TeamTimeline words={W} values={team} hours={opts.team.hours} dates={p?.steps ?? null} onChange={(x) => setSquad((t) => ({ ...t, ...x }))} />
              </ViewSection>
            ) : (
              <ViewSection title={P.timeline}>
                <SignupTimeline words={W} now values={{ ...auto, lock_hours_before: Number(lock) }} dates={p?.steps ?? null}
                  hours={{ lock_hours_before: opts.locks.map((l) => ({ value: l.hours, words: l.words })) }}
                  shown={(k) => k === "auto_lock" || k === "auto_lock_fill" || k === "extra_rosters"}
                  onChange={({ lock_hours_before: l, ...x }) => { if (l !== undefined) setLock(String(l)); setAuto((a) => ({ ...a, ...x })); }} />
              </ViewSection>
            )}
            <FoldLine words={W} title={W.channels} value={channelsLine(section, chans, P.guild_channels, W.channel_gone)}>
              <ChannelFields section={{ ...section, fields: places }} values={chans} about={W.help_about} gone={W.channel_gone} flat nameDefault={p?.new_channel_name ?? null}
                onChange={(k, v) => setChannels({ [k]: v })} onPatch={setChannels} />
            </FoldLine>
          </div>
        </FormShell>
      )}
      {dialog}
    </Stack>
  );
}
