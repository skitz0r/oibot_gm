import { Group, Select, Table, Text, TextInput, Tooltip } from "@mantine/core";
import { WhenPicker } from "../WhenPicker";
import type { CompSlot, RaidPage } from "../../api";
import { Facts, ViewSection } from "../Facts";
import css from "../../pages/listpage.module.css";

/** One minimum in the draft: the slot, its words, at least how many (a select's string), the stored reason kept, and the
 *  lowest it may go: 0 for a minimum the guild set itself (0 = a clear, so the game's applies again), the game's own value
 *  for a row only the game sets (a clear would change nothing; the server says "Nothing to save"). */
export type MinRow = { slot: string; label: string; min: string; note: string | null; floor: number };
/** The raid's edit draft (Rules and Priority share it; one Save writes both). Selects hold strings. */
export type RaidDraft = { name: string; size: string; lockout_days: string; duration_hours: string; first_open: string; weights: Record<string, string>; mins: MinRow[] };

const LOCKOUT_DAYS = Array.from({ length: 14 }, (_, i) => String(i + 1));
const HALF_HOURS = Array.from({ length: 16 }, (_, i) => String((i + 1) / 2));

/** The draft keeps the API's machine form ('2026-12-09T15:00', guild time, what the Save sends); First opens is picked
 *  as the Clock rule says — the day from a calendar, the time from the 15-minute select (WhenPicker) — and composed
 *  back into that form. Nobody types a time. */
const dayOf = (iso: string) => (iso ? iso.slice(0, 10) : null);
const timeOf = (iso: string) => (iso ? iso.slice(11, 16) : null);
const firstOpen = (day: string | null, time: string | null, keep: string) => (day && time ? `${day}T${time}` : keep);

/** The Raids page's Rules view (design §7a): Details (the server's facts — Size, Groups, Lockout, Length, First opens,
 *  Played in) and Group make-up (In each roster · Minimum: Registry.minimums, the one answer). In the edit mode the
 *  Lockout, the Length (half hours) and First opens become pickers, each minimum a select up to the raid's size, from 0
 *  on a row the guild set (0 takes it away: sent as a clear, never saved) and from the game's value on a row only the
 *  game sets; Add a role or class adds a row.
 *  The size is shown, never edited (the game's) — except on a raid the guild added itself (`page.own`, design §5.70),
 *  whose Name and Size are edited too. No other time than First opens is a raid's. */
export function RulesView({ page, size, draft, setDraft, slots, sizes: ownSizes, nameMax }: {
  page: RaidPage; size: number; draft: RaidDraft | null; setDraft: (d: RaidDraft) => void; slots: CompSlot[] | null; sizes: number[]; nameMax: number;
}) {
  const sizes = Array.from({ length: (draft && page.own ? Number(draft.size) : size) + 1 }, (_, i) => String(i));
  const editValue = draft ? (label: string) => {
    if (label === "Size" && page.own) return <Select aria-label="Size in players" w={120} data={ownSizes.map(String)} value={draft.size} allowDeselect={false} onChange={(v) => v && setDraft({ ...draft, size: v })} />;
    if (label === "Lockout") return <Select aria-label="Lockout in days" w={120} data={LOCKOUT_DAYS} value={draft.lockout_days} allowDeselect={false} onChange={(v) => v && setDraft({ ...draft, lockout_days: v })} rightSection={<Text size="xs" c="dimmed">days</Text>} />;
    if (label === "Length") return <Select aria-label="Length in hours" w={120} data={HALF_HOURS} value={draft.duration_hours} allowDeselect={false} onChange={(v) => v && setDraft({ ...draft, duration_hours: v })} rightSection={<Text size="xs" c="dimmed">h</Text>} />;
    if (label === "First opens") return (
      <WhenPicker label="First opens" dayFormat="ddd D MMM YYYY" day={dayOf(draft.first_open)} time={timeOf(draft.first_open)}
        onDay={(d) => setDraft({ ...draft, first_open: firstOpen(d, timeOf(draft.first_open) || "00:00", draft.first_open) })}
        onTime={(t) => setDraft({ ...draft, first_open: firstOpen(dayOf(draft.first_open), t, draft.first_open) })} />
    );
    return undefined;
  } : null;
  const taken = new Set((draft?.mins || []).map((m) => m.slot));
  const setMin = (i: number, v: string) => draft && setDraft({ ...draft, mins: draft.mins.map((m, j) => (j === i ? { ...m, min: v } : m)) });
  return (
    <>
      <ViewSection title="Details">
        {draft && page.own && <TextInput label="Name" maw={320} mb="sm" value={draft.name} maxLength={nameMax} onChange={(e) => setDraft({ ...draft, name: e.currentTarget.value })} />}
        <Facts items={page.details} show={editValue ? (f) => editValue(f.label) : undefined} />
      </ViewSection>
      <ViewSection title="Group make-up">
        {!draft && !page.make_up.length && <Text size="sm" c="dimmed">{page.make_up_empty}</Text>}
        {(draft ? draft.mins.length > 0 : page.make_up.length > 0) && (
          <div className={css.scroll}>
            <Table maw={520} verticalSpacing={6}>
              <Table.Thead><Table.Tr><Table.Th>In each roster</Table.Th><Table.Th w={140}>Minimum</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {draft ? draft.mins.map((m, i) => (
                  <Table.Tr key={m.slot}>
                    <Table.Td>{m.label}</Table.Td>
                    <Table.Td><Select aria-label={`${m.label}: minimum`} w={110} data={sizes.slice(m.floor)} value={m.min} allowDeselect={false} onChange={(v) => v !== null && setMin(i, v)} /></Table.Td>
                  </Table.Tr>
                )) : page.make_up.map((m) => (
                  <Table.Tr key={m.slot}>
                    <Table.Td>{m.label}</Table.Td>
                    <Table.Td>{m.note ? <Tooltip label={m.note}><Text span fw={700}>{m.min}</Text></Tooltip> : <Text span fw={700}>{m.min}</Text>}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </div>
        )}
        {draft && (
          <Group mt="sm" gap="xs" wrap="wrap">
            <Select w={260} searchable aria-label="Add a role or class" placeholder="Add a role or class" value={null} nothingFoundMessage="No role, class or spec by that name"
              data={(slots || []).filter((x) => !taken.has(x.value)).map((x) => ({ value: x.value, label: x.label }))}
              onChange={(v) => {
                const s = (slots || []).find((x) => x.value === v);
                if (s) setDraft({ ...draft, mins: [...draft.mins, { slot: s.value, label: s.label, min: "1", note: null, floor: 0 }] });
              }} />
          </Group>
        )}
      </ViewSection>
    </>
  );
}
