import { ClosesFields, closesOf, closesWhen, type Closes } from "./ClosesFields";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ActionIcon, Anchor, Box as MBox, Button, Checkbox, Group, Modal, SegmentedControl, Select, Stack, Table, Text, TextInput, Title, Tooltip } from "@mantine/core";
import { IconCheck, IconChevronDown, IconChevronRight } from "@tabler/icons-react";
import { Answers } from "./Answers";
import { TimesHistory } from "./TimesHistory";
import { api, ApiError, type Box, type Meta, type TimesNew, type TimesPerson, type TimesView } from "../../api";
import { fail, ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { useConfirm } from "../ConfirmModal";
import { ChannelFields } from "../ChannelFields";
import { FieldHelp } from "../FieldHelp";
import { useDirty } from "../../hooks/useDirty";
import { boxOf } from "../events/shared";
import { RoleCounts } from "../board/shared";
import { countsOf, lettersOf, seatOf, TimeLetter, TimesBoard } from "./TimesBoard";
import { GameIcon } from "../Icons";
import { useAnswerFor } from "./AnswerFor";
import { FIRST_START, WhenPicker, wallTime } from "../WhenPicker";
import { useZone } from "../zone";
import { classColour } from "../../theme";
import css from "../../pages/listpage.module.css";
import tcss from "./times.module.css";

/** Where this browser keeps whether the plan page's Answers and History sections are folded. */
const FOLD_KEY = "times.answers.folded";
const HISTORY_FOLD_KEY = "times.history.folded";

/** A section's folded state, kept in this browser under `key` (for every plan). */
function useFold(key: string): [boolean, (on: boolean) => void] {
  const [folded, setFolded] = useState(() => { try { return localStorage.getItem(key) === "1"; } catch { return false; } });
  return [folded, (on: boolean) => { setFolded(on); try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* a private window: it lasts the visit */ } }];
}

/** One event with a choice of times on the Events page (design §5.71): the times with Held ticks, Answers (who picked
 *  which time, who hasn't answered: Answers.tsx, folds), the Roster once a time is held, History (TimesHistory.tsx, folds), Auto-fill (the only press that spreads people), Reset Assignments, Add a time, and Confirm plan / Cancel these times through the server's
 *  box. No draft: every control writes at once and draws the view the server answers. */
