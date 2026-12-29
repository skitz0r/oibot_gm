import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Anchor, Box as MBox, Button, Group, Stack, Text, Title } from "@mantine/core";
import { api, ApiError, type Box, type Fact, type Meta } from "../api";
import { fail, ok } from "../components/Page";
import { Facts, ViewSection } from "../components/Facts";
import { BoxBody, BoxButtons, useConfirmBox } from "../components/ConfirmBox";
import { guardNav } from "../components/LeaveGuard";
import { LineupBuilder, type LineupEntry, type PaletteRaid } from "../components/lineup/LineupBuilder";
import type { PictureStep } from "../components/lineup/LineupPicture";
import { clearDirty, useDirty } from "../hooks/useDirty";
import { useLive } from "../hooks/useLive";
import css from "./listpage.module.css";

const boxOf = (e: unknown): Box | undefined => (e instanceof ApiError ? (e.body as { box?: Box } | undefined)?.box : undefined);
/** GET /api/event/{key}/lineup (event_view.lineup_edit_json): the event's own lineup and clock, the palette, and on a
 *  locked or finished event the server's refusal box. */
type EditStart = {
  key: string; title: string; start_time: string; lineup: LineupEntry[]; raids: PaletteRaid[]; lineup_max: number; lineup_full: string;
  refusal_box: Box | null;
};
/** POST /api/event/{key}/lineup (event_view.lineup_draft_json): a draft's "What this makes" — the facts, each step's
 *  start in the server's words, the Save box (consequences.lineup_box) and `same` (nothing to save). Nothing written. */
type Draft = { facts: Fact[]; lineup: (PictureStep & { raid: string; starts: number })[]; box: Box; same: boolean };

/** Edit lineup (design §7a, Confirms.dc.html box 4): the ONE builder with the first raid fixed, seeded from the event's
 *  own lineup and started at its clock — a kept raid keeps its start unless the edit moves it (removing a middle raid
 *  moves the next one earlier, shown in its Starts before the Save) —, and What this makes from the server on every
 *  change (the latest answer wins; the step times are the server's only while its raids and starts ARE the builder's).
 *  Save asks with the server's lineup box — the new start times, what a removed raid takes with it, that moves on a
 *  removed roster are dropped — and presses with the fp of the box on screen: a box whose facts changed comes back
 *  fresh (409) and the next press goes through. A locked or finished event shows the server's refusal and only Back.
 *  The draft is registered (useDirty, with its count and the event's title), so leaving asks first. */
