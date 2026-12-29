import { useState } from "react";
import { Button, Checkbox, Group, Modal, Select, Stack } from "@mantine/core";
import { api, type TimesMember, type TimesView } from "../../api";
import { fail, ok } from "../Page";
import { useZone } from "../zone";

type Pick = { uid: string; character: string | null; spec: string | null; times: string[] };

/** What `m` answered so far, else their main and no time. */
function pickOf(m: TimesMember): Pick {
  const a = m.answer;
  const ch = a && m.chars.some((c) => c.label === a.character) ? a.character : (m.chars.find((c) => c.main) || m.chars[0])?.label || null;
  return { uid: m.uid, character: ch, spec: a && a.character === ch ? a.spec : null, times: a ? [...a.times] : [] };
}

/** Answer for someone on a choice of times (officers; the /raid times wizard's button of the same name): Member, then
 *  the times they can make, the character and its spec, Save or Can't make any. Nothing is written before Save. The
 *  member is told nothing: the card and the plan show their answer. */
export function useAnswerFor(v: TimesView | null, onSaved: () => Promise<void> | void): [(uid?: string) => void, React.ReactNode] {
  const zone = useZone();
  const members = v?.members || [];
  const [pick, setPick] = useState<Pick | null>(null);
  const [busy, setBusy] = useState(false);
  const open = (uid?: string) => {
    const m = members.find((x) => x.uid === uid) || members.find((x) => !x.answer) || members[0];
    if (m) setPick(pickOf(m));
  };
  const m = pick ? members.find((x) => x.uid === pick.uid) : undefined;
  const ch = m?.chars.find((c) => c.label === pick?.character);
  const spec = pick?.spec && ch?.specs.includes(pick.spec) ? pick.spec : ch?.spec || null;

  async function send(times: string[]) {
    if (!pick || !v || busy) return;
    setBusy(true);
    try {
      const x = await api.post<{ message: string }>(`/api/times/${encodeURIComponent(v.key)}/answer`,
        { member: pick.uid, times, ...(pick.character ? { character: pick.character } : {}), ...(spec ? { spec } : {}) });
      ok(x.message);
      setPick(null);
      await onSaved();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  const dialog = (
    <Modal opened={!!pick} onClose={() => setPick(null)} title="Answer for someone" centered>
      {pick && m && v && (
        <Stack gap="sm">
          <Select label="Member" searchable allowDeselect={false} value={pick.uid} comboboxProps={{ withinPortal: true }}
            data={members.map((x) => ({ value: x.uid, label: x.display_name }))} nothingFoundMessage="Nobody registered has that name."
            onChange={(uid) => { const n = members.find((x) => x.uid === uid); if (n) setPick(pickOf(n)); }} />
          <Checkbox.Group label={zone.label("Times")} value={pick.times} onChange={(times) => setPick((p) => p && ({ ...p, times: v.times.map((t) => t.id).filter((id) => times.includes(id)) }))}>
            <Stack gap={6} mt={4}>
              {v.times.map((t) => <Checkbox key={t.id} value={t.id} label={t.when} />)}
            </Stack>
          </Checkbox.Group>
          {(m.chars.length > 1 || (ch && ch.specs.length > 1)) && (
            <Group gap="sm" wrap="wrap" grow>
              {m.chars.length > 1 && (
                <Select label="Character" allowDeselect={false} value={pick.character} comboboxProps={{ withinPortal: true }}
                  data={m.chars.map((c) => c.label)} onChange={(c) => setPick((p) => p && ({ ...p, character: c, spec: null }))} />
              )}
              {ch && ch.specs.length > 1 && (
                <Select label="Spec" allowDeselect={false} value={spec} comboboxProps={{ withinPortal: true }}
                  data={ch.specs} onChange={(s) => setPick((p) => p && ({ ...p, spec: s }))} />
              )}
            </Group>
          )}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setPick(null)}>Back</Button>
            <Button variant="default" disabled={busy} onClick={() => send([])}>Can't make any</Button>
            <Button disabled={pick.times.length === 0} loading={busy} onClick={() => send(pick.times)}>Save</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
  return [open, dialog];
}
