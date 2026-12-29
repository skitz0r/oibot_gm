import { ActionIcon, Box, Button, Group, Select, Stack, Text } from "@mantine/core";
import { IconPlus, IconX } from "@tabler/icons-react";
import { clock12, FIRST_START, QUARTER_HOURS } from "./WhenPicker";
import { useZone } from "./zone";

const DAYS = [["Mon", "Monday"], ["Tue", "Tuesday"], ["Wed", "Wednesday"], ["Thu", "Thursday"], ["Fri", "Friday"], ["Sat", "Saturday"], ["Sun", "Sunday"]]
  .map(([value, label]) => ({ value, label }));
/** what a new schedule's one row starts at */
export const FIRST_SLOT = `Tue ${FIRST_START}`;

/** 'Tue 9:05' → its day, its clock as the API stores it ('09:05') and its minutes; null for a slot nobody can read. */
function parts(slot: string): { day: string; hm: string; min: number } | null {
  const m = /^(\w{3})\w*\s+(\d{1,2}):(\d{2})/.exec(slot.trim());
  return m && { day: m[1], hm: `${m[2].padStart(2, "0")}:${m[3]}`, min: Number(m[2]) * 60 + Number(m[3]) };
}
/** Sort key: weekday, then time of day. */
const slotKey = (slot: string): number => {
  const p = parts(slot);
  return p ? DAYS.findIndex((d) => d.value === p.day) * 1440 + p.min : 1e9;
};
/** The slots as they are saved: each once, in the week's order (the rows keep the order they were picked in). */
export const sortedSlots = (slots: string[]): string[] => [...new Set(slots)].sort((a, b) => slotKey(a) - slotKey(b));

/** A weekly schedule's event times, picked — never typed: a row per time, its weekday and a 15-minute start (the Clock
 *  rule: QUARTER_HOURS, labelled with clock12). What a row shows is what counts; the last row has no ×, because a weekly
 *  schedule needs a time. The value is the machine form the API stores ('Tue 19:30'). */
export function SlotEditor({ value, onChange, label }: { value: string[]; onChange: (v: string[]) => void; label: string }) {
  const zone = useZone();
  const put = (i: number, day: string, hm: string) => onChange(value.map((s, k) => (k === i ? `${day} ${hm}` : s)));
  /** another time: the last row's clock on the next day no row has at that clock */
  const add = () => {
    const last = parts(value[value.length - 1] ?? "");
    if (!last) return onChange([...value, FIRST_SLOT]);
    const from = DAYS.findIndex((d) => d.value === last.day);
    const free = DAYS.map((_, k) => `${DAYS[(from + k + 1) % 7].value} ${last.hm}`).find((s) => !value.includes(s));
    if (free) onChange([...value, free]);
  };
  return (
    <Box>
      <Text size="sm" fw={500} mb={6}>{zone.label(label)}</Text>
      <Stack gap="xs">
        {value.map((s, i) => {
          const p = parts(s);
          const clocks = p && !QUARTER_HOURS.some((q) => q.value === p.hm) ? [{ value: p.hm, label: clock12(p.min) }, ...QUARTER_HOURS] : QUARTER_HOURS;
          const twice = value.indexOf(s) < i;
          return (
            <Group key={i} gap="xs" align="flex-start" wrap="nowrap">
              <Select aria-label={`Day ${i + 1}`} data={DAYS} value={p?.day ?? null} allowDeselect={false} w={150} size="sm" comboboxProps={{ withinPortal: true }}
                error={twice && "Already added"} onChange={(v) => v && put(i, v, p?.hm ?? FIRST_START)} />
              <Select aria-label={`Time ${i + 1}`} data={clocks} value={p?.hm ?? null} allowDeselect={false} w={130} size="sm" maxDropdownHeight={260}
                comboboxProps={{ withinPortal: true }} onChange={(v) => v && put(i, p?.day ?? "Tue", v)} />
              {value.length > 1 && (
                <ActionIcon variant="subtle" color="gray" size={36} aria-label={`Remove time ${i + 1}`} onClick={() => onChange(value.filter((_, k) => k !== i))}><IconX size={16} /></ActionIcon>
              )}
            </Group>
          );
        })}
      </Stack>
      <Button mt="xs" size="sm" variant="default" leftSection={<IconPlus size={15} />} onClick={add}>Add another time</Button>
    </Box>
  );
}
