import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMediaQuery } from "@mantine/hooks";
import { Anchor, Button, Group, Menu, MultiSelect, SegmentedControl, Select, Stack, Text, TextInput, Title } from "@mantine/core";
import { api, ApiError, type Meta, type ScheduleDraftView, type ScheduleEditorOptions, type ScheduleList, type ScheduleView } from "../api";
import { fail } from "../components/Page";
import { ViewSection } from "../components/Facts";
import { guardNav } from "../components/LeaveGuard";
import { QUARTER_HOURS } from "../components/WhenPicker";
import { FIRST_SLOT, SlotEditor, sortedSlots } from "../components/SlotEditor";
import { useOpsSave } from "../components/ReviewModal";
import { FoldLine, FormNote, FormShell } from "../components/form/FormShell";
import { SignupTimeline, TeamTimeline } from "../components/form/Timeline";
import { PRIORITY_KEYS, PriorityFields } from "../components/schedules/SettingsFields";
import { KindCards, postsOf, RaidersFacts, TEAM_KEYS, TEAM_OFF, TEAM_WEIGHTS, teamOf, type TeamDraft } from "../components/schedules/TeamFields";
import type { LineupEntry } from "../components/lineup/lineup";
import { RaidRows } from "../components/lineup/RaidRows";
import { ChannelFields, MadeSection } from "../components/ChannelFields";
import { clearDirty, useDirty } from "../hooks/useDirty";
import css from "./listpage.module.css";

const SAME = "same";  // the split select's "Use the raid's": the draft holds ""
type Opts = ScheduleEditorOptions;
/** A schedule's draft: what its fields hold now. Hours are numbers, switches booleans; `split` "" = the raid's split,
 *  a weight "" = the raid's weight. */
type SchedDraft = {
  name: string; kind: string; slots: string[]; days: string[]; time: string;
  lineup: LineupEntry[]; timing: Record<string, number | boolean>; split: string; weights: Record<string, string>;
  /** its own channels by place (null = the guild's) */
  channels: Record<string, string | null>;
  /** its kind: true = Raid team, whose own settings are `team` (both halves are kept while the kind is switched) */
  raidTeam: boolean; team: TeamDraft;
};
/** The places the server's Channels section names (opts.channels.fields): never a hand-kept list (Post board review I1). */
const channelKeys = (o: Opts): string[] => [...o.channels.fields.map((f) => f.key), ...(o.channels.new_channel?.keys ?? [])];
/** A stored channel setting as the draft holds it: text, a list joined by commas, a number as text (0 kept), null unset. */
const storedChannel = (v: unknown): string | null =>
  v === null || v === undefined || v === false || v === "" ? null : Array.isArray(v) ? v.join(",") : v === true ? "1" : String(v);
const TIMING_HOURS = ["signup_lead_hours", "nudge_hours_before", "lock_hours_before", "confirm_hours_before", "fill_ask_hours"] as const;
const TIMING_SWITCHES = ["nudge", "autofill", "open_dm", "confirm", "auto_lock", "auto_lock_fill", "extra_rosters"] as const;
/** a pickup template opens when an officer opens it and reminds nobody: these mean nothing there */
const PICKUP_HIDDEN = new Set<string>(["signup_lead_hours", "nudge_hours_before", "nudge", "open_dm"]);
const SCHEDULES = "/schedules";

/** A new schedule's id from its name: unique across the guild (`taken`), never one of the server's reserved ids. */
function slug(name: string, taken: string[], reserved: string[]): string {
  const base = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 24).replace(/^-+|-+$/g, "") || "schedule";
  let id = base, n = 2;
  while (taken.includes(id) || reserved.includes(id)) id = `${base}-${n++}`;
  return id;
}

/** Where step `i` starts when nobody picked its start: when the step before it ends (the builder's chain, C12). */
function chained(list: LineupEntry[], opts: Opts, i: number): number {
  const prev = list[i - 1];
  return prev.starts + (Math.round((opts.raids.find((r) => r.id === prev.raid)?.hours || 0) * 60) || 60);
}

/** The draft's timing as the server's suggestion for its first raid (a pickup: the pickup's; no raid yet: the game's first). */
const suggested = (opts: Opts, kind: string, raid?: string): Record<string, number | boolean> =>
  ({ ...(kind === "pickup" ? opts.adhoc.timing : (opts.raids.find((r) => r.id === raid) ?? opts.raids[0])?.timing || {}) });

