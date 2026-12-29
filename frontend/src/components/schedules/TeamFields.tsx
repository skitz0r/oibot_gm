import { Anchor, Box, Group, Select, Stack, Switch, Text, UnstyledButton } from "@mantine/core";
import type { ChannelSection, NewChannelBlock, PageWords, TeamBlock } from "../../api";
import { ChannelFields, madePosts } from "../ChannelFields";
import { Facts } from "../Facts";
import { FieldHelp } from "../FieldHelp";
import { guardNav } from "../LeaveGuard";
import css from "./team.module.css";

/** A Raid team's roster post settings as a draft holds them (registry.TEAM_FIELDS but the kind itself; hours 0 = off). */
export type TeamDraft = { confirm_buttons: boolean; confirm_remind_hours: number; roster_ping: boolean };
export const TEAM_OFF: TeamDraft = { confirm_buttons: false, confirm_remind_hours: 0, roster_ping: false };
export const TEAM_KEYS = ["confirm_buttons", "confirm_remind_hours", "roster_ping"] as const;
/** The priority weights that mean something with no signups (event_view.TEAM_WEIGHTS). */
export const TEAM_WEIGHTS = ["rank", "main", "sat_out"] as const;

/** Stored settings (a schedule's `stored`, an event's `edit.values`) as the draft holds them. */
export const teamOf = (v: Record<string, unknown>): TeamDraft =>
  ({ confirm_buttons: v.confirm_buttons === true, confirm_remind_hours: Number(v.confirm_remind_hours || 0), roster_ping: v.roster_ping === true });

/** How people join (Jon, 2026-12-28): Signups or Raid team, two cards side by side with the server's words
 *  (PAGE_WORDS join_kinds); New event adds a Choice of times (`kinds`). The pick decides which of the form's sections are drawn. */
export type JoinKind = "signups" | "team" | "times";
export function KindCards({ words, kind, kinds = ["signups", "team"], onPick }: { words: PageWords; kind: JoinKind; kinds?: JoinKind[]; onPick: (kind: JoinKind) => void }) {
  return (
    <div className={css.kinds} data-n={kinds.length} role="radiogroup" aria-label={words.how_people_join}>
      {kinds.map((k) => {
        const on = k === kind;
        return (
          <UnstyledButton key={k} role="radio" aria-checked={on} className={css.kind} data-on={on || undefined} onClick={() => onPick(k)}>
            <span className={css.dot} aria-hidden />
            <Box>
              <Text size="sm" fw={700}>{words.join_kinds[k].label}</Text>
              <Text size="sm">{words.join_kinds[k].note}</Text>
            </Box>
          </UnstyledButton>
        );
      })}
    </div>
  );
}

/** The form's Raiders section: who the bot expects, and the members it can't count as raiders because none of their
 *  characters is linked (schedule_view.team_block). Which rank is a raider is Config's, not a form's. */
export function RaidersFacts({ words, team, plain }: { words: PageWords; team: TeamBlock; /** its heading already says who is expected */ plain?: boolean }) {
  return (
    <Stack gap="sm">
      {plain ? <Text size="sm" fw={600}>{team.expected}</Text> : <Facts items={[{ label: words.who_is_expected, value: team.expected }]} />}
      {team.unlinked && (
        <Text size="sm" role="status" className={css.warn}>
          <b>{team.unlinked.words}:</b> {team.unlinked.names.join(", ")}. <Anchor component="button" type="button" size="sm" onClick={() => guardNav("/members")}>{words.unlinked_link}</Anchor>
        </Text>
      )}
    </Stack>
  );
}

/** The Raid team half of a Channels section: no signup sheet, and Board posts is the roster post's own Channel. Where it
 *  falls back to the sheet's channel, the choice names that channel, because the form shows no sheet. */
