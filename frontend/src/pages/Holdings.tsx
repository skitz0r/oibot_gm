import { useEffect, useRef, useState } from "react";
import { ActionIcon, Button, Card, Checkbox, Group, Select, SimpleGrid, Stack, Table, Text, Title } from "@mantine/core";
import { IconChevronDown, IconChevronRight } from "@tabler/icons-react";
import { api, ApiError, type HoldGain, type HoldLine, type Holdings, type Meta } from "../api";
import { useConfirm } from "../components/ConfirmModal";
import { ItemName } from "../components/ItemName";
import { fail, ok } from "../components/Page";
import type { HoldingsBody } from "../tsm/tsmFile";
import type { TsmAsk, TsmReply } from "../tsm/tsmWorker";
import { filePicker, fileOf, forget, keep, recall, type DropItem, type ReadHandle } from "../tsm/remembered";
import css from "./prices.module.css";

const ROUTE = "/api/prices/holdings";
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
 *  file in the browser: its text goes to tsm/tsmWorker.ts, which hands back the numbers-only body (or the worlds to pick
 *  from, or NOT_TSM); the worker is terminated once it answers and the body is posted. Where the browser keeps file
 *  handles, Remember this file on this computer keeps one (tsm/remembered.ts) and the button re-reads it. Remove my
 *  holdings confirms with the server's sentences. A hook, so the Prices page puts `right` beside its title and `view`
 *  under it; nothing loads until the view is `active`; `reload` = the page's live reload (a new price table). `changed` =
 *  the watch list reloads (its rows carry `hold`). */
