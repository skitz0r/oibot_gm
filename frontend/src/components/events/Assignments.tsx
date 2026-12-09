import { useRef, useState } from "react";
import { ActionIcon, Box, Button, Group, Select, Text, TextInput } from "@mantine/core";
import { IconPlus, IconX } from "@tabler/icons-react";
import { assign, type AssignChoice, type AssignView, type Meta, type PartView } from "../../api";
import { classColour } from "../../theme";
import { fail } from "../Page";
import { ViewSection } from "../Facts";
import { GameIcon } from "../Icons";
import css from "./assignments.module.css";

const FOLD = "oibot.events.assignments";  // the viewer's own fold (a per-viewer convenience: localStorage), open by default
const fill = (s: string, at: Record<string, string>) => Object.entries(at).reduce((t, [k, v]) => t.split(`{${k}}`).join(v), s);

/** A spell's or a blessing's icon (/img/icon/<art>.jpg); its generated badge (`abbr`) when the image fails. `?abbr=`
 *  gives the server's own stand-in (no CDN: a scratch server) the profile's letters too, never the file name's. */
function SpellIcon({ art, abbr, title }: { art: string; abbr: string; title?: string }) {
  const [broken, setBroken] = useState(false);
  if (!art || broken) return <span className={css.badge} title={title} aria-hidden={!title}>{abbr}</span>;
  return <img className={css.icon} src={`/img/icon/${art}.jpg?abbr=${encodeURIComponent(abbr)}`} alt={title || ""} title={title} onError={() => setBroken(true)} />;
}

/** The event card's Assignments (spec 2026-12-02 §3, §5): between the Board and Post board, open by default and folded
 *  from its heading. Inside, per roster (one block each, under the board's own roster heading when the raid has several),
 *  three full-width cards, each drawn only when it has something: Debuffs (a row per debuff — every candidate a
 *  pressable name, each lit one keeps it up (several may: Jon, 2026-12-09), a press adds them, a press on a lit one takes
 *  it from them alone — then a line per kit with a select
 *  per person), one card per group of kits (Totems: a line per person, a select per kit, the kit's short word as its
 *  empty value), Blessings (paladin × class; a cell press steps none → each choice → none, the All cell sets the row),
 *  Custom (the officer's own labels, the people on each, Add a label). No sentence anywhere: a row is its name and its
 *  people (§2 anti-goals). Each press waits for POST /api/run/{key}/assign with its block's roster, draws that roster's
 *  view from the answer and reloads the page; a refusal is the server's sentence through `fail`. */
export function Assignments({ meta, part, onReload }: { meta: Meta; part: PartView | undefined; onReload: () => void }) {
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(FOLD) !== "0"; } catch { return true; } });
  const sets = part?.assignments || [];
  if (!part || sets.length === 0) return null;
  const fold = () => setOpen((o) => { try { localStorage.setItem(FOLD, o ? "0" : "1"); } catch { /* private window: per visit */ } return !o; });
  return (
    <ViewSection title={meta.page_words.assignments.title} fold={{ open, onToggle: fold, controls: "event-assignments" }}>
      {open && (
        <div id="event-assignments" className={css.blocks}>
          {sets.map((base, r) => (
            <div key={`${part.key}:${r}`} className={css.cards}>
              {/* several rosters: each block under the roster's name, as the board names it (its role counts stay the board's).
                  r + 1 is the board's own n: web/api.py board_json sets n = i + 1 in list order, and event_view's assignments[r] is that roster. */}
              {sets.length > 1 && <Text size="sm" fw={700}>{`Roster ${r + 1}`}</Text>}
              <RosterBlock meta={meta} partKey={part.key} roster={r} base={base} onReload={onReload} />
            </div>
          ))}
        </div>
      )}
    </ViewSection>
  );
}

/** One roster's three cards. `base` = the page's view of roster `roster`; a press draws its own answer until the page's
 *  reload brings a fresh view (a new object). `busy` = every control whose POST is in flight (each disables only itself,
 *  so a second press never lands on a control still saving); `seq` = the latest press: an older answer that lands after
 *  a newer one is never drawn. */
