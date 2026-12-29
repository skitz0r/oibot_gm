import { ActionIcon, Button, Menu, Select, Text } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconMinus, IconPlus, IconX } from "@tabler/icons-react";
import type { PageWords } from "../../api";
import { chain, MAX_ROSTERS, startOffsets, startWords, type LineupEntry, type PaletteRaid } from "./lineup";
import { useZone } from "../zone";
import css from "./rows.module.css";

/** An event's raids as rows (Jon's pick, 2026-12-29: the timeline forms): each raid with its size, when it starts, its
 *  rosters and a remove, then Add a raid. The first raid starts with the event; a later one starts when the raid before it
 *  ends until its start is picked, and moving one later moves those after it. `fixedFirst`: the first raid stays (an
 *  existing schedule or event keeps it). `children` go under the rows (how rosters are split). Never fetches. */
export function RaidRows({ words, raids, value, onChange, startClock, fixedFirst, max, fullWords, times, children }: {
  words: PageWords; raids: PaletteRaid[]; value: LineupEntry[]; onChange: (next: LineupEntry[]) => void; startClock: string | null;
  fixedFirst?: boolean; max: number; fullWords?: string;
  /** the server's own words for each start, shown for the picked value */
  times?: (string | undefined)[]; children?: React.ReactNode;
}) {
  const W = words.form;
  const zone = useZone();
  const nameOf = (rid: string) => raids.find((r) => r.id === rid)?.name || rid;
  const left = raids.filter((r) => !value.some((e) => e.raid === r.id));
  const full = value.length >= max;
  const locked = (i: number) => !!fixedFirst && i === 0;
  const move = (i: number, j: number) => {
    const next = [...value];
    const [e] = next.splice(i, 1);
    next.splice(j, 0, e);
    onChange(chain(next, raids, Math.min(i, j)));
  };
  const rosters = (i: number, n: number) => onChange(value.map((e, k) => (k === i ? { ...e, rosters: n } : e)));
  const start = (i: number, at: number) => {
    const by = at - value[i].starts;  // the raids after it keep their gaps
    onChange(value.map((e, k) => (k >= i ? { ...e, starts: e.starts + by } : e)));
  };
  const at = (m: number, i: number) => { const t = (m === value[i].starts && times?.[i]) || startWords(m, startClock); return startClock ? zone.time(t) : t; };
  return (
    <div>
      {value.map((e, i) => {
        const name = nameOf(e.raid);
        const size = raids.find((r) => r.id === e.raid)?.size;
        return (
          <div key={e.raid} className={css.raid} role="group" aria-label={name}>
            <div className={css.name}><b>{name}</b>{size ? <Text span size="sm" c="dimmed">{W.player.replace("{n}", String(size))}</Text> : null}</div>
            <div className={css.start}>
              {i === 0 ? startClock && <Text size="sm">{W.starts.replace("{time}", at(0, 0))}</Text> : (
                <Select aria-label={`${name} starts`} allowDeselect={false} value={String(e.starts)} maxDropdownHeight={260} comboboxProps={{ withinPortal: true }}
                  data={startOffsets(value, i).map((m) => ({ value: String(m), label: W.then.replace("{time}", at(m, i)) }))} onChange={(v) => v && start(i, Number(v))} />
              )}
            </div>
            <div className={css.rosters}>
              <ActionIcon variant="subtle" color="gray" size={34} aria-label={`One roster fewer for ${name}`} disabled={e.rosters <= 1} onClick={() => rosters(i, e.rosters - 1)}><IconMinus size={16} /></ActionIcon>
              <span aria-live="polite">{e.rosters === 1 ? W.one_roster : W.n_rosters.replace("{n}", String(e.rosters))}</span>
              <ActionIcon variant="subtle" color="gray" size={34} aria-label={`One roster more for ${name}`} disabled={e.rosters >= MAX_ROSTERS} onClick={() => rosters(i, e.rosters + 1)}><IconPlus size={16} /></ActionIcon>
            </div>
            <div className={css.acts}>
              {!locked(i) && value.length > (fixedFirst ? 2 : 1) && (
                <>
                  <ActionIcon variant="subtle" color="gray" size="md" aria-label={`Move ${name} earlier`} disabled={i === 0 || locked(i - 1)} onClick={() => move(i, i - 1)}><IconArrowUp size={16} /></ActionIcon>
                  <ActionIcon variant="subtle" color="gray" size="md" aria-label={`Move ${name} later`} disabled={i === value.length - 1} onClick={() => move(i, i + 1)}><IconArrowDown size={16} /></ActionIcon>
                </>
              )}
              {!locked(i) && <ActionIcon variant="subtle" color="gray" size="md" aria-label={`Remove ${name}`} onClick={() => onChange(chain(value.filter((_, k) => k !== i), raids, i))}><IconX size={16} /></ActionIcon>}
            </div>
          </div>
        );
      })}
      {children}
      {full ? fullWords && <Text size="sm" c="dimmed" role="status" mt={8}>{fullWords}</Text> : left.length > 0 && (
        <Menu position="bottom-start" withinPortal>
          <Menu.Target><Button variant="default" mt={value.length ? 8 : 0} leftSection={<IconPlus size={15} />}>{W.add_raid}</Button></Menu.Target>
          <Menu.Dropdown>
            {left.map((r) => (
              <Menu.Item key={r.id} className={css.menuItem} rightSection={<Text span size="xs" c="dimmed">{W.player.replace("{n}", String(r.size))}</Text>}
                onClick={() => onChange(chain([...value, { raid: r.id, rosters: 1, starts: 0 }], raids, value.length))}>{r.name}</Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
      )}
    </div>
  );
}

/** Copy from a schedule: the raids of one of the guild's schedules, picked from a menu. */
export function CopyLineup({ words, lineups, onPick }: { words: PageWords; lineups: { id: string; name: string; lineup: LineupEntry[] }[]; onPick: (l: LineupEntry[]) => void }) {
  if (!lineups.length) return null;
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target><Button variant="subtle" size="sm">{words.form.copy}</Button></Menu.Target>
      <Menu.Dropdown>
        {lineups.map((l) => <Menu.Item key={l.id} className={css.menuItem} onClick={() => onPick(l.lineup.map((e) => ({ ...e })))}>{l.name}</Menu.Item>)}
      </Menu.Dropdown>
    </Menu>
  );
}
