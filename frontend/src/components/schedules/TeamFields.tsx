import { Anchor, Box, Stack, Text, UnstyledButton } from "@mantine/core";
import type { ChannelSection, NewChannelBlock, PageWords, TeamBlock } from "../../api";
import { Facts } from "../Facts";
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