function seedOf(opts: Opts, view: ScheduleView | null): SchedDraft {
  if (view) {
    const st = view.stored as Record<string, unknown> & { weights?: Record<string, number> | null };
    const weights = Object.fromEntries(PRIORITY_KEYS.map((k) => [k, st.weights?.[k] != null ? String(st.weights[k]) : ""]));
    return {
      name: String(st.name || view.name), kind: String(st.kind || "weekly"), slots: [...((st.slots as string[]) || [])],
      days: ((st.days as number[]) || []).map(String), time: String(st.time || "20:00"),
      lineup: view.lineup.map((s) => ({ raid: s.raid, rosters: s.rosters, starts: s.starts })),
      timing: Object.fromEntries([...TIMING_HOURS, ...TIMING_SWITCHES].filter((k) => st[k] !== undefined && st[k] !== null).map((k) => [k, st[k] as number | boolean])),
      split: String(st.split_policy || ""), weights,
      channels: Object.fromEntries(channelKeys(opts).map((k) => [k, storedChannel(st[k])])),
      raidTeam: st.raid_team === true, team: teamOf(st),
    };
  }
  return { name: "", kind: "weekly", slots: [FIRST_SLOT], days: [], time: "20:00", lineup: [], timing: suggested(opts, "weekly"),
    split: "", weights: Object.fromEntries(PRIORITY_KEYS.map((k) => [k, ""])), channels: Object.fromEntries(channelKeys(opts).map((k) => [k, null])),
    raidTeam: false, team: { ...TEAM_OFF } };
}
/** A new schedule's edits against its seed: one per field that differs (the weights one per key). */
function newEdits(d: SchedDraft, seed: SchedDraft): number {
  return (Object.keys(d) as (keyof SchedDraft)[]).filter((k) => k !== "weights" && k !== "channels")
    .filter((k) => JSON.stringify(d[k]) !== JSON.stringify(seed[k])).length
    + Object.keys(d.weights).filter((k) => d.weights[k] !== seed.weights[k]).length
    + Object.keys(seed.channels).filter((k) => d.channels[k] !== seed.channels[k]).length;
}

/** New schedule and a schedule's Edit (`/schedules/<id>/edit`), one form (Jon's pick, 2026-12-29: option A, the
 *  timeline): Name, How people join, Raids (rows; an edit keeps its first raid), When, From signup to raid (a Raid team:
 *  From roster to raid) with the next event's own dates, then Channels and Priority folded to a line each. Beside it the
 *  summary of the next event as the draft would make it (POST /api/schedules/draft on every change, nothing written).
 *  One Save through useOpsSave's TOKEN path: the server's box first (create 13 / save 14 — "keeps its timing" when an
 *  open event keeps it), the press applies that preview's token, never `confirmed`. An edit sends only what differs
 *  from the schedule as loaded (an untouched editor saves nothing) with `config:schedule:<id>`: a stale one is a 409,
 *  the draft stays and the server's sentence says so, with Reload (through the leave guard). A new one is
 *  create-shaped (its kind and lineup), its id from its name. Leaving with edits asks first (useDirty + the leave guard). */