export const postsOf = (s: ChannelSection, words: PageWords, picked: Record<string, string | null>): ChannelSection => {
  const sheet = s.fields.find((f) => f.key === s.team.sheet);
  const back = s.options.find((o) => o.value === picked[s.team.sheet])?.label ?? sheet?.empty;
  return { ...s, title: words.team_channels,
    fields: s.fields.filter((f) => f !== sheet).map((f) => (f.key !== s.team.roster ? f
      : { ...f, label: words.roster_channel, help: null, empty: f.empty === words.channel_sheets && back ? back : f.empty })),
  ...(s.new_channel ? { new_channel: noSheet(s.new_channel, s.team.sheet) } : {}) };
};
/** The made channel's settings with no signup sheet among the posts it can hold. */
export const noSheet = (b: NewChannelBlock, sheet: string): NewChannelBlock =>
  ({ ...b, fields: b.fields.filter((k) => k !== sheet), posts: b.posts.filter((p) => p.value !== sheet), posts_default: b.posts_default.filter((k) => k !== sheet) });

/** Roster post: its channel, the confirmation buttons with their reminder (the reminder only while the buttons are on),
 *  the ping, and the event's other channels in the fold. Labels and (?) are the server's (PAGE_WORDS schedule_fields,
 *  schedule_field_help), so the Save box says the same. */
export function RosterPostFields({ words, values, hours, onChange, shown = () => true, section, channels, onChannels, nameDefault, madeHere }: {
  words: PageWords; values: TeamDraft; hours: { value: number; words: string }[]; onChange: (patch: Partial<TeamDraft>) => void;
  shown?: (setting: string) => boolean;
  section: ChannelSection; channels: Record<string, string | null>; onChannels: (patch: Record<string, string | null>) => void;
  nameDefault?: string | null; madeHere?: boolean;
}) {
  const F = words.schedule_fields as Record<string, string>;
  const help = (words.schedule_field_help || {}) as Record<string, string>;
  const about = (k: string) => help[k] && <FieldHelp label={(words.help_about || "{name}").replace("{name}", F[k])} text={help[k]} />;
  const toggle = (k: "confirm_buttons" | "roster_ping") => (
    <Group gap={2} wrap="nowrap" align="center">
      <Switch label={F[k]} checked={values[k]} onChange={(e) => onChange({ [k]: e.currentTarget.checked })} />
      {about(k)}
    </Group>
  );
  const team = postsOf(section, words, channels);
  const part = (board: boolean, here?: boolean) => (
    <ChannelFields section={{ ...team, fields: team.fields.filter((f) => (f.key === section.team.roster) === board) }} values={channels} about={words.help_about}
      gone={words.channel_gone} lead={board ? section.team.roster : undefined} nameDefault={nameDefault} madeHere={here}
      onChange={(k, v) => onChannels({ [k]: v })} onPatch={onChannels} />
  );
  // the made channel's own settings show once: under Channel while the roster goes there, else in the fold
  const inMade = !!(team.new_channel && channels.new_channel && madePosts(channels, team.new_channel).includes(section.team.roster));
  return (
    <Stack gap="md">
      {part(true, madeHere)}
      {shown("confirm_buttons") && toggle("confirm_buttons")}
      {shown("confirm_remind_hours") && values.confirm_buttons && (
        <Group gap={2} wrap="nowrap" align="flex-end" ml={24}>
          <Select label={F.confirm_remind_hours} w={220} maw="100%" allowDeselect={false} comboboxProps={{ withinPortal: true }}
            value={String(values.confirm_remind_hours)} data={[{ value: "0", label: words.reminder_off }, ...hours.map((c) => ({ value: String(c.value), label: c.words }))]}
            onChange={(v) => v !== null && onChange({ confirm_remind_hours: Number(v) })} />
          {about("confirm_remind_hours")}
        </Group>
      )}
      {shown("roster_ping") && toggle("roster_ping")}
      {part(false, madeHere === false || inMade ? false : undefined)}
    </Stack>
  );
}
