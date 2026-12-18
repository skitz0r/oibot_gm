import { useEffect, useState } from "react";
import { Autocomplete, Button, Checkbox, Group, Modal, Select, Stack, TextInput } from "@mantine/core";
import { DatePickerInput } from "@mantine/dates";
import { api, type Box, type LogRow } from "../../api";
import { fail, ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { useDirty } from "../../hooks/useDirty";
import { SLOT_WORDS } from "./shared";

interface Form { characters: { name: string; cls: string; spec: string }[]; responses: string[]; events: { key: string; label: string }[] }
type Found = { key: string; id: number; name: string };

const SLOTS = Object.entries(SLOT_WORDS).map(([value, label]) => ({ value, label }));

/** Edit one award (design §5.75): a trade (another character), a disenchant, or any field fixed. Only the fields the
 *  officer changed are sent; the server writes a void row for the award as it was and appends it as it reads now
 *  (Registry.edit_award). Delete asks first (its box from the server) and voids the award. Officers. */
export function AwardEdit({ row, onClose, onDone }: { row: LogRow; onClose: () => void; onDone: () => void }) {
  const [form, setForm] = useState<Form | null>(null);
  const [de, setDe] = useState(row.disenchant);
  const [who, setWho] = useState(row.disenchant ? "" : row.character);
  const [item, setItem] = useState(row.item);
  const [found, setFound] = useState<Found[]>([]);
  const [day, setDay] = useState<string | null>(row.received);
  const [event, setEvent] = useState(row.event || "");
  const [slot, setSlot] = useState<string | null>(row.slot || null);
  const [response, setResponse] = useState<string | null>(row.response || null);
  const [replaces, setReplaces] = useState(row.replaces || "");
  const [note, setNote] = useState(row.note || "");
  const [busy, setBusy] = useState(false);
  const [ask, dialog] = useConfirmBox(["loot:"]);
  useEffect(() => {
    api.get<Form>(`/api/loot/manual?day=${encodeURIComponent(day || "")}`).then(setForm).catch(fail);
  }, [day]);
  useEffect(() => {
    const t = setTimeout(() => {
      if (item.trim().length < 2 || item === row.item) { setFound([]); return; }
      api.get<{ items: Found[] }>(`/api/loot/items/search?q=${encodeURIComponent(item.trim())}`).then((d) => setFound(d.items)).catch(() => setFound([]));
    }, 250);
    return () => clearTimeout(t);
  }, [item]);  // eslint-disable-line react-hooks/exhaustive-deps
  const itemChanged = item.trim() !== row.item;
  useEffect(() => { if (itemChanged) setSlot(null); }, [itemChanged]);
  const hit = found.find((f) => f.name.toLowerCase() === item.trim().toLowerCase());
  const changes: Record<string, unknown> = {};
  if (de !== row.disenchant) changes.disenchant = de;
  if (!de && (who.trim() !== row.character || de !== row.disenchant)) changes.character = who.trim();
  if (itemChanged) { changes.item = item.trim(); changes.item_id = hit?.id || 0; }
  if (day && day !== row.received) changes.day = day;
  if (event !== (row.event || "")) changes.event = event;
  if ((slot || "") !== (itemChanged ? "" : row.slot || "")) changes.slot = slot || "";
  if ((response || "") !== (row.response || "")) changes.response = response || "";
  if (replaces.trim() !== (row.replaces || "")) changes.replaces = replaces.trim();
  if (note.trim() !== (row.note || "")) changes.note = note.trim();
  useDirty("award-edit", Object.keys(changes).length > 0);
  const ready = Object.keys(changes).length > 0 && (de || !!who.trim()) && !!item.trim() && !!day;
  async function save() {
    setBusy(true);
    try {
      const r = await api.post<{ message: string }>("/api/loot/award/edit", { ref: row.ref, ...changes });
      ok(r.message);
      onDone();
      onClose();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function del() {
    try {
      const { box } = await api.post<{ box: Box }>("/api/loot/award/delete", { ref: row.ref, preview: true });
      const said = { text: "" };
      const act = async () => { said.text = (await api.post<{ message: string }>("/api/loot/award/delete", { ref: row.ref, preview: false })).message; return null; };
      if (await ask({ box, act })) { if (said.text) ok(said.text); onDone(); onClose(); }
    } catch (e) { fail(e); }
  }
  const events = [{ value: "", label: "No event" }, ...(form?.events || []).map((e) => ({ value: e.key, label: e.label }))];
  if (row.event && row.event_label && !events.some((e) => e.value === row.event)) events.push({ value: row.event, label: row.event_label });
  const responses = Array.from(new Set([...(form?.responses || []), "Pass", ...(row.response ? [row.response] : [])]));
  const names = Array.from(new Set((form?.characters || []).map((c) => c.name)));
  return (
    <Modal opened onClose={onClose} title={`Edit ${row.item}`} size="lg">
      <Stack gap="sm">
        <Group grow align="flex-end">
          <Autocomplete label="Character" value={who} onChange={setWho} data={names} limit={20} disabled={de} />
          <Checkbox label="Disenchanted" checked={de} onChange={(e) => setDe(e.currentTarget.checked)} mb={8} style={{ flexGrow: 0 }} />
        </Group>
        <Group grow align="flex-start">
          <Autocomplete label="Item" value={item} onChange={setItem} data={Array.from(new Set(found.map((f) => f.name)))} limit={20} />
          <Select label="Slot" data={SLOTS} value={slot} onChange={setSlot} clearable placeholder="The item's slot" />
        </Group>
        <Group grow align="flex-start">
          <DatePickerInput label="Day" value={day} onChange={(v) => setDay(v ? String(v).slice(0, 10) : null)} valueFormat="ddd D MMM YYYY"
            popoverProps={{ withinPortal: false }} />
          <Select label="Event" data={events} value={event} allowDeselect={false} onChange={(v) => setEvent(v || "")} />
        </Group>
        <Group grow align="flex-start">
          <Select label="Response" data={responses} value={response} onChange={setResponse} clearable placeholder="No response" />
          <TextInput label="Replaces" value={replaces} maxLength={100} onChange={(e) => setReplaces(e.currentTarget.value)} />
        </Group>
        <TextInput label="Note" value={note} maxLength={200} onChange={(e) => setNote(e.currentTarget.value)} />
        <Group gap="sm">
          <Button variant="subtle" color="red" onClick={del} mr="auto">Delete award</Button>
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button disabled={!ready} loading={busy} onClick={save}>Save</Button>
        </Group>
      </Stack>
      {dialog}
    </Modal>
  );
}