export function EditLineup({ meta }: { meta: Meta }) {
  const { key = "" } = useParams();
  const navigate = useNavigate();
  const [edit, setEdit] = useState<EditStart | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [lineup, setLineup] = useState<LineupEntry[]>([]);
  const [seed, setSeed] = useState<LineupEntry[]>([]);  // the event's own lineup as last read: the draft's edits count against it
  const [x, setX] = useState<Draft | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);
  const seq = useRef(0);
  // how many steps the draft changes against the event's own lineup (added, removed, moved, its rosters or its start):
  // an officer who edits back to the original holds nothing to lose
  const changes = Array.from({ length: Math.max(lineup.length, seed.length) }, (_, k) => k)
    .filter((k) => JSON.stringify(lineup[k] ?? null) !== JSON.stringify(seed[k] ?? null)).length;
  const changed = useRef(0);
  changed.current = changes;
  const [ask, dialog] = useConfirmBox(["run:"]);
  const evKey = edit?.key || key;
  const back = `/events/${encodeURIComponent(evKey)}`;
  const dirtyKey = `lineup:${evKey}`;
  const dirtyName = edit?.title || "";
  useDirty(dirtyKey, changes > 0 && !edit?.refusal_box, { n: changes, name: dirtyName });

  /** the event's start: its lineup seeds the builder while no edit is made (a live reload never resets a draft) */
  const load = () => api.get<EditStart>(`/api/event/${encodeURIComponent(key)}/lineup`).then((e) => {
    setEdit(e); setGone(null);
    const own = e.lineup.map((s) => ({ raid: s.raid, rosters: s.rosters, starts: s.starts }));
    setSeed(own);
    if (!changed.current) setLineup(own);
    setTick((n) => n + 1);
  }).catch((e) => {
    if (e instanceof ApiError && e.status === 404) setGone((e.body as { error?: string } | undefined)?.error || e.message);
    else fail(e);
  });
  useEffect(() => { load(); }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["run:"]);  // locked, ended or edited elsewhere meanwhile: the refusal or the new start, the draft kept

  const asked = JSON.stringify(lineup);
  useEffect(() => {
    const n = ++seq.current;
    if (!edit || edit.refusal_box || !lineup.length) { setX(null); setChecking(false); return; }
    setChecking(true);
    api.post<Draft>(`/api/event/${encodeURIComponent(edit.key)}/lineup`, { lineup })
      .then((d) => { if (n === seq.current) setX(d); })
      .catch((e) => { if (n === seq.current) { setX(null); fail(e); } })
      .finally(() => { if (n === seq.current) setChecking(false); });
  }, [asked, tick]);  // eslint-disable-line react-hooks/exhaustive-deps

  if (gone) return <Text c="dimmed">{gone}</Text>;
  if (!edit) return <Text c="dimmed">Loading…</Text>;
  // the server's step times are the builder's only while the answer's raids and starts ARE the builder's (never times
  // borrowed from a lineup the officer has since changed)
  const own = !!x && !checking && x.lineup.map((s) => `${s.raid}:${s.starts}`).join() === lineup.map((e) => `${e.raid}:${e.starts}`).join();
  const refusal = x && x.box.verb === null && !x.same ? x.box : null;
  const ready = !!x && !checking && !x.same && x.box.verb !== null && changes > 0;

  async function save() {
    const url = `/api/run/${encodeURIComponent(evKey)}/lineup`;
    const sent = lineup.map((e) => ({ raid: e.raid, rosters: e.rosters, starts: e.starts }));
    /** the server's lineup box for this draft — asked again while it is open (someone joined, the event moved) */
    const preview = async (): Promise<Box> => {
      try { return (await api.post<{ box: Box }>(url, { lineup: sent, preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
    };
    let first: { box: Box };
    setBusy(true);
    try { first = { box: await preview() }; } catch (e) { fail(e); return; } finally { setBusy(false); }
    const said = { text: "" };
    const done = await ask({ box: first.box, refresh: preview, act: async (fp) => {
      try { said.text = (await api.post<{ message: string }>(url, { lineup: sent, seen: fp })).message; return null; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
    } });
    if (done && said.text) {
      clearDirty();
      setSeed(lineup);
      ok(said.text);
      navigate(`/events/${encodeURIComponent(evKey)}`);
    }
  }

  return (
    <Stack gap={0} className={css.touch}>
      <Group justify="space-between" align="center" wrap="wrap" gap="xs">
        <div>
          <Title order={1} size="h2">Edit lineup</Title>
          <Text size="sm" c="dimmed">{edit.title}</Text>
        </div>
        <Anchor component="button" type="button" onClick={() => guardNav(back)}>Back to the event</Anchor>
      </Group>
      <div className={css.view} style={{ marginTop: 18 }}>
        {edit.refusal_box ? (
          <ViewSection title={edit.refusal_box.title}>
            <Stack gap="md">
              <BoxBody box={edit.refusal_box} />
              <BoxButtons box={edit.refusal_box} onBack={() => guardNav(back)} onGo={() => undefined} />
            </Stack>
          </ViewSection>
        ) : (
          <>
            <ViewSection title="Lineup">
              <LineupBuilder raids={edit.raids} value={lineup} max={edit.lineup_max} fullWords={edit.lineup_full} startClock={edit.start_time} fixedFirst
                times={own ? x!.lineup.map((s) => s.time_words) : undefined}
                onChange={(next) => setLineup(next)} />
            </ViewSection>
            <ViewSection title={meta.page_words.what_this_makes}>
              <Stack gap="sm">
                {refusal && (
                  <MBox role="alert" p="sm" style={{ border: "1px solid var(--mantine-color-red-7)", borderRadius: 8 }}>
                    <Text size="sm" fw={700}>{refusal.title}</Text>
                    {refusal.sentences.map((s) => <Text key={s} size="sm">{s}</Text>)}
                  </MBox>
                )}
                {x && !refusal && <Facts items={x.facts} />}
                <Group justify="flex-end" gap="sm" mt="xs">
                  <Button variant="default" onClick={() => guardNav(back)}>Back</Button>
                  <Button disabled={!ready} loading={busy} onClick={save}>Save</Button>
                </Group>
              </Stack>
            </ViewSection>
          </>
        )}
      </div>
      {dialog}
    </Stack>
  );
}
