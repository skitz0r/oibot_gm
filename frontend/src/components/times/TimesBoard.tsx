import { useEffect, useState } from "react";
import { Box, Group, Menu, Text, Tooltip } from "@mantine/core";
import { IconArrowsMove, IconPin, IconRotate, IconUserOff } from "@tabler/icons-react";
import type { Meta, TimesPerson, TimesSlot, TimesView } from "../../api";
import { live, RoleCounts, SeatLine } from "../board/shared";
import css from "./times.module.css";

/** Role → count of `people`: the column's RoleCounts. */
export function countsOf(people: TimesPerson[]): Record<string, number> {
  const out: Record<string, number> = {};
  people.forEach((p) => { out[p.role] = (out[p.role] || 0) + 1; });
  return out;
}

const seat = (p: TimesPerson) => ({ display_name: p.name, character: p.character, cls: p.cls, spec: p.spec, role: p.role, uid: p.uid });

/** The Board view (the event board's look and its native drag and drop): a column per held time with the people the plan
 *  puts there, then Not placed — whoever ticked a held time and plays none. A drop on a time the person didn't tick is
 *  refused before any request; each chip's menu does every move without a drag. `move(uid, to)`: a time id, "" = no seat,
 *  null = hand back to the plan. */
export function TimesBoard({ v, meta, busy, move }: { v: TimesView; meta: Meta; busy: boolean; move: (uid: string, to: string | null) => void }) {
  const held = v.times.filter((t) => t.held);
  const [drag, setDrag] = useState<TimesPerson | null>(null);
  const [over, setOver] = useState<string | null>(null);
  useEffect(() => {
    const end = () => { live.dragging = false; setDrag(null); setOver(null); };
    window.addEventListener("dragend", end);
    return () => window.removeEventListener("dragend", end);
  }, []);
  if (!held.length) return <Text size="sm" c="dimmed">No time is held. Tick a time above to build the plan.</Text>;
  const heldIds = held.map((t) => t.id);
  const bank = v.people.filter((p) => p.placed === null && p.times.some((id) => heldIds.includes(id)));

  /** May `p` be dropped on `to` ("" = Not placed)? Only a held time they ticked, or Not placed. */
  const allowed = (p: TimesPerson, to: string) => to === "" ? p.placed !== null : p.times.includes(to) && p.placed !== to;
  const zone = (to: string) => ({
    onDragOver: (ev: React.DragEvent) => { if (!drag || !allowed(drag, to)) return; ev.preventDefault(); ev.dataTransfer.dropEffect = "move"; if (over !== to) setOver(to); },
    onDragLeave: () => setOver((o) => (o === to ? null : o)),
    onDrop: (ev: React.DragEvent) => {
      ev.preventDefault();
      const p = drag;
      live.dragging = false; setDrag(null); setOver(null);
      if (p && allowed(p, to)) move(p.uid, to);
    },
  });
  const home = (p: TimesPerson, to: string) => (p.placed ?? "") === to;
  const look = (to: string) => [css.col, to === "" ? css.bank : "", !drag || home(drag, to) ? "" : allowed(drag, to) ? (over === to ? css.over : css.ok) : css.no].join(" ");

  const chip = (p: TimesPerson) => (
    <Menu key={p.uid} shadow="md" width={240} position="bottom-start" disabled={busy} classNames={{ item: css.menuItem }}>
      <Menu.Target>
        <button type="button" className={css.chip} disabled={busy} draggable={!busy} aria-label={`${p.character}: move`}
          onDragStart={(ev) => { ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", p.uid); live.dragging = true; setDrag(p); }}>
          <SeatLine meta={meta} s={seat(p)} right={p.by_hand ? (
            <Tooltip label="Placed by hand"><Box component="span" aria-label="Placed by hand" style={{ display: "inline-flex", color: "var(--mantine-color-teal-4)" }}><IconPin size={14} /></Box></Tooltip>
          ) : undefined} />
        </button>
      </Menu.Target>
      <Menu.Dropdown>
        {held.filter((t) => p.times.includes(t.id)).map((t) => (
          <Menu.Item key={t.id} leftSection={<IconArrowsMove size={14} />} disabled={p.placed === t.id} onClick={() => move(p.uid, t.id)}>Move to {t.when}</Menu.Item>
        ))}
        <Menu.Item leftSection={<IconUserOff size={14} />} disabled={p.by_hand && p.placed === null} onClick={() => move(p.uid, "")}>No seat</Menu.Item>
        {p.by_hand && <Menu.Item leftSection={<IconRotate size={14} />} onClick={() => move(p.uid, null)}>Hand back to the plan</Menu.Item>}
      </Menu.Dropdown>
    </Menu>
  );

  const column = (t: TimesSlot) => (
    <div key={t.id} className={look(t.id)} {...zone(t.id)} data-time={t.id}>
      <Text size="sm" fw={700}>{t.when}</Text>
      <Group justify="space-between" gap="xs" mt={4} wrap="wrap">
        <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>{`${t.placed.length} of ${t.size}`}</Text>
        <RoleCounts meta={meta} counts={countsOf(t.placed)} size={14} />
      </Group>
      {t.short && <Text size="xs" c="red.4" mt={2}>{`needs ${t.short}`}</Text>}
      <div className={css.list}>{t.placed.map(chip)}</div>
    </div>
  );

  return (
    <div className={css.cols}>
      {held.map(column)}
      <div className={look("")} {...zone("")} data-time="">
        <Text size="sm" fw={700}>{`Not placed · ${bank.length}`}</Text>
        <div className={css.list}>
          {bank.length === 0 && <Text size="xs" c="dimmed">Everyone who can make a held time is placed.</Text>}
          {bank.map(chip)}
        </div>
      </div>
    </div>
  );
}
