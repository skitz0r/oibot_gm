import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Alert, Button, Group, Text } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { api, ApiError, type Box, type EventList, type EventView, type Meta, type PastTimesRow, type TimesRow } from "../api";
import { ListPage, type ListGroup } from "../components/ListPage";
import { fail, ok } from "../components/Page";
import { useAnyBoxOpen, useConfirmBox } from "../components/ConfirmBox";
import { EventDetails } from "../components/events/EventDetails";
import { SignupsSection } from "../components/events/SignupsSection";
import { ActivitySection } from "../components/events/ActivitySection";
import { ComingUpView } from "../components/events/ComingUpView";
import { HistoryView } from "../components/events/HistoryView";
import { EventLoot } from "../components/events/EventLoot";
import { RoleSwitches } from "../components/events/RoleSwitches";
import { EventBoard, pickedPart } from "../components/events/EventBoard";
import { Assignments } from "../components/events/Assignments";
import { BoardPostButton, PostRosterButton } from "../components/events/BoardPost";
import { useAfterDrag } from "../components/board/shared";
import { useRescheduleBox } from "../components/events/RescheduleBox";
import { useLockBox } from "../components/events/LockBox";
import { boxOf, EventHead } from "../components/events/shared";
import { EventMore } from "../components/events/EventMore";
import { EventTabs } from "../components/events/BotActivity";
import { guardNav } from "../components/LeaveGuard";
import { TimesPane } from "../components/times/TimesPane";
import type { NightSheet } from "../components/board/types";
import { useLive } from "../hooks/useLive";
import { usePoll } from "../hooks/usePoll";
import css from "./listpage.module.css";

const PAGE = 20;  // history rows per page (event_view.HISTORY_PAGE)
const comingId = (sid: string, occ: string) => `coming:${sid}:${occ}`;
const timesId = (key: string) => `times:${key}`;
const comingTo = (sid: string, occ: string) => `/events/coming/${encodeURIComponent(sid)}/${encodeURIComponent(occ)}`;

/** History's items: the closed events, and the confirmed or cancelled choices of times among them by start, newest first
 *  (a choice older than the last event shown waits for Show older). */
function history(list: EventList, past: PastTimesRow[]) {
  const t = (iso: string) => new Date(iso).getTime();
  const last = list.history.length ? t(list.history[list.history.length - 1].at) : -Infinity;
  const rows = [
    ...list.history.map((r) => ({ at: t(r.at), item: { id: r.key, title: r.title, subtitle: r.subtitle, struck: r.state === "cancelled", to: `/events/${encodeURIComponent(r.key)}` } })),
    ...past.filter((p) => !list.history_more || t(p.at) >= last)
      .map((p) => ({ at: t(p.at), item: { id: timesId(p.key), title: p.title, subtitle: p.subtitle, struck: p.state === "cancelled", to: `/events/times/${encodeURIComponent(p.key)}` } })),
  ];
  return rows.sort((a, b) => b.at - a.at).map((r) => r.item);
}

/** The Events page (design §7a, Main.dc.html): the list — Open · Coming up · History (Show older pages history) — beside
 *  one event in sections. `/events` = the first open event on a desktop (else the first coming-up night), the list alone
 *  on a phone; `/events/<key>` one event; `/events/coming/<schedule>/<night>` a schedule's night with no sheet yet.
 *  Every word and every box is the server's (/api/event-list, /api/event/…); the page lives on run: / member / config and
 *  a reload keeps the list's scroll, the selection and any box that is open. */
