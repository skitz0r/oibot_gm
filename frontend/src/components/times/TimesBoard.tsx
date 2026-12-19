import { useEffect, useState } from "react";
import { Box, Group, Menu, Text, Tooltip } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconChecklist, IconPin, IconUserOff } from "@tabler/icons-react";
import type { Meta, TimesPerson, TimesSlot, TimesView } from "../../api";
import { Aura, live, RoleCounts, SeatLine } from "../board/shared";
import { RaidWide } from "../GroupsBlock";
import { GameIcon } from "../Icons";
import { byClass } from "./Answers";
import css from "./times.module.css";

/** Role → count of `people`: the column's RoleCounts. */
export function countsOf(people: TimesPerson[]): Record<string, number> {
  const out: Record<string, number> = {};
  people.forEach((p) => { out[p.role] = (out[p.role] || 0) + 1; });
  return out;
}

/** Held time id → its letter (A, B, … in time order): the short name a chip prints for each held time its person ticked. */
export function lettersOf(v: TimesView): Record<string, string> {
  const out: Record<string, string> = {};
  v.times.filter((t) => t.held).forEach((t, i) => { out[t.id] = String.fromCharCode(65 + (i % 26)); });
  return out;
}

/** A held time's letter as a small tile: filled when `on` (the time that person plays, or a heading). */
export function TimeLetter({ letter, when, on, warn, words }: { letter: string; when: string; on?: boolean; warn?: boolean; words?: string }) {
  return <span className={[css.letter, on ? (warn ? css.letterWarn : css.letterOn) : ""].join(" ")} title={words || when} aria-label={words || when}>{letter}</span>;
}

const seat = (p: TimesPerson) => ({ display_name: p.name, character: p.character, cls: p.cls, spec: p.spec, role: p.role, uid: p.uid });

/** A move: a held time id ("" = Not placed), its group (0-based; undefined = the first with room) and the place in it
 *  (undefined = the end; a person there is swapped with). */
export type TimesMove = (uid: string, to: string, group?: number, index?: number) => void;
/** An officer's change of what a person comes as: POST /answer with that character and spec (an extra seat: POST /seat-as). */
export type TimesComeAs = (p: TimesPerson, character: string, spec: string) => void;
/** An officer puts another of person `member`'s characters on held time `time`: POST /seat. */
export type TimesAddSeat = (member: string, character: string, time: string) => void;

/** Where `uid` sits in `v`: the held time, its group and the place in it; null = Not placed. */
export function seatOf(v: TimesView, uid: string): { t: string; g: number; i: number } | null {
  for (const t of v.times) {
    for (let g = 0; g < t.groups.length; g++) {
      const i = t.groups[g].findIndex((x) => x.uid === uid);
      if (i >= 0) return { t: t.id, g, i };
    }
  }
  return null;
}

/** The Board view (the event board's look and its native drag and drop): a roster block per held time — its counts, the
 *  raid-wide buffs, its groups with each group's auras — then Not placed: whoever picked any time and plays none, by
 *  class then name (a chip carries a letter per held time its person ticked). TimesPane draws it only once a time is held;
 *  before that the Answers section shows who picked what. A drop
 *  on a time the person didn't tick goes ahead (the server's warning says so: the owner, 2026-12-07); a drop on a full
 *  group with nobody under the drop is refused before any request; a drop
 *  on a person of the same group reorders it, of another group swaps the two; a drop on the group's own empty space puts the person last. Each chip's menu does every move without a drag, and changes what the person comes as. */
