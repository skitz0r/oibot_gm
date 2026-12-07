import { useState } from "react";
import { Button, Group, Modal, Select, Stack, TextInput } from "@mantine/core";
import { opsApi, type Raids } from "../../api";
import { fail, ok } from "../Page";

/** Add a raid (design §5.70): a raid of the guild's own — its name, its size and how long a run takes, the two numbers
 *  from the server's lists. One typed change (`raid_add`); a refusal is the server's sentence. `onAdded(name)` after the
 *  write, so the page reloads and opens it. */
export function AddRaid({ data, onAdded }: { data: Raids; onAdded: (name: string) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [size, setSize] = useState("10");
  const [hours, setHours] = useState("2");
  const [busy, setBusy] = useState(false);
  const start = () => { setName(""); setSize("10"); setHours("2"); setOpen(true); };
  async function add() {
    setBusy(true);
    try {
      const clean = name.trim().replace(/\s+/g, " ");
      const x = await opsApi.confirm([{ kind: "raid_add", fields: { name: clean, size: Number(size), hours: Number(hours) } }]);
      if (x.refused?.length) { fail(new Error(x.refused.join("\n"))); return; }
      ok(x.summary || "saved");
      setOpen(false);
      onAdded(clean);
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  return (
    <>
      <Button size="sm" variant="default" onClick={start}>Add a raid</Button>
      <Modal opened={open} onClose={() => setOpen(false)} title="Add a raid" centered>
        <Stack gap="sm">
          <TextInput label="Name" value={name} maxLength={data.own_name_max} data-autofocus onChange={(e) => setName(e.currentTarget.value)} />
          <Group grow>
            <Select label="Size" data={data.own_sizes.map((n) => ({ value: String(n), label: `${n} players` }))} value={size} allowDeselect={false} onChange={(v) => v && setSize(v)} />
            <Select label="Length" data={data.own_hours.map((n) => ({ value: String(n), label: `${n} ${n === 1 ? "hour" : "hours"}` }))} value={hours} allowDeselect={false} onChange={(v) => v && setHours(v)} />
          </Group>
          <Group justify="flex-end" gap="xs">
            <Button variant="default" onClick={() => setOpen(false)} disabled={busy}>Cancel</Button>
            <Button onClick={add} loading={busy} disabled={!name.trim()}>Add</Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
