import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Badge, Box, Button, Checkbox, Group, Modal, Select, Stack, Tabs, Text, UnstyledButton } from "@mantine/core";
import { IconChevronDown, IconChevronRight } from "@tabler/icons-react";
import { api, dmHold, type BotActivity, type BotActivityRow, type DmHold, type EventPerson, type EventView, type Meta } from "../../api";
import { GameIcon } from "../Icons";
import { ViewSection } from "../Facts";
import { fail, ok } from "../Page";
import { classColour } from "../../theme";
import css from "../../pages/listpage.module.css";

const HASH = "#bot-activity";
const AMBER = "var(--mantine-color-yellow-5)";
const EACH_SHOWN = 12;  // the Each person list's first people; Show N more unfolds the rest

/** The event page's two top tabs (design 2026-11-28-event-activity-tab): **Event** — the page as it was — and **Bot
 *  activity** with the count of DMs still waiting for an answer when there are any. The tab is in the URL hash
 *  (#bot-activity), so a link opens it. The tab is read from the router's location, so back / forward land on the tab
 *  their address names; a switch goes through the router's own navigate (replace, its history state kept). The Event tab
 *  stays mounted while hidden (the board is never rebuilt by a switch). The tab's rows come from GET
 *  /api/event/{key}/activity, read again whenever the event is (the page's live topics); another event's rows are
 *  cleared at once, never shown under this one. Every word is the server's (meta.page_words, the route). */
export function EventTabs({ ev, meta, onChanged, children }: { ev: EventView; meta: Meta; onChanged: () => void; children: React.ReactNode }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const tab = loc.hash === HASH ? "activity" : "event";
  const [data, setData] = useState<BotActivity | null>(null);
  const seq = useRef(0);
  useEffect(() => { setData(null); }, [ev.key]);
  useEffect(() => {
    const n = ++seq.current;
    api.get<BotActivity>(`/api/event/${encodeURIComponent(ev.key)}/activity`).then((d) => { if (n === seq.current) setData(d); }).catch(fail);
  }, [ev]);
  const pick = (v: string | null) => {
    navigate({ pathname: loc.pathname, search: loc.search, hash: v === "activity" ? HASH : "" }, { replace: true, state: loc.state });
  };
  const mine = data && data.key === ev.key ? data : null;
  const held = mine ? mine.holds.length : 0;
  const n = held || (mine ? mine.pending_count : 0);
  return (
    <Tabs value={tab} onChange={pick}>
      <Box px={20} pt={6}>
        {mine?.holds_bar && (
          <UnstyledButton onClick={() => pick("activity")} w="100%" mb={12} px={14} py={10}
            style={{ display: "flex", alignItems: "center", gap: 12, borderRadius: 8, background: "rgba(232,180,76,0.12)", border: "1px solid rgba(232,180,76,0.35)" }}>
            <Box w={9} h={9} style={{ borderRadius: "50%", background: AMBER, flex: "0 0 auto" }} />
            <Text fw={600} size="sm">{mine.holds_bar}</Text>
            {mine.holds_line && <Text size="sm" c="dimmed">{mine.holds_line}</Text>}
          </UnstyledButton>
        )}
        <Tabs.List>
          <Tabs.Tab value="event">{meta.page_words.tab_event}</Tabs.Tab>
          <Tabs.Tab value="activity" rightSection={n ? <Badge size="sm" variant="filled" color={held ? "yellow" : "teal"} circle>{n}</Badge> : undefined}>{meta.page_words.tab_bot_activity}</Tabs.Tab>
        </Tabs.List>
      </Box>
      <Tabs.Panel value="event">{children}</Tabs.Panel>
      <Tabs.Panel value="activity">
        {data && data.key === ev.key ? <BotActivityPanel data={data} meta={meta} onChanged={onChanged} /> : <div className={css.sect}><Text c="dimmed">Loading…</Text></div>}
      </Tabs.Panel>
    </Tabs>
  );
}

/** The DMs tab (the owner's pick C, 2026-12-15): what waits for an officer's OK, with Send… (the people to keep and the
 *  server's confirm words, then the press) and Don't send; the asks still waiting for an answer, with Withdraw; then
 *  each person the bot DMed about this event, every DM on a line with how it ended, filtered by person. Every label,
 *  outcome and empty state is the server's. */
