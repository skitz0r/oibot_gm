import { useEffect, useState } from "react";
import { Alert, Button, Card, Checkbox, Group, Select, Stack, Text } from "@mantine/core";
import { api } from "../api";
import type { Box } from "../api";
import { useLive } from "../hooks/useLive";
import { useDirty } from "../hooks/useDirty";
import { useConfirmBox } from "./ConfirmBox";
import { CardHeader, fail, ok } from "./Page";

/** GET /api/admin/event-channels (web/api_setup.event_channels_view): the two categories, the delete rule, the server's
 *  categories, how full Archive is, and one sentence per category the bot can't use. */
interface EventChannels {
  event_category: string | null; archive_category: string | null; delete_days: string | null;
  categories: { value: string; label: string }[]; problems: string[]; holds: string | null; owner: boolean;
  words: Record<"event_channels" | "event_category" | "archive_category" | "archive_delete" | "archive_delete_after" | "made_category_unset", string>;
  days: { value: string; label: string }[]; message?: string; box?: Box;
}
const NONE = "none";

/** Config › Channels › Event channels (the owner, 2026-12-15): where a channel the bot makes for an event goes, the
 *  Archive category an event's channel moves to when the event asks for it, and the rule that deletes channels in
 *  Archive (off until the owner turns it on; turning it on asks first). Each event chooses its own channel and move. */
export function EventChannelsCard() {
  const [data, setData] = useState<EventChannels | null>(null);
  const [draft, setDraft] = useState<{ event_category: string | null; archive_category: string | null; delete_days: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [ask, dialog] = useConfirmBox(["config"]);
  const load = () => api.get<EventChannels>("/api/admin/event-channels").then(setData).catch(fail);
  useEffect(() => { load(); }, []);
  useLive(() => { if (draft === null) load(); }, ["config"]);
  const changed = !!(data && draft && (draft.event_category !== data.event_category || draft.archive_category !== data.archive_category
    || draft.delete_days !== data.delete_days));
  useDirty("event-channels", changed);
  if (!data) return null;
  const W = data.words;
  const v = draft ?? { event_category: data.event_category, archive_category: data.archive_category, delete_days: data.delete_days };
  const cats = [{ value: NONE, label: W.made_category_unset }, ...data.categories];
  const editing = draft !== null;
  const set = (x: Partial<typeof v>) => setDraft({ ...v, ...x });
  async function save() {
    if (!draft) return;
    setBusy(true);
    try {
      const send = (seen: boolean) => api.post<EventChannels>("/api/admin/event-channels", { ...draft, seen });
      const r = await send(false);
      if (r.box) {
        const done = await ask({ box: r.box, act: async () => { const x = await send(true); setData(x); return null; } });
        if (!done) return;
      } else {
        setData(r);
        if (r.message) ok(r.message);
      }
      setDraft(null);
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader title={W.event_channels}
        action={data.owner && (editing
          ? <Group gap="xs"><Button size="xs" variant="default" onClick={() => setDraft(null)} disabled={busy}>Discard</Button><Button size="xs" onClick={save} loading={busy} disabled={!changed}>Save</Button></Group>
          : <Button size="xs" variant="default" onClick={() => setDraft({ ...v })}>Edit</Button>)} />
      <Stack gap="sm" p="md" maw={560}>
        {data.problems.map((p) => <Alert key={p} color="yellow" variant="light" py="xs">{p}</Alert>)}
        <Select label={W.event_category} disabled={!editing} allowDeselect={false} comboboxProps={{ withinPortal: true }}
          value={v.event_category ?? NONE} data={cats} onChange={(x) => set({ event_category: x && x !== NONE ? x : null })} />
        <Select label={W.archive_category} disabled={!editing} allowDeselect={false} comboboxProps={{ withinPortal: true }}
          value={v.archive_category ?? NONE} data={cats} onChange={(x) => set({ archive_category: x && x !== NONE ? x : null })} />
        <Checkbox mt="xs" label={W.archive_delete} disabled={!editing} checked={!!v.delete_days}
          onChange={(e) => set({ delete_days: e.currentTarget.checked ? "30" : null })} />
        {v.delete_days && (
          <Group gap="sm" ml={30} wrap="nowrap">
            <Select w={140} disabled={!editing} allowDeselect={false} comboboxProps={{ withinPortal: true }} value={v.delete_days} data={data.days}
              aria-label={W.archive_delete} onChange={(x) => x && set({ delete_days: x })} />
            <Text size="sm">{W.archive_delete_after}</Text>
          </Group>
        )}
        {data.holds && <Text size="sm" c="dimmed" ml={30}>{data.holds}</Text>}
      </Stack>
      {dialog}
    </Card>
  );
}
