import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Button, CloseButton, Group, SegmentedControl, Select, Stack, Text, TextInput, Tooltip } from "@mantine/core";
import { IconSearch } from "@tabler/icons-react";
import { api, ApiError, type Meta, type PriceHistory, type PriceSearch, type PriceTable, type PriceWeekdays, type TableRow, type WatchList } from "../api";
import { itemHref } from "../components/ItemName";
import { PageTitle, fail, ok } from "../components/Page";
import { PriceStatus } from "../components/PriceStatus";
import { PriceTableView } from "../components/PriceTableView";
import { WeekdayBars } from "../components/WeekdayBars";
import { useLive } from "../hooks/useLive";
import { HoldLineRow, useHoldings } from "./Holdings";
import css from "./prices.module.css";

const PANE_KEY = "oibot.prices.pane";  // Market or Your holdings, remembered in this browser only
type Pane = "market" | "holdings";
/** What the old panes' addresses open since they became choices of the one table (the owner, 2026-12-28). */
const OLD: Record<string, { items: string; show: string }> = { "raid-mats": { items: "raid-materials", show: "all" }, weekly: { items: "all", show: "flips" } };
const CARDS = 6;  // watched items shown above the table (two on a phone)

/** The Prices page (the owner, 2026-12-28), for every member where the version has auction houses. The search comes
 *  first (GET /api/prices/search): while something is typed its rows stand in for everything below, the best match open.
 *  Then the viewer's newest watched items as cards (GET /api/prices/watching), and one table (GET /api/prices/table):
 *  WHICH items (the server's `sets`) against WHAT (its `shows`) over which window, with the raid lists' usual price by day
 *  of the week above it (GET /api/prices/weekdays). A row opens in place to the item's chart and facts (GET
 *  /api/prices/history), one at a time. Every sentence, price and time is the server's words; the page composes none. The
 *  `prices` topic (a new price table) and `member` (a watch from another tab) reload it. */
