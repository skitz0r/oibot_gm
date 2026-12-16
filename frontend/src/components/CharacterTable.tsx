import { useEffect, useState } from "react";
import { useDirty } from "../hooks/useDirty";
import { ActionIcon, Button, Card, Group, Menu, Modal, MultiSelect, SegmentedControl, Select, Stack, Table, Text, TextInput, Tooltip } from "@mantine/core";
import { IconCrown, IconDots, IconPlus, IconTrash } from "@tabler/icons-react";
import { api, ApiError, type ArmoryFound, type Character, type Me, type Meta, type TableSaved } from "../api";
import { ProfessionLine } from "./ProfessionLine";
import { ProfessionsEditor } from "./ProfessionsEditor";
import { armoryWords, EDITING_FIRST, FoundCard, linkable, synced, syncedSentence, useArmoryActions } from "./ArmoryLink";
import { GameIcon } from "./Icons";
import { CharacterCell, SpecCell } from "./Cells";
import { CardHeader, fail, ok } from "./Page";
import { useConfirm } from "./ConfirmModal";

/** A character dialog opened from the card: a new character (the header's Add a character), or one row's ⋮ → Spec…,
 *  Extra roles… or Name… (a planned character). */
type Dialog = { kind: "add" } | { kind: "spec" | "flex" | "name"; c: Character };

const STANDING: Record<"member" | "guest", string> = { member: "Member", guest: "Guest" };

/** The roles a character could ALSO play: every role its spec and offspec don't already give (the server's set_flex rule). */
export function flexChoices(meta: Meta, cls: string, spec: string, offspec: string | null): string[] {
  const own = new Set([meta.classes[cls]?.[spec], offspec ? meta.classes[cls]?.[offspec] : undefined].filter(Boolean) as string[]);
  return (meta.roles || []).filter((r) => !own.has(r));
}

/** A character's extra roles: role icons alone (the iconography rule — the tooltip carries the name). */
export function FlexIcons({ meta, flex }: { meta: Meta; flex?: string[] }) {
  if (!flex || !flex.length) return <Text c="dimmed">—</Text>;
  return <Group gap={4} wrap="nowrap">{flex.map((r) => <GameIcon key={r} meta={meta} kind="role" id={r} size={20} title={`could also play ${r}`} />)}</Group>;
}

/** The server's confirm words from a /api/me/characters preview (flat on the Me page). */
function sentencesOf(p: TableSaved): string[] {
  return (p.sentences || []).filter((x): x is string => typeof x === "string");
}

/** The Me page's characters card (design §3.3 cluster A, §5.58 phase 3): a view with one ⋮ per row for everything
 *  that changes a character (Make main · Spec… · Extra roles… · Name… · Professions… · the armory's · Retire · Delete)
 *  and Add a character in the header. Every write is POST /api/me/characters — THE character verb, one HTTP face — with
 *  the table's base `rev` (a change made elsewhere meanwhile is refused, 409). Every press asks the server first
 *  (`preview`) and the confirm prints ONLY its `sentences` (consequences.people_consequence / save_consequence) — `[]` =
 *  nothing beyond the record changes, and the first press saves. The header names the member's standing as the Members
 *  page does (Member / Guest · in-game rank). `onEditing` tells the page not to reload under the professions editor. */
