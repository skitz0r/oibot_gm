import { Checkbox, Group, Select, Text } from "@mantine/core";
import type { PageWords } from "../../api";
import { FieldHelp } from "../FieldHelp";
import type { HourChoice, TimingDraft } from "../schedules/SettingsFields";
import type { TeamDraft } from "../schedules/TeamFields";
import css from "./form.module.css";

/** The next event's date for each step, in guild time as the server words it (schedule_draft.draft_view); null = the
 *  step is off, or the schedule has no date. */
export type StepDates = { opens: string | null; reminder: string | null; locks: string | null; confirm: string | null; starts: string | null;
  /** why the lock comes later than the hours picked (the event opens too late for them) */
  lock_note?: string | null };

/** One step: its date (or `off`, the words for a step with none), its dot on the line, its name and its settings. */
function Step({ at, off, dot = "on", what, children }: { at?: string | null; off?: string; dot?: "on" | "off" | "raid"; what: string; children?: React.ReactNode }) {
  return (
    <li className={css.step} data-dot={dot}>
      <span className={css.at} data-off={at ? undefined : true}>{at || off || ""}</span>
      <span className={css.dot} aria-hidden />
      <span className={css.what}>{what}</span>
      <div className={css.set}>{children}</div>
    </li>
  );
}

const OFF = "off";
/** The settings' pieces both timelines draw, every label and (?) the server's (schedule_fields, schedule_field_help). */
function pieces(words: PageWords) {
  const F = words.schedule_fields as Record<string, string>, help = (words.schedule_field_help || {}) as Record<string, string>;
  const about = (k: string) => help[k] && <FieldHelp label={(words.help_about || "{name}").replace("{name}", F[k])} text={help[k]} />;
  return {
    about,
    tick: (k: string, on: boolean, set: (v: boolean) => void, o: { nest?: boolean; disabled?: boolean } = {}) => (
      <div key={k} className={css.tick} data-nest={o.nest || undefined}>
        <Checkbox label={F[k]} checked={on} disabled={o.disabled} onChange={(e) => set(e.currentTarget.checked)} />
        {about(k)}
      </div>
    ),
    pick: (label: string, value: string | null, data: { value: string; label: string }[], set: (v: string) => void, w = 180) => (
      <Select aria-label={label} w={w} maw="100%" allowDeselect={false} comboboxProps={{ withinPortal: true }} value={value} data={data}
        onChange={(v) => v !== null && set(v)} />
    ),
  };
}
/** `list` without the hours that would put the step out of order; the one picked now always stays. */
const between = (list: HourChoice[] | undefined, after: number, before: number, now: unknown) => (list || []).filter((c) => (c.value > after && c.value < before) || c.value === Number(now));
const choices = (list?: HourChoice[]) => (list || []).map((c) => ({ value: String(c.value), label: c.words }));

/** From signup to raid: the sheet opens, the reminder, the lock and what it does, who fills open seats, the raid — each
 *  setting on the step it belongs to, each step with the next event's own date. `shown(setting)` hides what means nothing
 *  here (a pickup has no opening time and reminds nobody). Pickers only; every choice is the server's (`hours`). */