export function EventsPage({ meta }: { meta: Meta }) {
  const { key, sid, occurrence, tkey } = useParams();
  const phone = useMediaQuery("(max-width: 48em)");
  const [list, setList] = useState<EventList | null>(null);
  const [times, setTimes] = useState<TimesRow[]>([]);
  const [past, setPast] = useState<PastTimesRow[]>([]);  // confirmed and cancelled choices of times: History
  const [pages, setPages] = useState(1);
  const [tick, setTick] = useState(0);
  const [failed, setFailed] = useState(false);  // the first load failed: say so (never "Loading…" until the next refresh)
  const loadList = async (n: number) => {
    try {
      const [all, choices] = await Promise.all([
        Promise.all(Array.from({ length: n }, (_, i) => api.get<EventList>(`/api/event-list?history_offset=${i * PAGE}`))),
        api.get<{ rows: TimesRow[]; past?: PastTimesRow[] }>("/api/times").catch(() => ({ rows: [] as TimesRow[], past: [] as PastTimesRow[] })),
      ]);
      setTimes(choices.rows);
      setPast(choices.past || []);
      setList({ ...all[0], history: all.flatMap((x) => x.history), history_more: all[all.length - 1].history_more });
      setFailed(false);
    } catch (e) {
      setFailed(true);
      throw e;
    }
  };
  const pagesRef = useRef(pages);
  pagesRef.current = pages;
  const load = () => { loadList(pagesRef.current).catch(fail); setTick((t) => t + 1); };
  useEffect(() => { loadList(1).catch(fail); }, []);
  useLive(load, ["run:", "member", "config"]);
  usePoll(load);
  if (!list) return <Text c="dimmed">{failed ? meta.page_words.events_failed : "Loading…"}</Text>;

  const groups: ListGroup[] = [
    { label: "Open", items: [
      ...times.map((t) => ({ id: timesId(t.key), title: t.title, subtitle: t.subtitle, to: `/events/times/${encodeURIComponent(t.key)}` })),
      ...list.open.map((r) => ({ id: r.key, title: r.title, subtitle: r.subtitle, to: `/events/${encodeURIComponent(r.key)}` })),
    ] },
    { label: "Coming up", items: list.coming.map((c) => ({ id: comingId(c.schedule, c.occurrence), title: c.title, subtitle: c.subtitle, to: comingTo(c.schedule, c.occurrence) })) },
    { label: "History", items: history(list, past), quiet: true },
  ];
  // the detail: the route's, else (desktop) the first open event, else the first coming-up night
  const pick = tkey ? { tkey } : key ? { key } : sid && occurrence ? { sid, occurrence } : phone ? null
    : list.open[0] ? { key: list.open[0].key } : list.coming[0] ? { sid: list.coming[0].schedule, occurrence: list.coming[0].occurrence } : null;
  const selected = !pick ? null : "tkey" in pick ? timesId(pick.tkey!) : "key" in pick ? pick.key! : comingId(pick.sid!, pick.occurrence!);
  const more = list.history_more ? (
    <Button variant="subtle" size="sm" mt={4} onClick={() => { const n = pages + 1; setPages(n); loadList(n).catch(fail); }}>Show older</Button>
  ) : null;
  return (
    <ListPage title="Events" selected={selected} back="/events" groups={groups} more={more} intro={list.tz_words}
      action={<Group gap="xs"><Button component={Link} to="/events/new">New event</Button><Button component={Link} to="/events/times/new" variant="default">Choice of times</Button></Group>}
      empty={<Text size="sm" c="dimmed">{meta.page_words.events_empty}</Text>}>
      {pick && "tkey" in pick && <TimesPane key={pick.tkey} tkey={pick.tkey!} meta={meta} tick={tick} onChanged={load} />}
      {pick && "key" in pick && <EventPane key={pick.key} evKey={pick.key!} meta={meta} tick={tick} onChanged={load} />}
      {pick && "sid" in pick && <ComingUpView key={selected!} sid={pick.sid!} occurrence={pick.occurrence!} tick={tick} onChanged={load} />}
    </ListPage>
  );
}