function BotActivityPanel({ data, meta, onChanged }: { data: BotActivity; meta: Meta; onChanged: () => void }) {
  const [who, setWho] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [sending, setSending] = useState<DmHold | null>(null);
  const [all, setAll] = useState(false);
  const each = data.each.filter((e) => !who || e.person.uid === who);
  const shown = all || who ? each : each.slice(0, EACH_SHOWN);
  async function withdraw(r: BotActivityRow) {
    if (!r.withdraw || busy) return;
    setBusy(r.id);
    try { const res = await api.post<{ message: string }>(r.withdraw.path, { uid: r.withdraw.uid, asked_at: r.withdraw.asked_at }); if (res.message) ok(res.message); onChanged(); }
    catch (e) { fail(e); } finally { setBusy(null); }
  }
  async function decide(h: DmHold, action: "send" | "drop", ids?: string[]) {
    if (busy) return;
    setBusy(h.id);
    try { const res = await dmHold(h.key, h.id, { action, ids }); if (res.message) ok(res.message); setSending(null); onChanged(); }
    catch (e) { fail(e); } finally { setBusy(null); }
  }
  return (
    <>
      <ViewSection title={data.holds_title}>
        {data.holds.length === 0 ? <Text size="sm" c="dimmed">{data.empty_holds}</Text> : (
          <Stack gap={0}>{data.holds.map((h) => (
            <HoldRow key={h.id} h={h} meta={meta} words={data.hold_words} busy={busy === h.id} readOnly={data.read_only}
              onSend={() => setSending(h)} onDrop={() => decide(h, "drop")} />
          ))}</Stack>
        )}
      </ViewSection>
      {data.pending.length > 0 && (
        <ViewSection title={data.pending_title}>
          {data.paused.map((p) => <Text key={p} size="sm" c="orange" mb={6}>{p}</Text>)}
          <Stack gap={0}>{data.pending.map((r) => <Row key={r.id} r={r} meta={meta} busy={busy === r.id} onWithdraw={() => withdraw(r)} />)}</Stack>
        </ViewSection>
      )}
      <ViewSection title={data.each_title}>
        {data.each.length > 1 && (
          <Group mb="xs">
            <Select size="xs" w={190} aria-label={meta.page_words.filter_person} value={who ?? ""} onChange={(v) => setWho(v || null)} allowDeselect={false} searchable
              data={[{ value: "", label: data.filters.everyone }, ...data.each.map((e) => ({ value: e.person.uid, label: e.person.display_name }))]} comboboxProps={{ withinPortal: true }} />
          </Group>
        )}
        {each.length === 0 ? <Text size="sm" c="dimmed">{data.empty_each}</Text> : (
          <Stack gap={0}>{shown.map((e) => <PersonRow key={e.person.uid} e={e} meta={meta} />)}</Stack>
        )}
        {shown.length < each.length && (
          <UnstyledButton mt="xs" onClick={() => setAll(true)}><Text size="sm" c="dimmed" td="underline">{data.show_more.replace("{n}", String(each.length - shown.length))}</Text></UnstyledButton>
        )}
        {data.unrecorded && <Text size="xs" c="dimmed" mt="sm">{data.unrecorded}</Text>}
      </ViewSection>
      {sending && <SendBox h={sending} meta={meta} title={data.hold_words.choose} busy={busy === sending.id}
        onClose={() => setSending(null)} onSend={(ids) => decide(sending, "send", ids)} />}
    </>
  );
}

/** One batch waiting for the OK: its DM and since when, the first spec icons and how many people, Send… and Don't send. */
function HoldRow({ h, meta, words, busy, readOnly, onSend, onDrop }: { h: DmHold; meta: Meta; words: BotActivity["hold_words"]; busy: boolean; readOnly: boolean; onSend: () => void; onDrop: () => void }) {
  return (
    <Group py={12} gap="md" wrap="wrap" style={{ borderTop: "1px solid var(--mantine-color-slate-5)" }}>
      <Box miw={190}>
        <Text fw={700}>{h.kind_label}</Text>
        <Text size="xs" c="dimmed">{[h.where, h.since].filter(Boolean).join(" · ")}</Text>
      </Box>
      <Group gap={0} wrap="nowrap">
        {h.people.slice(0, 8).map((p) => <Box key={p.uid} mr={-4}>{p.cls ? <GameIcon meta={meta} kind="spec" id={`${p.cls}:${p.spec}`} size={22} title={`${p.character} · ${p.icon_title}`} /> : null}</Box>)}
        <Text size="sm" c="dimmed" ml={12}>{h.count_words}</Text>
      </Group>
      {!readOnly && (
        <Group gap="xs" ml="auto">
          <Button size="xs" onClick={onSend} loading={busy}>{words.send}</Button>
          <Button size="xs" variant="default" onClick={onDrop} disabled={busy}>{words.drop}</Button>
        </Group>
      )}
    </Group>
  );
}

