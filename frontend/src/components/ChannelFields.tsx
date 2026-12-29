import { useState } from "react";
import { Accordion, Checkbox, Group, Select, Stack, Switch, Text, TextInput, Textarea } from "@mantine/core";
import type { ChannelSection, NewChannelBlock } from "../api";
import { FieldHelp } from "./FieldHelp";

/** A select's empty choice: the channel the place falls back to (Mantine needs a value; the draft holds null). */
const FALLBACK = "fallback";
/** The choice "A new channel for this event" in the selects that offer it (section.new_channel.fields). */
const NEW = "new";
/** The delete days' choice "14 days (the guild's)": the draft holds null. */
const GUILD = "guild";

type Values = Record<string, string | null>;
type Patch = (p: Values) => void;

/** Which places post in the made channel (registry.made_posts): the draft's list, else the block's default. */
export function madePosts(values: Values, nc: NewChannelBlock): string[] {
  const v = values.new_channel_posts;
  const got = Array.isArray(v) ? (v as string[]) : v ? String(v).split(",") : nc.posts_default;
  return nc.posts.map((p) => p.value).filter((p) => got.includes(p));
}
/** The posts as the draft stores them: null when they are the default (the server stores nothing then either). */
function postsValue(list: string[], nc: NewChannelBlock): string | null {
  const sorted = nc.posts.map((p) => p.value).filter((p) => list.includes(p));
  return sorted.join(",") === nc.posts_default.join(",") ? null : sorted.join(",");
}
/** A Discord channel name from typed text, as registry.channel_slug makes it: the preview only, the server keeps its own. */
export function channelSlug(text: string): string {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/-{2,}/g, "-").replace(/^-+|-+$/g, "").slice(0, 90).replace(/-+$/, "");
}
/** What follows the name (registry.made_then): the draft's, else the day and date with no typed name and nothing with one. */
export function madeThen(values: Values): string {
  return values.new_channel_then || (values.new_channel_name ? "name_only" : "day_date");
}

/** A control, then its (?) with the server's sentence on exactly what it does. */
function Help({ nc, k, about, children, center }: { nc: NewChannelBlock; k: string; about: string; children: React.ReactNode; center?: boolean }) {
  const h = nc.help?.[k];
  return (
    <Group gap={2} wrap="nowrap" align={center ? "center" : "flex-end"}>
      {children}
      {h && <FieldHelp label={h.about || about} text={h.text} />}
    </Group>
  );
}

/** The Channels section of New schedule, Edit schedule, New event and Edit event (design 2026-11-27-event-channels):
 *  collapsed under the timing settings (open when one is set), one select per place — Signup sheet · Officers' cards ·
 *  Loot log · Board posts — listing the server's text channels as the Config page's pickers do. Every word is the
 *  server's (event_view.channel_section): the section's title, each label and (?), and the empty choice naming the
 *  channel it falls back to ("#raid-signups (the guild's)", "(the schedule's)"). A value the list no longer holds (a
 *  channel deleted, or Discord unreachable) stays selectable under `gone`'s words. Pickers only: nothing is typed but a
 *  made channel's name and topic.
 *  `section.new_channel` (the owner, 2026-12-15 / 12-16): Signup sheet, Board posts and Loot log also offer "A new
 *  channel for this event", each on its own (registry.new_channel_posts: picking another channel there takes that post
 *  out of the made channel, and the last one out turns the made channel off). On an event's form its settings (MadeFields)
 *  show under the first select that picks it; on a schedule (`madeHere` false) they live in the schedule's own section
 *  (MadeSection) and this fold only shows which posts go there. They travel in `values` under the block's `keys`. */
