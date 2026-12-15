import { useEffect, useRef, useState } from "react";
import { Autocomplete, Button, Group, Modal, Select, Stack, Text, TextInput } from "@mantine/core";
import { DatePickerInput } from "@mantine/dates";
import { api } from "../../api";
import { fail, ok } from "../Page";

interface Form { characters: { name: string; cls: string; spec: string }[]; responses: string[]; events: { key: string; label: string }[]; suggested: string | null }
interface Preview { new: number; rev: string; duplicate: string | null; not_rostered: string[] }
type Found = { key: string; id: number; name: string };

/** Today in the browser, ISO: the calendar's last day. */
function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Add loot (design §5.74): one award the council didn't handle, typed in by an officer. Who (a character, or any name
 *  for someone nobody registered), the item (searched; a name the tables don't know is kept by name), the day (picked),
 *  the event (suggested for that day), the response and a note. The server checks each change (a preview, nothing
 *  written); a repeat of an award that day warns and Add anyway still records it. `fixed`: the event page's Add loot. */
export function ManualAdd({ fixed, onClose, onDone }: {
  fixed?: { key: string; label: string; day: string }; onClose: () => void; onDone: () => void;
}) {
  const [form, setForm] = useState<Form | null>(null);
  const [who, setWho] = useState("");
  const [item, setItem] = useState("");
  const [found, setFound] = useState<Found[]>([]);
  const [day, setDay] = useState<string | null>(fixed?.day || today());
  const [event, setEvent] = useState<string>(fixed?.key || "");
  const [response, setResponse] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [pv, setPv] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const seq = useRef(0);
  useEffect(() => {  // the characters, and the day's events with the suggestion
    api.get<Form>(`/api/loot/manual?day=${encodeURIComponent(day || "")}`).then((f) => {
      setForm(f);
      if (!fixed) setEvent(f.suggested || "");
    }).catch(fail);
  }, [day]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const t = setTimeout(() => {
      if (item.trim().length < 2) { setFound([]); return; }
      api.get<{ items: Found[] }>(`/api/loot/items/search?q=${encodeURIComponent(item.trim())}`).then((d) => setFound(d.items)).catch(() => setFound([]));
    }, 250);
    return () => clearTimeout(t);
  }, [item]);
  const hit = found.find((f) => f.name.toLowerCase() === item.trim().toLowerCase());
  const body = { character: who.trim(), item_id: hit?.id || undefined, item: item.trim(), day, event, response: response || "", note: note.trim() };
  const ready = !!who.trim() && !!item.trim() && !!day;
  useEffect(() => {  // the server's check of the entry as it reads now: nothing written
    if (!ready) { setPv(null); return; }
    const n = ++seq.current;
    const t = setTimeout(() => {
      api.post<{ preview: Preview }>("/api/loot/manual", body).then((d) => { if (n === seq.current) setPv(d.preview); })
        .catch(() => { if (n === seq.current) setPv(null); });
    }, 300);
    return () => clearTimeout(t);
  }, [who, item, hit?.id, day, event, response, note]);  // eslint-disable-line react-hooks/exhaustive-deps
  async function add() {
    if (!pv) return;
    setBusy(true);
    try {
      const again = !!pv.duplicate;
      let rev = pv.rev;
      if (again) rev = (await api.post<{ preview: Preview }>("/api/loot/manual", { ...body, again })).preview.rev;
      const r = await api.post<{ message: string }>("/api/loot/manual", { ...body, preview: false, rev, again });
      ok(r.message);
      onDone();
      onClose();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const events = [{ value: "", label: "No event" }, ...(form?.events || []).map((e) => ({ value: e.key, label: e.label }))];
  const names = Array.from(new Set((form?.characters || []).map((c) => c.name)));
  const warn = [pv?.duplicate, pv?.not_rostered.length ? `${pv.not_rostered[0]} was not rostered for this event.` : null].filter(Boolean) as string[];
  return (
    <Modal opened onClose={onClose} title={fixed ? `Add loot to ${fixed.label}` : "Add loot"} size="lg">
      <Stack gap="sm">
        <Group grow align="flex-start">
          <Autocomplete label="Character" value={who} onChange={setWho} data={names} limit={20} data-autofocus />
          <Autocomplete label="Item" value={item} onChange={setItem} data={Array.from(new Set(found.map((f) => f.name)))} limit={20} />
        </Group>
        <Group grow align="flex-start">
          <DatePickerInput label="Day" value={day} onChange={(v) => setDay(v ? String(v).slice(0, 10) : null)} valueFormat="ddd D MMM YYYY"
            maxDate={today()} popoverProps={{ withinPortal: false }} />
          {fixed
            ? <TextInput label="Event" value={fixed.label} readOnly />
            : <Select label="Event" data={events} value={event} allowDeselect={false} onChange={(v) => setEvent(v || "")} />}
        </Group>
        <Group grow align="flex-start">
          <Select label="Response" data={form?.responses || []} value={response} onChange={setResponse} clearable placeholder="No response" />
          <TextInput label="Note" value={note} maxLength={200} onChange={(e) => setNote(e.currentTarget.value)} />
        </Group>
        {warn.length > 0 && <Stack gap={2}>{warn.map((x) => <Text key={x} size="sm" c="yellow">⚠ {x}</Text>)}</Stack>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button disabled={!ready || !pv} loading={busy} onClick={add}>{pv?.duplicate ? "Add anyway" : "Add"}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