export function ScheduleForm({ meta, edit }: { meta: Meta; edit: boolean }) {
  const navigate = useNavigate();
  const { id: param } = useParams();
  const sid = edit ? param : undefined;
  const phone = useMediaQuery("(max-width: 48em)");
  const [list, setList] = useState<ScheduleList | null>(null);
  const [view, setView] = useState<ScheduleView | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [d, setD] = useState<SchedDraft | null>(null);
  const seed = useRef<SchedDraft | null>(null);
  const [timingTyped, setTimingTyped] = useState(false);
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [save, review] = useOpsSave();

  useEffect(() => {
    Promise.all([api.get<ScheduleList>("/api/schedules"), sid ? api.get<ScheduleView>(`/api/schedules/${encodeURIComponent(sid)}`) : Promise.resolve(null)])
      .then(([l, v]) => {
        setList(l); setView(v);
        const s = seedOf(l.editor, v);  // a new schedule starts with no raid (the owner, 2026-11-27); Copy from a schedule is a pick
        seed.current = s; setD(s);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 404) setGone((e.body as { error?: string } | undefined)?.error || e.message);
        else fail(e);
      });
  }, [sid]);

  const opts = list?.editor;
  const taken = list ? [...list.active, ...list.paused].map((s) => s.id) : [];
  const id = sid ?? (d ? slug(d.name, taken, list?.reserved_ids || []) : "");
  const fields = d && opts ? fieldsOf(d, opts) : {};
  // the leave guard's count: what differs from the draft the editor started with — an edit, the fields it would send; a
  // new schedule, each field changed from its seed (an edit undone holds nothing to lose)
  const n = sid ? Object.entries(fields).reduce((a, [k, v]) => a + (k === "weights" ? Object.keys(v as object).length : 1), 0)
    : d && seed.current ? newEdits(d, seed.current) : 0;
  const name = sid ? view?.name || "" : d?.name.trim() || "New schedule";
  useDirty(`schedule:${sid ?? "new"}`, n > 0, { n, name });
  const drafted = useDraft(d?.lineup.length ? { id, fields, edit: !!sid } : null);
  const back = sid ? `${SCHEDULES}/${encodeURIComponent(sid)}` : SCHEDULES;

  /** The draft as the `schedule` change's fields. An edit: what differs from the schedule as loaded (the weights per
   *  key). A new one: everything it is made with, its kind first. A later step's start is sent only where it isn't
   *  "when the step before ends" or the schedule already held one. */
  function fieldsOf(d: SchedDraft, o: Opts): Record<string, unknown> {
    const base = seed.current!;
    const held = new Set(sid ? ((view?.stored.lineup || []).filter((e) => e.starts != null).map((e) => e.raid)) : []);
    const lineupOut = d.lineup.map((e, i) => ({ raid: e.raid, rosters: e.rosters,
      ...(i > 0 && (held.has(e.raid) || e.starts !== chained(d.lineup, o, i)) ? { starts: e.starts } : {}) }));
    const shown = (k: string) => !(d.kind === "pickup" && PICKUP_HIDDEN.has(k));
    const weighs = (k: string) => !d.raidTeam || (TEAM_WEIGHTS as readonly string[]).includes(k);
    const fields: Record<string, unknown> = {};
    // each kind sends its own half: a Raid team has no sheet to time, a signup schedule no roster post to set
    const timed = !d.raidTeam;
    const teamField = (k: (typeof TEAM_KEYS)[number]) => (k === "confirm_remind_hours" ? d.team[k] || null : d.team[k]);
    if (!sid) {
      Object.assign(fields, { kind: d.kind, ...(d.name.trim() ? { name: d.name.trim() } : {}) });
      if (d.kind === "weekly") fields.slots = sortedSlots(d.slots);
      if (d.kind === "lockout") Object.assign(fields, { days: d.days.map(Number), time: d.time });
      fields.lineup = lineupOut;
      if (timed) { for (const k of [...TIMING_HOURS, ...TIMING_SWITCHES]) if (shown(k) && d.timing[k] !== undefined) fields[k] = d.timing[k]; }
      else { fields.raid_team = true; for (const k of TEAM_KEYS) if (d.team[k]) fields[k] = teamField(k); }
      if (d.split) fields.split_policy = d.split;
      const w = Object.fromEntries(Object.entries(d.weights).filter(([k, v]) => v !== "" && weighs(k)).map(([k, v]) => [k, Number(v)]));
      if (Object.keys(w).length) fields.weights = w;
      for (const k of channelKeys(o)) if (d.channels[k]) fields[k] = d.channels[k];
      return fields;
    }
    if (d.name.trim() !== base.name) fields.name = d.name.trim() || null;
    if (d.kind === "weekly" && JSON.stringify(sortedSlots(d.slots)) !== JSON.stringify(sortedSlots(base.slots))) fields.slots = sortedSlots(d.slots);
    if (d.kind === "lockout" && JSON.stringify(d.days) !== JSON.stringify(base.days)) fields.days = d.days.map(Number);
    if (d.kind === "lockout" && d.time !== base.time) fields.time = d.time;
    if (JSON.stringify(d.lineup) !== JSON.stringify(base.lineup)) fields.lineup = lineupOut;
    if (d.raidTeam !== base.raidTeam) fields.raid_team = d.raidTeam;
    if (timed) { for (const k of [...TIMING_HOURS, ...TIMING_SWITCHES]) if (shown(k) && d.timing[k] !== base.timing[k]) fields[k] = d.timing[k]; }
    else for (const k of TEAM_KEYS) if (d.team[k] !== base.team[k]) fields[k] = teamField(k);
    if (d.split !== base.split) fields.split_policy = d.split || null;
    const w = Object.fromEntries(Object.entries(d.weights).filter(([k, v]) => v !== base.weights[k] && weighs(k)).map(([k, v]) => [k, v === "" ? null : Number(v)]));
    if (Object.keys(w).length) fields.weights = w;
    for (const k of channelKeys(o)) if ((d.channels[k] ?? null) !== (base.channels[k] ?? null)) fields[k] = d.channels[k] ?? null;  // null = back to the guild's
    return fields;
  }

  if (gone) return <Text c="dimmed">{gone}</Text>;
  if (!list || !opts || !d) return <Text c="dimmed">Loading…</Text>;
  if (view?.gone) return <Text c="dimmed">{view.gone}</Text>;

  const set = (patch: Partial<SchedDraft>) => { setD({ ...d, ...patch }); setRefusal(null); };
  const setTiming = (patch: Record<string, number | boolean>) => { setTimingTyped(true); set({ timing: { ...d.timing, ...patch } }); };
  const setLineup = (next: LineupEntry[]) => set({ lineup: next, ...(sid || timingTyped || next[0]?.raid === d.lineup[0]?.raid ? {} : { timing: suggested(opts, d.kind, next[0]?.raid) }) });
  const firstRaid = opts.raids.find((r) => r.id === d.lineup[0]?.raid);
  // what follows the made channel's name on the next three events' days (the server's dates, by the slots' days)
  const madePreview = d.kind === "weekly" ? [...new Set(d.slots.map((x) => x.split(" ")[0]))].flatMap((day) => opts.made_dates?.[day] ?? [])
    .sort((a, b) => a.at.localeCompare(b.at)).slice(0, 3) : [];
  const setChannels = (x: Record<string, string | null>) => set({ channels: { ...d.channels, ...x } });
  const startClock = d.kind === "weekly" ? (d.slots[0] ? d.slots[0].split(" ")[1] : null) : d.kind === "lockout" ? d.time : null;
  const pickup = d.kind === "pickup";
  const shown = (k: string) => !(pickup && PICKUP_HIDDEN.has(k));
  /** every label is the server's word for the setting (PAGE_WORDS schedule_fields): the Save box's diff lines say the same */
  const W = meta.page_words, F = W.schedule_fields;
  // a pickup template is an open sheet anyone may join: a Raid team repeats weekly or by lockout
  const KINDS = (["weekly", "lockout", "pickup"] as const).filter((k) => k !== "pickup" || !d.raidTeam).map((value) => ({ value, label: W.kinds[value] }));  // the server's words (PAGE_WORDS kinds)
  const useRaids = `Use ${W.raids_own}`;  // the Priority section's button: clears every weight back to the raid's
  const raidWeights = pickup ? opts.adhoc.weights : firstRaid?.weights || {};

  async function saveSchedule() {
    if (!Object.keys(fields).length) return;
    setBusy(true); setRefusal(null);
    try {
      const x = await save([{ kind: "schedule", target: id, fields }], {
        always: true, box: true, onShown: () => setBusy(false),
        revs: sid && view ? { [`config:schedule:${sid}`]: view.rev } : undefined, staleOnPage: true,
      });
      if (x?.changed?.length) setStale(x.error || "");  // someone changed it meanwhile: the draft stays, the server's words say so
      else if (x?.applied?.length) { clearDirty(); navigate(`${SCHEDULES}/${encodeURIComponent(id)}`); }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) setStale(e.message);
      else if (e instanceof ApiError && e.status === 400) setRefusal(e.message);  // the server's refusal (an id another schedule holds)
      else fail(e);
    } finally { setBusy(false); }
  }

  const days = Array.from({ length: firstRaid?.lockout_days || 7 }, (_, i) => ({ value: String(i + 1), label: `Day ${i + 1}` }));
  const P = W.form;
  // the preset the draft's hours match; a reminder or a confirmation that is off has no hours to match
  const off = new Set([...(d.timing.nudge === true ? [] : ["nudge_hours_before"]), ...(d.timing.confirm === true ? [] : ["confirm_hours_before"])]);
  const preset = opts.presets.find((p) => Object.entries(p.values).every(([k, v]) => off.has(k) || Number(d.timing[k]) === v));
  const splits = d.lineup.some((e) => e.rosters > 1) || (!d.raidTeam && d.timing.extra_rosters === true) || !!d.split;
  const section = d.raidTeam ? postsOf(opts.channels, W, d.channels) : opts.channels;
  const places = [...section.fields].sort((a, b) => Number(b.key === opts.channels.team.roster && d.raidTeam) - Number(a.key === opts.channels.team.roster && d.raidTeam));  // a Raid team: its roster first
  const made = section.new_channel;
  return (
    <Stack gap={0} className={css.touch}>
      <Group justify="space-between" align="center" wrap="wrap" gap="xs">
        <div>
          <Title order={1} size="h2">{sid ? "Edit schedule" : "New schedule"}</Title>
          {sid && <Text size="sm" c="dimmed">{view?.name}</Text>}
        </div>
        <Anchor component="button" type="button" onClick={() => guardNav(back)}>{sid ? "Back to the schedule" : "Back to Schedules"}</Anchor>
      </Group>
      <FormShell title={P.next_event} facts={drafted?.facts ?? []} next={drafted?.steps?.starts}
        notes={<>
          {stale && (
            <FormNote action={<Button mt={8} variant="default" onClick={() => guardNav(`${SCHEDULES}/${encodeURIComponent(sid || id)}/edit`)}>Reload</Button>}>{stale}</FormNote>
          )}
          {(refusal || drafted?.refusal) && <FormNote>{refusal || drafted?.refusal}</FormNote>}
          {!d.lineup.length && <Text size="sm">{W.schedule_no_lineup}</Text>}
        </>}
        buttons={<>
          <Button variant="default" onClick={() => guardNav(back)}>Back</Button>
          <Button loading={busy} disabled={!Object.keys(fields).length || !d.lineup.length || !!drafted?.refusal} onClick={saveSchedule}>{sid ? "Save" : "Create schedule"}</Button>
        </>}>
        <div className={css.view}>
          <ViewSection title={F.name}>
            <TextInput aria-label={F.name} w={320} maw="100%" maxLength={40} value={d.name} placeholder="Tuesday raid night" onChange={(e) => set({ name: e.currentTarget.value })} />
          </ViewSection>
          {!(sid && pickup) && (
            <ViewSection title={W.how_people_join}>
              <KindCards words={W} team={d.raidTeam} onPick={(on) => set({ raidTeam: on, ...(on && d.kind === "pickup" ? { kind: "weekly" } : {}) })} />
            </ViewSection>
          )}
          {d.raidTeam && (
            <ViewSection title={W.who_is_expected}><RaidersFacts words={W} plain team={{ ...opts.team, expected: view?.regulars?.count ? view.regulars.words : opts.team.expected }} /></ViewSection>
          )}
          <ViewSection title={P.raids} action={!sid && opts.lineups.length > 0 && (
            <Menu position="bottom-end" withinPortal>
              <Menu.Target><Button variant="subtle" size="sm">{P.copy}</Button></Menu.Target>
              <Menu.Dropdown>
                {opts.lineups.map((l) => <Menu.Item key={l.id} className={css.menuItem} onClick={() => setLineup(l.lineup.map((e) => ({ ...e })))}>{l.name}</Menu.Item>)}
              </Menu.Dropdown>
            </Menu>
          )}>
            <RaidRows words={W} raids={opts.raids} value={d.lineup} max={opts.lineup_max} fullWords={opts.lineup_full} startClock={startClock} fixedFirst={!!sid} onChange={setLineup}>
              {splits && (
                <Select label={F.split_policy} w={280} maw="100%" my={8} allowDeselect={false} comboboxProps={{ withinPortal: true }} value={d.split || SAME}
                  data={[{ value: SAME, label: useRaids }, ...opts.split_policies.map((p) => ({ value: p, label: W.split[p] || p }))]} onChange={(v) => set({ split: !v || v === SAME ? "" : v })} />
              )}
            </RaidRows>
          </ViewSection>
          <ViewSection title={P.when}>
            <Stack gap="sm" align="flex-start">
              {sid ? <Text size="sm" fw={600}>{KINDS.find((k) => k.value === d.kind)?.label}</Text> : (
                <SegmentedControl aria-label={F.kind} value={d.kind} data={KINDS} orientation={phone ? "vertical" : "horizontal"} fullWidth={!!phone}
                  onChange={(v) => set({ kind: v, ...(timingTyped ? {} : { timing: suggested(opts, v, d.lineup[0]?.raid) }) })} />
              )}
              {d.kind === "weekly" && <SlotEditor label={F.slots} value={d.slots} onChange={(slots) => set({ slots })} />}
              {d.kind === "lockout" && (
                <Group gap="md" align="flex-end" wrap="wrap">
                  <MultiSelect label={F.days} w={260} maw="100%" data={days} value={d.days} comboboxProps={{ withinPortal: true }}
                    onChange={(v) => set({ days: [...v].sort((a, b) => Number(a) - Number(b)) })} />
                  <Select label={F.time} w={140} allowDeselect={false} value={d.time} data={QUARTER_HOURS} maxDropdownHeight={260} comboboxProps={{ withinPortal: true }}
                    onChange={(v) => v && set({ time: v })} />
                </Group>
              )}
              {pickup && <Text size="sm" c="dimmed">{W.by_an_officer}</Text>}
            </Stack>
          </ViewSection>
          {d.raidTeam ? (
            <ViewSection title={P.team_timeline}>
              <TeamTimeline words={W} values={d.team} hours={opts.team.hours} appears={opts.team.appears} dates={drafted?.steps ?? null} onChange={(x) => set({ team: { ...d.team, ...x } })} />
            </ViewSection>
          ) : (
            <ViewSection title={P.timeline} action={!pickup && (
              <Group gap={8}>
                <Text size="sm" c="dimmed">{P.preset}</Text>
                <Select aria-label={P.preset} w={150} placeholder={P.own_timing} value={preset?.name ?? null} comboboxProps={{ withinPortal: true }} allowDeselect={false}
                  data={opts.presets.map((p) => p.name)} onChange={(v) => { const p = opts.presets.find((x) => x.name === v); if (p) setTiming(p.values); }} />
              </Group>
            )}>
              <SignupTimeline words={W} values={d.timing} hours={opts.hours} dates={drafted?.steps ?? null} shown={shown} onChange={setTiming} />
            </ViewSection>
          )}
          <FoldLine words={W} title={W.channels} value={drafted?.channels ?? P.guild_channels}>
            <Stack gap="lg">
              {made && <MadeSection block={made} values={d.channels} patch={setChannels} about={W.help_about} base={firstRaid?.made_base ?? ""} preview={madePreview} />}
              <ChannelFields section={{ ...section, fields: places }} values={d.channels} about={W.help_about} gone={W.channel_gone} flat madeHere={false}
                onChange={(k, v) => setChannels({ [k]: v })} onPatch={setChannels} />
            </Stack>
          </FoldLine>
          {drafted?.priority && (
            <FoldLine words={W} title={F.weights} value={drafted.priority}
              action={<Button mt="sm" variant="subtle" size="sm" onClick={() => set({ weights: Object.fromEntries(Object.keys(d.weights).map((k) => [k, ""])) })}>{useRaids}</Button>}>
              <PriorityFields words={W} keys={d.raidTeam ? TEAM_WEIGHTS : undefined} weights={d.weights} maxWeight={opts.max_weight} policies={[]} splits={[]}
                same={(k) => W.weight_same.replace("{n}", String(raidWeights[k] ?? 0))} onWeight={(k, v) => set({ weights: { ...d.weights, [k]: v } })} />
            </FoldLine>
          )}
        </div>
      </FormShell>
      {review}
    </Stack>
  );
}

/** What the server says the draft makes, asked for shortly after each change; the last answer stays until the next one.
 *  A refused draft has no words for the folded lines, so they keep their last ones. */
function useDraft(ask: { id: string; fields: Record<string, unknown>; edit: boolean } | null): ScheduleDraftView | null {
  const [got, setGot] = useState<ScheduleDraftView | null>(null);
  const body = ask && JSON.stringify(ask);
  useEffect(() => {
    if (!body) { setGot(null); return; }
    let on = true;
    const t = setTimeout(() => {
      api.post<ScheduleDraftView>("/api/schedules/draft", JSON.parse(body)).then((v) => on && setGot((was) => (v.refusal ? { ...v, priority: was?.priority ?? null, channels: was?.channels ?? null } : v))).catch((e) => on && fail(e));
    }, 200);
    return () => { on = false; clearTimeout(t); };
  }, [body]);
  return got;
}