function RosterBlock({ meta, partKey, roster, base, onReload }: { meta: Meta; partKey: string; roster: number; base: AssignView; onReload: () => void }) {
  const [answered, setAnswered] = useState<{ base: AssignView; view: AssignView } | null>(null);
  const [busy, setBusy] = useState<ReadonlySet<string>>(() => new Set());
  const seq = useRef(0);
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const [addTo, setAddTo] = useState<string | null>(null);
  const view = answered && answered.base === base ? answered.view : base;
  const w = meta.page_words.assignments;
  const colour = (cls: string) => classColour(meta, cls);

  async function press(id: string, body: { field: string; member?: string; value?: string; text?: string }): Promise<boolean> {
    const n = ++seq.current;
    setBusy((b) => new Set(b).add(id));
    try {
      const a = await assign(partKey, { roster, ...body });
      if (n === seq.current) setAnswered({ base, view: a.assignments });
      onReload();
      return true;
    } catch (e) { fail(e); return false; } finally { setBusy((b) => { const c = new Set(b); c.delete(id); return c; }); }
  }

  const next = (choices: AssignChoice[], cur: string) => {
    const i = choices.findIndex((c) => c.id === cur);
    return i < 0 ? choices[0]?.id || "" : i + 1 < choices.length ? choices[i + 1].id : "";
  };
  async function addLabel() {
    const t = text.trim();
    if (!t) return;
    if (await press("label:add", { field: "label", value: "add", text: t })) { setText(""); setAdding(false); }
  }

  const debuffs = view.rows.length > 0 || view.kits.length > 0;
  const bl = view.blessings;
  return (
    <>
      {debuffs && (
        <div className={css.card}>
          <div className={css.head}>{w.debuffs}</div>
          {view.rows.map((row) => {
            return (
              <div key={row.id} className={css.line}>
                <span className={css.name}>{row.name}</span>
                <div className={css.people}>
                  {row.who.map((p) => {
                    const id = `row:${row.id}:${p.name}`;
                    return (
                      <button key={p.name} type="button" className={css.pick} aria-pressed={p.on}
                        disabled={busy.has(id)} style={{ color: colour(p.cls) }}
                        onClick={() => { press(id, { field: `row:${row.id}`, member: p.name, ...(p.on ? { value: "off" } : {}) }); }}>
                        <SpellIcon art={p.art} abbr={p.abbr} title={p.spell} />{p.name}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
          {view.kits.map((kit) => (
            <div key={kit.id} className={css.line}>
              <span className={css.name}>{kit.name}</span>
              <div className={css.people}>
                {kit.who.map((p) => {
                  const id = `kit:${kit.id}:${p.name}`;
                  const pick = kit.choices.find((c) => c.id === p.choice);
                  return (
                    <span key={p.name} className={css.kitWho}>
                      <Box component="span" fw={600} fz="sm" style={{ color: colour(p.cls) }}>{p.name}</Box>
                      <Select size="sm" w={230} clearable allowDeselect={false} disabled={busy.has(id)} aria-label={`${p.name}, ${kit.name}`}
                        data={kit.choices.map((c) => ({ value: c.id, label: c.name }))} value={p.choice || null}
                        leftSection={pick ? <SpellIcon art={pick.art} abbr={pick.abbr} /> : undefined}
                        onChange={(v) => { if ((v || "") !== p.choice) press(id, { field: `kit:${kit.id}`, member: p.name, value: v || "" }); }} />
                    </span>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
      {(view.groups || []).map((g) => (
        <div key={g.id} className={css.card}>
          <div className={css.head}>{g.name}</div>
          {g.who.map((p) => (
            <div key={p.name} className={css.line}>
              <span className={css.name} style={{ color: colour(p.cls) }}>{p.name}</span>
              <div className={css.people}>
                {g.columns.map((col) => {
                  const id = `kit:${col.id}:${p.name}`;
                  const cur = p.picks[col.id] || "";
                  const pick = col.choices.find((c) => c.id === cur);
                  return (
                    <Select key={col.id} size="sm" w={210} clearable allowDeselect={false} disabled={busy.has(id)}
                      aria-label={`${p.name}, ${col.name}`} placeholder={col.short}
                      data={col.choices.map((c) => ({ value: c.id, label: c.name }))} value={cur || null}
                      leftSection={pick ? <SpellIcon art={pick.art} abbr={pick.abbr} /> : undefined}
                      onChange={(v) => { if ((v || "") !== cur) press(id, { field: `kit:${col.id}`, member: p.name, value: v || "" }); }} />
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      ))}
      {bl && (
        <div className={css.card}>
          <div className={css.head}>{w.blessings}</div>
          <div className={css.scroll}>
            <table className={css.grid}>
              <thead>
                <tr>
                  <th />
                  <th className={css.all} scope="col">{w.all}</th>
                  {bl.classes.map((c) => <th key={c} scope="col"><GameIcon meta={meta} kind="class" id={c} size={22} title={c} /></th>)}
                </tr>
              </thead>
              <tbody>
                {bl.rows.map((row) => {
                  const cls = view.people.find((p) => p.name === row.name)?.cls || "";
                  const cell = (field: string, where: string, cur: string, all: boolean) => {
                    const id = `bless:${row.name}:${field}`;
                    const c = bl.choices.find((x) => x.id === cur);
                    return (
                      <td key={field}>
                        <button type="button" className={css.cell} data-all={all} disabled={busy.has(id)}
                          aria-label={[row.name, where, c?.name].filter(Boolean).join(", ")}
                          onClick={() => { press(id, { field: `bless:${field}`, member: row.name, value: next(bl.choices, cur) }); }}>
                          {c && <SpellIcon art={c.art} abbr={c.abbr} title={c.name} />}
                        </button>
                      </td>
                    );
                  };
                  return (
                    <tr key={row.name}>
                      <th scope="row" className={css.who} style={{ color: colour(cls) }}>{row.name}</th>
                      {cell("*", w.all, row.all, true)}
                      {bl.classes.map((c) => cell(c, c, row.cells[c] || "", false))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <div className={css.card}>
        <div className={css.head}>{w.custom}</div>
        {view.labels.map((lb) => {
          const left = view.people.filter((p) => !lb.who.some((x) => x.name === p.name));
          const at = { label: lb.text };
          return (
            <div key={lb.text} className={css.line}>
              <span className={css.name}>{lb.text}</span>
              <div className={css.people}>
                {lb.who.map((p) => {
                  const id = `label:${lb.text}:${p.name}`;
                  return (
                    <span key={p.name} className={`${css.pick} ${css.chip}`} style={{ color: colour(p.cls) }}>
                      {p.name}
                      <ActionIcon variant="subtle" color="gray" size={36} disabled={busy.has(id)} aria-label={fill(w.remove_person, { ...at, name: p.name })}
                        onClick={() => { press(id, { field: "label", member: p.name, value: "off", text: lb.text }); }}>
                        <IconX size={14} />
                      </ActionIcon>
                    </span>
                  );
                })}
                {addTo === lb.text ? (
                  <Select size="sm" w={200} searchable autoFocus defaultDropdownOpened aria-label={fill(w.add_person, at)}
                    data={left.map((p) => p.name)} value={null} disabled={busy.has(`label:${lb.text}:+`)}
                    onDropdownClose={() => setAddTo(null)}
                    onChange={(v) => { if (v) press(`label:${lb.text}:+`, { field: "label", member: v, value: "on", text: lb.text }).then(() => setAddTo(null)); }} />
                ) : left.length > 0 && (
                  <button type="button" className={`${css.pick} ${css.add}`} aria-label={fill(w.add_person, at)} disabled={busy.has(`label:${lb.text}:+`)}
                    onClick={() => setAddTo(lb.text)}>
                    <IconPlus size={14} />
                  </button>
                )}
              </div>
              <ActionIcon variant="subtle" color="gray" size={36} disabled={busy.has(`label:${lb.text}`)} aria-label={fill(w.remove_label, at)}
                onClick={() => { press(`label:${lb.text}`, { field: "label", value: "drop", text: lb.text }); }}>
                <IconX size={16} />
              </ActionIcon>
            </div>
          );
        })}
        <div className={css.line}>
          {adding ? (
            <Group gap="xs" wrap="wrap" component="form" onSubmit={(e: React.FormEvent) => { e.preventDefault(); addLabel(); }}>
              <TextInput size="sm" w={260} maxLength={40} autoFocus aria-label={w.label_field} value={text}
                onChange={(e) => setText(e.currentTarget.value)}
                onKeyDown={(e) => { if (e.key === "Escape") { setText(""); setAdding(false); } }}
                onBlur={() => { if (!text.trim()) setAdding(false); }} />
              <Button type="submit" size="sm" variant="default" loading={busy.has("label:add")} disabled={!text.trim()}>{w.add_label}</Button>
            </Group>
          ) : (
            <Button size="sm" variant="default" onClick={() => setAdding(true)}>{w.add_label}</Button>
          )}
        </div>
      </div>
    </>
  );
}