export function ChannelFields({ section, values, onChange, onPatch, about, gone, lead, nameDefault, madeHere = true, flat }: {
  section: ChannelSection; values: Values; onChange: (key: string, value: string | null) => void;
  /** several keys at once (picking or leaving "A new channel"); without it each key goes through onChange */
  onPatch?: Patch;
  /** the (?)'s name for a screen reader, "What {name} does" (PAGE_WORDS help_about) */
  about: string;
  /** a selected channel the server's list doesn't hold (PAGE_WORDS channel_gone) */
  gone: string;
  /** a field shown above the fold, outside the section (Confirm plan's one channel per time); the rest fold away */
  lead?: string;
  /** the made channel's name until one is typed, where the page knows the day (New event's preview) */
  nameDefault?: string | null;
  /** false on a schedule: the made channel's settings are in its own section above, not in this fold */
  madeHere?: boolean;
  /** every place in plain view (the form's own Channels line already folds them) */
  flat?: boolean;
}) {
  const nc = section.new_channel;
  const made = !!(nc && values.new_channel);
  const posts = nc && made ? madePosts(values, nc) : [];
  const patch: Patch = (p) => {
    if (onPatch) onPatch(p);
    else for (const [k, v] of Object.entries(p)) onChange(k, v);
  };
  const offersNew = (key: string) => !!nc && nc.fields.includes(key);
  const field = (f: ChannelSection["fields"][number]) => {
    const v = values[f.key] ?? null;
    const known = section.options.some((o) => o.value === v);
    const data = [...(offersNew(f.key) ? [{ value: NEW, label: nc!.label }] : []), { value: FALLBACK, label: f.empty },
      ...(v && !known ? [{ value: v, label: gone }] : []), ...section.options.map((o) => ({ value: o.value, label: o.label }))];
    const inMade = posts.includes(f.key);
    const shown = inMade ? NEW : (v ?? FALLBACK);
    const pick = (x: string | null) => {
      if (x === NEW) {
        const next = made ? [...posts, f.key] : [...new Set([...nc!.posts_default, f.key])];
        patch({ new_channel: "1", new_channel_posts: postsValue(next, nc!) });
      } else if (inMade) {
        const next = posts.filter((p) => p !== f.key);
        patch(next.length ? { new_channel_posts: postsValue(next, nc!), [f.key]: x && x !== FALLBACK ? x : null }
          : { new_channel: null, new_channel_posts: null, [f.key]: x && x !== FALLBACK ? x : null });
      } else onChange(f.key, x && x !== FALLBACK ? x : null);
    };
    return (
      <Stack key={f.key} gap="xs">
        <Group gap={2} wrap="nowrap" align="flex-end">
          <Select label={f.label} w={320} maw="100%" searchable allowDeselect={false} comboboxProps={{ withinPortal: true }}
            value={shown} data={data} onChange={pick} />
          {f.help && <FieldHelp label={about.replace("{name}", f.label)} text={f.help.text} />}
        </Group>
        {madeHere && inMade && f.key === firstNew && <MadeFields key={values.new_channel_name ?? ""} block={nc!} values={values} patch={patch}
          nameDefault={nameDefault} about={about} />}
      </Stack>
    );
  };
  // the made channel's fields sit under the first select showing it (the lead one on Confirm plan)
  const newKeys = section.fields.filter((f) => posts.includes(f.key)).map((f) => f.key);
  const firstNew = made ? (lead && newKeys.includes(lead) ? lead : newKeys[0]) : undefined;
  if (flat) return <Stack gap="md">{section.fields.map(field)}</Stack>;
  const top = section.fields.find((f) => f.key === lead);
  const rest = section.fields.filter((f) => f !== top);
  const open = (madeHere && made && firstNew !== lead) || rest.some((f) => values[f.key]);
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
  if (top && !rest.length) return field(top);  // the lead alone: nothing to fold away
  return top ? <Stack gap="sm">{field(top)}{fold}</Stack> : fold;
}

/** The folded Channels line of an event's form: a channel made for it, then each place that isn't the guild's. */
export function channelsLine(section: ChannelSection, values: Values, guild: string, gone: string): string {
  const said = section.new_channel && values.new_channel ? [section.new_channel.label] : [];
  for (const f of section.fields) if (values[f.key]) said.push(`${f.label} ${section.options.find((o) => o.value === values[f.key])?.label ?? gone}`);
  return said.join(", ") || guild;
}

/** The schedule's own section "Each event's channel" (the owner, 2026-12-16, option B): its switch, then every setting
 *  of the channel the bot makes for each event the schedule opens — MadeFields with Then, the posts it holds and the
 *  next three events' channel names (`preview`). Off: the switch alone. */
