import { Group, Input, SegmentedControl, Select, Stack } from "@mantine/core";
import type { PageWords } from "../../api";

/** One setting's choices from the server ({value, words}: "5 days before", an ask's wait "2 hours"). */
export type HourChoice = { value: number; words: string };
/** The sheet timing a draft holds: hours as numbers, switches as booleans (the setting names are the server's). */
export type TimingDraft = Record<string, number | boolean>;

const SAME = "same";  // a select's "the raid's" choice: the draft holds "" (nothing of its own)

/** the priority's five weights in the Priority view's order (constants.PAGE_WORDS["priority"]'s keys) */
export const PRIORITY_KEYS = ["regular", "rank", "main", "sat_out", "signup_order"] as const;

/** The Priority pieces the schedule editor and Edit event share: (an event's) Who gets a seat — First to join or By
 *  priority —, the five weights from 0 to the server's highest (the schedule's own "" = the raid's, shown as `same(k)`),
 *  and nothing else. Labels and value words are the server's (PAGE_WORDS priority / schedule_fields). */
export function PriorityFields({ words, weights, maxWeight, same, onWeight, several, firstCome, keys = PRIORITY_KEYS }: {
  words: PageWords; weights: Record<string, string>; maxWeight: number; same?: (key: string) => string;
  onWeight: (key: string, value: string) => void; /** an event of several raids: its later ones are weighed under First to join too */ several?: boolean;
  firstCome?: { value: boolean; onChange: (v: boolean) => void };
  /** the weights drawn (a Raid team has no signup order and no regulars to weigh) */
  keys?: readonly (typeof PRIORITY_KEYS)[number][];
}) {
  const F = words.schedule_fields;
  const data = (k: string) => [...(same ? [{ value: SAME, label: same(k) }] : []),
    ...Array.from({ length: maxWeight + 1 }, (_, i) => ({ value: String(i), label: String(i) }))];
  // first to join seats people in answer order whatever the weights say (raidcycle.first_come_out), on the event's first
  // raid only: an event of several raids still weighs its later ones
  const weighed = firstCome?.value && !several ? [] : keys;
  return (
    <Stack gap="md">
      {firstCome && (
        <Input.Wrapper label={F.first_come} maw={420}>
          <SegmentedControl aria-label={F.first_come} value={firstCome.value ? "first" : "priority"} fullWidth
            data={[{ value: "first", label: words.first_to_join }, { value: "priority", label: words.by_priority }]}
            onChange={(v) => firstCome.onChange(v === "first")} />
        </Input.Wrapper>
      )}
      <Group gap="md" align="flex-end" wrap="wrap">
        {weighed.map((k) => (
          <Select key={k} label={words.priority[k]} w={190} maw="100%" allowDeselect={false} comboboxProps={{ withinPortal: true }}
            value={weights[k] || (same ? SAME : null)} data={data(k)} onChange={(v) => onWeight(k, !v || v === SAME ? "" : v)} />
        ))}
      </Group>
    </Stack>
  );
}
