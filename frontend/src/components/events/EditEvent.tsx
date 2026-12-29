import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Anchor, Button, Group, Select, Stack, Text, Title } from "@mantine/core";
import { api, ApiError, type Box, type EventView, type Meta, type TextLink } from "../../api";
import { fail, ok } from "../Page";
import { ViewSection } from "../Facts";
import { useConfirmBox } from "../ConfirmBox";
import { guardNav } from "../LeaveGuard";
import { LinkedText } from "../LinkedText";
import { WhenPicker, wallTime } from "../WhenPicker";
import { FoldLine, FormNote, FormShell, type SummaryFact } from "../form/FormShell";
import { SignupTimeline, TeamTimeline, type StepDates } from "../form/Timeline";
import type { LineupEntry } from "../lineup/lineup";
import { RaidRows } from "../lineup/RaidRows";
import { PRIORITY_KEYS, PriorityFields, type TimingDraft } from "../schedules/SettingsFields";
import { postsOf, TEAM_KEYS, TEAM_WEIGHTS, teamOf, type TeamDraft } from "../schedules/TeamFields";
import { clearDirty, useDirty } from "../../hooks/useDirty";
import { useLive } from "../../hooks/useLive";
import { boxOf } from "./shared";
import { ChannelFields, channelsLine, MadeEventFields } from "../ChannelFields";
import { useCancelBox } from "./useCancelBox";
import css from "../../pages/listpage.module.css";

/** What the editor holds: the start, the raids, the sheet timing and switches by setting, the five weights as strings (a select's value),
 *  the seating, each raid's split by its key. */
type Draft = { day: string | null; time: string | null; lineup: LineupEntry[]; timing: TimingDraft; weights: Record<string, string>; firstCome: boolean; splits: Record<string, string>;
  /** the event's own channels by place (null = the empty choice: its schedule's, else the guild's) */
  channels: Record<string, string | null>;
  /** the settings of the channel the bot made for the event ({} = it made none) */
  made: Record<string, string | null>;
  /** a Raid team event's roster post settings */
  team: TeamDraft };

/** POST /api/event/{key}/edit with `draft` (event_edit.draft_view): the event's dates as the draft makes them, each change
 *  old and new, who is told. Nothing written. */
type Drafted = { refusal: string | null; steps: StepDates | null; times: string[]; changes: { label: string; old: string; new: string }[];
  told: string | null; warnings: string[]; links: TextLink[]; priority: string | null };

const TIMING = ["lock_hours_before", "auto_lock", "auto_lock_fill", "extra_rosters", "nudge", "nudge_hours_before", "confirm", "confirm_hours_before", "autofill", "fill_ask_hours"];

function seedOf(ev: EventView): Draft {
  const e = ev.edit!;
  const v = e.values;
  const w = (v.weights || {}) as Record<string, number>;
  return {
    day: ev.start_day, time: ev.start_time,
    lineup: ev.lineup.map((x) => ({ raid: x.raid, rosters: x.rosters, starts: x.starts })),
    timing: Object.fromEntries(TIMING.filter((k) => v[k] !== undefined && v[k] !== null).map((k) => [k, v[k] as number | boolean])),
    weights: Object.fromEntries(PRIORITY_KEYS.map((k) => [k, w[k] != null ? String(w[k]) : "0"])),
    firstCome: v.first_come === true,
    splits: Object.fromEntries(e.splits.map((s) => [s.key, s.value])),
    channels: Object.fromEntries(e.channels.fields.map((f) => [f.key, f.value])),
    made: { ...(e.made?.values || {}) },
    team: teamOf(v),
  };
}

/** The draft as reschedule's `timing`: only what differs from the seed and the editor may change now (the weights
 *  per key, the splits by raid key). Empty = nothing to save. */