export function TimesPane({ tkey, meta, tick, onChanged }: { tkey: string; meta: Meta; tick: number; onChanged: () => void }) {
  const zone = useZone();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  // the Answers section folds (the owner, 2026-12-15); the choice is this browser's, for every plan
  const [folded, fold] = useFold(FOLD_KEY);
  const [historyFolded, foldHistory] = useFold(HISTORY_FOLD_KEY);
  const view = params.get("view") === "table" ? "table" : "board";
  const base = `/api/times/${encodeURIComponent(tkey)}`;
  const [v, setV] = useState<TimesView | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(false);
  // the per-time screen before a box: "all" = Confirm plan's (every held time not posted yet), a time id = Post now's
  const [channels, setChannels] = useState<false | "all" | string>(false);
  const [refusal, setRefusal] = useState<{ time: string; why: string } | null>(null);  // a channel pick the server refused, shown under its time
  const seq = useRef(0);
  const [ask, dialog] = useConfirmBox([`run:times:${tkey}`]);
  const [confirm, confirmDialog] = useConfirm();
  const reload = async () => {
    const n = ++seq.current;
    try { const x = await api.get<TimesView>(base); if (n === seq.current) setV(x); } catch (e) { fail(e); }
  };
  const [answerFor, answerDialog] = useAnswerFor(v, reload);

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
  async function write(path: string, body: object, after?: () => void, guess?: TimesView, said?: (why: string | null) => void): Promise<boolean> {
    if (busy) return false;
    const was = v;
    setBusy(true);
    ++seq.current;
    if (guess) setV(guess);
    try {
      const x = await api.post<{ view: TimesView }>(`${base}/${path}`, body);
      setV(x.view);
      said?.(null);
      after?.();
      return true;
    } catch (e) {
      if (guess) setV(was);
      if (said) said(e instanceof Error ? e.message : String(e));
      else fail(e);
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (gone) return <Text c="dimmed">{gone}</Text>;
  if (!v) return <Text c="dimmed">{failed ? "These times didn't load. Press Refresh to try again." : "Loading…"}</Text>;

  // why Confirm plan is greyed while a time is held (the server's refusal), then the server's warnings (people the
  // plan puts on a second event at a time whose event they already answered, people placed on a time they did not
  // pick): Confirm stays open for those
  const blocked = v.state === "open" && v.any_held && !v.boxes.confirm.verb ? v.boxes.confirm.sentences[0] : null;
  const warnings = v.state === "open" ? v.warnings || [] : [];
  const head = (actions?: React.ReactNode) => (
    <div className={css.sect}>
      <Group justify="space-between" align="center" wrap="wrap" gap="sm">
        <MBox style={{ minWidth: 0 }}>
          <Title order={2} size="h3">{v.label}</Title>
          <Text size="sm" c="dimmed" mt={4}>{v.state_words}</Text>
        </MBox>
        {actions}
      </Group>
      {blocked && <Text size="sm" c="red.4" mt="xs" ta="right" role="status">{blocked}</Text>}
      {warnings.map((w) => <Text key={w} size="sm" c="yellow.5" mt="xs" ta="right" role="status">{w}</Text>)}
    </div>
  );

  // the kept log: on an open plan above Cancel these times, on a confirmed or cancelled one under its events
  const historySect = (
        <div className={css.sect}>
          <Group justify="space-between" align="center" wrap="wrap" gap="sm" mb={historyFolded ? 0 : "sm"}>
            <button type="button" className={tcss.fold} aria-expanded={!historyFolded} onClick={() => foldHistory(!historyFolded)}>
              {historyFolded ? <IconChevronRight size={18} aria-hidden /> : <IconChevronDown size={18} aria-hidden />}
              <Title order={3} size="h5">History</Title>
            </button>
          </Group>
          {!historyFolded && <TimesHistory meta={meta} rows={v.history || []} />}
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
        {historySect}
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
  /** An officer changes what `p` comes as: their ticks stay, the answer's character and spec change; the page is read again. */
  const comeAs = async (p: TimesPerson, character: string, spec: string) => {
    if (busy) return;
    setBusy(true);
    const n = ++seq.current;
    try {
      await api.post(`${base}/answer`, { member: p.uid, times: p.times, character, spec });
      const x = await api.get<TimesView>(base);
      if (n === seq.current) setV(x);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const clear = async () => {
    if (!(await confirm({ title: "Reset assignments?", message: "Everyone on the plan goes back to Not placed. Nobody is told. Auto-fill can place everyone again.",
      confirmLabel: "Reset Assignments", cancelLabel: "Back", color: "red" }))) return;
    write("clear", {});
  };
  const sections = v.times.filter((t) => t.held && t.channel_section && (channels === "all" || t.id === channels));
  const confirmPlan = () => { setRefusal(null); if (v.times.some((t) => t.held && t.channel_section)) setChannels("all"); else boxed("confirm"); };
  /** Post this roster now: that held time opens as its event through the server's box; the plan stays open. */
  async function postNow(tid: string) {
    const fresh = async (): Promise<Box> => {
      try { return (await api.post<{ box: Box }>(`${base}/post-now`, { time: tid, preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
    };
    let first: Box;
    try { first = await fresh(); } catch (e) { fail(e); return; }
    const said = { text: "" };
    const done = await ask({
      box: first, refresh: fresh,
      act: async (fp) => {
        try {
          said.text = (await api.post<{ message: string }>(`${base}/post-now`, { time: tid, seen: fp })).message;
          return null;
        } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (!done) return;
    if (said.text) ok(said.text);
    onChanged();
    reload();
  }
  const posting = typeof channels === "string" && channels !== "all" ? v.times.find((t) => t.id === channels) : undefined;
  const fill = async () => {
    if (busy) return;
    setBusy(true);
    ++seq.current;
    try {
      const x = await api.post<{ view: TimesView }>(`${base}/fill`, {});
      setV(x.view);
    } catch (e) { fail(e); } finally { setBusy(false); }
  };

  return (
    <section className={css.view} aria-label={v.title}>
      {head(
        <Group gap="xs" wrap="wrap">
          <Button variant="default" disabled={busy} onClick={() => setEditing(true)}>Edit plan</Button>
          <Button variant="default" disabled={!v.can_add || busy} onClick={() => setAdding(true)}>Add a time</Button>
          <Button disabled={!v.any_held || busy || !v.boxes.confirm.verb} onClick={confirmPlan}>Confirm plan</Button>
        </Group>,
      )}

      <div className={css.sect}>
        <Group justify="space-between" align="center" wrap="wrap" gap="sm" mb="xs">
          <Title order={3} size="h5">Times</Title>
          <Group gap="xs" wrap="wrap">
            <Button variant="default" size="xs" disabled={!v.any_held || busy} onClick={fill}>Auto-fill</Button>
            <Button variant="subtle" color="red" size="xs" disabled={!v.any_placed || busy} onClick={clear}>Reset Assignments</Button>
          </Group>
        </Group>
        <div className={css.scroll}>
          <Table verticalSpacing={6} horizontalSpacing="sm" style={{ minWidth: 820 }}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Held</Table.Th>
                <Table.Th>{zone.label("When")}</Table.Th>
                <Table.Th>Players</Table.Th>
                <Table.Th />
                <Table.Th />
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {v.times.map((t) => {
                const free = v.people.filter((p) => p.placed === null && p.times.includes(t.id));
                return (
                  <Table.Tr key={t.id}>
                    <Table.Td><Checkbox aria-label={`Hold ${t.when}`} checked={t.held} disabled={busy || t.posted} onChange={(e) => toggle(t.id, e.currentTarget.checked)} /></Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}><Group gap={6} wrap="nowrap">{t.held && <TimeLetter letter={lettersOf(v)[t.id]} when={t.when} on />}<Text size="sm" fw={600}>{t.when}</Text></Group></Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}><Text size="sm">{t.held ? `${t.placed.length} of ${t.size}` : `${t.could} could play`}</Text></Table.Td>
                    <Table.Td style={{ minWidth: 236 }}><RoleCounts meta={meta} counts={countsOf(t.held ? t.placed : free)} /></Table.Td>
                    <Table.Td style={{ minWidth: 170 }}><Text size="sm" c={t.short ? "red" : "dimmed"}>{t.short ? `needs ${t.short}` : "—"}</Text></Table.Td>
                    <Table.Td style={{ whiteSpace: "nowrap" }}>
                      <Group gap="xs" wrap="nowrap" justify="flex-end">
                        {t.posted && t.event ? <Anchor component={Link} size="sm" to={`/events/${encodeURIComponent(t.event)}`}>Open its event</Anchor>
                          : t.held ? <Button variant="default" size="xs" disabled={busy} onClick={() => { setRefusal(null); setChannels(t.id); }}>Post now</Button> : null}
                        {v.can_remove && !t.posted && <Button variant="subtle" color="gray" size="xs" disabled={busy} onClick={() => write("time", { remove: t.id }, onChanged)}>Remove</Button>}
                      </Group>
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </div>
      </div>

      <div className={css.sect}>
        <Group justify="space-between" align="center" wrap="wrap" gap="sm" mb={folded ? 0 : "sm"}>
          <button type="button" className={tcss.fold} aria-expanded={!folded} onClick={() => fold(!folded)}>
            {folded ? <IconChevronRight size={18} aria-hidden /> : <IconChevronDown size={18} aria-hidden />}
            <Title order={3} size="h5">Answers</Title>
          </button>
          <Button variant="default" size="xs" disabled={busy || !(v.members || []).length} onClick={() => answerFor()}>Answer for someone</Button>
        </Group>
        {!folded && <>
          {v.answered === 0 && <Text size="sm" c="dimmed" mb="sm">{v.card_posted ? `Nobody has answered yet. Members pick their times in ${v.card_channel_label}.` : "Nobody has answered yet. The times are not posted in Discord, so members answer on their Me page."}</Text>}
          <Answers v={v} meta={meta} answerFor={v.members?.length ? answerFor : undefined} />
        </>}
      </div>

      {held.length > 0 && v.answered > 0 && <div className={css.sect}>
        <Group justify="space-between" align="center" wrap="wrap" gap="sm" mb="sm">
          <Title order={3} size="h5">Roster</Title>
          <SegmentedControl aria-label="Which view" size="xs" value={view} onChange={(x) => setParams(x === "table" ? { view: "table" } : {}, { replace: true })}
            data={[{ value: "board", label: "Board" }, { value: "table", label: "Table" }]} />
        </Group>
        {view === "board" ? (
          <TimesBoard v={v} meta={meta} busy={busy} comeAs={comeAs} answerFor={answerFor}
            move={(uid, to, group, index) => { write("move", { uid, to, ...(group === undefined ? {} : { group }), ...(index === undefined ? {} : { index }) }, undefined, moved(v, uid, to, group, index)); }} />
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
                          if (!ticked && p.placed !== t.id) return <Table.Td key={t.id} />;  // placed by hand on a time they didn't pick: shown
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
          </>
        )}
      </div>}

      {historySect}

      <div className={css.sect}>
        <Group justify="flex-end">
          <Button variant="subtle" color="red" size="xs" disabled={busy || !v.boxes.cancel.verb} onClick={() => boxed("cancel")}>Cancel these times</Button>
        </Group>
      </div>

      <AddTime opened={adding} busy={busy} onClose={() => setAdding(false)}
        onAdd={async (when) => { if (await write("time", { add: when }, onChanged)) setAdding(false); }} />
      <EditPlan opened={editing} busy={busy} v={v} meta={meta} onClose={() => setEditing(false)}
        onSave={(changes, said) => { write("edit", changes, () => { setEditing(false); onChanged(); }, undefined, said); }} />
      <Modal opened={!!channels} onClose={() => { if (!busy) setChannels(false); }} title={posting ? `Post ${posting.when} now` : "Confirm plan"} centered size="lg" classNames={{ content: css.touch }}>
        <Stack gap="md">
          {sections.map((t) => (
            <Stack key={t.id} gap={6}>
              {!posting && <Title order={4} size="h6">{t.when}</Title>}
              <SegmentedControl value={t.post} disabled={busy} data={v.posts} onChange={(post) => { write("post", { time: t.id, post }); }} />
              {t.post === "roster" && <Checkbox label={v.keep_open_label} checked={t.keep_open} disabled={busy}
                onChange={(e) => { write("keep-open", { time: t.id, on: e.currentTarget.checked }); }} />}
              {t.post === "roster" && <Checkbox label={v.ping_label} checked={t.ping} disabled={busy}
                onChange={(e) => { write("ping", { time: t.id, on: e.currentTarget.checked }); }} />}
              <ChannelFields section={t.channel_section!} values={t.channels} about={meta.page_words.help_about} gone={meta.page_words.channel_gone} lead={t.lead}
                onChange={(key, value) => {
                  write("channels", { time: t.id, channels: { ...t.channels, [key]: value ?? "" } }, undefined, undefined,
                    (why) => setRefusal(why ? { time: t.id, why } : null));
                }}
                onPatch={(x) => {
                  write("channels", { time: t.id, channels: { ...t.channels, ...Object.fromEntries(Object.entries(x).map(([k, v]) => [k, v ?? ""])) } },
                    undefined, undefined, (why) => setRefusal(why ? { time: t.id, why } : null));
                }} />
              {refusal?.time === t.id && <Text c="red" size="sm" role="alert">{refusal.why}</Text>}
            </Stack>
          ))}
          <Group justify="flex-end" gap="sm">
            <Button variant="default" size="sm" disabled={busy} onClick={() => setChannels(false)}>Back</Button>
            <Button size="sm" disabled={busy} onClick={() => { setChannels(false); if (posting) postNow(posting.id); else boxed("confirm"); }}>Continue</Button>
          </Group>
        </Stack>
      </Modal>
      {confirmDialog}
      {answerDialog}
      {dialog}
    </section>
  );
}

/** `v` with one person moved — to held time `to` ("" = Not placed), its group `group` (undefined = theirs on that time, else
 *  the first with room) at place `index` (undefined = the end; a person there is swapped with, as the server does) —
 *  drawn while the write is on its way. The counts' words and the buffs stay as they were until the answer. A move the
 *  server will refuse (a full group, a full time) draws nothing. */
function moved(v: TimesView, uid: string, to: string, group?: number, index?: number): TimesView {
  const p = v.people.find((x) => x.uid === uid);
  if (!p) return v;
  const lay: Record<string, string[][]> = Object.fromEntries(v.times.map((t) => [t.id, t.groups.map((g) => g.map((x) => x.uid))]));
  const where: Record<string, { placed: string | null; by_hand: boolean }> = { [uid]: { placed: to || null, by_hand: !!to } };
  const s = seatOf(v, uid);
  const origin = s ? lay[s.t][s.g] : null;
  if (!to) {
    if (origin) origin.splice(s!.i, 1);
  } else {
    const t = v.times.find((x) => x.id === to);
    const gs = lay[to];
    if (!t || !gs || !gs.length) return v;
    const cap = v.group_size;
    const gi = group ?? (s && s.t === to ? s.g : gs.findIndex((g) => g.length < cap));
    if (gi < 0 || gi >= gs.length) return v;
    const g = gs[gi];
    const other = index !== undefined && index >= 0 && index < g.length && g[index] !== uid ? g[index] : undefined;
    const here = !!s && s.t === to;
    const room = g.length < cap || (here && s!.g === gi);
    const swap = !!other && (!!s || !room);
    if (!here && !swap && gs.reduce((n, x) => n + x.length, 0) >= t.size) return v;
    if (swap) {
      const oi = g.indexOf(other!);
      const o = v.people.find((x) => x.uid === other);
      if (!s) { g[oi] = uid; where[other!] = { placed: null, by_hand: false }; }
      else if (origin === g) { g.splice(s.i, 1); g.splice(oi, 0, uid); }
      else if (o && o.times.includes(s.t)) { g[oi] = uid; origin![s.i] = other!; where[other!] = { placed: s.t, by_hand: true }; }
      else { g[oi] = uid; origin!.splice(s.i, 1); where[other!] = { placed: null, by_hand: false }; }
    } else if (!room) {
      return v;
    } else {
      if (origin) origin.splice(s!.i, 1);
      g.splice(index === undefined ? g.length : Math.max(0, Math.min(index, g.length)), 0, uid);
    }
  }
  const people = v.people.map((x) => (where[x.uid] ? { ...x, ...where[x.uid] } : x));
  const byUid = Object.fromEntries(people.map((x) => [x.uid, x]));
  return {
    ...v,
    people,
    times: v.times.map((t) => {
      if (!t.held) return t;
      const groups = lay[t.id].map((g) => g.map((u) => byUid[u]).filter(Boolean));
      return { ...t, groups, placed: groups.flat() };
    }),
  };
}

/** What Edit plan sends: only what changed ("" = the raid's name again, a channel back to the guild's). */
type PlanChanges = { name?: string; closes?: string; card_channel?: string; channels?: Record<string, string> };

/** Edit plan: the plan's own name (empty = the raid's name again), when answers close, the channel its card is in (Save moves the card), and
 *  Edit event's four channels for every event the plan opens; Confirm plan sets a time's own over them. One Save. */
function EditPlan({ opened, busy, v, meta, onClose, onSave }: { opened: boolean; busy: boolean; v: TimesView; meta: Meta; onClose: () => void;
  onSave: (changes: PlanChanges, said: (why: string | null) => void) => void }) {
  const W = meta.page_words;
  const section = v.channel_section;
  const [name, setName] = useState("");
  const [closes, setCloses] = useState<Closes>(closesOf(null));
  const [card, setCard] = useState<string | null>(null);
  const [channels, setChannels] = useState<Record<string, string | null>>({});
  const [why, setWhy] = useState<string | null>(null);
  useEffect(() => {
    if (opened) { setName(v.name ?? ""); setCloses(closesOf(v.closes_local)); setCard(v.card_channel); setChannels({ ...v.event_channels }); setWhy(null); }
  }, [opened]);  // eslint-disable-line react-hooks/exhaustive-deps
  const changes: PlanChanges = {};
  if (name.trim() !== (v.name ?? "")) changes.name = name.trim();
  const closing = closesWhen(closes);  // null = At a time with no day or time picked yet
  if (closing !== null && closing !== (v.closes_local ?? "")) changes.closes = closing;
  if (card && card !== v.card_channel) changes.card_channel = card;
  if ((section?.fields || []).some((f) => (channels[f.key] ?? null) !== (v.event_channels[f.key] ?? null)))
    changes.channels = Object.fromEntries((section?.fields || []).map((f) => [f.key, channels[f.key] ?? ""]));
  const dirty = Object.keys(changes).length > 0;
  useDirty(`times-edit:${v.key}`, opened && dirty);
  const options = section?.options || [];
  return (
    <Modal opened={opened} onClose={() => { if (!busy) onClose(); }} title="Edit plan" centered size="lg" classNames={{ content: css.touch }}>
      <Stack gap="md">
        <TextInput label="Name" value={name} maxLength={v.max_name} placeholder={v.raid_name} onChange={(e) => { setName(e.currentTarget.value); setWhy(null); }} data-autofocus />
        <ClosesFields value={closes} onChange={(x) => { setCloses(x); setWhy(null); }} today={v.today} />
        <Group gap={2} wrap="nowrap" align="flex-end">
          <Select label={W.times_card} w={320} maw="100%" searchable allowDeselect={false} comboboxProps={{ withinPortal: true }}
            placeholder="Not posted in Discord" value={card} onChange={(x) => { setCard(x); setWhy(null); }}
            data={[...(card && !options.some((o) => o.value === card) ? [{ value: card, label: W.channel_gone }] : []),
              ...options.map((o) => ({ value: o.value, label: o.label }))]} />
          <FieldHelp label={W.help_about.replace("{name}", W.times_card)} text={W.times_card_help} />
        </Group>
        {section && <ChannelFields section={section} values={channels} about={W.help_about} gone={W.channel_gone}
          onChange={(k, x) => { setChannels((d) => ({ ...d, [k]: x })); setWhy(null); }} />}
        {why && <Text c="red" size="sm" role="alert">{why}</Text>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" size="sm" disabled={busy} onClick={onClose}>Back</Button>
          <Button size="sm" loading={busy} disabled={!dirty || closing === null} onClick={() => onSave(changes, setWhy)}>Save</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** Add a time: a day from a calendar and a quarter hour (never typed); the guild's date bounds the calendar. */
function AddTime({ opened, busy, onClose, onAdd }: { opened: boolean; busy: boolean; onClose: () => void; onAdd: (when: string) => void }) {
  const [day, setDay] = useState<string | null>(null);
  const [time, setTime] = useState<string | null>(FIRST_START);
  const [today, setToday] = useState<string | undefined>(undefined);
  useEffect(() => {
    if (!opened) return;
    setDay(null); setTime(FIRST_START);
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
