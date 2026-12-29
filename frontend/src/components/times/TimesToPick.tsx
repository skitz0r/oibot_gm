import { useEffect, useState } from "react";
import { Button, Card, Checkbox, Group, Select, Stack, Text } from "@mantine/core";
import { api, type MyTimes, type MyTimesRow } from "../../api";
import { CardHeader, fail, ok } from "../Page";
import { useLive } from "../../hooks/useLive";
import css from "../../pages/me.module.css";
import { useZone } from "../zone";

type Pick = { times: string[]; character: string | null; spec: string | null };

/** Me › Times to pick (design §5.71): every open choice of times, a tick per time the member can make, the character
 *  (and its spec) they answer with, Save, and Can't make any. Drawn only while there is a choice to answer. */
export function TimesToPick() {
  const [data, setData] = useState<MyTimes | null>(null);
  const load = () => api.get<MyTimes>("/api/me/times").then(setData).catch(fail);
  useEffect(() => { load(); }, []);
  useLive(load, ["run:times:"]);
  if (!data || data.rows.length === 0) return null;
  return (
    <Card>
      <CardHeader title="Times to pick" />
      <Stack p="md" gap="lg">
        {data.rows.map((r) => <PickRow key={r.key} row={r} characters={data.characters} onSaved={load} />)}
      </Stack>
    </Card>
  );
}

function PickRow({ row, characters, onSaved }: { row: MyTimesRow; characters: MyTimes["characters"]; onSaved: () => void }) {
  const zone = useZone();
  const first = (): Pick => ({
    times: row.mine?.times || [],
    character: row.mine?.character || characters.find((c) => c.main)?.label || characters[0]?.label || null,
    spec: row.mine?.spec || null,
  });
  const [pick, setPick] = useState<Pick>(first);
  const [busy, setBusy] = useState(false);
  const mineKey = JSON.stringify(row.mine);
  useEffect(() => { setPick(first()); }, [mineKey]);

  const ch = characters.find((c) => c.label === pick.character);
  const spec = pick.spec || ch?.spec || null;
  async function send(times: string[]) {
    if (busy) return;
    setBusy(true);
    try {
      const x = await api.post<{ message: string }>(`/api/times/${encodeURIComponent(row.key)}/answer`,
        { times, ...(pick.character ? { character: pick.character } : {}), ...(spec ? { spec } : {}) });
      ok(x.message);
      onSaved();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const off = row.closed || busy;
  return (
    <Stack gap={8}>
      <Group gap="sm" align="baseline">
        <Text fw={700}>{row.raid_name}</Text>
        <Text size="xs" c="dimmed">{row.state_words}</Text>
      </Group>
      <div className={css.times}>
        {row.times.map((t) => (
          <Checkbox key={t.id} label={zone.time(t.when)} disabled={off} checked={pick.times.includes(t.id)}
            onChange={(e) => { const on = e.currentTarget.checked; setPick((p) => ({ ...p, times: on ? [...p.times, t.id] : p.times.filter((x) => x !== t.id) })); }} />
        ))}
      </div>
      <Group gap="sm" justify="space-between" mt={6}>
      {(characters.length > 1 || (ch && ch.specs.length > 1)) && (
        <Group gap="sm" wrap="wrap">
          {characters.length > 1 && (
            <Select aria-label="Character" w={180} disabled={off} value={pick.character} allowDeselect={false} comboboxProps={{ withinPortal: true }}
              data={characters.map((c) => c.label)} onChange={(c) => setPick((p) => ({ ...p, character: c, spec: null }))} />
          )}
          {ch && ch.specs.length > 1 && (
            <Select aria-label="Spec" w={160} disabled={off} value={spec} allowDeselect={false} comboboxProps={{ withinPortal: true }}
              data={ch.specs} onChange={(s) => setPick((p) => ({ ...p, spec: s }))} />
          )}
        </Group>
      )}
      <Group gap="sm">
        <Button size="sm" disabled={off || pick.times.length === 0} loading={busy} onClick={() => send(pick.times)}>Save</Button>
        <Button size="sm" variant="default" disabled={off} onClick={() => send([])}>Can't make any</Button>
      </Group>
      </Group>
    </Stack>
  );
}
