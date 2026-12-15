import { Group, Text } from "@mantine/core";
import type { Meta, TimesView } from "../../api";
import { SeatLine } from "../board/shared";
import { GameIcon } from "../Icons";
import { classColour } from "../../theme";
import { lettersOf, TimeLetter } from "./TimesBoard";
import css from "./times.module.css";

/** One person as the Answers section lists them: who they are and what they come as (an answer's character, else their main). */
export type AnswerRow = { uid: string; name: string; character: string; cls: string; spec: string; role: string; times: string[]; placed: string | null };

/** The profile's class order, then the character's name: how every list of people on the plan page is sorted (the owner,
 *  2026-12-15: "group by class and subgroup alphabetical"). */
export function byClass(meta: Meta) {
  const order = Object.keys(meta.classes || {});
  const at = (cls: string) => { const i = order.indexOf(cls); return i < 0 ? order.length : i; };
  return (a: { cls: string; character: string }, b: { cls: string; character: string }) =>
    at(a.cls) - at(b.cls) || a.character.localeCompare(b.character, undefined, { sensitivity: "base" });
}

/** The Answers section's people: who answered with a time (`answered`), who answered none (`cannot`) and every registered
 *  member who has not answered at all (`none`, test-bench puppets left out: they never answer themselves), each sorted by class. */
export function answerRows(v: TimesView, meta: Meta) {
  const sort = byClass(meta);
  const people: AnswerRow[] = v.people.map((p) => ({ uid: p.uid, name: p.name, character: p.character, cls: p.cls, spec: p.spec, role: p.role, times: p.times, placed: p.placed }));
  const seen = new Set(v.people.map((p) => p.uid));
  const none = (v.members || []).filter((m) => !seen.has(m.uid) && !m.answer && !m.test).map((m) => {
    const c = m.chars.find((x) => x.main) || m.chars[0];
    return { uid: m.uid, name: m.display_name, character: c?.label || m.display_name, cls: c?.cls || "", spec: c?.spec || "",
      role: c ? meta.classes?.[c.cls]?.[c.spec] || "" : "", times: [], placed: null, standing: m.standing };
  });
  return { answered: people.filter((p) => p.times.length > 0).sort(sort), cannot: people.filter((p) => p.times.length === 0).sort(sort), none: none.sort(sort) };
}

const seat = (p: AnswerRow) => ({ display_name: p.name, character: p.character, cls: p.cls, spec: p.spec, role: p.role, uid: p.uid });

/** The Answers section (the owner, 2026-12-15): a column per offered time with everyone who picked it, a held time's letter on
 *  its heading, people grouped by class with a rule between classes, dimmed when the plan puts them on another time; then Not
 *  answered (Members, then Guests, as the Members page splits them; one list when nobody can tell) and Can't make any. A name
 *  opens Answer for them. */
export function Answers({ v, meta, answerFor }: { v: TimesView; meta: Meta; answerFor?: (uid: string) => void }) {
  const { answered, cannot, none } = answerRows(v, meta);
  const letters = lettersOf(v);
  const members = none.filter((p) => p.standing === "member"), guests = none.filter((p) => p.standing === "guest");
  const unknown = none.filter((p) => p.standing !== "member" && p.standing !== "guest");
  const chips = (list: AnswerRow[]) => (
    <div className={css.bankList} style={{ minHeight: 0, marginTop: 6 }}>
      {list.map((p) => (
        <button key={p.uid} type="button" className={[css.chip, css.quiet].join(" ")} disabled={!answerFor} aria-label={`${p.character}: answer for them`}
          onClick={() => answerFor?.(p.uid)}><SeatLine meta={meta} s={seat(p)} /></button>
      ))}
    </div>
  );
  const part = (label: string | null, list: AnswerRow[]) => list.length > 0 && (
    <div className={css.answerPart}>
      {label && <Text size="xs" c="dimmed" fw={600} tt="uppercase" className={css.partLabel}>{label}</Text>}
      {chips(list)}
    </div>
  );
  return (
    <div className={css.board}>
      {answered.length > 0 && (
        <div className={css.answerCols}>
          {v.times.map((t) => {
            const who = answered.filter((p) => p.times.includes(t.id));
            return (
              <div key={t.id} className={css.answerCol} data-time={t.id}>
                <Group gap={6} wrap="nowrap">
                  {t.held && <TimeLetter letter={letters[t.id]} when={t.when} on />}
                  <Text size="sm" fw={700} style={{ whiteSpace: "nowrap" }}>{t.when.split(" ").slice(0, 2).join(" ")}</Text>
                </Group>
                <div className={css.answerList}>
                  {who.map((p, i) => (
                    <button key={p.uid} type="button" disabled={!answerFor} title={`${p.character}: answer for them`}
                      className={[css.answerName, i > 0 && who[i - 1].cls !== p.cls ? css.classStart : "", p.placed && p.placed !== t.id ? css.elsewhere : ""].join(" ")}
                      onClick={() => answerFor?.(p.uid)}>
                      <GameIcon meta={meta} kind="spec" id={`${p.cls}:${p.spec}`} size={18} title={`${p.cls} ${p.spec} · ${p.role}`} />
                      <Text size="sm" fw={600} c={classColour(meta, p.cls)} truncate>{p.character}</Text>
                    </button>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {none.length > 0 && (
        <div className={css.bank}>
          <Text size="sm" fw={700}>Not answered</Text>
          {part("Members", members)}
          {part("Guests", guests)}
          {part(null, unknown)}
        </div>
      )}
      {cannot.length > 0 && (
        <div className={css.bank}>
          <Text size="sm" fw={700}>Can't make any</Text>
          {chips(cannot)}
        </div>
      )}
    </div>
  );
}