/** Send…: everyone on the batch ticked, untick who should not get it, then the server's confirm words and Send to N. */
function SendBox({ h, meta, title, busy, onClose, onSend }: { h: DmHold; meta: Meta; title: string; busy: boolean; onClose: () => void; onSend: (ids: string[]) => void }) {
  const [kept, setKept] = useState<Set<string>>(() => new Set(h.people.map((p) => p.uid)));
  const n = kept.size;
  const said = (n === 1 ? h.confirm.one : h.confirm.many).map((x) => x.replace("{n}", String(n)));
  const toggle = (uid: string) => setKept((k) => { const c = new Set(k); if (c.has(uid)) c.delete(uid); else c.add(uid); return c; });
  return (
    <Modal opened onClose={onClose} title={`${h.kind_label} · ${title}`} centered>
      <Stack gap="md">
        <Stack gap={4} mah={320} style={{ overflowY: "auto" }}>
          {h.people.map((p) => <Checkbox key={p.uid} checked={kept.has(p.uid)} onChange={() => toggle(p.uid)} label={<Who p={p} meta={meta} />} />)}
        </Stack>
        {n > 0 && <Text size="sm" style={{ whiteSpace: "pre-line" }}>{said.join("\n")}</Text>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" size="sm" onClick={onClose}>Back</Button>
          <Button size="sm" disabled={n === 0} loading={busy} onClick={() => onSend([...kept])}>{h.send_to.replace("{n}", String(n))}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

const LINE_TONE: Record<string, string | undefined> = { yes: "teal", no: "red", waiting: "blue", closed: "dimmed", hold: "yellow" };

/** One person: the spec icon and character, then each DM on its own line — what it was, when, and how it ended. */
function PersonRow({ e, meta }: { e: BotActivity["each"][number]; meta: Meta }) {
  return (
    <Box py={10} style={{ borderTop: "1px solid var(--mantine-color-slate-5)", display: "grid", gridTemplateColumns: "minmax(140px, 200px) 1fr", gap: 12 }}>
      <Who p={e.person} meta={meta} />
      <Stack gap={4}>
        {e.lines.map((l, i) => (
          <Group key={i} gap="md" wrap="wrap">
            <Text size="sm" miw={150}>{l.kind_label}</Text>
            <Text size="sm" c="dimmed" miw={170}>{l.when}</Text>
            <Text size="sm" fw={600} c={LINE_TONE[l.tone]}>{l.answer}</Text>
          </Group>
        ))}
      </Stack>
    </Box>
  );
}

const TONE: Record<BotActivityRow["tone"], string | undefined> = { yes: "teal", no: "red", waiting: "blue", closed: undefined };

/** A person on one line: the spec icon alone (role + spec, the names in its tooltip) and the character in its class colour. */
function Who({ p, meta }: { p: EventPerson; meta: Meta }) {
  return (
    <Group gap={6} wrap="nowrap" style={{ minWidth: 0 }}>
      {p.cls && <GameIcon meta={meta} kind="spec" id={`${p.cls}:${p.spec}`} size={18} title={p.icon_title} />}
      <Text size="sm" fw={600} c={classColour(meta, p.cls)} truncate>{p.character}</Text>
    </Group>
  );
}

/** A send to many people: its sentence, unfolding to one person per line. */
function Fold({ text, people, meta, color }: { text: string; people: EventPerson[]; meta: Meta; color?: string }) {
  const [open, setOpen] = useState(false);
  if (!people.length) return <Text size="sm" c={color}>{text}</Text>;
  return (
    <Box>
      <UnstyledButton onClick={() => setOpen((o) => !o)} aria-expanded={open} style={{ display: "inline-flex", alignItems: "center", gap: 4, minHeight: 28 }}>
        {open ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}<Text size="sm" c={color}>{text}</Text>
      </UnstyledButton>
      {open && <Stack gap={2} pl={18} pb={4}>{people.map((p) => <Who key={p.uid || p.character} p={p} meta={meta} />)}</Stack>}
    </Box>
  );
}

function Row({ r, meta, busy, onWithdraw }: { r: BotActivityRow; meta: Meta; busy: boolean; onWithdraw?: () => void }) {
  return (
    <Box py={10} style={{ borderTop: "1px solid var(--mantine-color-slate-5)", minWidth: 0 }}>
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="xs">
        <Group gap={8} wrap="wrap" style={{ minWidth: 0 }}>
          {r.person && <Who p={r.person} meta={meta} />}
          <Badge variant="light" color={TONE[r.tone] || "gray"} tt="none">{r.kind_label}</Badge>
          {r.where && <Text size="xs" c="dimmed">{r.where}</Text>}
        </Group>
        {r.withdraw && onWithdraw && <Button size="compact-xs" variant="subtle" color="gray" loading={busy} onClick={onWithdraw}>{r.withdraw.label}</Button>}
      </Group>
      {r.summary && <Fold text={r.summary} people={r.people} meta={meta} />}
      {r.failed_summary && <Fold text={r.failed_summary} people={r.failed_people} meta={meta} color="orange" />}
      {r.outcome && <Text size="sm" c={TONE[r.tone]}>{r.outcome}</Text>}
      {r.detail && <Text size="xs" c="dimmed" style={{ overflowWrap: "anywhere" }}>{r.detail}</Text>}
      {r.delivery && <Text size="xs" c="orange">{r.delivery}</Text>}
      <Group gap="md" wrap="wrap" mt={2}>
        {r.times.map((t) => <Text key={t.label} size="xs" c="dimmed">{t.label} {t.when}{t.rel ? ` · ${t.rel}` : ""}</Text>)}
      </Group>
    </Box>
  );
}