/** One event by its key: open or locked → its sections and actions; finished or cancelled → HistoryView. A key of a
 *  later raid answers as its event: the address becomes the event's own. A reload keeps what is drawn; the latest GET
 *  wins (a slow earlier answer never overwrites a newer one, even one held back by a drag). While a box is open the
 *  live view stays mounted with its last answer, so an event that ended underneath never takes the box away: the box's
 *  own refresh brings the server's refusal, and History follows once it is closed. */
function EventPane({ evKey, meta, tick, onChanged }: { evKey: string; meta: Meta; tick: number; onChanged: () => void }) {
  const navigate = useNavigate();
  const [ev, setEv] = useState<EventView | null>(null);
  const [gone, setGone] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);  // the GET failed and nothing is drawn yet: say so
  const [sentAt, setSentAt] = useState(0);  // when the GET behind `ev` was sent: the board's own move answer outranks older reads
  const seq = useRef(0);
  const lastLive = useRef<EventView | null>(null);
  const held = useAnyBoxOpen();
  const afterDrag = useAfterDrag();  // one pending answer while a drag is on: the newest is drawn after the drop
  useEffect(() => {
    const n = ++seq.current;
    const at = performance.now();
    api.get<EventView>(`/api/event/${encodeURIComponent(evKey)}`).then((v) => afterDrag(() => {  // never redrawn under a drag
      if (n !== seq.current) return;  // a newer GET was sent meanwhile: its answer is the one drawn
      setEv(v); setSentAt(at); setGone(null); setFailed(false);
      if (v.key !== evKey) navigate(`/events/${encodeURIComponent(v.key)}${window.location.hash}`, { replace: true });  // the tab's hash stays
    })).catch((e) => {
      if (n !== seq.current) return;
      if (e instanceof ApiError && e.status === 404) setGone((e.body as { error?: string } | undefined)?.error || e.message);
      else { setFailed(true); fail(e); }
    });
  }, [evKey, tick]);  // eslint-disable-line react-hooks/exhaustive-deps
  const closed = !!ev && (ev.state === "done" || ev.state === "cancelled");
  if (ev && !closed) lastLive.current = ev;
  if (held && lastLive.current && (gone || closed)) return <LiveEvent ev={lastLive.current} meta={meta} onChanged={onChanged} sentAt={sentAt} />;
  if (gone) return <Text c="dimmed">{gone}</Text>;
  if (!ev) return <Text c="dimmed">{failed ? meta.page_words.event_failed : "Loading…"}</Text>;
  if (closed) return <HistoryView ev={ev} meta={meta} onChanged={onChanged} />;
  return <LiveEvent ev={ev} meta={meta} onChanged={onChanged} sentAt={sentAt} />;
}

/** An open or locked event (Main.dc.html): the header (Reschedule, Lock now), Details, Signups, then Activity with the
 *  quiet Cancel event at its right. Lock now and Cancel event print the server's box; the press sends the fp of the box
 *  on screen as `seen`, so a box whose facts changed comes back fresh (409) and waits again. */