function changesOf(d: Draft, seed: Draft, fields: string[]): Record<string, unknown> {
  const may = new Set(fields);
  const out: Record<string, unknown> = {};
  for (const k of TIMING) if (may.has(k) && d.timing[k] !== seed.timing[k]) out[k] = d.timing[k];
  for (const k of TEAM_KEYS) if (may.has(k) && d.team[k] !== seed.team[k]) out[k] = k === "confirm_remind_hours" ? d.team[k] || null : d.team[k];
  if (may.has("first_come") && d.firstCome !== seed.firstCome) out.first_come = d.firstCome;
  if (may.has("weights")) {
    const w = Object.fromEntries(PRIORITY_KEYS.filter((k) => d.weights[k] !== seed.weights[k]).map((k) => [k, Number(d.weights[k])]));
    if (Object.keys(w).length) out.weights = w;
  }
  if (may.has("split_policy")) {
    const s = Object.fromEntries(Object.entries(d.splits).filter(([k, v]) => v !== seed.splits[k]));
    if (Object.keys(s).length) out.split_policy = s;
  }
  // the channels are not timing: they change until the event ends, after the lock and the start too ("" = the empty choice)
  for (const [k, v] of Object.entries(d.channels)) if (v !== seed.channels[k]) out[k] = v ?? "";
  for (const [k, v] of Object.entries(d.made)) if (v !== seed.made[k]) out[k] = v ?? "";
  return out;
}
/** how many edits the leave guard counts: each setting, each weight and each raid's split that differs from the seed */
const countOf = (c: Record<string, unknown>) => Object.entries(c).reduce((n, [k, v]) => n + (k === "weights" || k === "split_policy" ? Object.keys(v as object).length : 1), 0);

/** Edit event (Jon's pick, 2026-12-29: the timeline forms — /events/<key>/edit): ONE editor for the event's start, its raids
 *  and every setting it holds for itself, on the pieces New event uses: When, Raids (the first one stays), From signup to
 *  raid, then Channels and Priority folded to a line, beside Your changes — each change old and new and who is told, the
 *  server's words, asked again on every change. After the lock only what still means something is offered (the server's
 *  `edit.fields`, `lineup_fixed`) under its sentence. Save asks POST /api/event/{key}/edit `preview` for the SERVER's box and
 *  presses with its fp as `seen`: an event changed meanwhile answers 409 with the fresh box, which waits again; a refusal is
 *  its box, Back alone. Cancel event is at the foot. The draft is compared with the seed (useDirty: the leave guard). */