export function SignupTimeline({ words, values, hours, dates, shown = () => true, onChange, now, opened }: {
  words: PageWords; values: TimingDraft; hours: Record<string, HourChoice[]>; dates: StepDates | null; shown?: (setting: string) => boolean;
  onChange: (patch: Record<string, number | boolean>) => void;
  /** New event: the sheet opens when the form is sent */
  now?: boolean;
  /** Edit event: the sheet is up, since dates.opens */
  opened?: boolean;
}) {
  const W = words.form, F = words.schedule_fields as Record<string, string>;
  const { about, tick, pick } = pieces(words);
  const hour = (k: string, list = hours[k]) => pick(F[k], values[k] !== undefined ? String(values[k]) : null, choices(list), (v) => onChange({ [k]: Number(v) }));
  const box = (k: string, o?: { nest?: boolean; disabled?: boolean }) => shown(k) && tick(k, values[k] === true, (v) => onChange({ [k]: v }), o);
  const remind = values.nudge === true;
  const asks = values.autofill === true;
  const lock = Number(values.lock_hours_before ?? 0);
  // the reminder goes out between the sheet's opening and the lock; Confirm by comes after the lock
  const reminders = between(hours.nudge_hours_before, lock, Number(values.signup_lead_hours ?? Infinity), remind ? values.nudge_hours_before : NaN);
  const confirms = between(hours.confirm_hours_before, 0, lock, values.confirm_hours_before);
  return (
    <ol className={css.tl}>
      {shown("signup_lead_hours") ? (
        <Step at={dates?.opens} what={W.sheet_opens}><div className={css.control}>{hour("signup_lead_hours")}</div>{box("open_dm")}</Step>
      ) : opened ? <Step at={dates?.opens} what={W.sheet_opened} /> : now ? <Step at={dates?.opens ?? W.now} what={W.sheet_opens} /> : <Step dot="off" what={W.sheet_opens}><div className={css.control}><Text size="sm">{W.officer_opens}</Text></div></Step>}
      {shown("nudge") && (
        <Step at={remind ? dates?.reminder : null} off={remind ? "" : W.not_sent} dot={remind ? "on" : "off"} what={W.reminder}>
          <div className={css.control}>
            {pick(F.nudge, remind ? String(values.nudge_hours_before) : OFF, [{ value: OFF, label: words.switch_off }, ...choices(reminders)],
              (v) => onChange(v === OFF ? { nudge: false } : { nudge: true, nudge_hours_before: Number(v) }))}
            {about("nudge")}
          </div>
        </Step>
      )}
      <Step at={dates?.locks} what={W.lock}>
        {shown("lock_hours_before") && <div className={css.control}>{hour("lock_hours_before")}</div>}
        {dates?.lock_note && <Text size="sm" mt={4}>{dates.lock_note}</Text>}
        {box("auto_lock")}
        {box("auto_lock_fill", { nest: true, disabled: values.auto_lock === false })}
        {box("extra_rosters")}
        {box("confirm")}
      </Step>
      {shown("confirm") && values.confirm === true && (
        <Step at={dates?.confirm} what={F.confirm_hours_before}><div className={css.control}>{hour("confirm_hours_before", confirms)}</div></Step>
      )}
      {shown("autofill") && (
        <Step off={W.after_lock} dot={asks ? "on" : "off"} what={W.open_seats}>
          <div className={css.control}>
            {pick(F.autofill, asks ? "bot" : "officer", [{ value: "officer", label: W.officer_fills }, { value: "bot", label: W.bot_asks }], (v) => onChange({ autofill: v === "bot" }), 210)}
            {about("autofill")}
          </div>
          {asks && <Group gap={8} mt={6}><Text size="sm">{F.fill_ask_hours}</Text>{hour("fill_ask_hours")}</Group>}
        </Step>
      )}
      <Step at={dates?.starts} dot="raid" what={W.raid_starts} />
    </ol>
  );
}

/** From roster to raid, a Raid team's timeline: the event appears, an officer posts the roster, the reminder while the
 *  roster asks for a confirmation, the raid. */
export function TeamTimeline({ words, values, hours, appears, dates, shown = () => true, onChange }: {
  words: PageWords; values: TeamDraft; hours: HourChoice[]; appears?: string; dates: StepDates | null; shown?: (setting: string) => boolean; onChange: (patch: Partial<TeamDraft>) => void;
}) {
  const W = words.form, F = words.schedule_fields as Record<string, string>;
  const { about, tick, pick } = pieces(words);
  const remind = values.confirm_remind_hours > 0;
  return (
    <ol className={css.tl}>
      <Step at={dates?.opens ?? (appears ? null : W.now)} what={W.event_appears}>{appears && <div className={css.control}><Text size="sm">{appears}</Text></div>}</Step>
      <Step off={W.no_set_time} dot="off" what={W.post_roster}>
        <div className={css.control}><Text size="sm">{W.officer_posts}</Text></div>
        {shown("roster_ping") && tick("roster_ping", values.roster_ping, (v) => onChange({ roster_ping: v }))}
        {shown("confirm_buttons") && tick("confirm_buttons", values.confirm_buttons, (v) => onChange({ confirm_buttons: v }))}
      </Step>
      {shown("confirm_remind_hours") && values.confirm_buttons && (
        <Step at={remind ? dates?.reminder : null} off={remind ? "" : W.not_sent} dot={remind ? "on" : "off"} what={W.reminder}>
          <div className={css.control}>
            {pick(F.confirm_remind_hours, String(values.confirm_remind_hours), [{ value: "0", label: words.reminder_off }, ...choices(hours)], (v) => onChange({ confirm_remind_hours: Number(v) }))}
            {about("confirm_remind_hours")}
          </div>
        </Step>
      )}
      <Step at={dates?.starts} dot="raid" what={W.raid_starts} />
    </ol>
  );
}