export function CharacterTable({ meta, me, onChanged, onEditing }: { meta: Meta; me: Me; onChanged: () => void; onEditing?: (editing: boolean) => void }) {
  const [open, setOpen] = useState<Dialog | null>(null);
  useDirty("characters", open !== null);
  const [busy, setBusy] = useState<string | null>(null);
  const [ask, dialog] = useConfirm();
  const [prof, setProf] = useState<Character | null>(null);  // the one character whose professions are edited in place (it registers its own useDirty)
  const hasProfs = !!meta.professions?.list.length;
  const armory = useArmoryActions(meta, "/api/me/armory", onChanged);  // Set name… · Sync now · the switch · Unlink…
  const armoryOn = (c: Character) => !!meta.armory && !!c.armory && linkable(c);
  useEffect(() => { onEditing?.(open !== null || prof !== null); }, [open, prof]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {  // the editor's character renamed, moved away or now kept by the armory: the editor closes with it
    if (prof === null) return;
    const now = me.characters.find((c) => c.label === prof.label);
    if (!now || synced(now)) setProf(null);
  }, [me]);  // eslint-disable-line react-hooks/exhaustive-deps

  function stale(e: unknown): boolean {
    if (e instanceof ApiError && e.status === 409) { fail(new Error(`${e.message} Nothing was saved. Try again on the latest.`)); return true; }
    return false;
  }
  /** One row through the verb: the server's preview → its sentences in the confirm → save. True when it saved. */
  async function act(key: string, row: Record<string, unknown>, title: string, confirmLabel: string, color?: string): Promise<boolean> {
    setBusy(key);
    try {
      const p = await api.post<TableSaved>("/api/me/characters", { rows: [row], rev: me.characters_rev, preview: true });
      const said = sentencesOf(p);
      if (said.length && !(await ask({ title, message: said.join("\n"), confirmLabel, color }))) return false;
      const r = await api.post<TableSaved>("/api/me/characters", { rows: [row], rev: me.characters_rev });
      ok(r.message); onChanged(); return true;
    } catch (e) { if (stale(e)) onChanged(); else fail(e); return false; } finally { setBusy(null); }
  }
  const makeMain = (c: Character) => act(c.label, { label: c.label, main: true }, `Make ${c.label} your main?`, "Make it my main");
  const retire = (c: Character) => act(c.label, { label: c.label, retire: true }, `Retire ${c.label}?`, "Retire", "orange");
  const del = (c: Character) => act(c.label, { label: c.label, delete: true }, `Delete ${c.label}?`, "Delete", "red");
  const standing = [me.standing ? STANDING[me.standing] : null, me.guild_rank].filter(Boolean).join(" · ");
  // a planned character says so under its name, unless the armory line below already offers Set name…
  const waits = (c: Character) => (!c.name && !armoryOn(c) ? "Planned: no name yet." : null);

  return (
    <Card>
      <CardHeader title="Characters" hint={standing || undefined}
        action={!me.must_apply ? <Button size="xs" variant="default" leftSection={<IconPlus size={13} />} disabled={prof !== null} onClick={() => setOpen({ kind: "add" })}>Add a character</Button> : undefined} />
      <Table.ScrollContainer minWidth={560}>
        <Table style={{ tableLayout: "fixed" }}>
          <Table.Thead><Table.Tr><Table.Th w={44} /><Table.Th>Character</Table.Th><Table.Th w="16%">Spec</Table.Th><Table.Th w="16%">Offspec</Table.Th><Table.Th w="16%">Flex</Table.Th><Table.Th w={48} /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {me.characters.map((c) => {
              const below = hasProfs || armoryOn(c) || !!waits(c);
              return [
              <Table.Tr key={c.label} style={below ? { borderBottom: "none" } : undefined}>
                <Table.Td>{c.is_main && <Tooltip label="your main"><IconCrown size={18} color="var(--mantine-color-slate-2)" /></Tooltip>}</Table.Td>
                <Table.Td><CharacterCell meta={meta} cls={c.cls} label={c.label} size={34} /></Table.Td>
                <Table.Td><SpecCell meta={meta} cls={c.cls} spec={c.spec} role={c.role} /></Table.Td>
                <Table.Td>{c.offspec ? <SpecCell meta={meta} cls={c.cls} spec={c.offspec} role={c.off_role || ""} /> : <Text c="dimmed">—</Text>}</Table.Td>
                <Table.Td><FlexIcons meta={meta} flex={c.flex} /></Table.Td>
                <Table.Td>
                  <Menu position="bottom-end" withinPortal>
                    <Menu.Target><ActionIcon variant="subtle" color="gray" loading={busy === c.label || armory.isBusy(c)} aria-label={`${c.label} actions`}><IconDots size={17} /></ActionIcon></Menu.Target>
                    <Menu.Dropdown>
                      {!c.is_main && <Menu.Item leftSection={<IconCrown size={14} />} onClick={() => makeMain(c)}>Make main</Menu.Item>}
                      <Menu.Item onClick={() => setOpen({ kind: "spec", c })}>Spec…</Menu.Item>
                      <Menu.Item onClick={() => setOpen({ kind: "flex", c })}>Extra roles…</Menu.Item>
                      {!c.name && !meta.armory && <Menu.Item onClick={() => setOpen({ kind: "name", c })}>Name…</Menu.Item>}
                      {hasProfs && <Menu.Item disabled={synced(c) || (prof !== null && prof.label !== c.label)} onClick={() => setProf(c)}>
                        <Text size="sm" inherit>Professions…</Text>
                        {synced(c) && <Text size="xs" c="dimmed">the armory keeps them: Keep professions by hand first</Text>}
                      </Menu.Item>}
                      {armory.actions(c, undefined, me.characters_rev || undefined).map((a) => prof?.label === c.label
                        ? <Menu.Item key={a.key} disabled><Text size="sm" inherit>{a.label}</Text><Text size="xs" c="dimmed">{EDITING_FIRST}</Text></Menu.Item>
                        : <Menu.Item key={a.key} color={a.color} onClick={a.run}>{a.label}</Menu.Item>)}
                      <Menu.Divider />
                      <Menu.Item onClick={() => retire(c)}>Retire</Menu.Item>
                      <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={() => del(c)}>Delete</Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                </Table.Td>
              </Table.Tr>,
              below && (
                <Table.Tr key={`${c.label}:professions`}>
                  <Table.Td />
                  <Table.Td colSpan={5} pt={0}>
                    {waits(c) && <Text size="xs" c="dimmed" mb={hasProfs || armoryOn(c) ? 4 : 0}>{waits(c)}</Text>}
                    {armoryOn(c) && (
                      <Text size="xs" c="dimmed" mb={hasProfs ? 4 : 0}>
                        {c.armory?.linked ? armoryWords(c) : "Not linked to the armory yet."}
                      </Text>
                    )}
                    {!hasProfs ? null : prof?.label === c.label
                      ? <ProfessionsEditor meta={meta} label={c.label} professions={c.professions} onCancel={() => setProf(null)}
                          onSaved={() => { setProf(null); onChanged(); }}
                          onSave={(entries, { preview }) => api.post<TableSaved>("/api/me/characters", { rows: [{ label: c.label, professions: entries }], rev: me.characters_rev, preview })} />
                      : <ProfessionLine meta={meta} professions={c.professions} synced={synced(c) ? syncedSentence(c) : undefined} />}
                  </Table.Td>
                </Table.Tr>
              ),
            ];
            })}
            {me.characters.length === 0 && <Table.Tr><Table.Td colSpan={6}><Text c="dimmed">No character yet. Press <b>Add a character</b> and add your main.</Text></Table.Td></Table.Tr>}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <CharacterDialog meta={meta} me={me} open={open} onClose={() => setOpen(null)} act={act} onLinked={onChanged} />
      {armory.dialogs}
      {dialog}
    </Card>
  );
}

