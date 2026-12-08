import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ActionIcon, Anchor, Box as MBox, Button, Checkbox, Group, Modal, SegmentedControl, Stack, Table, Text, Title, Tooltip } from "@mantine/core";
import { IconCheck } from "@tabler/icons-react";
import { api, ApiError, type Box, type Meta, type TimesNew, type TimesView } from "../../api";
import { fail, ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { boxOf } from "../events/shared";
import { RoleCounts } from "../board/shared";
import { countsOf, TimesBoard } from "./TimesBoard";
import { GameIcon } from "../Icons";
import { WhenPicker, wallTime } from "../WhenPicker";
import { classColour } from "../../theme";
import css from "../../pages/listpage.module.css";


/** One event with a choice of times on the Events page (design §5.71): the times with Held ticks, who can make which
 *  time with the plan drawn in, Auto-fill (the only press that spreads people), Another plan, Add a time, and Confirm plan / Cancel these times through the server's
 *  box. No draft: every control writes at once and draws the view the server answers. */
export function TimesPane({ tkey, meta, tick, onChanged }: { tkey: string; meta: Meta; tick: number; onChanged: () => void }) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") === "table" ? "table" : "board";
  const base = `/api/times/${encodeURIComponent(tkey)}`;
  const [v, setV] = useState<TimesView | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const seq = useRef(0);
  const [ask, dialog] = useConfirmBox([`run:times:${tkey}`]);

  useEffect(() => {
    const n = ++seq.current;
    api.get<TimesView>(base).then((x) => {
      if (n !== seq.current) return;
      setV(x); setGone(null); setFailed(false);
    }).catch((e) => {
      if (n !== seq.current) return;
      if (e instanceof ApiError && e.status === 404) setGone(e.message);
      else { setFailed(true); fail(e); }
    });
  }, [base, tick]);

  /** One write: the answer's view replaces the one drawn (a GET still in flight is dropped). `guess` is drawn at
   *  once and taken back when the write is refused. */
  async function write(path: string, body: object, after?: () => void, guess?: TimesView): Promise<boolean> {
    if (busy) return false;
    const was = v;
    setBusy(true);
    ++seq.current;
    if (guess) setV(guess);
    try {
      const x = await api.post<{ view: TimesView }>(`${base}/${path}`, body);
      setV(x.view);
      after?.();
      return true;
    } catch (e) {
      if (guess) setV(was);
      fail(e);
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (gone) return <Text c="dimmed">{gone}</Text>;
  if (!v) return <Text c="dimmed">{failed ? "These times didn't load. Press Refresh to try again." : "Loading…"}</Text>;

  const head = (actions?: React.ReactNode) => (
    <div className={css.sect}>
      <Group justify="space-between" align="center" wrap="wrap" gap="sm">
        <MBox style={{ minWidth: 0 }}>
          <Title order={2} size="h3">{v.raid_name}</Title>
          <Text size="sm" c="dimmed" mt={4}>{v.state_words}</Text>
        </MBox>
        {actions}
      </Group>
    </div>
  );

  if (v.state !== "open") {
    const opened = v.times.filter((t) => t.event);
    return (
      <section className={css.view} aria-label={v.title}>
        {head()}
        {opened.length > 0 && (
          <div className={css.sect}>
            <Stack gap={6}>
              {opened.map((t) => <Anchor key={t.id} component={Link} to={`/events/${encodeURIComponent(t.event!)}`}>{t.when}</Anchor>)}
            </Stack>
          </div>
        )}
      </section>
    );
  }

  const fresh = (verb: "confirm" | "cancel") => async (): Promise<Box> => {
    try { return (await api.post<{ box: Box }>(`${base}/${verb}`, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
  };
  async function boxed(verb: "confirm" | "cancel") {
    const said = { text: "", events: [] as string[] };
    const done = await ask({
      box: v!.boxes[verb], refresh: fresh(verb),
      act: async (fp) => {
        try {
          const x = await api.post<{ message: string; events: string[] }>(`${base}/${verb}`, { seen: fp });
          said.text = x.message; said.events = x.events || [];
          return null;
        } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (!done) return;
    if (said.text) ok(said.text);
    onChanged();
    if (verb === "confirm" && said.events[0]) navigate(`/events/${encodeURIComponent(said.events[0])}`);
    else navigate("/events");
  }

  const held = v.times.filter((t) => t.held).map((t) => t.id);
  const toggle = (id: string, on: boolean) => write("held", { held: on ? [...held, id] : held.filter((x) => x !== id) });
  const spread = async (verb: "fill" | "another") => {
    if (busy) return;
    setBusy(true);
    ++seq.current;
    try {
      const x = await api.post<{ view: TimesView }>(`${base}/${verb}`, {});
      setV(x.view);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  return (
    <section className={css.view} aria-label={v.title}>
      {head(
        <Group gap="xs" wrap="wrap">
          <Button variant="default" disabled={!v.can_add || busy} onClick={() => setAdding(true)}>Add a time</Button>
          <Button disabled={!v.any_held || busy || !v.boxes.confirm.verb} onClick={() => boxed("confirm")}>Confirm plan</Button>
        </Group>,
      )}

      <div className={css.sect}>
        <Group justify="space-between" align="center" wrap="wrap" gap="sm" mb="xs">
          <Title order={3} size="h5">Times</Title>
          <Group gap="xs" wrap="nowrap">
            <Button variant="default" size="xs" disabled={!v.any_held || busy} onClick={() => spread("fill")}>Auto-fill</Button>
            <Button variant="default" size="xs" disabled={!v.any_placed || busy} onClick={() => spread("another")}>Another plan</Button>
          </Group>
        </Group>
        <div className={css.scroll}>
          <Table verticalSpacing={6} horizontalSpacing="sm" style={{ minWidth: 820 }}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Held</Table.Th>
                <Table.Th>When</Table.Th>
                <Table.Th>Players</Table.Th>
                <Table.Th />
                <Table.Th />
                {v.can_remove && <Table.Th />}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {v.times.map((t) => {
                const free = v.people.filter((p) => p.placed === null && p.times.includes(t.id));
                return (
                  <Table.Tr key={t.id}>
                    <Table.Td><Checkbox aria-label={`Hold ${t.when}`} checked={t.held} disabled={busy} onChange={(e) => toggle(t.id, e.currentTarget.checked)} /></Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}><Text size="sm" fw={600}>{t.when}</Text></Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}><Text size="sm">{t.held ? `${t.placed.length} of ${t.size}` : `${t.could} could play`}</Text></Table.Td>
                    <Table.Td style={{ minWidth: 270 }}><RoleCounts meta={meta} counts={countsOf(t.held ? t.placed : free)} /></Table.Td>
                    <Table.Td style={{ minWidth: 170 }}><Text size="sm" c={t.short ? "red" : "dimmed"}>{t.short ? `needs ${t.short}` : "—"}</Text></Table.Td>
                    {v.can_remove && (
                      <Table.Td><Button variant="subtle" color="gray" size="xs" disabled={busy} onClick={() => write("time", { remove: t.id }, onChanged)}>Remove</Button></Table.Td>
                    )}
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </div>
      </div>

      <div className={css.sect}>
        <Group justify="space-between" align="center" wrap="wrap" gap="sm" mb="sm">
          <Title order={3} size="h5">Who can make which time</Title>
          <SegmentedControl aria-label="Which view" size="xs" value={view} onChange={(x) => setParams(x === "table" ? { view: "table" } : {}, { replace: true })}
            data={[{ value: "board", label: "Board" }, { value: "table", label: "Table" }]} />
        </Group>
        {v.answered === 0 ? (
          <Text size="sm" c="dimmed">{v.card_posted ? "Nobody has answered yet. The card in the signup channel takes answers." : "Nobody has answered yet. No card is posted, so members answer on their Me page."}</Text>
        ) : view === "board" ? (
          <>
            <TimesBoard v={v} meta={meta} busy={busy} move={(uid, to) => { write("move", { uid, to }, undefined, moved(v, uid, to)); }} />
            {v.cannot.length > 0 && <Text size="sm" mt="sm" c="dimmed">Can't make any: {v.cannot.join(", ")}</Text>}
          </>
        ) : (
          <>
            <div className={css.scroll}>
              <Table verticalSpacing={4} horizontalSpacing="xs">
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th />
                    {v.times.map((t) => <Table.Th key={t.id} style={{ whiteSpace: "nowrap", textAlign: "center" }}><Text size="xs" fw={t.held ? 700 : 500} c={t.held ? undefined : "dimmed"}>{t.when}</Text></Table.Th>)}
                    <Table.Th />
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {v.people.map((p) => {
                    const canHeld = p.times.some((id) => held.includes(id));
                    return (
                      <Table.Tr key={p.uid}>
                        <Table.Td>
                          <Group gap={6} wrap="nowrap">
                            <GameIcon meta={meta} kind="spec" id={`${p.cls}:${p.spec}`} size={18} title={`${p.cls} ${p.spec} · ${p.role}`} />
                            <Text size="sm" fw={600} c={classColour(meta, p.cls)} style={{ whiteSpace: "nowrap" }}>{p.character}</Text>
                            {p.character !== p.name && <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>{p.name}</Text>}
                          </Group>
                        </Table.Td>
                        {v.times.map((t) => {
                          const ticked = p.times.includes(t.id);
                          if (!ticked) return <Table.Td key={t.id} />;
                          if (!t.held) return <Table.Td key={t.id} style={{ textAlign: "center" }}><IconCheck size={16} color="var(--mantine-color-dimmed)" aria-label={`${p.character} can make ${t.when}`} /></Table.Td>;
                          const here = p.placed === t.id;
                          return (
                            <Table.Td key={t.id} style={{ textAlign: "center" }}>
                              <Tooltip label={here ? `${p.character} plays ${t.when}` : `Move ${p.character} to ${t.when}`}>
                                <ActionIcon variant={here ? "filled" : "default"} color="teal" aria-pressed={here} disabled={busy}
                                  aria-label={here ? `${p.character} plays ${t.when}` : `Move ${p.character} to ${t.when}`}
                                  onClick={() => { if (!here) write("move", { uid: p.uid, to: t.id }); }}>
                                  <IconCheck size={16} />
                                </ActionIcon>
                              </Tooltip>
                            </Table.Td>
                          );
                        })}
                        <Table.Td style={{ whiteSpace: "nowrap" }}>
                          <Group gap={4} wrap="nowrap">
                            {canHeld && p.placed !== null && (
                              <Button variant="subtle" color="gray" size="xs" disabled={busy} onClick={() => write("move", { uid: p.uid, to: "" })}>Not placed</Button>
                            )}
                          </Group>
                        </Table.Td>
                      </Table.Tr>
                    );
                  })}
                </Table.Tbody>
              </Table>
            </div>
            {v.left_out.length > 0 && <Text size="sm" mt="sm">Not placed: {v.left_out.join(", ")}</Text>}
            {v.cannot.length > 0 && <Text size="sm" mt={4} c="dimmed">Can't make any: {v.cannot.join(", ")}</Text>}
          </>
        )}
      </div>

      <div className={css.sect}>
        <Group justify="flex-end">
          <Button variant="subtle" color="red" size="xs" disabled={busy || !v.boxes.cancel.verb} onClick={() => boxed("cancel")}>Cancel these times</Button>
        </Group>
      </div>

      <AddTime opened={adding} busy={busy} onClose={() => setAdding(false)}
        onAdd={async (when) => { if (await write("time", { add: when }, onChanged)) setAdding(false); }} />
      {dialog}
    </section>
  );
}

/** Add a time: a day from a calendar and a quarter hour (never typed); the guild's date bounds the calendar. */
/** `v` with one person moved to held time `to` ("" / null = not placed), drawn while the write is on its way. */
function moved(v: TimesView, uid: string, to: string | null): TimesView {
  const at = to || null;
  const p = v.people.find((x) => x.uid === uid);
  if (!p) return v;
  const next = { ...p, placed: at, by_hand: at !== null };
  return {
    ...v,
    people: v.people.map((x) => (x.uid === uid ? next : x)),
    times: v.times.map((t) => ({ ...t, placed: [...t.placed.filter((x) => x.uid !== uid), ...(t.id === at ? [next] : [])] })),
  };
}

function AddTime({ opened, busy, onClose, onAdd }: { opened: boolean; busy: boolean; onClose: () => void; onAdd: (when: string) => void }) {
  const [day, setDay] = useState<string | null>(null);
  const [time, setTime] = useState<string | null>(null);
  const [today, setToday] = useState<string | undefined>(undefined);
  useEffect(() => {
    if (!opened) return;
    setDay(null); setTime(null);
    api.get<TimesNew>("/api/times-new").then((x) => setToday(x.today)).catch(() => undefined);
  }, [opened]);
  return (
    <Modal opened={opened} onClose={() => { if (!busy) onClose(); }} title="Add a time" centered classNames={{ content: css.touch }}>
      <Stack gap="md">
        <WhenPicker label="The new time" day={day} time={time} onDay={setDay} onTime={setTime} minDate={today} />
        <Group justify="flex-end" gap="sm">
          <Button variant="default" size="sm" disabled={busy} onClick={onClose}>Back</Button>
          <Button size="sm" loading={busy} disabled={!day || !time} onClick={() => day && time && onAdd(wallTime(day, time))}>Add</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
