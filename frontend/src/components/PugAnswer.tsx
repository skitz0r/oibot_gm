import { useState } from "react";
import { Button, Group, Select, Stack } from "@mantine/core";
import { api, type Meta } from "../api";
import type { ConfirmOpts, ConfirmResult } from "./ConfirmModal";
import { fail, ok } from "./Page";

/** A pug's first answer on the members' event page (Jon, 2026-12-08): someone from outside the guild with no record picks
 *  the class and spec they'd bring, then Join · Tentative · Bench. The confirm's sentences are the server's
 *  (POST /api/me/run/<key>/pug with preview: consequences.pug_join_consequence); the second press writes the record and the
 *  answer. The class and spec lists are the game's (meta.classes). */
export function PugAnswer({ runKey, meta, ask, onDone }: {
  runKey: string; meta: Meta; ask: (o: ConfirmOpts) => Promise<ConfirmResult>; onDone: () => void;
}) {
  const [cls, setCls] = useState<string | null>(null);
  const [spec, setSpec] = useState<string | null>(null);
  const [offspec, setOffspec] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const specs = cls ? Object.keys(meta.classes[cls] || {}) : [];
  const url = `/api/me/run/${encodeURIComponent(runKey)}/pug`;
  async function answer(status: string) {
    if (!cls || !spec) return;
    const body = { status, cls, spec, offspec: offspec || null };
    setBusy(status);
    try {
      const p = await api.post<{ sentences: string[] }>(url, { ...body, preview: true });
      const label = meta.labels[status] || status;
      if (!(await ask({ title: `${label} as ${spec} ${cls}?`, message: p.sentences.join("\n"), confirmLabel: label }))) return;
      const r = await api.post<{ message: string }>(url, body);
      ok(r.message);
      onDone();
    } catch (e) { fail(e); } finally { setBusy(null); }
  }
  return (
    <Stack gap={6}>
      <Group gap={6} wrap="wrap">
        <Select size="xs" w={140} label="Class" placeholder="Pick a class" allowDeselect={false} value={cls} disabled={busy !== null}
          data={Object.keys(meta.classes)} onChange={(v) => { setCls(v); setSpec(null); setOffspec(null); }} />
        <Select size="xs" w={140} label="Spec" placeholder="Pick a spec" allowDeselect={false} value={spec} disabled={busy !== null || !cls}
          data={specs} onChange={(v) => { setSpec(v); if (v === offspec) setOffspec(null); }} />
        <Select size="xs" w={140} label="Offspec" placeholder="Optional" clearable value={offspec} disabled={busy !== null || !spec}
          data={specs.filter((s) => s !== spec)} onChange={setOffspec} />
      </Group>
      <Group gap={6} wrap="wrap">
        {["in", "maybe", "sub"].map((st) => (
          <Button key={st} size="compact-sm" variant="default" color={st === "sub" ? "yellow" : st === "maybe" ? "gray" : "teal"}
            loading={busy === st} disabled={busy !== null || !spec} onClick={() => answer(st)}>{meta.labels[st] || st}</Button>
        ))}
      </Group>
    </Stack>
  );
}
