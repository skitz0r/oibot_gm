import { useEffect, useRef, useState, type ReactNode } from "react";
import { ActionIcon, Button, Card, Checkbox, CloseButton, Group, SegmentedControl, Select, SimpleGrid, Stack, Table, Text, TextInput, Title, UnstyledButton } from "@mantine/core";
import { IconArrowDown, IconArrowUp, IconChevronDown, IconChevronRight, IconSearch } from "@tabler/icons-react";
import { api, ApiError, type HoldGain, type HoldLine, type Holdings, type HoldingsRow, type Meta } from "../api";
import { useConfirm } from "../components/ConfirmModal";
import { ItemName } from "../components/ItemName";
import { fail, ok } from "../components/Page";
import { NOT_TSM, type HeldBy, type HoldingsBody } from "../tsm/tsmFile";
import type { TsmAsk, TsmReply } from "../tsm/tsmWorker";
import { filePicker, fileOf, forget, keep, recall, type DropItem, type ReadHandle } from "../tsm/remembered";
import css from "./prices.module.css";

const ROUTE = "/api/prices/holdings";
/** The table's columns a member can sort by; "" = the server's order (most worth first). */
type SortKey = "name" | "qty" | "paid" | "low" | "worth" | "gain";
type Sort = { key: SortKey; down: boolean } | null;
const SORT_KEPT = "oibot.holdings.sort";
const SORT_KEYS: SortKey[] = ["name", "qty", "paid", "low", "worth", "gain"];
const keptSort = (): Sort => {
  try {
    const d = JSON.parse(localStorage.getItem(SORT_KEPT) || "null");
    return d && SORT_KEYS.includes(d.key) ? { key: d.key, down: !!d.down } : null;
  } catch { return null; }
};
const LEAST_KEPT = "oibot.holdings.least";
const keptLeast = (): number => {
  try { return Math.max(0, Number(localStorage.getItem(LEAST_KEPT)) || 0); } catch { return 0; }
};
/** Which character holds each item, kept in this browser only (the names never reach the site), with the read it
 *  belongs to: shown only while the site's read is that one (a read from another browser hides it). */
const WHO_KEPT = "oibot.holdings.who.";
type Who = { read: string; who: HeldBy };
const keptWho = (key: string): Who | null => {
  try {
    const d = JSON.parse(localStorage.getItem(WHO_KEPT + key) || "null");
    return d && typeof d.read === "string" && d.who && typeof d.who === "object" ? d : null;
  } catch { return null; }
};
const keepWho = (key: string, w: Who | null) => {
  try { if (w) localStorage.setItem(WHO_KEPT + key, JSON.stringify(w)); else localStorage.removeItem(WHO_KEPT + key); } catch { /* the names just aren't kept */ }
};
/** 'Ann' for one character; 'Ann 12 · Bo 3' for several. */
const whoWords = (list: [string, number][]) => (list.length === 1 ? list[0][0] : list.map(([n, q]) => `${n} ${count(q)}`).join(" · "));
/** The Prices page's own watch list, for the table's Watch column: the ids on it and the page's Watch / Stop watching button. */
export type Watching = { mine: Set<number>; button: (r: { id: number }, on: boolean) => ReactNode };
const sortValue = (r: HoldingsRow, k: SortKey): number | string | null => (k === "name" ? r.name.toLowerCase() : k === "qty" ? r.qty : r.by[k]);
/** The rows in the chosen order: a row with no figure in that column always last, ties in the server's order. */
const sorted = (rows: HoldingsRow[], s: Sort): HoldingsRow[] => {
  if (!s) return rows;
  return rows.map((r, i) => ({ r, i, v: sortValue(r, s.key) })).sort((a, b) => {
    if (a.v === null || b.v === null) return a.v === b.v ? a.i - b.i : a.v === null ? 1 : -1;
    const c = typeof a.v === "string" ? a.v.localeCompare(b.v as string) : a.v - (b.v as number);
    return c === 0 ? a.i - b.i : s.down ? -c : c;
  }).map((x) => x.r);
};
/** A read the page stopped (Market chosen, a new read started): nothing to say. */
const STOPPED = new Error("");
const DASH = "—";  // a missing figure (the Copy rule's bare dash)
/** A whole count with thousands marks ('4,400'); money, percents and times are the server's words. */
const count = (n: number) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
/** A return's colour: gain teal, loss orange, neither plain. */
const tone = (up: boolean | null) => (up == null ? undefined : up ? "var(--mantine-color-teal-4)" : "var(--mantine-color-orange-4)");