function LiveEvent({ ev, meta, onChanged, sentAt }: { ev: EventView; meta: Meta; onChanged: () => void; sentAt: number }) {
  const [ask, dialog] = useConfirmBox(["run:", "member"]);
  const [reschedule, rescheduleDialog] = useRescheduleBox(ev, onChanged);
  const [lockBox, lockDialog] = useLockBox(meta, onChanged);  // the sheet card's lock box too: one component, with the choice
  const [raid, setRaid] = useState<string | null>(null);  // the Board's raid switch: the Assignments below show the same raid
  const run = `/api/run/${encodeURIComponent(ev.key)}`;

  /** The box for `verb` asked again (its `preview`): the open box's live refresh. A refusal comes back as its box. */
  const fresh = (verb: "cancel") => async (): Promise<Box> => {
    try { return (await api.post<{ box: Box }>(`${run}/${verb}`, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
  };
  /** One write with the fp of the box on screen: done → the server's line; a stale or refused box → that box. */
  const press = (path: string, body: (fp: string) => object, said: { text: string }) => async (fp: string): Promise<Box | null> => {
    try { said.text = (await api.post<{ message: string }>(path, body(fp))).message; return null; }
    catch (e) { const b = boxOf(e); if (b) return b; throw e; }
  };

  function lock() {
    if (ev.boxes.lock) lockBox(ev.key, { box: ev.boxes.lock });
  }
  async function cancel() {
    if (!ev.boxes.cancel) return;
    const said = { text: "" };
    if (await ask({ box: ev.boxes.cancel, refresh: fresh("cancel"), act: press(`${run}/cancel`, (fp) => ({ seen: fp, notify: false }), said) })) {
      if (said.text) ok(said.text);  // no line: the event was already cancelled (`done`), the page reloads
      onChanged();
    }
  }

  return (
    <section className={css.view} aria-label={ev.title}>
      <EventHead title={ev.title} chip={ev.chip} open={ev.state === "open"} tag={ev.test_chip}>
        <Group gap="xs" wrap="wrap">
          {ev.actions.reschedule && ev.boxes.reschedule && <Button variant="default" onClick={reschedule}>Reschedule</Button>}
          {/* Edit lineup: the builder with the first raid fixed (LineupPage mode="edit-lineup"); gone once the roster locks */}
          {ev.actions.edit_lineup && <Button variant="default" onClick={() => guardNav(`/events/${encodeURIComponent(ev.key)}/lineup`)}>Edit lineup</Button>}
          {/* Edit event (the third action): every setting of this event alone (components/events/EditEvent); after the lock only what still applies */}
          {ev.actions.edit && <Button variant="default" onClick={() => guardNav(`/events/${encodeURIComponent(ev.key)}/edit`)}>Edit event</Button>}
          {ev.actions.lock && ev.boxes.lock && <Button onClick={lock}>Lock now</Button>}
          {ev.raid_team && ev.state === "open" && ev.board_post && <PostRosterButton ev={ev} onChanged={onChanged} />}
          <EventMore ev={ev} meta={meta} onChanged={onChanged} />
        </Group>
      </EventHead>
      {/* a scheduled lock that failed (the run stays open and retries): the server's sentence, per raid */}
      {ev.parts.map((p) => (p.sheet as unknown as NightSheet | null)?.lock_error ? (
        <div key={p.key} className={css.sect}><Alert color="red" variant="light" p="xs"><Text size="sm">{(p.sheet as unknown as NightSheet).lock_error}</Text></Alert></div>
      ) : null)}
      {/* two top tabs (design 2026-11-28-event-activity-tab): Event — every section below, untouched — and Bot activity */}
      <EventTabs ev={ev} meta={meta} onChanged={onChanged}>
        <EventDetails details={ev.details} />
        <SignupsSection ev={ev} meta={meta} onDone={onChanged} />
        <RoleSwitches meta={meta} view={ev} onReload={onChanged} />
        <EventBoard meta={meta} view={ev} onReload={onChanged} sentAt={sentAt} pick={raid} onPick={setRaid} />
        {/* Assignments (spec 2026-12-02 §5): between the Board and Post board, the raid the Board's switch picked */}
        <Assignments meta={meta} part={pickedPart(ev, raid)} onReload={onChanged} />
        {/* Post board (design 2026-11-27-post-board): under the board, the server's word and box */}
        <BoardPostButton ev={ev} onChanged={onChanged} />
        {/* Loot (design §5.72): a locked event's RC paste — the night can be logged before the bot closes the event */}
        {ev.state === "locked" && <EventLoot ev={ev} meta={meta} />}
        <ActivitySection activity={ev.activity}
          action={ev.actions.cancel && ev.boxes.cancel ? <Button variant="subtle" color="gray" size="xs" onClick={cancel}>Cancel event</Button> : undefined} />
      </EventTabs>
      {dialog}
      {rescheduleDialog}
      {lockDialog}
    </section>
  );
}