type Act = (key: string, row: Record<string, unknown>, title: string, confirmLabel: string) => Promise<boolean>;

/** The card's one dialog: Add a character (class, spec, offspec, first + last name, main or alt), or a row's Spec…
 *  (spec + offspec), Extra roles… (flex) or Name… (a planned character's first + last name). Its button runs the row
 *  through `act` — the server's preview, its sentences if any, then the write — and closes on a save. */
function CharacterDialog({ meta, me, open, onClose, act, onLinked }: { meta: Meta; me: Me; open: Dialog | null; onClose: () => void; act: Act; onLinked: () => void }) {
  const [cls, setCls] = useState<string | null>(null);
  const [spec, setSpec] = useState<string | null>(null);
  const [off, setOff] = useState<string | null>(null);
  const [flex, setFlex] = useState<string[]>([]);
  const [name, setName] = useState("");
  const [surname, setSurname] = useState("");
  const [slot, setSlot] = useState<"main" | "alt">("alt");
  const [busy, setBusy] = useState(false);
  // Add a character with a name: the armory lookup (Look it up), its answer for the boxes as they are now
  const [found, setFound] = useState<{ key: string; f: ArmoryFound; said: string[] } | null>(null);
  const [miss, setMiss] = useState<{ key: string; words: string } | null>(null);
  const [looking, setLooking] = useState(false);
  const nameKey = `${name.trim()}\u0000${surname.trim()}`;
  const hit = found?.key === nameKey ? found : null;
  const missed = miss?.key === nameKey ? miss : null;
  async function lookUp() {
    if (!name.trim() || looking) return;
    const asked = nameKey;
    setLooking(true); setFound(null); setMiss(null);
    try {
      const r = await api.post<{ found: ArmoryFound; sentences: string[] }>("/api/me/armory/find", { label: null, name: name.trim(), surname: surname.trim() || null });
      setFound({ key: asked, f: r.found, said: r.sentences });
      if (r.found.cls && meta.classes[r.found.cls]) { setCls(r.found.cls); if (cls !== r.found.cls) { setSpec(Object.keys(meta.classes[r.found.cls])[0]); setOff(null); } }
    } catch (e) { setMiss({ key: asked, words: (e as Error).message }); } finally { setLooking(false); }
  }
  useEffect(() => {
    if (!open) return;
    setFound(null); setMiss(null);
    const c = open.kind === "add" ? null : open.c;
    setCls(c?.cls ?? null); setSpec(c?.spec ?? null); setOff(c?.offspec ?? null); setFlex([...(c?.flex || [])]);
    setName(""); setSurname(""); setSlot(me.characters.length ? "alt" : "main");
  }, [open]);  // eslint-disable-line react-hooks/exhaustive-deps
  const specsOf = (k: string | null) => (k ? Object.entries(meta.classes[k] || {}).map(([s, role]) => ({ value: s, label: `${s} · ${role}` })) : []);
  const choices = cls && spec ? flexChoices(meta, cls, spec, off) : [];

  let title = "", label = "", asks = "", row: Record<string, unknown> | null = null;
  if (open?.kind === "add") {
    title = "Add a character"; asks = "Add this character?";
    label = hit ? "Add and link" : missed ? "Add without linking" : "Add it";
    const looked = !meta.armory || !name.trim() || !!hit || !!missed;  // with the armory, a typed name is looked up first
    const nm = hit ? { name: hit.f.name, surname: hit.f.surname || "" } : { name: name.trim(), surname: surname.trim() };
    row = cls && spec && looked ? { label: null, cls, spec, offspec: off, ...nm, slot } : null;
  } else if (open?.kind === "spec") {
    title = `${open.c.label}'s spec`; label = "Save the spec"; asks = `Change ${open.c.label}'s spec?`;
    row = spec && (spec !== open.c.spec || (off || null) !== (open.c.offspec || null)) ? { label: open.c.label, spec, offspec: off || "" } : null;
  } else if (open?.kind === "flex") {
    title = `${open.c.label}'s extra roles`; label = "Save the extra roles"; asks = `Change ${open.c.label}'s extra roles?`;
    const now = flex.filter((x) => choices.includes(x)), was = (open.c.flex || []).filter((x) => choices.includes(x));
    row = now.length !== was.length || now.some((x) => !was.includes(x)) ? { label: open.c.label, flex: now } : null;
  } else if (open?.kind === "name") {
    title = `Name ${open.c.label}`; label = "Save the name"; asks = `Name ${open.c.label}?`;
    row = name.trim() ? { label: open.c.label, name: name.trim(), surname: surname.trim() } : null;
  }

  async function go() {
    if (!open || !row) return;
    setBusy(true);
    const key = open.kind === "add" ? "add" : open.c.label;
    let saved = await act(key, row, asks, label);
    if (saved && open.kind === "add" && hit) {  // Add and link: the new character takes the found one's armory link
      try {
        const full = hit.f.surname ? `${hit.f.name} ${hit.f.surname}` : hit.f.name;
        const r = await api.post<{ message: string }>("/api/me/armory/link", { label: full, name: hit.f.name, surname: hit.f.surname, armory_id: hit.f.id });
        ok(r.message);
      } catch (e) { fail(e); saved = true; } finally { onLinked(); }
    }
    setBusy(false);
    if (saved) onClose();
  }

  const names = (
    <Group gap={6} wrap="nowrap" grow>
      <TextInput label="First name" maxLength={12} value={name} onChange={(e) => setName(e.currentTarget.value)} />
      <TextInput label="Last name" maxLength={12} value={surname} onChange={(e) => setSurname(e.currentTarget.value)} />
    </Group>
  );
  return (
    <Modal opened={open !== null} onClose={onClose} title={title} centered>
      <Stack gap="md">
        {open?.kind === "add" && (
          <>
            {me.characters.length > 0 && <SegmentedControl value={slot} onChange={(v) => setSlot(v as "main" | "alt")} data={[{ value: "alt", label: "Alt" }, { value: "main", label: "Main" }]} />}
            {names}
            {meta.armory && (
              <>
                <Group justify="flex-end"><Button variant="light" size="sm" loading={looking} disabled={!name.trim()} onClick={lookUp}>Look it up</Button></Group>
                {hit && <FoundCard meta={meta} f={hit.f} sentences={hit.said} />}
                {missed && <Text size="sm" c="red">{missed.words}</Text>}
              </>
            )}
            <Select label="Class" data={Object.keys(meta.classes)} value={cls} allowDeselect={false}
              onChange={(v) => { setCls(v); setSpec(v ? Object.keys(meta.classes[v])[0] : null); setOff(null); }} />
          </>
        )}
        {(open?.kind === "add" || open?.kind === "spec") && (
          <>
            <Select label="Spec" data={specsOf(cls)} value={spec} onChange={(v) => setSpec(v || spec)} allowDeselect={false} disabled={!cls} />
            <Select label="Offspec" placeholder="No offspec" data={specsOf(cls)} value={off} onChange={setOff} clearable disabled={!cls} />
          </>
        )}
        {open?.kind === "flex" && <MultiSelect label="Could also play" placeholder="No extra roles" data={choices} value={flex.filter((x) => choices.includes(x))} onChange={setFlex} />}
        {open?.kind === "name" && names}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" size="sm" onClick={onClose}>Back</Button>
          <Button size="sm" loading={busy} disabled={!row} onClick={go}>{label}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
