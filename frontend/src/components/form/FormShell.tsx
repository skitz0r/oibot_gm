import { useState } from "react";
import { Anchor, Text, Title } from "@mantine/core";
import type { PageWords } from "../../api";
import css from "./form.module.css";

/** One line of the summary: a label, its value in the server's words, a quieter second line. */
export type SummaryFact = { label: string; value: string; note?: string | null; /** what it was, struck through */ old?: string };

/** A form beside its summary: what the draft makes (`facts`), what is in the way (`notes`), then Back and the one button
 *  that saves. On a narrow screen the summary follows the form and the buttons stay in view with `next`, the next start. */
export function FormShell({ title, facts, notes, next, children, buttons }: {
  title: string; facts: SummaryFact[]; notes?: React.ReactNode; next?: string | null; children: React.ReactNode; buttons: React.ReactNode;
}) {
  return (
    <div className={css.cols}>
      {children}
      <aside className={css.side} aria-label={title}>
        {facts.length > 0 && (
          <div className={css.sum}>
            <Title order={2} className={css.sideTitle} style={{ color: "var(--mantine-color-slate-7)", fontSize: 20 }}>{title}</Title>
            <dl className={css.facts}>
              {facts.map((f, i) => <div key={`${f.label}${i}`}><dt>{f.label}</dt><dd>{f.old && <><s>{f.old}</s> </>}{f.value}{f.note && <small>{f.note}</small>}</dd></div>)}
            </dl>
          </div>
        )}
        <div className={css.foot}>
          {notes}
          <div className={css.btns}>
            {next && <span className={css.next}><small>{title}</small>{next}</span>}
            {buttons}
          </div>
        </div>
      </aside>
    </div>
  );
}

/** A line in the way of the save: a refusal, a schedule someone else changed meanwhile. */
export function FormNote({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return <div className={css.note} role="alert"><Text size="sm">{children}</Text>{action}</div>;
}

/** A section folded to one line, its name and what it holds now, until Change opens it. */
export function FoldLine({ words, title, value, action, children }: { words: PageWords; title: string; value: string; action?: React.ReactNode; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <section className={css.fold} aria-label={title}>
      <Text fw={600}>{title}</Text>
      <Text size="sm" className={css.value}>{value}</Text>
      <Anchor component="button" type="button" underline="always" aria-expanded={open} aria-label={`${open ? words.form.done : words.form.change} ${title}`} onClick={() => setOpen(!open)}>{open ? words.form.done : words.form.change}</Anchor>
      {open && <div className={css.foldBody}>{children}{action}</div>}
    </section>
  );
}
