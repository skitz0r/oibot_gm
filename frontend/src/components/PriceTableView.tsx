import type { ReactNode } from "react";
import { ActionIcon, Button, Group, Text } from "@mantine/core";
import { IconChevronDown, IconChevronRight, IconStar, IconStarFilled } from "@tabler/icons-react";
import type { PriceHistory, TableRow } from "../api";
import css from "../pages/prices.module.css";
import { PriceChart, Sparkline } from "./PriceChart";

export interface PriceTableProps {
  rows: TableRow[];
  /** the comparison's column heading and, for one that has two, the second's; `figures` = the rows' figure_words fill them
   *  (Cheap for Classic, Below vendor, Weekly flips), else the change against the usual price */
  heading: string; second?: string; figures?: boolean;
  /** the search's rows: the price is the biggest figure on the page */
  big?: boolean;
  sort?: string; down?: boolean; onSort?: (sort: string, down: boolean) => void;
  open: number | null; onOpen: (id: number) => void;
  hist: PriceHistory | null; span: string; onSpan: (span: string) => void;
  mine: Set<number>; pressing: Set<number>; onWatch: (id: number, on: boolean) => void;
  itemHref: (id: number) => string | null;
  /** a second line under the item's name */
  under?: (r: TableRow) => ReactNode;
}
const FALLS = new Set(["now", "figure", "listed"]);  // columns whose first press puts the largest first

/** The Prices page's table: an item, its price now, how that compares, its lowest price over 30 days and how many are
 *  listed; every figure and heading the server's words. A row opens under itself to the item's chart and facts. On a phone
 *  a row is the name over how many are listed, the line, and the price over the change; the star moves into the open row. */
export function PriceTableView(p: PriceTableProps) {
  const head = (key: string, label: string, right = true) => {
    const on = p.sort === key;
    return (
      <th className={right ? css.right : undefined} aria-sort={on ? (p.down ? "descending" : "ascending") : undefined}>
        {p.onSort ? (
          <button type="button" className={css.sort} data-on={on || undefined} onClick={() => p.onSort!(key, on ? !p.down : FALLS.has(key))}>
            {label}{on && <span aria-hidden>{p.down ? "↓" : "↑"}</span>}
          </button>
        ) : label}
      </th>
    );
  };
  return (
    <>
      {p.heading && <div className={css.caption}>{p.heading}{p.second ? ` · ${p.second}` : ""}</div>}
      <table className={`${css.table} ${p.big ? css.big : ""}`}>
        <thead>
          <tr>
            <th aria-label="Open" /><th aria-label="Watch" />
            {head("name", "Item", false)}{head("now", "Now")}{head(p.figures ? "figure" : "change", p.heading)}
            {p.second && <th className={css.right}>{p.second}</th>}
            <th className={css.line}>30 days</th>{head("listed", "Listed")}
          </tr>
        </thead>
        <tbody>
          {p.rows.map((r) => {
            const opened = p.open === r.id;
            const watched = p.mine.has(r.id);
            return [
              <tr key={r.id} className={css.priceRow} data-open={opened || undefined} onClick={() => p.onOpen(r.id)}>
                <td className={css.chev}>{opened ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}</td>
                <td className={css.star}>
                  <ActionIcon variant="transparent" size="md" aria-pressed={watched} aria-label={`${watched ? "Stop watching" : "Watch"} ${r.name}`} loading={p.pressing.has(r.id)}
                    onClick={(e) => { e.stopPropagation(); p.onWatch(r.id, !watched); }}>
                    {watched ? <IconStarFilled size={19} className={css.starred} /> : <IconStar size={19} />}
                  </ActionIcon>
                </td>
                <td className={css.itemCell}>
                  <button type="button" className={css.open} aria-expanded={opened} onClick={(e) => { e.stopPropagation(); p.onOpen(r.id); }}>{r.name}</button>
                  {(r.last_words || r.watchers_words) && <div className={css.under}>{r.last_words || r.watchers_words}</div>}
                  {r.listed_words && <div className={`${css.under} ${css.phone}`}>{r.listed_words} listed</div>}
                  {p.under?.(r)}
                </td>
                <td className={css.now}>{r.low_words}</td>
                <td className={css.against}>
                  {p.figures ? <b>{r.figure_words}</b> : r.change_words && <span className={css.change} data-tone={r.tone || undefined}>{r.change_words}</span>}
                </td>
                {p.second && <td className={css.second}>{r.second_words}</td>}
                <td className={css.line}>{r.spark && <Sparkline data={r.spark} label={`${r.name}: lowest price over 30 days`} />}</td>
                <td className={css.count}>{r.listed_words}</td>
              </tr>,
              opened && (
                <tr key={`${r.id}-open`} className={css.openedRow}>
                  <td colSpan={p.second ? 8 : 7}><Opened {...p} row={r} watched={watched} /></td>
                </tr>
              ),
            ];
          })}
        </tbody>
      </table>
    </>
  );
}

/** An open row: the chart, the price against each usual and the other economies, what the item goes into, what the weekly
 *  flip paid, and Watch / Stop watching. */
function Opened({ row, watched, hist, span, onSpan, pressing, onWatch, itemHref }: PriceTableProps & { row: TableRow; watched: boolean }) {
  if (hist === null || hist.id !== row.id) return <Text size="sm" c="dimmed" py="xs">Loading…</Text>;
  const href = itemHref(row.id);
  return (
    <div className={css.facts}>
      <div>
        <h3 className={css.label}>Lowest price</h3>
        <PriceChart data={hist} onSpan={onSpan} span={span} busy={span !== hist.span} />
        {hist.note_words && <Text size="sm" mt={4}>{hist.note_words}</Text>}
        {hist.uses_words && <><h3 className={css.label}>Goes into</h3><Text size="sm">{hist.uses_words}</Text></>}
      </div>
      <div>
        {hist.against.length > 0 && (
          <>
            <h3 className={css.label}>Against</h3>
            <dl className={css.againstList}>
              {hist.against.map((a) => (
                <div key={a.label}>
                  <dt>{a.label}</dt>
                  <dd>{a.words}{a.change_words && <span className={css.change} data-tone={a.tone || undefined}>{a.change_words}</span>}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
        {hist.flip && <><h3 className={css.label}>{hist.flip.label}</h3><Text size="sm">{hist.flip.words}</Text></>}
        <Group mt="md" gap="md" className={css.openActions}>
          <Button size="sm" variant="default" loading={pressing.has(row.id)} onClick={() => onWatch(row.id, !watched)}>{watched ? "Stop watching" : "Watch"}</Button>
          {href && <a href={href} target="_blank" rel="noopener noreferrer" className={css.page_link}>Item page</a>}
        </Group>
      </div>
    </div>
  );
}
