import { useEffect, useState } from "react";
import { Button, Group, Loader, Modal, SegmentedControl, Stack, Text } from "@mantine/core";
import { api, type Board, type Meta } from "../../api";
import { BoardPreview } from "./BoardPreview";

/** Auto-fill groups' preview (the owner's pick C, 2026-12-12): POST /autofill `preview` solves and writes nothing; the
 *  box draws the board it would write (each group's plan name, the people it places or moves tinted) and the server's
 *  sentences, then Apply sends the preview's token. Keep my placements / Start over (an open raid only) asks again.
 *  A refusal or a failed solve is the server's sentence in the box, with Back alone. */
export interface AutofillPreview { board: Board; names: string[]; sentences: string[]; token: string; fresh: boolean }
type Answer = { preview?: AutofillPreview; board?: Board; needs?: unknown; rev?: string; message?: string };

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

  async function ask(f: boolean) {
    setBusy(true); setSaid(null); setPreview(null);
    try { setPreview((await api.post<Answer>(url, { preview: true, fresh: f })).preview || null); }
    catch (e) { setSaid(e instanceof Error ? e.message : String(e)); }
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

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="xl">
      <Stack gap="md">
        {canStartOver && (
          <SegmentedControl value={fresh ? "fresh" : "keep"} disabled={busy || applying}
            onChange={(v) => { setFresh(v === "fresh"); ask(v === "fresh"); }}
            data={[{ value: "keep", label: "Keep my placements" }, { value: "fresh", label: "Start over" }]} />
        )}
        {busy && <Group justify="center" py="xl" gap="sm"><Loader size="sm" /><Text size="sm" c="dimmed">{meta.page_words.autofill_working}</Text></Group>}
        {preview && !busy && <BoardPreview meta={meta} board={preview.board} names={preview.names} changed={changed} />}
        {preview && !busy && preview.sentences.map((s) => <Text key={s} size="sm">{s}</Text>)}
        {said && !busy && <Text size="sm" c="red.4" role="status">{said}</Text>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onClose}>{preview ? "Cancel" : "Back"}</Button>
          {preview && <Button disabled={busy} loading={applying} onClick={apply}>Apply</Button>}
        </Group>
      </Stack>
    </Modal>
  );
}
