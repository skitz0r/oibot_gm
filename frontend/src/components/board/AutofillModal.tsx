import { useEffect, useRef, useState } from "react";
import { Button, Group, Loader, Modal, Progress, SegmentedControl, Stack, Text } from "@mantine/core";
import { api, type Board, type Meta } from "../../api";
import { useLive } from "../../hooks/useLive";
import { BoardPreview } from "./BoardPreview";
import { LiveGroups, movedBetween, type AutofillStep } from "./LiveGroups";

/** Auto-fill groups' preview (the owner's pick C, 2026-12-12): POST /autofill `preview` solves and writes nothing; the
 *  box draws the board it would write (each group's plan name, the people it places or moves tinted) and the server's
 *  sentences, then Apply sends the preview's token. Keep my placements / Start over (an open raid only) asks again.
 *  A refusal or a failed solve is the server's sentence in the box, with Back alone.
 *  While it works (2026-12-21, the owner's mockup) the box draws each better board the search finds (LiveGroups: the
 *  names slide to their new groups), one at a time at least STEP_MS apart, with a bar of how far the work has got; the
 *  preview's own board follows once the last of them has been drawn. */
export interface AutofillPreview { board: Board; names: string[]; sentences: string[]; token: string; fresh: boolean }
type Answer = { preview?: AutofillPreview; board?: Board; needs?: unknown; rev?: string; message?: string };
type StepsAnswer = { run: number | null; working: boolean; steps: AutofillStep[] };

const STEP_MS = 650;  // the least time one drawn board stays before the next: long enough to watch the names slide

export function AutofillModal({ meta, runKey, title, before, canStartOver, opened, onClose, onApplied }: {
  meta: Meta; runKey: string; title: string; before: Board; canStartOver: boolean; opened: boolean; onClose: () => void;
  onApplied: (answer: Answer) => void;
}) {
  const url = `/api/run/${encodeURIComponent(runKey)}/autofill`;
  const [fresh, setFresh] = useState(false);
  const [preview, setPreview] = useState<AutofillPreview | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [applying, setApplying] = useState(false);
  const [steps, setSteps] = useState<AutofillStep[]>([]);
  const [shown, setShown] = useState(-1);
  const [now, setNow] = useState(0);
  const run = useRef(0);
  const [pressedAt, setPressedAt] = useState(0);

  /** Every board the search has found so far (a few tens at most): the latest press's only. */
  async function more(press: number) {
    try {
      const r = await api.get<StepsAnswer>(`${url}/steps`);
      if (press === run.current && r.run !== null) setSteps((was) => (r.steps.length >= was.length ? r.steps : was));
    } catch { /* the next step's event asks again */ }
  }
  useLive(() => { if (busy) more(run.current); }, [`autofill:${runKey}`]);

  // one drawn board at a time, at least STEP_MS apart, until the last one found
  useEffect(() => {
    if (shown >= steps.length - 1) return;
    const t = setTimeout(() => setShown((i) => Math.min(i + 1, steps.length - 1)), shown < 0 ? 0 : STEP_MS);
    return () => clearTimeout(t);
  }, [shown, steps.length]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => setNow(Date.now()), 200);
    return () => clearInterval(t);
  }, [busy]);

  async function ask(f: boolean) {
    setBusy(true); setSaid(null); setPreview(null);
    const press = ++run.current;
    setSteps([]); setShown(-1); const t0 = Date.now(); setPressedAt(t0); setNow(t0);
    try {
      const pv = (await api.post<Answer>(url, { preview: true, fresh: f })).preview || null;
      if (pv) await more(press);  // the boards not heard yet, the answer's last: drawn before the preview's own board
      if (press === run.current) setPreview(pv);
    }
    catch (e) { setSaid(e instanceof Error ? e.message : String(e)); setSteps([]); }
    finally { setBusy(false); }
  }
  useEffect(() => { if (opened) { setFresh(false); ask(false); } /* eslint-disable-line react-hooks/exhaustive-deps */ }, [opened]);

  async function apply() {
    if (!preview) return;
    setApplying(true);
    try { onApplied(await api.post<Answer>(url, { apply: preview.token })); onClose(); }
    catch (e) { setSaid(e instanceof Error ? e.message : String(e)); setPreview(null); }
    finally { setApplying(false); }
  }

  const was = new Map<string, number>();
  before.rosters.forEach((r, ri) => r.groups.forEach((g, gi) => g.forEach((s) => was.set(s.display_name, ri * r.groups.length + gi))));
  const changed = new Set<string>();
  preview?.board.rosters.forEach((r, ri) => r.groups.forEach((g, gi) => g.forEach((s) => {
    if (was.get(s.display_name) !== ri * r.groups.length + gi) changed.add(s.display_name);
  })));

  // the live board: while it works, and after it until the last board found has been drawn
  const live = shown >= 0 && !said && (busy || shown < steps.length - 1) ? steps[shown] : null;
  const moved = live ? movedBetween(shown > 0 ? steps[shown - 1].layout : null, live.layout) : new Set<string>();
  const latest = steps[steps.length - 1];
  const spent = Math.max(0, (now - pressedAt) / 1000);
  const rate = latest && latest.at > 0 ? latest.done / latest.at : 0;
  const bar = busy ? Math.min(97, 100 * Math.max(latest?.done || 0, spent * rate)) : 100;

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="xl">
      <Stack gap="md">
        {canStartOver && (
          <SegmentedControl value={fresh ? "fresh" : "keep"} disabled={busy || applying}
            onChange={(v) => { setFresh(v === "fresh"); ask(v === "fresh"); }}
            data={[{ value: "keep", label: "Keep my placements" }, { value: "fresh", label: "Start over" }]} />
        )}
        {busy && !live && <Group justify="center" py="xl" gap="sm"><Loader size="sm" /><Text size="sm" c="dimmed">{meta.page_words.autofill_working}</Text></Group>}
        {live && (
          <Stack gap={6}>
            <Text size="sm" role="status"><Text span fw={700}>Better layout {shown + 1}</Text>{shown > 0 && moved.size > 0 && ` · ${moved.size} moved`}</Text>
            <Progress value={bar} size="sm" color="teal" aria-label="How far the work has got" transitionDuration={200} />
          </Stack>
        )}
        {live && <LiveGroups meta={meta} before={before} step={live} moved={shown > 0 ? moved : new Set()} />}
        {preview && !busy && !live && <BoardPreview meta={meta} board={preview.board} names={preview.names} changed={changed} />}
        {preview && !busy && !live && preview.sentences.map((s) => <Text key={s} size="sm">{s}</Text>)}
        {said && !busy && <Text size="sm" c="red.4" role="status">{said}</Text>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onClose}>{preview ? "Cancel" : "Back"}</Button>
          {preview && <Button disabled={busy || !!live} loading={applying} onClick={apply}>Apply</Button>}
        </Group>
      </Stack>
    </Modal>
  );
}