/** A return in the server's words, '+53g 23s  +21%', or a bare dash. */
function Gain({ g, size = "sm", big = false }: { g: HoldGain; size?: string; big?: boolean }) {
  const ta = big ? "left" : "right";
  if (g.gain_words === null) return <Text size={size} fw={big ? 700 : undefined} c="dimmed" ta={ta}>{DASH}</Text>;
  return (
    <Text size={size} fw={700} ta={ta} className={big ? css.tabular : css.num} style={{ color: tone(g.up) }}>
      <span className={css.num}>{g.gain_words}</span>{g.pct_words && <>{" "}<span className={`${css.pct} ${css.num}`}>{g.pct_words}</span></>}
    </Text>
  );
}

/** The watch list's second line for an item the viewer holds (their OWN list only): You hold N · Paid each X · the
 *  return, or, with no paid figure, You hold N · Worth Y. */
export function HoldLineRow({ hold }: { hold: HoldLine }) {
  return (
    <div className={css.hold}>
      <Text size="xs"><span className={css.dim}>You hold</span> {count(hold.qty)}</Text>
      {hold.paid_words !== null ? (
        <>
          <Text size="xs"><span className={css.dim}>Paid each</span> {hold.paid_words}</Text>
          {hold.gain_words !== null && (
            <Text size="xs" fw={700} style={{ color: tone(hold.up) }}>{hold.gain_words}{hold.pct_words && <span className={css.pct}>{hold.pct_words}</span>}</Text>
          )}
        </>
      ) : hold.worth_words !== null && <Text size="xs"><span className={css.dim}>Worth</span> {hold.worth_words}</Text>}
    </div>
  );
}

/** Your holdings on the Prices page (spec 2026-12-05-holdings-design.md): the viewer's own last TSM read — four totals
 *  and a row per held item (opened in place to where it is held and what was paid) — from GET /api/prices/holdings; every
 *  figure the server's words, a bare dash where there is none. Read my TSM file (or a file dropped on the view) reads the
 *  file in the browser: the File goes to tsm/tsmWorker.ts, which reads its text there (never in the page) and hands back
 *  the numbers-only body (or the worlds to pick from, or NOT_TSM); the worker is terminated once it answers and the body
 *  is posted. A read is busy from start to end (on the remembered file: the allow prompt and the picker too); a second
 *  press or a drop meanwhile does nothing, and only a drag carrying files is taken. A crashed worker shows NOT_TSM. Choosing Market stops a read in progress
 *  (`stop`, which the page calls).
 *  Where the browser keeps file handles, Remember this file on this computer keeps one (tsm/remembered.ts) and the
 *  button re-reads it; forgetting the handle (it failed, or Remove my holdings) clears the box. Remove my holdings
 *  confirms with the server's sentences. A hook, so the Prices page puts `right` beside its title and `view`
 *  under it; nothing loads until the view is `active`; `reload` = the page's live reload (a new price table). `changed` =
 *  the watch list reloads (its rows carry `hold`). */