export function PricesPage({ meta }: { meta: Meta }) {
  const { pane: linked } = useParams();
  const navigate = useNavigate();
  const [pane, setPane] = useState<Pane>(() => {
    if (linked) return linked === "holdings" ? "holdings" : "market";
    try { return localStorage.getItem(PANE_KEY) === "holdings" ? "holdings" : "market"; } catch { return "market"; }
  });
  const [list, setList] = useState<WatchList | null>(null);
  const [words, setWords] = useState(meta.prices?.words || "");
  const [q, setQ] = useState("");
  const [found, setFound] = useState<PriceSearch | null>(null);
  // the table's choices: "" = the server's first list; `sort` "" = the comparison's own order
  const [ask, setAsk] = useState({ items: "", show: "all", window: "168", sort: "", down: false, limit: 25, ...(linked ? OLD[linked] : undefined) });
  const [table, setTable] = useState<PriceTable | null>(null);
  const [busy, setBusy] = useState(false);
  const [week, setWeek] = useState<{ items: string; data: PriceWeekdays } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [span, setSpan] = useState("30");
  const [hist, setHist] = useState<PriceHistory | null>(null);
  const [pressing, setPressing] = useState<Set<number>>(new Set());
  const [refusal, setRefusal] = useState("");
  const typed = q.trim();
  const now = useRef({ typed, ask, open, span });  // what the page asks for now: an answer to an older question is dropped
  now.current = { typed, ask, open, span };

  const search = (text: string, first: boolean) => api.get<PriceSearch>(`/api/prices/search?q=${encodeURIComponent(text)}`)
    .then((d) => {
      if (now.current.typed !== d.q) return;
      setFound(d);
      if (first) setOpen(d.rows[0]?.id ?? null);
    }).catch(fail);
  const loadTable = (a: typeof ask) => {
    setBusy(true);
    const { items, show, window: over, sort, down, limit } = a;
    api.get<PriceTable>(`/api/prices/table?${new URLSearchParams({ items, show, window: over, sort, down: String(down), limit: String(limit) })}`)
      .then((d) => { if (now.current.ask === a) { setTable(d); setBusy(false); } })
      .catch((e) => { if (now.current.ask === a) setBusy(false); fail(e); });
  };
  const loadHistory = (id: number, s: string) => api.get<PriceHistory>(`/api/prices/history?id=${id}&span=${encodeURIComponent(s)}`)
    .then((d) => { if (now.current.open === d.id && now.current.span === d.span) setHist(d); })
    .catch((e) => { if (e instanceof ApiError && e.status === 400) setOpen(null); else fail(e); });  // an item the bot can't name any more
  const loadList = () => api.get<WatchList>("/api/prices/watching").then((d) => { setList(d); setWords(d.words); }).catch(fail);
  const items = table?.items ?? "";  // the list the table answers for (the server's first one until the page chooses)
  const loadWeek = (which: string) => api.get<PriceWeekdays>(`/api/prices/weekdays?items=${encodeURIComponent(which)}`)
    .then((data) => setWeek({ items: which, data })).catch(fail);

  useEffect(() => { loadList(); }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadTable(ask); }, [ask]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (table?.ready) loadWeek(items); }, [items, table?.ready]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!typed) { setFound(null); setOpen(null); return; }
    const t = setTimeout(() => search(typed, true), 250);
    return () => clearTimeout(t);
  }, [typed]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setHist(null); if (open !== null) loadHistory(open, span); }, [open]);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(() => {
    loadList();
    loadTable(now.current.ask);
    if (table?.ready) loadWeek(items);
    if (now.current.typed) search(now.current.typed, false);
    if (now.current.open !== null) loadHistory(now.current.open, now.current.span);
    holdings.reload();
  }, ["prices", "member"], { every: 3000 });
  // most checks find the same prices and publish nothing: ask again a little after the next one, so "Last checked" moves
  useEffect(() => {
    if (!list?.again_in) return;
    const t = setTimeout(loadList, list.again_in * 1000);
    return () => clearTimeout(t);
  }, [list]);  // eslint-disable-line react-hooks/exhaustive-deps

  const choose = (to: Partial<typeof ask>) => { setOpen(null); setAsk({ ...ask, items, limit: 25, ...to }); };
  const changeSpan = (s: string) => { setSpan(s); if (open !== null) loadHistory(open, s); };

  /** Watch / Stop watching: the server's sentence and its list. */
  const press = async (id: number, on: boolean) => {
    setPressing((b) => new Set(b).add(id));
    try {
      const d = await api.post<{ message: string; rows: WatchList["rows"] }>("/api/prices/watch", { id, on });
      setList((l) => (l ? { ...l, rows: d.rows } : l));
      setRefusal("");
      if (items === "watching" || items === "guild") loadTable(now.current.ask);
      ok(d.message);
    } catch (e) {
      if (e instanceof ApiError && e.status === 400) setRefusal(e.message);
      fail(e);
    } finally {
      setPressing((b) => { const n = new Set(b); n.delete(id); return n; });
    }
  };
  /** Visibility, Public | Private (the owner, 2026-11-16): the member's own choice whether their items count on the guild's list. */
  const [sharing, setSharing] = useState(false);
  const share = async (on: boolean) => {
    setSharing(true);
    try {
      const d = await api.post<{ message: string; shared: boolean }>("/api/prices/watch/share", { on });
      setList((l) => (l ? { ...l, shared: d.shared } : l));
      ok(d.message);
    } catch (e) { fail(e); } finally { setSharing(false); }
  };

  const watched = list?.rows || [];
  const mine = new Set(watched.map((r) => r.id));
  const watchButton = (r: { id: number }, on: boolean) => (
    <Button size="xs" variant={on ? "light" : "subtle"} color={on ? "teal" : "gray"} loading={pressing.has(r.id)} onClick={() => press(r.id, !on)}>
      {on ? "Stop watching" : "Watch"}
    </Button>
  );
  const holdings = useHoldings(meta, pane === "holdings", () => { loadList(); }, { mine, button: watchButton });
  const choosePane = (p: string) => {
    if (p !== "holdings") holdings.stop();  // a read in progress stops, a world still to pick with it
    setPane(p as Pane);
    try { localStorage.setItem(PANE_KEY, p); } catch { /* not remembered */ }
    navigate(`/prices${p === "market" ? "" : `/${p}`}${window.location.search}`, { replace: true });
  };

  const held = new Map(watched.flatMap((r) => (r.hold ? [[r.id, r.hold] as const] : [])));
  const rowsProps = {
    open, onOpen: (id: number) => setOpen(open === id ? null : id), hist, span, onSpan: changeSpan, mine, pressing, onWatch: press, itemHref,
    under: (r: TableRow) => (items === "watching" && !typed && held.has(r.id) ? <HoldLineRow hold={held.get(r.id)!} /> : null),
  };
  const shown = list?.shown ?? !!meta.prices?.on;  // prices show (fresh or stale); else the watched items' names alone
  const usual = !table || ["all", "dropped", "rising"].includes(table.show);  // compared with a usual price: the window counts
  const groups = [...new Set((table?.sets || []).map((s) => s.group))].filter(Boolean);
  const menu = [...(table?.sets || []).filter((s) => !s.group).map((s) => ({ value: s.id, label: s.name })),
    ...groups.map((group) => ({ group, items: (table?.sets || []).filter((s) => s.group === group).map((s) => ({ value: s.id, label: s.name })) }))];

  const market = (
    <>
      <TextInput className={css.search} size="xl" value={q} onChange={(e) => setQ(e.currentTarget.value)} placeholder="Search any item" aria-label="Search any item"
        leftSection={<IconSearch size={26} stroke={2.2} />} leftSectionWidth={62}
        rightSection={q ? <CloseButton size="lg" aria-label="Clear the search" onClick={() => setQ("")} /> : null} rightSectionWidth={56} />
      {typed ? (found && (
        <div className={css.sheet}>
          {found.rows.length === 0 ? <Text px="md" py="md">{found.none_words}</Text>
            : <PriceTableView rows={found.rows} heading={table?.columns.change || ""} big {...rowsProps} />}
          {found.more && <Text c="dimmed" px="md" py="sm">{found.more}</Text>}
        </div>
      )) : (<>
        {list !== null && (
          <section>
            <Group justify="space-between" mb={8}>
              <h2 className={css.label}>Watching, against 7 day usual</h2>
              {watched.length > 0 && <button type="button" className={css.all} onClick={() => choose({ items: "watching", show: "all", sort: "" })}>All {watched.length}</button>}
            </Group>
            {watched.length === 0 ? <div className={css.sheet}><Text px="md" py="sm">{!list.registered && refusal ? refusal : list.empty}</Text></div> : (
              <div className={css.cards}>
                {watched.slice(0, CARDS).map((r) => (
                  <button key={r.id} type="button" className={css.card} onClick={() => setQ(r.name)}>
                    <span className={css.cardName}>{r.name}</span>
                    <span className={css.cardFigures}><b>{r.low_words}</b>{r.change_words && <span className={css.change} data-tone={r.tone || undefined}>{r.change_words}</span>}</span>
                  </button>
                ))}
              </div>
            )}
          </section>
        )}
        {table !== null && (
          <div className={css.sheet} aria-busy={busy}>
            <div className={css.filters}>
              <Select className={css.items} data={menu} value={table.items} allowDeselect={false} onChange={(v) => v && choose({ items: v, sort: "" })} aria-label="Items"
                maxDropdownHeight={420} />
              <Select className={css.showPick} data={table.shows.map((s) => ({ value: s.id, label: s.label }))} value={table.show} allowDeselect={false}
                onChange={(v) => v && choose({ show: v, sort: "" })} aria-label="Show" />
              <div className={css.shows} role="group" aria-label="Show">
                {table.shows.map((s) => (
                  <button key={s.id} type="button" aria-pressed={table.show === s.id} onClick={() => choose({ show: s.id, sort: "" })}>{s.label}</button>
                ))}
              </div>
              {usual && <SegmentedControl className={css.windows} value={table.window} onChange={(w) => choose({ window: w })} aria-label="Against the usual price over"
                data={table.windows.map((w) => ({ value: w.id, label: w.label }))} />}
            </div>
            {items === "watching" && list?.registered && (
              <Group px="md" py="xs" gap="sm" className={css.strip}>
                <Tooltip multiline w={240} label="Public: your items count on the guild watch list, never with your name. Private: they count for nothing there.">
                  <Text size="sm">Visibility</Text>
                </Tooltip>
                <SegmentedControl size="xs" value={(list.shared ?? true) ? "public" : "private"} disabled={sharing} aria-label="Visibility"
                  onChange={(v) => share(v === "public")} data={[{ value: "public", label: "Public" }, { value: "private", label: "Private" }]} />
              </Group>
            )}
            {week !== null && week.items === items && table.show === "all" && week.data.days.length > 0 && <WeekdayBars data={week.data} />}
            {table.since_words && <Text size="sm" c="dimmed" px="md" pt="sm">{table.since_words}</Text>}
            {table.rows.length === 0 ? (
              <Group px="md" py="md" gap="md">
                <Text>{table.none_words}</Text>
                {table.elsewhere > 0 && <Button size="xs" variant="default" onClick={() => choose({ items: "all" })}>Show {table.elsewhere} in Everything</Button>}
              </Group>
            ) : (
              <PriceTableView rows={table.rows} heading={usual ? table.columns.change : table.columns.figure} second={usual ? "" : table.columns.second} figures={!usual}
                sort={table.sort} down={table.down} onSort={(sort, down) => choose({ sort, down })} {...rowsProps} />
            )}
            {table.total > table.rows.length && (
              <Group px="md" py="sm">
                <Button variant="default" size="sm" loading={busy} onClick={() => setAsk({ ...ask, items, limit: table.rows.length + table.page })}>
                  Show more ({table.total - table.rows.length} left)
                </Button>
              </Group>
            )}
          </div>
        )}
      </>)}
    </>
  );
  /** No price table to show: the watched items' names, each with Stop watching. */
  const names = list !== null && (
    <div className={css.sheet}>
      {watched.length === 0 ? <Text px="md" py="sm">{list.empty}</Text> : watched.map((r) => (
        <Group key={r.id} px="md" py="xs" justify="space-between" className={css.strip}>
          <div><Text fw={600}>{r.name}</Text>{r.hold && <HoldLineRow hold={r.hold} />}</div>
          {watchButton(r, true)}
        </Group>
      ))}
    </div>
  );

  return (
    <Stack gap="md" className={`${css.touch} ${css.page}`}>
      <PageTitle title="Prices" right={holdings.right}
        beside={(
          <div className={css.tabs} role="group" aria-label="Prices">
            <button type="button" aria-pressed={pane === "market"} onClick={() => choosePane("market")}>Market</button>
            <button type="button" aria-pressed={pane === "holdings"} onClick={() => choosePane("holdings")}>Your holdings</button>
          </div>
        )} />
      <PriceStatus words={words} checked={list?.checked} />
      {pane === "holdings" ? holdings.view : shown ? market : names}
    </Stack>
  );
}
