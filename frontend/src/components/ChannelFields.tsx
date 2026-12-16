import { useState } from "react";
import { Accordion, Checkbox, Group, Select, Stack, Text, TextInput } from "@mantine/core";
import type { ChannelSection } from "../api";
import { FieldHelp } from "./FieldHelp";

/** A select's empty choice: the channel the place falls back to (Mantine needs a value; the draft holds null). */
const FALLBACK = "fallback";
/** The choice "A new channel for this event" in the selects that offer it (section.new_channel.fields). */
const NEW = "new";

/** The Channels section of New schedule, Edit schedule, New event and Edit event (design 2026-11-27-event-channels):
 *  collapsed under the timing settings (open when one is set), one select per place — Signup sheet · Officers' cards ·
 *  Loot log — listing the server's text channels as the Config page's pickers do. Every word is the server's
 *  (event_view.channel_section): the section's title, each label and (?), and the empty choice naming the channel it
 *  falls back to ("#raid-signups (the guild's)", "(the schedule's)"). A value the list no longer holds (a channel
 *  deleted, or Discord unreachable) stays selectable under `gone`'s words. Pickers only: nothing is typed but a made
 *  channel's name.
 *  `section.new_channel` (the owner, 2026-12-15): Signup sheet and Board posts also offer "A new channel for this event";
 *  picked, its Name (the raid and the day until one is typed), In (the category, the guild's first) and the Archive tick
 *  with its days show under that select. They travel in `values` under the block's `keys`. */
export function ChannelFields({ section, values, onChange, onPatch, about, gone, lead, nameDefault }: {
  section: ChannelSection; values: Record<string, string | null>; onChange: (key: string, value: string | null) => void;
  /** several keys at once (picking or leaving "A new channel"); without it each key goes through onChange */
  onPatch?: (patch: Record<string, string | null>) => void;
  /** the (?)'s name for a screen reader, "What {name} does" (PAGE_WORDS help_about) */
  about: string;
  /** a selected channel the server's list doesn't hold (PAGE_WORDS channel_gone) */
  gone: string;
  /** a field shown above the fold, outside the section (Confirm plan's one channel per time); the rest fold away */
  lead?: string;
  /** the made channel's name until one is typed, where the page knows the day (New event's preview) */
  nameDefault?: string | null;
}) {
  const nc = section.new_channel;
  const made = !!(nc && values.new_channel);
  const patch = (p: Record<string, string | null>) => {
    if (onPatch) onPatch(p);
    else for (const [k, v] of Object.entries(p)) onChange(k, v);
  };
  const offersNew = (key: string) => !!nc && nc.fields.includes(key);
  const field = (f: ChannelSection["fields"][number]) => {
    const v = values[f.key] ?? null;
    const known = section.options.some((o) => o.value === v);
    const data = [...(offersNew(f.key) ? [{ value: NEW, label: nc!.label }] : []), { value: FALLBACK, label: f.empty },
      ...(v && !known ? [{ value: v, label: gone }] : []), ...section.options.map((o) => ({ value: o.value, label: o.label }))];
    const shown = offersNew(f.key) && made ? NEW : (v ?? FALLBACK);
    const pick = (x: string | null) => {
      if (x === NEW) patch({ new_channel: "1" });
      else if (offersNew(f.key) && made) patch({ new_channel: null, [f.key]: x && x !== FALLBACK ? x : null });
      else onChange(f.key, x && x !== FALLBACK ? x : null);
    };
    return (
      <Stack key={f.key} gap="xs">
        <Group gap={2} wrap="nowrap" align="flex-end">
          <Select label={f.label} w={320} maw="100%" searchable allowDeselect={false} comboboxProps={{ withinPortal: true }}
            value={shown} data={data} onChange={pick} />
          {f.help && <FieldHelp label={about.replace("{name}", f.label)} text={f.help.text} />}
        </Group>
        {shown === NEW && f.key === firstNew && <MadeFields key={values.new_channel_name ?? ""} block={nc!} values={values} patch={patch} nameDefault={nameDefault} />}
      </Stack>
    );
  };
  // the made channel's fields sit under the first select showing it (the lead one on Confirm plan)
  const newKeys = section.fields.filter((f) => offersNew(f.key)).map((f) => f.key);
  const firstNew = made ? (lead && newKeys.includes(lead) ? lead : newKeys[0]) : undefined;
  const top = section.fields.find((f) => f.key === lead);
  const rest = section.fields.filter((f) => f !== top);
  const open = (made && firstNew !== lead) || rest.some((f) => values[f.key]);
  const fold = (
    <Accordion variant="contained" chevronPosition="left" defaultValue={open ? "channels" : null}>
      <Accordion.Item value="channels">
        <Accordion.Control>{section.title}</Accordion.Control>
        <Accordion.Panel>
          <Stack gap="md">{rest.map(field)}</Stack>
        </Accordion.Panel>
      </Accordion.Item>
    </Accordion>
  );
  return top ? <Stack gap="sm">{field(top)}{fold}</Stack> : fold;
}

/** Name · In · Move the event's channel to Archive [days] after the event — the made channel's own settings. */
function MadeFields({ block, values, patch, nameDefault }: {
  block: NonNullable<ChannelSection["new_channel"]>; values: Record<string, string | null>;
  patch: (p: Record<string, string | null>) => void; nameDefault?: string | null;
}) {
  const [name, setName] = useState(values.new_channel_name ?? "");
  const placeholder = nameDefault ?? block.name_default ?? "";
  const cat = values.new_channel_category ?? null;
  const days = values.archive_days ?? null;
  return (
    <Stack gap="xs" maw={560}>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <TextInput label={block.name_label} w={260} maw="100%" placeholder={placeholder} value={name}
          styles={{ input: { fontFamily: "monospace" } }} onChange={(e) => setName(e.currentTarget.value)}
          onBlur={() => { if ((values.new_channel_name ?? "") !== name.trim()) patch({ new_channel_name: name.trim() || null }); }} />
        <Select label={block.category_label} w={260} maw="100%" allowDeselect={false} comboboxProps={{ withinPortal: true }}
          value={cat ?? FALLBACK} data={[{ value: FALLBACK, label: block.category_empty }, ...block.categories]}
          onChange={(x) => patch({ new_channel_category: x && x !== FALLBACK ? x : null })} />
      </Group>
      <Checkbox mt={4} label={block.archive_label} checked={!!days}
        onChange={(e) => patch({ archive_days: e.currentTarget.checked ? block.days_default : null })} />
      {days && (
        <Group gap="sm" ml={30} wrap="nowrap">
          <Select w={140} allowDeselect={false} comboboxProps={{ withinPortal: true }} value={days} data={block.days}
            aria-label={block.archive_label} onChange={(x) => x && patch({ archive_days: x })} />
          <Text size="sm">{block.after}</Text>
        </Group>
      )}
    </Stack>
  );
}
