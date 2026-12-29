import { Select, Stack } from "@mantine/core";
import { WhenPicker, wallTime } from "../WhenPicker";

/** When members' answers close, as New choice of times and Edit plan hold it: `at` = a picked day and time. */
export type Closes = { at: boolean; day: string | null; time: string | null };

/** The draft of a stored closing time ('YYYY-MM-DD HH:MM' guild time, null = when the plan is confirmed). */
export const closesOf = (local: string | null): Closes => ({ at: !!local, day: local?.slice(0, 10) ?? null, time: local?.slice(11) ?? null });
/** What a form sends: "" = when the plan is confirmed, a wall time, or null while the day or the time is still to pick. */
export const closesWhen = (c: Closes): string | null => (!c.at ? "" : c.day && c.time ? wallTime(c.day, c.time) : null);

/** Answers close: when the plan is confirmed, or at a day and time picked from widgets. */
export function ClosesFields({ value, onChange, today }: { value: Closes; onChange: (c: Closes) => void; today: string }) {
  return (
    <Stack gap={6}>
      <Select label="Answers close" w={280} value={value.at ? "at" : "open"} onChange={(x) => onChange({ ...value, at: x === "at" })} allowDeselect={false}
        data={[{ value: "open", label: "When the plan is confirmed" }, { value: "at", label: "At a time" }]} comboboxProps={{ withinPortal: true }} />
      {value.at && <WhenPicker label="When answers close" timeLabel="Time" day={value.day} time={value.time} minDate={today}
        onDay={(day) => onChange({ ...value, day })} onTime={(time) => onChange({ ...value, time })} />}
    </Stack>
  );
}