export function MadeSection({ block, values, patch, about, base, preview }: {
  block: NewChannelBlock; values: Values; patch: Patch; about: string;
  /** the raid's name as a channel name: the name until one is typed */
  base: string;
  /** what follows the name on the next events' days ({day_date, date}), soonest first; [] when the days aren't known */
  preview: { day_date: string; date: string }[];
}) {
  const on = !!values.new_channel;
  return (
    <Stack gap="md">
      <Help center nc={block} k="new_channel" about={about.replace("{name}", block.switch_label)}>
        <Switch label={block.switch_label} checked={on}
          onChange={(e) => patch({ new_channel: e.currentTarget.checked ? "1" : null })} />
      </Help>
      {on && <MadeFields key={values.new_channel_name ?? ""} block={block} values={values} patch={patch} about={about}
        schedule={{ base, preview }} />}
    </Stack>
  );
}

/** Edit event's own section for the channel the bot made for the event: its name in Discord, then the settings that
 *  still change — topic, the move to Archive, the delete from it (the server's rc.MADE_EDIT). */
export function MadeEventFields({ name, block, values, patch, about }: { name: string; block: NewChannelBlock; values: Values; patch: Patch; about: string }) {
  const ab = (label: string) => about.replace("{name}", label);
  return (
    <Stack gap="sm" maw={800}>
      <Text size="sm" ff="monospace">{name}</Text>
      <TopicField block={block} values={values} patch={patch} ab={ab} />
      <ArchiveFields block={block} values={values} patch={patch} ab={ab} />
    </Stack>
  );
}

/** Name · Then · In, the next names, the posts it holds, Channel topic, Who can see the channel, then Move the event's
 *  channel to Archive [days] after the event and Delete the event's channel from Archive [days] after the move — the
 *  made channel's own settings, each with its (?). `schedule` (the schedule's section) adds Then, the next names and
 *  the posts; an event's form picks the posts in its selects and shows the one name in the Name box. */