export function useHoldings(meta: Meta, active: boolean, changed: () => void, watch: Watching) {
  const [h, setH] = useState<Holdings | null>(null);
  const [busy, setBusy] = useState(false);
  const pressing = useRef(false);  // busy, read without waiting for a render: a second press or drop does nothing
  const [refusal, setRefusal] = useState("");  // a refused read, for a viewer without a record (the watch list's way)
  const [open, setOpen] = useState<number | null>(null);
  const [sort, setSort] = useState<Sort>(keptSort);
  const [q, setQ] = useState("");
  const [group, setGroup] = useState("all");
  const [least, setLeast] = useState(keptLeast);  // copper: rows worth less are hidden (kept in this browser)
  const chooseLeast = (v: string) => {
    const n = Number(v) || 0;
    setLeast(n);
    try { if (n) localStorage.setItem(LEAST_KEPT, String(n)); else localStorage.removeItem(LEAST_KEPT); } catch { /* the choice just isn't kept */ }
  };
  /** A press on a column: first its natural order (a name A to Z, a number largest first), then the other way, then the server's order again. */
  const sortBy = (key: SortKey) => {
    const first = key !== "name";  // down first for numbers
    const next: Sort = sort?.key !== key ? { key, down: first } : sort.down === first ? { key, down: !first } : null;
    setSort(next);
    try { if (next) localStorage.setItem(SORT_KEPT, JSON.stringify(next)); else localStorage.removeItem(SORT_KEPT); } catch { /* the choice just isn't kept */ }
  };
  const handleKey = `${meta.guild_key}:${meta.viewer.uid}`;
  const [who, setWho] = useState<Who | null>(() => keptWho(handleKey));
  const holders = (id: number) => (who && h?.has && who.read === h.read_words ? who.who[id] ?? null : null);
  const wanted = q.trim().toLowerCase();
  const matches = (r: HoldingsRow) => r.name.toLowerCase().includes(wanted) || !!holders(r.id)?.some(([n]) => n.toLowerCase().includes(wanted));
  const named = wanted && h ? h.rows.filter(matches) : h?.rows ?? [];
  const steps = h?.shown ? h.worth_steps : [];  // no worth while prices are hidden: nothing to choose by
  const floor = steps.some((s) => s.min === least) ? least : 0;
  const worthy = floor ? named.filter((r) => r.by.worth !== null && r.by.worth >= floor) : named;
  const groups = (h?.groups ?? []).filter((g) => g.id === "all" || worthy.some((r) => r.group === g.id));  // only groups the list holds
  const inGroup = groups.some((g) => g.id === group) ? group : "all";
  const listed = sorted(inGroup === "all" ? worthy : worthy.filter((r) => r.group === inGroup), sort);
  const cols = h?.shown ? 7 : 6;  // the Watch column only while prices show (a watch is refused otherwise)
  const head = (key: SortKey, label: string, right = true) => (
    <Table.Th ta={right ? "right" : undefined} aria-sort={sort?.key === key ? (sort.down ? "descending" : "ascending") : "none"}>
      <UnstyledButton className={css.sortHead} onClick={() => sortBy(key)}>
        {label}{sort?.key === key ? (sort.down ? <IconArrowDown size={12} aria-hidden /> : <IconArrowUp size={12} aria-hidden />) : null}
      </UnstyledButton>
    </Table.Th>
  );
  const [worlds, setWorlds] = useState<string[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [ask, dialog] = useConfirm();
  const input = useRef<HTMLInputElement>(null);
  const worker = useRef<Worker | null>(null);  // holds the file's text, never the page: only until it answers or the world is picked
  const waiting = useRef<((e: Error) => void) | null>(null);  // the ask in flight, failed with STOPPED when the read is stopped
  // reading it again with one press (only where the browser keeps file handles)
  const [pick] = useState(filePicker);
  const [handle, setHandle] = useState<ReadHandle | null>(null);
  const [remember, setRemember] = useState(false);

  const load = () => api.get<Holdings>(ROUTE).then(setH).catch(fail);
  useEffect(() => { if (active && h === null) load(); }, [active]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!pick) return;
    let live = true;
    recall(handleKey).then((k) => { if (live && k) { setHandle(k); setRemember(true); } });
    return () => { live = false; };
  }, [pick, handleKey]);

  /** Stop any read in progress: the worker (and the text it holds) goes, a pending world choice with it. */
  const stop = () => {
    worker.current?.terminate();
    worker.current = null;
    waiting.current?.(STOPPED);
    waiting.current = null;
    setWorlds(null);
  };
  useEffect(() => stop, []);

  const talk = (m: TsmAsk) => new Promise<TsmReply>((resolve, reject) => {
    const w = worker.current ?? (worker.current = new Worker(new URL("../tsm/tsmWorker.ts", import.meta.url), { type: "module" }));
    waiting.current = reject;
    w.onmessage = (e: MessageEvent<TsmReply>) => { waiting.current = null; resolve(e.data); };
    w.onerror = (e) => { e.preventDefault(); waiting.current = null; reject(new Error(NOT_TSM)); };  // a crashed reader: the reader's sentence
    w.postMessage(m);
  });

  /** One press, start to end (the browser's allow prompt, the picker, the read and the post): busy throughout. */
  const press = async (act: () => Promise<void>) => {
    if (pressing.current) return;
    pressing.current = true;
    setBusy(true);
    try {
      await act();
    } catch (e) {
      if (e !== STOPPED) fail(e);
    } finally {
      pressing.current = false;
      setBusy(false);
    }
  };

  const send = async (body: HoldingsBody, held: HeldBy) => {
    try {
      const { message, ...d } = await api.post<Holdings & { message: string }>(ROUTE, body);
      const w = { read: d.read_words, who: held };
      setWho(w);
      keepWho(handleKey, w);
      setH(d);
      setRefusal("");
      setOpen(null);
      changed();
      ok(message);
    } catch (e) {
      if (e instanceof ApiError && e.status === 400) setRefusal(e.message);
      else load();  // a failure after the read was kept: show what the site holds now
      fail(e);
    }
  };

  /** The file → the worker (which reads its text) → the body (or the worlds to pick from) → the post. */
  const readFile = async (file: File) => {
    stop();
    try {
      const r = await talk({ file });
      if ("body" in r) { stop(); await send(r.body, r.who); return; }
      if (!r.read.ok) { stop(); fail(new Error(r.read.error)); return; }
      setWorlds(r.read.worlds);  // the worker keeps the text until the world is picked
    } catch (e) {
      stop();
      throw e;
    }
  };
  const pickWorld = (world: string | null) => {
    if (!world || !worker.current) return;
    setWorlds(null);
    if (pressing.current) { stop(); return; }  // no worker is left holding the text with nobody to answer it
    press(async () => {
      try {
        const r = await talk({ world });
        stop();
        if ("body" in r) await send(r.body, r.who);
        else if (!r.read.ok) fail(new Error(r.read.error));
      } catch (e) {
        stop();
        throw e;
      }
    });
  };

  const keepHandle = (k: ReadHandle) => { setHandle(k); keep(handleKey, k); };
  /** Forget the kept file, and the box that kept it with it. */
  const dropHandle = () => { setHandle(null); setRemember(false); forget(handleKey); };
  /** The picker that keeps the handle (Remember ticked, where the browser has it). */
  const pickKept = async () => {
    if (!pick) return;
    const k = await pick();
    if (!k) return;
    keepHandle(k);
    const f = await fileOf(k);
    if (f) await readFile(f);
  };
  const pickNew = () => press(pickKept);
  /** Read my TSM file: the kept file again where there is one (a handle that fails is forgotten, its box cleared, and
   *  the plain picker is tried — a browser that ignores it leaves nothing busy, and the next press opens it). The plain
   *  picker opens straight from the press; the input's own change reads the file (busy from there). */
  const readPress = () => {
    if (pressing.current) return;
    if (pick && handle) {
      const kept = handle;
      press(async () => {
        const f = await fileOf(kept);
        if (f) { await readFile(f); return; }
        dropHandle();
        input.current?.click();
      });
      return;
    }
    if (pick && remember) { press(pickKept); return; }
    input.current?.click();
  };
  const onRemember = (on: boolean) => { setRemember(on); if (!on) dropHandle(); };

  const remove = async () => {
    if (!h || !(await ask({ title: "Remove my holdings?", message: h.remove_confirm.join("\n"), confirmLabel: "Remove my holdings", color: "red" }))) return;
    stop();  // a read waiting on a world choice goes with it
    try {
      const { message, ...d } = await api.del<Holdings & { message: string }>(ROUTE);
      setH(d);
      setOpen(null);
      setWho(null);
      keepWho(handleKey, null);
      dropHandle();
      changed();
      ok(message);
    } catch (e) { fail(e); load(); }  // removed or not, show what the site holds now
  };

  const carriesFiles = (e: React.DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes("Files");
  const onDragOver = (e: React.DragEvent) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    if (!pressing.current) setDragging(true);
  };
  const onDrop = (e: React.DragEvent) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    setDragging(false);
    if (pressing.current) return;
    const f = e.dataTransfer.files?.[0];
    if (!f) return;
    const item = e.dataTransfer.items?.[0] as DropItem | undefined;
    if (pick && remember && item?.getAsFileSystemHandle) {
      item.getAsFileSystemHandle().then((k) => { if (k && k.kind === "file") keepHandle(k); }).catch(() => undefined);
    }
    press(() => readFile(f));
  };

  const fileInput = (
    <input ref={input} type="file" accept=".lua" hidden onChange={(e) => {
      const f = e.currentTarget.files?.[0];
      e.currentTarget.value = "";
      if (f) press(() => readFile(f));
    }} />
  );
  const readButton = <Button size="sm" loading={busy} onClick={readPress}>Read my TSM file</Button>;
  const pickOther = pick && handle && <Button size="sm" variant="default" disabled={busy} onClick={pickNew}>Pick a different file</Button>;
  const rememberBox = pick && (
    <Checkbox size="sm" className={css.check} label="Remember this file on this computer" checked={remember} onChange={(e) => onRemember(e.currentTarget.checked)} />
  );
  const worldPick = worlds && (
    <Select size="sm" data={worlds} value={null} onChange={pickWorld} placeholder="Game world" aria-label="Game world" allowDeselect={false} w={220} />
  );

  const right = active && h?.has ? (
    <Stack gap={6} align="flex-end" className={css.holdRight}>
      <Group gap="sm" justify="flex-end">
        <Text size="sm" c="dimmed">{h.read_words}</Text>
        {readButton}
        {pickOther}
        <Button size="sm" variant="subtle" color="gray" c="dimmed" fw={500} disabled={busy} onClick={remove}>Remove my holdings</Button>
      </Group>
      {rememberBox}
      {worldPick}
    </Stack>
  ) : null;

  const t = h?.totals;
  const view = (
    <div className={`${css.holdings} ${dragging ? css.dragging : ""}`}
      onDragOver={onDragOver} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false); }} onDrop={onDrop}>
      {fileInput}
      {dialog}
      {h === null ? <Text size="sm" c="dimmed">Loading…</Text> : !h.has ? (
        <Card className={css.empty}>
          <Stack gap="md" align="center" ta="center">
            <Title order={2} size="h5">Your holdings</Title>
            <Text size="sm" maw={420}>{!h.registered && refusal ? refusal : h.empty}</Text>
            <Group gap="sm" justify="center">
              {readButton}
              {pickOther}
            </Group>
            {rememberBox}
            {worldPick}
          </Stack>
        </Card>
      ) : (
        <Stack gap="lg">
          {t && (
            <SimpleGrid cols={{ base: 2, md: 4 }} spacing="md">
              <Total label="Net worth" value={t.net_words} />
              <Total label={`Gold on ${t.characters} character${t.characters === 1 ? "" : "s"}`} value={t.gold_words} />
              <Total label="Items at today's prices" value={t.items_words} />
              <Card className={css.total} p="md">
                <Text size="xs" c="dimmed" tt="uppercase" className={css.totalLabel}>Return on what you bought</Text>
                <Gain g={t} size="xl" big />
              </Card>
            </SimpleGrid>
          )}
          <Card p={0}>
            <Group px="md" pt="sm">
              <TextInput size="xs" style={{ flex: 1 }} leftSection={<IconSearch size={14} />} placeholder="Filter this list by name" value={q}
                aria-label="Filter this list by name" onChange={(e) => setQ(e.currentTarget.value)}
                rightSection={q ? <CloseButton size="sm" aria-label="Clear the filter" onClick={() => setQ("")} /> : null} />
              {steps.length > 0 && (
                <SegmentedControl size="xs" value={String(floor)} onChange={chooseLeast} aria-label="Worth at least"
                  data={steps.map((s) => ({ value: String(s.min), label: s.label }))} />
              )}
            </Group>
            {groups.length > 2 && (
              <Group px="md" pt="xs" gap={6}>
                {groups.map((g) => (
                  <Button key={g.id} size="compact-xs" radius="xl" variant={inGroup === g.id ? "filled" : "default"}
                    aria-pressed={inGroup === g.id} onClick={() => setGroup(g.id)}>
                    {g.name} · {g.id === "all" ? worthy.length : worthy.filter((r) => r.group === g.id).length}
                  </Button>
                ))}
              </Group>
            )}
            <Table.ScrollContainer minWidth={cols === 7 ? 880 : 760}>
              <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    {head("name", "Item", false)}
                    {head("qty", "You hold")}
                    {head("paid", "Paid each")}
                    {head("low", "Price now")}
                    {head("worth", "Worth")}
                    {head("gain", h.heading)}
                    {cols === 7 && <Table.Th aria-label="Your watch list" />}
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {listed.length === 0 && (
                    <Table.Tr><Table.Td colSpan={cols}><Text size="sm" c="dimmed">{wanted && !floor && inGroup === "all"
                      ? "No item you hold matches that name. Clear the filter to see them all."
                      : "No item you hold matches these choices. Clear the filter or pick a smaller worth to see more."}</Text></Table.Td></Table.Tr>
                  )}
                  {listed.map((r) => {
                    const opened = open === r.id;
                    const by = holders(r.id);
                    const flip = () => setOpen(opened ? null : r.id);
                    return [
                      <Table.Tr key={r.id} className={`${css.opens} ${opened ? css.openRow : ""}`} onClick={flip}>
                        <Table.Td>
                          <Group gap={6} wrap="nowrap">
                            <ActionIcon variant="subtle" color="gray" size="sm" aria-expanded={opened} aria-label={r.name}
                              onClick={(e) => { e.stopPropagation(); flip(); }}>
                              {opened ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
                            </ActionIcon>
                            <div>
                              <Text size="sm" fw={600} className={css.itemName}><ItemName id={r.id} name={r.name} /></Text>
                              {by && <Text size="xs" c="dimmed" className={css.heldBy}>{whoWords(by)}</Text>}
                            </div>
                          </Group>
                        </Table.Td>
                        <Table.Td ta="right" className={css.num}>{count(r.qty)}</Table.Td>
                        <Table.Td ta="right" className={css.num}><Figure v={r.paid_words} /></Table.Td>
                        <Table.Td ta="right" className={css.num}><Figure v={r.low_words} dim={!r.listed} /></Table.Td>
                        <Table.Td ta="right" className={css.num}><Figure v={r.worth_words} /></Table.Td>
                        <Table.Td><Gain g={r} /></Table.Td>
                        {cols === 7 && (
                          <Table.Td ta="right" onClick={(e) => e.stopPropagation()}>{r.named || watch.mine.has(r.id) ? watch.button(r, watch.mine.has(r.id)) : null}</Table.Td>
                        )}
                      </Table.Tr>,
                      opened && (
                        <Table.Tr key={`${r.id}-where`} className={css.openRow}>
                          <Table.Td colSpan={cols}>
                            <Group gap="xl" className={css.where}>
                              <Pair label="Bags" value={count(r.bags)} />
                              <Pair label="Bank" value={count(r.bank)} />
                              <Pair label="Mail" value={count(r.mail)} />
                              <Pair label="On the auction house" value={count(r.auctions)} />
                              <Pair label="Bought" value={count(r.bought)} />
                              <Pair label="Paid in all" value={r.paid_total_words ?? DASH} />
                              <Pair label="Listed now" value={h.shown ? count(r.listed) : DASH} />
                            </Group>
                          </Table.Td>
                        </Table.Tr>
                      ),
                    ];
                  })}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </Card>
        </Stack>
      )}
    </div>
  );
  return { right, view, reload: () => { if (active) load(); }, stop };  // stop: the page calls it when Market is chosen
}

function Figure({ v, dim = false }: { v: string | null; dim?: boolean }) {
  return v === null ? <Text span size="sm" c="dimmed">{DASH}</Text> : <Text span size="sm" c={dim ? "dimmed" : undefined}>{v}</Text>;
}

function Total({ label, value }: { label: string; value: string | null }) {
  return (
    <Card className={css.total} p="md">
      <Text size="xs" c="dimmed" tt="uppercase" className={css.totalLabel}>{label}</Text>
      <Text size="xl" fw={700} c={value === null ? "dimmed" : undefined} className={css.tabular}>{value ?? DASH}</Text>
    </Card>
  );
}

function Pair({ label, value }: { label: string; value: string }) {
  return <Text size="sm"><span className={css.dim}>{label}</span> {value}</Text>;
}
