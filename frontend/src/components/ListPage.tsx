import { Anchor, Group, Text, Title } from "@mantine/core";
import { Link } from "react-router-dom";
import { guardClick } from "./LeaveGuard";
import css from "../pages/listpage.module.css";

/** `struck` = the title struck through (the Events page's cancelled events; the subtitle still says so). */
export type ListItem = { id: string; title: string; subtitle?: string; to?: string; chip?: string; struck?: boolean };
/** `quiet` = rows drawn dimmer and tighter (the Events page's History), so the live groups stand out. */
export type ListGroup = { label: string; items: ListItem[]; quiet?: boolean };

/** A list page (phase 4 — Raids, Events, Schedules; design §7a): the title with its one action, the list (≤ 290 px,
 *  grouped) beside the chosen item's detail. Below sm the list alone while nothing is chosen, else the detail under a
 *  "Back to …" link. Every pick and the Back link go through the leave guard, so a draft is never dropped unasked.
 *  A group's label is printed only when the page has more than one group: the label, its count and a rule across the list. `empty` stands in for an empty list; `more`
 *  closes the list (the Events page's Show older). `intro` = one line under the title, in the server's words (the Events
 *  page's time zone). An item without `to` has no page of its own (the members' Coming up nights): it is drawn as a plain
 *  row, never a link. `notice` = one sentence above the list (the members' page: a link to an event it doesn't list). */
export function ListPage({ title, action, groups, selected, back, children, empty, more, intro, notice }: {
  title: string; action?: React.ReactNode; groups: ListGroup[]; selected: string | null; back: string;
  children?: React.ReactNode; empty?: React.ReactNode; more?: React.ReactNode; intro?: string; notice?: React.ReactNode;
}) {
  const none = groups.every((g) => !g.items.length);
  const first = groups.find((g) => g.items.length);  // the top header: no room above it
  return (
    <div className={css.touch}>
      <Group justify="space-between" align="center" wrap="wrap" gap="sm">
        <Title order={1} size="h2">{title}</Title>
        {action}
      </Group>
      {intro && <Text size="sm" c="dimmed" mt={4}>{intro}</Text>}
      {notice && <div className={css.notice}>{notice}</div>}
      <div className={[css.split, selected !== null ? css.chosen : ""].join(" ")}>
        <nav className={css.list} aria-label={title}>
          {none ? empty : groups.map((g) => (
            <div key={g.label} style={{ display: "contents" }}>
              {groups.length > 1 && g.items.length > 0 && (
                <div className={[css.group, g === first ? css.top : ""].join(" ")}>{g.label}<span className={css.groupCount}>{g.items.length}</span></div>
              )}
              {g.items.map((it) => it.to ? (
                <a key={it.id} href={`/app${it.to}`} data-list-item
                  className={[css.item, g.quiet ? css.quiet : "", it.id === selected ? css.on : ""].join(" ")}
                  aria-current={it.id === selected ? "page" : undefined} onClick={guardClick(it.to)}>
                  <span className={[css.itemTitle, it.struck ? css.struck : ""].join(" ")}>{it.title}</span>
                  {it.subtitle}{it.chip ? ` · ${it.chip}` : ""}
                </a>
              ) : (
                <div key={it.id} className={[css.item, css.still, g.quiet ? css.quiet : ""].join(" ")}>
                  <span className={[css.itemTitle, it.struck ? css.struck : ""].join(" ")}>{it.title}</span>
                  {it.subtitle}{it.chip ? ` · ${it.chip}` : ""}
                </div>
              ))}
            </div>
          ))}
          {!none && more}
        </nav>
        <div className={css.detail}>
          {selected !== null && (
            <Anchor component={Link} to={back} className={css.back} onClick={guardClick(back)} size="sm">Back to {title}</Anchor>
          )}
          {children}
        </div>
      </div>
    </div>
  );
}