function MadeFields({ block, values, patch, nameDefault, about, schedule }: {
  block: NewChannelBlock; values: Values; patch: Patch; nameDefault?: string | null; about: string;
  schedule?: { base: string; preview: { day_date: string; date: string }[] };
}) {
  const [name, setName] = useState(values.new_channel_name ?? "");
  const ab = (label: string) => about.replace("{name}", label);
  const then = madeThen({ ...values, new_channel_name: name || null });
  const base = channelSlug(name) || schedule?.base || "";
  const names = schedule ? schedule.preview.slice(0, 3).map((d) => then === "name_only" ? base
    : [base, then === "date" ? d.date : d.day_date].filter(Boolean).join("-")) : [];
  const placeholder = schedule ? schedule.base : nameDefault ?? block.name_default ?? "";
  const cat = values.new_channel_category ?? null;
  const role = values.new_channel_role ?? null;
  const posts = madePosts(values, block);
  return (
    <Stack gap="sm" maw={800}>
      <Group gap="sm" align="flex-end" wrap="wrap">
        <Help nc={block} k={schedule ? "new_channel_base" : "new_channel_name"} about={ab(block.name_label)}>
          <TextInput label={block.name_label} w={200} maw="100%" placeholder={placeholder} value={name}
            styles={{ input: { fontFamily: "monospace" } }} onChange={(e) => setName(e.currentTarget.value)}
            onBlur={() => {
              if ((values.new_channel_name ?? "") === name.trim()) return;
              // a name typed on a schedule keeps the Then it shows (a stored Then, else what it showed before)
              patch({ new_channel_name: name.trim() || null, ...(schedule ? { new_channel_then: madeThen(values) } : {}) });
            }} />
        </Help>
        {schedule && (
          <Help nc={block} k="new_channel_then" about={ab(block.then_label)}>
            <Select label={block.then_label} w={180} maw="100%" allowDeselect={false} comboboxProps={{ withinPortal: true }}
              value={then} data={block.then} onChange={(x) => x && patch({ new_channel_then: x })} />
          </Help>
        )}
        <Help nc={block} k="new_channel_category" about={ab(block.category_label)}>
          <Select label={block.category_label} w={200} maw="100%" allowDeselect={false} comboboxProps={{ withinPortal: true }}
            value={cat ?? FALLBACK} data={[{ value: FALLBACK, label: block.category_empty }, ...block.categories]}
            onChange={(x) => patch({ new_channel_category: x && x !== FALLBACK ? x : null })} />
        </Help>
      </Group>
      {names.length > 0 && (
        <Group gap={6} wrap="wrap" aria-label={block.switch_label}>
          {names.map((n, i) => <Text key={i} size="sm" ff="monospace" px={8} py={2}
            style={{ border: "1px solid var(--mantine-color-default-border)", borderRadius: 6 }}>#{n}</Text>)}
        </Group>
      )}
      {schedule && (
        <Stack gap={6}>
          <Help center nc={block} k="new_channel_posts" about={ab(block.posts_label)}>
            <Text size="sm" fw={500}>{block.posts_label}</Text>
          </Help>
          <Group gap="lg" wrap="wrap">
            {block.posts.map((p) => (
              <Checkbox key={p.value} label={p.label} checked={posts.includes(p.value)}
                disabled={posts.length === 1 && posts.includes(p.value)}
                onChange={(e) => patch({ new_channel_posts: postsValue(e.currentTarget.checked ? [...posts, p.value] : posts.filter((x) => x !== p.value), block) })} />
            ))}
          </Group>
        </Stack>
      )}
      <TopicField block={block} values={values} patch={patch} ab={ab} />
      <Help nc={block} k="new_channel_role" about={ab(block.role_label)}>
        <Select label={block.role_label} w={300} maw="100%" allowDeselect={false} searchable comboboxProps={{ withinPortal: true }}
          value={role ?? FALLBACK} data={[{ value: FALLBACK, label: block.role_empty }, ...block.roles,
            ...(role && !block.roles.some((r) => r.value === role) ? [{ value: role, label: block.role_empty }] : [])]}
          onChange={(x) => patch({ new_channel_role: x && x !== FALLBACK ? x : null })} />
      </Help>
      <ArchiveFields block={block} values={values} patch={patch} ab={ab} />
    </Stack>
  );
}

type Piece = { block: NewChannelBlock; values: Values; patch: Patch; ab: (label: string) => string };

/** Channel topic: kept while typed, handed on when the box is left. */
function TopicField({ block, values, patch, ab }: Piece) {
  const [topic, setTopic] = useState(values.new_channel_topic ?? "");
  return (
    <Help nc={block} k="new_channel_topic" about={ab(block.topic_label)}>
      <Textarea label={block.topic_label} w={460} maw="100%" autosize minRows={1} maxRows={4} maxLength={1024} value={topic}
        onChange={(e) => setTopic(e.currentTarget.value)}
        onBlur={() => { if ((values.new_channel_topic ?? "") !== topic.trim()) patch({ new_channel_topic: topic.trim() || null }); }} />
    </Help>
  );
}

/** Move the event's channel to Archive [days] after the event, then Delete it from Archive [days] after the move. */
function ArchiveFields({ block, values, patch, ab }: Piece) {
  const days = values.archive_days ?? null;
  const del = values.delete_days ?? null;
  const delOn = del == null ? !!block.delete_guild : del !== "0";
  const dayData = block.days;
  return (
    <>
      <Help center nc={block} k="archive_days" about={ab(block.archive_label)}>
        <Checkbox label={block.archive_label} checked={!!days}
          onChange={(e) => patch({ archive_days: e.currentTarget.checked ? block.days_default : null })} />
      </Help>
      {days && (
        <Group gap="sm" ml={30} wrap="nowrap">
          <Select w={200} allowDeselect={false} comboboxProps={{ withinPortal: true }} value={days} data={dayData}
            aria-label={block.archive_label} onChange={(x) => x && patch({ archive_days: x })} />
          <Text size="sm">{block.after}</Text>
        </Group>
      )}
      {days && (
        <Help center nc={block} k="delete_days" about={ab(block.delete_label)}>
          <Checkbox label={block.delete_label} checked={delOn}
            onChange={(e) => patch({ delete_days: e.currentTarget.checked ? (block.delete_guild ? null : block.delete_default) : "0" })} />
        </Help>
      )}
      {days && delOn && (
        <Group gap="sm" ml={30} wrap="nowrap">
          <Select w={200} allowDeselect={false} comboboxProps={{ withinPortal: true }} value={del ?? GUILD} aria-label={block.delete_label}
            data={[...(block.delete_guild ? [{ value: GUILD, label: block.delete_guild }] : []), ...dayData]}
            onChange={(x) => x && patch({ delete_days: x === GUILD ? null : x })} />
          <Text size="sm">{block.delete_after}</Text>
        </Group>
      )}
    </>
  );
}