export function EditEvent({ evKey, meta }: { evKey: string; meta: Meta }) {
  const navigate = useNavigate();
  const [ev, setEv] = useState<EventView | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [d, setD] = useState<Draft | null>(null);
  const seed = useRef<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);
  const [ask, dialog] = useConfirmBox(["run:", "member"]);
  const [cancel, cancelDialog] = useCancelBox(ev, () => { clearDirty(); navigate(back); });

  const back = `/events/${encodeURIComponent(ev?.key || evKey)}`;

  useEffect(() => {
    api.get<EventView>(`/api/event/${encodeURIComponent(evKey)}`).then((v) => {
      setEv(v);
      if (v.edit) { const s = seedOf(v); seed.current = s; setD(s); }
    }).catch((e) => {
      if (e instanceof ApiError && e.status === 404) setGone((e.body as { error?: string } | undefined)?.error || e.message);
      else fail(e);
    });
  }, [evKey]);
  useLive(() => setTick((t) => t + 1), ["run:"]);  // someone joined or changed the event: the summary is asked again

  const fields = ev?.edit?.fields || [];
  const url = `/api/event/${encodeURIComponent(ev?.key || evKey)}/edit`;
  const from = seed.current;
  const timing = d && from ? changesOf(d, from, fields) : {};
  const moved = !!d && !!from && !!d.day && !!d.time && (d.day !== from.day || d.time !== from.time);
  const raids = d && from ? Array.from({ length: Math.max(d.lineup.length, from.lineup.length) }, (_, k) => k)
    .filter((k) => JSON.stringify(d.lineup[k] ?? null) !== JSON.stringify(from.lineup[k] ?? null)).length : 0;
  const n = countOf(timing) + (moved ? 1 : 0) + raids;
  useDirty(`event:${evKey}`, n > 0, { n, name: ev?.title || "" });
  const body = d && ev?.edit ? {
    ...(moved ? { start: wallTime(d.day!, d.time!) } : {}), ...(raids ? { lineup: d.lineup } : {}), ...(Object.keys(timing).length ? { timing } : {}),
  } : null;
  const [x, checking] = useDrafted(url, body, tick);

  if (gone) return <Text c="dimmed">{gone}</Text>;
  if (!ev) return <Text c="dimmed">Loading…</Text>;
  const e = ev.edit;
  const W = meta.page_words, F = W.schedule_fields, P = W.form;
  const may = (k: string) => fields.includes(k);
  const head = (
    <Group justify="space-between" align="center" wrap="wrap" gap="xs">
      <div>
        <Title order={1} size="h2">Edit event</Title>
        <Text size="sm" c="dimmed">{ev.title}</Text>
      </div>
      <Anchor component="button" type="button" onClick={() => guardNav(back)}>Back to the event</Anchor>
    </Group>
  );
  if (!e || !d) return <Stack gap={0} className={css.touch}>{head}<div className={css.view} style={{ marginTop: 18 }}><div className={css.sect}><Text size="sm" c="dimmed">{W.edit_over}</Text></div></div></Stack>;

  async function save() {
    if (!body || !n) return;
    const preview = async (): Promise<Box> => {
      try { return (await api.post<{ box: Box }>(url, { ...body, preview: true })).box; } catch (err) { const b = boxOf(err); if (b) return b; throw err; }
    };
    setBusy(true);
    let first: Box;
    try { first = await preview(); } catch (err) { fail(err); return; } finally { setBusy(false); }
    let said = "";
    const done = await ask({
      box: first, refresh: preview,
      act: async (fp) => {  // the fp of the box on screen: the fresh one after a 409, so the next press goes through
        try { said = (await api.post<{ message: string }>(url, { ...body, seen: fp })).message; return null; }
        catch (err) { const b = boxOf(err); if (b) return b; throw err; }
      },
    });
    if (done) { ok(said); clearDirty(); navigate(back); }
  }

  const set = (patch: Partial<Draft>) => setD((was) => (was ? { ...was, ...patch } : was));
  const setChannels = (patch: Record<string, string | null>) => set({ channels: { ...d.channels, ...patch } });
  const facts: SummaryFact[] = !x || x.refusal ? [] : [...x.changes.map((c) => ({ label: c.label, old: c.old, value: c.new })), ...(x.told ? [{ label: P.people_kept, value: x.told }] : [])];
  const section = e.raid_team ? postsOf(e.channels, W, d.channels) : e.channels;
  // each raid that fills several rosters says how people are split between them; a raid just added has no split of its own yet
  const splits = !may("split_policy") ? [] : e.splits.filter((s) => {
    const row = d.lineup.find((r) => r.raid === ev.parts.find((p) => p.key === s.key)?.raid);
    return row && (row.rosters > 1 || (!e.raid_team && d.timing.extra_rosters === true) || d.splits[s.key] !== from?.splits[s.key]);
  });
  // the server's start times are shown only while its answer is about these raids at these starts
  const times = x && !x.refusal && !checking && x.times.length === d.lineup.length ? x.times : undefined;
  return (
    <Stack gap={0} className={css.touch}>
      {head}
      <FormShell title={P.your_changes} facts={facts} next={x?.steps?.starts}
        notes={<>
          {!n && <Text size="sm">{P.no_changes}</Text>}
          {n > 0 && x?.refusal && <FormNote>{x.refusal}</FormNote>}
          {n > 0 && x && !x.refusal && x.warnings.map((s) => <FormNote key={s}><LinkedText text={s} links={x.links} /></FormNote>)}
        </>}
        buttons={<>
          <Button variant="default" onClick={() => guardNav(back)}>Back</Button>
          <Button loading={busy} disabled={!n || checking || !x || !!x.refusal || !x.changes.length} onClick={save}>Save</Button>
        </>}>
        <div className={css.view}>
          {e.fixed_note && <div className={css.sect}><Text size="sm">{e.fixed_note}</Text></div>}
          {e.can_move && (
            <ViewSection title={P.when}>
              <WhenPicker label="When the event starts" day={d.day} time={d.time} minDate={ev.today} onDay={(day) => set({ day })} onTime={(time) => set({ time })} />
            </ViewSection>
          )}
          {!e.lineup_fixed && (
            <ViewSection title={P.raids}>
              <RaidRows words={W} raids={e.raids} value={d.lineup} max={e.lineup_max} fullWords={e.lineup_full} startClock={d.time} fixedFirst times={times}
                onChange={(lineup) => set({ lineup })}>
                {splits.length > 0 && (
                  <Group gap="md" align="flex-end" wrap="wrap" my={8}>
                    {splits.map((s) => (
                      <Select key={s.key} label={e.splits.length > 1 ? `${s.raid} · ${F.split_policy}` : F.split_policy} w={320} maw="100%" allowDeselect={false}
                        comboboxProps={{ withinPortal: true }} value={d.splits[s.key]} data={e.split_policies.map((p) => ({ value: p, label: W.split[p] || p }))}
                        onChange={(v) => v && set({ splits: { ...d.splits, [s.key]: v } })} />
                    ))}
                  </Group>
                )}
              </RaidRows>
            </ViewSection>
          )}
          {fields.length > 0 && (e.raid_team ? (
            <ViewSection title={P.team_timeline}>
              <TeamTimeline words={W} values={d.team} hours={e.hours.confirm_remind_hours} dates={x?.steps ?? null} shown={may}
                onChange={(t) => set({ team: { ...d.team, ...t } })} />
            </ViewSection>
          ) : (
            <ViewSection title={P.timeline}>
              <SignupTimeline words={W} opened values={d.timing} hours={e.hours} dates={x?.steps ?? null} shown={may}
                onChange={(t) => set({ timing: { ...d.timing, ...t } })} />
            </ViewSection>
          ))}
          <FoldLine words={W} title={W.channels} value={channelsLine(section, d.channels, P.guild_channels, W.channel_gone)}>
            <ChannelFields section={section} values={d.channels} about={W.help_about} gone={W.channel_gone} flat onChange={(k, v) => setChannels({ [k]: v })} />
          </FoldLine>
          {e.made && (
            <FoldLine words={W} title={e.made.title} value={e.made.name}>
              <MadeEventFields name={e.made.name} block={e.made.block} values={d.made} about={W.help_about} patch={(p) => set({ made: { ...d.made, ...p } })} />
            </FoldLine>
          )}
          {may("weights") && x?.priority && (
            <FoldLine words={W} title={F.weights} value={x.priority}>
              <PriorityFields words={W} keys={e.raid_team ? TEAM_WEIGHTS : undefined} weights={d.weights} maxWeight={e.max_weight} several={d.lineup.length > 1}
                firstCome={may("first_come") ? { value: d.firstCome, onChange: (v) => set({ firstCome: v }) } : undefined}
                onWeight={(k, v) => set({ weights: { ...d.weights, [k]: v } })} />
            </FoldLine>
          )}
          {cancel && <div className={css.sect}><Button variant="outline" color="red" onClick={cancel}>Cancel event</Button></div>}
        </div>
      </FormShell>
      {dialog}
      {cancelDialog}
    </Stack>
  );
}

/** The server's answer about the draft, asked shortly after each change; the last answer stays until the next one, and
 *  `checking` is true meanwhile. An answer without a priority line (a refused start) keeps the last one. */
function useDrafted(url: string, body: object | null, tick: number): [Drafted | null, boolean] {
  const [got, setGot] = useState<{ asked: string; x: Drafted } | null>(null);
  const asked = body && JSON.stringify([url, body, tick]);
  useEffect(() => {
    if (!asked) return;
    let on = true;
    const [to, sent] = JSON.parse(asked) as [string, object];
    const t = setTimeout(() => {
      api.post<Drafted>(to, { ...sent, draft: true }).then((x) => on && setGot((was) => ({ asked, x: { ...x, priority: x.priority ?? was?.x.priority ?? null } }))).catch((e) => on && fail(e));
    }, 150);
    return () => { on = false; clearTimeout(t); };
  }, [asked]);
  return [got?.x ?? null, got?.asked !== asked];
}
