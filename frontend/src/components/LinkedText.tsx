import { Anchor } from "@mantine/core";
import { Fragment } from "react";
import { Link } from "react-router-dom";
import { guildQuery, type TextLink } from "../api";
import { guardClick } from "./LeaveGuard";

/** A server sentence with the names of other events or schedules in it as links (consequences.links_json: each
 *  `text` once, to its page). On a page a link goes through the leave guard; inside a confirm box (`newTab`) it opens
 *  in a new tab so the box stays. Words the sentence doesn't hold are skipped. */
export function LinkedText({ text, links, newTab }: { text: string; links?: TextLink[]; newTab?: boolean }) {
  const parts: React.ReactNode[] = [];
  let rest = text;
  for (const l of links || []) {
    const i = rest.indexOf(l.text);
    if (i < 0) continue;
    parts.push(rest.slice(0, i));
    parts.push(newTab
      ? <Anchor key={parts.length} href={`/app${l.to}${guildQuery()}`} target="_blank" rel="noopener noreferrer" inherit>{l.text}</Anchor>
      : <Anchor key={parts.length} component={Link} to={l.to} onClick={guardClick(l.to)} inherit>{l.text}</Anchor>);
    rest = rest.slice(i + l.text.length);
  }
  parts.push(rest);
  return <>{parts.map((p, i) => <Fragment key={i}>{p}</Fragment>)}</>;
}