export function useHoldings(meta: Meta, active: boolean, changed: () => void) {
  const [h, setH] = useState<Holdings | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState("");  // a refused read, for a viewer without a record (the watch list's way)
  const [open, setOpen] = useState<number | null>(null);
  const [worlds, setWorlds] = useState<string[] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [ask, dialog] = useConfirm();
  const input = useRef<HTMLInputElement>(null);
  const worker = useRef<Worker | null>(null);
  const held = useRef<string | null>(null);  // the file's text, only while the member picks a world
  // reading it again with one press (only where the browser keeps file handles)
  const [pick] = useState(filePicker);
  const handleKey = `${meta.guild_key}:${meta.viewer.uid}`;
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

  const stop = () => {
    worker.current?.terminate();
    worker.current = null;
    held.current = null;
    setWorlds(null);
  };
  useEffect(() => stop, []);

  const talk = (m: TsmAsk) => new Promise<TsmReply>((resolve, reject) => {
    const w = worker.current ?? (worker.current = new Worker(new URL("../tsm/tsmWorker.ts", import.meta.url), { type: "module" }));
    w.onmessage = (e: MessageEvent<TsmReply>) => resolve(e.data);
    w.onerror = (e) => { e.preventDefault(); reject(new Error("")); };  // the page's own fallback sentence
    w.postMessage(m);
  });

  const send = async (body: HoldingsBody) => {
    try {
      const { message, ...d } = await api.post<Holdings & { message: string }>(ROUTE, body);
      setH(d);
      setRefusal("");
      setOpen(null);
      changed();
      ok(message);
    } catch (e) {
      if (e instanceof ApiError && e.status === 400) setRefusal(e.message);
      fail(e);
    }
  };

  /** A file's text → the worker → the body (or the worlds to pick from) → the post. */
  const readFile = async (file: File) => {
    stop();
    setBusy(true);
    try {
      const text = await file.text();
      const r = await talk({ text });
      if ("body" in r) { stop(); await send(r.body); return; }
      if (!r.read.ok) { stop(); fail(new Error(r.read.error)); return; }
      held.current = text;
      setWorlds(r.read.worlds);
    } catch (e) {
      stop();
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const pickWorld = async (world: string | null) => {
    const text = held.current;
    if (!world || text === null) return;
    held.current = null;
    setWorlds(null);
    setBusy(true);
    try {
      const r = await talk({ text, world });
      stop();
      if ("body" in r) await send(r.body);
    } catch (e) {
      stop();
      fail(e);
    } finally {
      setBusy(false);
    }
  };

  const keepHandle = (k: ReadHandle) => { setHandle(k); keep(handleKey, k); };
  const dropHandle = () => { setHandle(null); forget(handleKey); };
  /** The picker that keeps the handle (Remember ticked, where the browser has it). */
  const pickNew = async () => {
    if (!pick) return;
    const k = await pick();
    if (!k) return;
    keepHandle(k);
    const f = await fileOf(k);
    if (f) await readFile(f);
  };
  /** Read my TSM file: the kept file again where there is one (a handle that fails is forgotten and the picker opens). */
  const readPress = async () => {
    if (pick && handle) {
      const f = await fileOf(handle);
      if (f) { await readFile(f); return; }
      dropHandle();
    }
    if (pick && remember) { await pickNew(); return; }
    input.current?.click();
  };
  const onRemember = (on: boolean) => { setRemember(on); if (!on) dropHandle(); };

  const remove = async () => {
    if (!h || !(await ask({ title: "Remove my holdings?", message: h.remove_confirm.join("\n"), confirmLabel: "Remove my holdings", color: "red" }))) return;
    try {
      const { message, ...d } = await api.del<Holdings & { message: string }>(ROUTE);
      setH(d);
      setOpen(null);
      dropHandle();
      changed();
      ok(message);
    } catch (e) { fail(e); }
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (!f) return;
    const item = e.dataTransfer.items?.[0] as DropItem | undefined;
    if (pick && remember && item?.getAsFileSystemHandle) {
      item.getAsFileSystemHandle().then((k) => { if (k && k.kind === "file") keepHandle(k); }).catch(() => undefined);
    }
    readFile(f);
  };

  const fileInput = (
    <input ref={input} type="file" accept=".lua" hidden onChange={(e) => {
      const f = e.currentTarget.files?.[0];
      e.currentTarget.value = "";
      if (f) readFile(f);
    }} />
  );
  const readButton = <Button size="sm" loading={busy} onClick={readPress}>Read my TSM file</Button>;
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
        {pick && handle && <Button size="sm" variant="default" disabled={busy} onClick={pickNew}>Pick a different file</Button>}
        <Button size="sm" variant="subtle" color="gray" c="dimmed" fw={500} disabled={busy} onClick={remove}>Remove my holdings</Button>
      </Group>
      {rememberBox}
      {worldPick}
    </Stack>
  ) : null;

  const t = h?.totals;
  const view = (
    <div className={`${css.holdings} ${dragging ? css.dragging : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false); }} onDrop={onDrop}>
      {fileInput}
      {dialog}
      {h === null ? <Text size="sm" c="dimmed">Loading…</Text> : !h.has ? (
        <Card className={css.empty}>
          <Stack gap="md" align="center" ta="center">
            <Title order={2} size="h5">Your holdings</Title>
            <Text size="sm" maw={420}>{!h.registered && refusal ? refusal : h.empty}</Text>
            <Group gap="sm" justify="center">
              {readButton}
              {pick && handle && <Button size="sm" variant="default" disabled={busy} onClick={pickNew}>Pick a different file</Button>}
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
            <Table.ScrollContainer minWidth={760}>
              <Table className={css.holdTable} verticalSpacing="sm" highlightOnHover>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Item</Table.Th>
                    <Table.Th ta="right">You hold</Table.Th>
                    <Table.Th ta="right">Paid each</Table.Th>
                    <Table.Th ta="right">Price now</Table.Th>
                    <Table.Th ta="right">Worth</Table.Th>
                    <Table.Th ta="right">{h.heading}</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {h.rows.map((r) => {
                    const opened = open === r.id;
                    const flip = () => setOpen(opened ? null : r.id);
                    return [
                      <Table.Tr key={r.id} className={`${css.opens} ${opened ? css.openRow : ""}`} onClick={flip}>
                        <Table.Td>
                          <Group gap={6} wrap="nowrap">
                            <ActionIcon variant="subtle" color="gray" size="sm" aria-expanded={opened} aria-label={r.name}
                              onClick={(e) => { e.stopPropagation(); flip(); }}>
                              {opened ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
                            </ActionIcon>
                            <Text size="sm" fw={600} className={css.itemName}><ItemName id={r.id} name={r.name} /></Text>
                          </Group>
                        </Table.Td>
                        <Table.Td ta="right" className={css.num}>{count(r.qty)}</Table.Td>
                        <Table.Td ta="right" className={css.num}><Figure v={r.paid_words} /></Table.Td>
                        <Table.Td ta="right" className={css.num}><Figure v={r.low_words} dim={!r.listed} /></Table.Td>
                        <Table.Td ta="right" className={css.num}><Figure v={r.worth_words} /></Table.Td>
                        <Table.Td><Gain g={r} /></Table.Td>
                      </Table.Tr>,
                      opened && (
                        <Table.Tr key={`${r.id}-where`} className={css.openRow}>
                          <Table.Td colSpan={6}>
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
  return { right, view, reload: () => { if (active) load(); } };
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