export function TimesBoard({ v, meta, busy, move, comeAs, addSeat, answerFor }: { v: TimesView; meta: Meta; busy: boolean; move: TimesMove; comeAs: TimesComeAs;
  addSeat?: TimesAddSeat; answerFor?: (uid: string) => void }) {
  const held = v.times.filter((t) => t.held);
  const [drag, setDrag] = useState<TimesPerson | null>(null);
  const [over, setOver] = useState<string | null>(null);
  useEffect(() => {
    const end = () => { live.dragging = false; setDrag(null); setOver(null); };
    window.addEventListener("dragend", end);
    return () => window.removeEventListener("dragend", end);
  }, []);
  const letters = lettersOf(v);
  /** The held times `p` ticked, as letters (the one they play filled; a gap for one they did not tick, so a letter keeps
   *  its column), then the hand-placement pin. */
  const marks = (p: TimesPerson, pinned: React.ReactNode) => (
    <Group gap={3} wrap="nowrap" ml="auto" style={{ flex: "none" }}>
      {held.map((t) => (p.times.includes(t.id) || p.placed === t.id
        ? <TimeLetter key={t.id} letter={letters[t.id]} when={t.when} on={p.placed === t.id} warn={!p.times.includes(t.id)}
            words={p.placed !== t.id ? `${p.character} can make ${t.when}` : p.times.includes(t.id) ? `${p.character} plays ${t.when}` : `${p.character} plays ${t.when} but did not pick it`} />
        : <span key={t.id} className={css.letterGap} aria-hidden />))}
      {pinned}
    </Group>
  );
  // everyone who picked a time and plays none, by class then name as the Answers section lists them
  const bank = v.people.filter((p) => p.placed === null && p.times.length > 0).sort(byClass(meta));
  const cap = v.group_size;

  const at = (p: TimesPerson) => seatOf(v, p.uid);
  const filled = (t: TimesSlot) => t.groups.reduce((n, g) => n + g.length, 0);
  /** May `p` be dropped on group `gi` of time `t` with nobody under the drop? A group with room (or their own), and a
   *  time with room (or theirs already) — a time they did not tick too. */
  const intoGroup = (p: TimesPerson, t: TimesSlot, gi: number) => {
    const s = at(p);
    if (s && s.t === t.id && s.g === gi) return s.i < t.groups[gi].length - 1; // their own group: to its last place
    if (t.groups[gi].length >= cap) return false;
    return (s && s.t === t.id) || filled(t) < t.size;
  };
  /** May `p` be dropped on `o` (a swap, or from Not placed taking their place)? */
  const ontoPerson = (p: TimesPerson, _t: TimesSlot, o: TimesPerson) => p.uid !== o.uid;
  const toBank = (p: TimesPerson) => p.placed !== null;

  const zone = (id: string, ok: (p: TimesPerson) => boolean, go: (p: TimesPerson) => void) => ({
    onDragOver: (ev: React.DragEvent) => { ev.stopPropagation(); if (!drag || !ok(drag)) return; ev.preventDefault(); ev.dataTransfer.dropEffect = "move"; if (over !== id) setOver(id); },
    onDragLeave: () => setOver((o) => (o === id ? null : o)),
    onDrop: (ev: React.DragEvent) => {
      ev.preventDefault(); ev.stopPropagation();
      const p = drag;
      live.dragging = false; setDrag(null); setOver(null);
      if (p && ok(p)) go(p);
    },
  });

  const pin = <Tooltip label="Placed by hand"><Box component="span" aria-label="Placed by hand" style={{ display: "inline-flex", color: "var(--mantine-color-teal-4)" }}><IconPin size={14} /></Box></Tooltip>;

  /** One person's chip: drag it, or open its menu (every move, then what they come as). `where` = their seat on the board
   *  (a drop on them swaps), null in Not placed. */
  const chip = (p: TimesPerson, where: { t: TimesSlot; g: number; i: number } | null) => {
    const s = at(p);
    const member = p.member || p.uid;
    const chars = v.people.find((x) => x.uid === member)?.chars || [];
    // the person's seats on the plan (their own answer and any extra seats): a character plays one seat, a time holds one of theirs
    const mine = [...v.people.filter((x) => x.uid === member), ...(v.extras || []).filter((x) => x.member === member)];
    const used = new Set(mine.filter((x) => x.uid !== p.uid).map((x) => x.character));
    const others = chars.filter((ch) => !used.has(ch.label)).flatMap((ch) => ch.specs
      .filter((sp) => !(ch.label === p.character && sp === p.spec)).map((sp) => ({ ch, sp })));
    const busyAt = new Set(mine.map((x) => x.placed).filter(Boolean) as string[]);
    const elsewhere = new Set(mine.filter((x) => x.uid !== p.uid).map((x) => x.placed).filter(Boolean) as string[]);  // a time one of their other seats plays
    const spare = chars.filter((ch) => !mine.some((x) => x.character === ch.label));
    const adds = addSeat && !p.extra ? held.filter((t) => !t.posted && !busyAt.has(t.id)).flatMap((t) => spare.map((ch) => ({ t, ch }))) : [];
    const id = where ? `p:${where.t.id}:${where.g}:${where.i}` : "";
    const drop = where ? zone(id, (d) => ontoPerson(d, where.t, p), (d) => move(d.uid, where.t.id, where.g, where.i)) : {};
    return (
      <Menu key={p.uid} shadow="md" width={300} position="bottom-start" disabled={busy} classNames={{ item: css.menuItem }}>
        <Menu.Target>
          <button type="button" className={[css.chip, where ? css.seated : "", over === id && id ? css.chipOver : ""].join(" ")} disabled={busy} draggable={!busy} aria-label={`${p.character}: move`}
            onDragStart={(ev) => { ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", p.uid); live.dragging = true; setDrag(p); }} {...drop}>
            <SeatLine meta={meta} s={seat(p)} right={marks(p, p.by_hand ? pin : null)} />
          </button>
        </Menu.Target>
        <Menu.Dropdown>
          {held.flatMap((t) => t.groups.map((g, gi) => {
            const own = !!s && s.t === t.id && s.g === gi;
            return (
              <Menu.Item key={`${t.id}:${gi}`} leftSection={<TimeLetter letter={letters[t.id]} when={t.when} />} disabled={own || elsewhere.has(t.id)}
                rightSection={<Text size="xs" c="dimmed" style={{ fontVariantNumeric: "tabular-nums" }}>{`${g.length}/${cap}`}</Text>}
                onClick={() => move(p.uid, t.id, gi)}>{`${t.when} · Group ${gi + 1}`}</Menu.Item>
            );
          }))}
          {where && <>
            <Menu.Item leftSection={<IconArrowUp size={14} />} disabled={where.i === 0} onClick={() => move(p.uid, where.t.id, where.g, where.i - 1)}>Move up</Menu.Item>
            <Menu.Item leftSection={<IconArrowDown size={14} />} disabled={where.i >= where.t.groups[where.g].length - 1} onClick={() => move(p.uid, where.t.id, where.g, where.i + 1)}>Move down</Menu.Item>
          </>}
          {p.extra
            ? <Menu.Item leftSection={<IconUserOff size={14} />} onClick={() => move(p.uid, "")}>{`Take ${p.character} off the plan`}</Menu.Item>
            : <Menu.Item leftSection={<IconUserOff size={14} />} disabled={p.placed === null} onClick={() => move(p.uid, "")}>Not placed</Menu.Item>}
          {answerFor && <Menu.Item leftSection={<IconChecklist size={14} />} onClick={() => answerFor(member)}>Answer for them</Menu.Item>}
          {adds.length > 0 && addSeat && <>
            <Menu.Divider />
            <Menu.Label>Also bring</Menu.Label>
            {adds.map(({ t, ch }) => (
              <Menu.Item key={`add:${t.id}:${ch.label}`} aria-label={`Also bring ${ch.label} on ${t.when}`}
                leftSection={<GameIcon meta={meta} kind="spec" id={`${ch.cls}:${ch.spec}`} size={18} title={`${ch.cls} ${ch.spec}`} />}
                rightSection={<TimeLetter letter={letters[t.id]} when={t.when} />}
                onClick={() => addSeat(member, ch.label, t.id)}>{`${ch.label} · ${t.when}`}</Menu.Item>
            ))}
          </>}
          {others.length > 0 && <>
            <Menu.Divider />
            <Menu.Label>Come as</Menu.Label>
            {others.map(({ ch, sp }) => (
              <Menu.Item key={`${ch.label}:${sp}`} aria-label={`Come as ${ch.label}, ${sp}`} title={`${ch.label} · ${sp}`}
                leftSection={<GameIcon meta={meta} kind="spec" id={`${ch.cls}:${sp}`} size={18} title={`${ch.cls} ${sp}`} />}
                onClick={() => comeAs(p, ch.label, sp)}>{ch.label}</Menu.Item>
            ))}
          </>}
        </Menu.Dropdown>
      </Menu>
    );
  };

  const block = (t: TimesSlot) => {
    const people = t.groups.flat();
    return (
      <div key={t.id} className={css.time} data-time={t.id}>
        <Group gap={6} wrap="nowrap"><TimeLetter letter={letters[t.id]} when={t.when} on /><Text size="sm" fw={700}>{t.when}</Text></Group>
        <Group justify="space-between" gap="xs" mt={4} wrap="wrap">
          <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>{`${people.length} of ${t.size}`}</Text>
          <RoleCounts meta={meta} counts={countsOf(people)} size={14} />
        </Group>
        {t.short && <Text size="xs" c="red.4" mt={2}>{`needs ${t.short}`}</Text>}
        {t.not_picked && <Text size="xs" c="yellow.5" mt={2} role="status">{t.not_picked}</Text>}
        {t.summary && t.summary.raid.length > 0 && <RaidWide sm={t.summary} />}
        <div className={css.groups}>
          {t.groups.map((g, gi) => {
            const gid = `g:${t.id}:${gi}`;
            const sm = t.summary?.groups[gi];
            const s = drag ? at(drag) : null;
            const own = !!s && s.t === t.id && s.g === gi;
            const look = !drag || (own && !intoGroup(drag, t, gi)) ? "" : intoGroup(drag, t, gi) ? (drag.times.includes(t.id) ? (over === gid ? css.over : css.ok) : over === gid ? css.overWarn : css.okWarn) : g.some((o) => ontoPerson(drag, t, o)) ? "" : css.no;
            return (
              <div key={gi} className={[css.group, look].join(" ")} data-group={gi} {...zone(gid, (d) => intoGroup(d, t, gi), (d) => move(d.uid, t.id, gi))}>
                <Group justify="space-between" mb={4} wrap="nowrap"><Text size="sm" fw={700}>Group {gi + 1}</Text><Text size="xs" c="dimmed">{g.length}/{cap}</Text></Group>
                {Array.from({ length: cap }, (_, i) => g[i]
                  ? <div key={g[i].uid} className={css.slot}>{chip(g[i], { t, g: gi, i })}</div>
                  : <div key={`e${i}`} className={[css.slot, css.open].join(" ")} aria-hidden />)}
                {sm && (sm.present.length > 0 || sm.missing.length > 0) && (
                  <Group gap={4} mt={8}>
                    {sm.present.map((a) => <Aura key={a.abbr} a={a} who={a.who} />)}
                    {sm.missing.map((a) => <Aura key={`m${a.abbr}`} a={a} missing />)}
                  </Group>
                )}
              </div>
            );
          })}
        </div>
      </div>
    );
  };

  const bankLook = !drag || drag.placed === null ? "" : over === "bank" ? css.over : css.ok;
  return (
    <div className={css.board}>
      <div className={css.times}>{held.map(block)}</div>
      <div className={[css.bank, bankLook].join(" ")} {...zone("bank", toBank, (d) => move(d.uid, ""))} data-time="">
        <Text size="sm" fw={700}>{`Not placed · ${bank.length}`}</Text>
        <div className={css.bankList}>
          {bank.length === 0 && <Text size="xs" c="dimmed">Everyone who picked a time is placed.</Text>}
          {bank.map((p) => chip(p, null))}
        </div>
      </div>
    </div>
  );
}
