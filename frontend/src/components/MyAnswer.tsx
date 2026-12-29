import { useState } from "react";
import { Anchor, Badge, Box, Button, Group, Select, Stack, Text } from "@mantine/core";
import { Link } from "react-router-dom";
import { api, type Meta, type MySheet } from "../api";
import type { ConfirmOpts, ConfirmResult } from "./ConfirmModal";
import { guardClick } from "./LeaveGuard";
import { fail, ok } from "./Page";
import css from "../pages/me.module.css";

/** One live sheet, answerable here (design B1) — the Me page's My sheets row and the members' event page's Your answer
 *  (`link` makes the raid line a link to that event's page): Join · Bench · No thanks while the sheet is open (the current answer filled), a
 *  character select when you have more than one (`dated` = a row of the Me page's list by date: the date in its own column), and — on a locked run you joined or are rostered on — "Can't make it…" with an
 *  optional note for the officers. Rendered from the server's state only: every button is disabled while a press is in flight,
 *  nothing flips before the reply, the reply's receipt is the toast and the page reloads (two devices: the last press wins). An
 *  ad hoc run you joined asks once before a change away from Join (the queue). Under it what you keep up there (`jobs`), joined by " · ". */
export function MyAnswer({ s, characters, meta, ask, onDone, flash, link, dated }: {
  s: MySheet; characters: { label: string; is_main: boolean }[]; meta: Meta; ask: (o: ConfirmOpts) => Promise<ConfirmResult>; onDone: () => void; flash?: boolean; link?: boolean; dated?: boolean;
}) {
  const chars = characters;  // the active ones (planned by label), main first on the server
  const main = chars.find((c) => c.is_main) || chars[0];
  const [pick, setPick] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const character = pick || s.character || main?.label || null;
  const title = `${s.raid}${s.then ? `, then ${s.then}` : ""}${s.lead_raid ? ` · after ${s.lead_raid}` : ""}${s.kind === "adhoc" ? " · one-off" : ""}`;
  const href = `/events/${encodeURIComponent(s.key)}`;
  async function answer(status: string) {
    if (s.queue_note && status !== "in" && !(await ask({ title: `${meta.labels[status] || status} on ${s.raid}?`, message: s.queue_note, confirmLabel: meta.labels[status] || status }))) return;
    setBusy(status);
    try {
      const r = await api.post<{ message: string }>(`/api/me/run/${encodeURIComponent(s.key)}/answer`, { status, character: chars.length > 1 ? character : null });
      ok(r.message);
    } catch (e) { fail(e); } finally { setBusy(null); setPick(null); onDone(); }
  }
  async function cant() {
    const r = await ask({ title: `Can't make ${s.raid} · ${s.when}?`, message: s.cant_consequence || "",
      confirmLabel: "Can't make it", color: "red", note: { label: "Note for the officers (optional, never on the public sheet)", maxLength: 300 } });
    if (!r) return;
    setBusy("cant");
    try {
      const x = await api.post<{ message: string }>(`/api/me/run/${encodeURIComponent(s.key)}/out`, { note: typeof r === "object" ? r.note : "" });
      ok(x.message);
    } catch (e) { fail(e); } finally { setBusy(null); onDone(); }
  }
  // a Raid team event: the roster post's two buttons, here (the server says which one does something now)
  async function team(yes: boolean) {
    const words = (yes ? s.team?.yes : s.team?.no) || "";
    if (!yes && s.team?.consequence && !(await ask({ title: `Can't make ${s.raid} · ${s.when}?`, message: s.team.consequence, confirmLabel: words, color: "red" }))) return;
    setBusy(yes ? "yes" : "no");
    try {
      const r = await api.post<{ message: string }>(`/api/me/run/${encodeURIComponent(s.key)}/team`, { yes });
      ok(r.message);
    } catch (e) { fail(e); } finally { setBusy(null); onDone(); }
  }
  // a follow-on (design §5.62): leave after the lead, or take it back
  async function leave() {
    const r = await ask({ title: `Leaving after ${s.lead_raid}?`, message: s.leave_consequence || "", confirmLabel: "Leaving early", color: "red",
      note: { label: "Note for the officers (optional, never on the public sheet)", maxLength: 300 } });
    if (!r) return;
    setBusy("leave");
    try { const x = await api.post<{ message: string }>(`/api/me/run/${encodeURIComponent(s.key)}/out`, { note: typeof r === "object" ? r.note : "" }); ok(x.message); }
    catch (e) { fail(e); } finally { setBusy(null); onDone(); }
  }
  async function stay() {
    setBusy("stay");
    try { const x = await api.post<{ message: string }>(`/api/me/run/${encodeURIComponent(s.key)}/stay`, {}); ok(x.message); }
    catch (e) { fail(e); } finally { setBusy(null); onDone(); }
  }
  const picked = (st: string) => s.status === st && (!pick || pick === s.character);
  const lit = flash ? { background: "var(--mantine-color-slate-7)", boxShadow: "0 0 0 2px var(--mantine-color-teal-5)" } : {};
  const under = [dated ? "" : s.when, s.state_word || "", (!dated || !s.receipt || !s.status) && s.character || "", s.regular && !s.status ? "you're a regular: answer it" : ""].filter(Boolean).join(" · ");
  const answers = (
    <Stack gap={4} style={{ minWidth: 0 }}>
      <Group justify="space-between" wrap="nowrap">
        <Box style={{ minWidth: 0 }}><Text size="sm" fw={600} truncate={!dated}>{link ? <Anchor component={Link} to={href} onClick={guardClick(href)} inherit>{title}</Anchor> : title}</Text>{under && <Text size="xs" c="dimmed">{under}</Text>}</Box>
        {/* the badge's words are the server's (rc.answer_word): "not rostered" for a joiner the lock left out, never "Join" on a locked run */}
        <Badge variant="light" tt="none" style={{ flex: "none" }} color={s.rostered ? "teal" : s.state !== "open" && s.status === "in" ? "gray" : s.status === "in" ? "teal" : s.status === "out" ? "red" : s.status === "sub" ? "yellow" : "gray"}>{s.badge || s.label || "not answered"}</Badge>
      </Group>
      {s.may_answer && (
        <Group gap={6} wrap="wrap">
          {chars.length > 1 && (
            <Select size="xs" w={150} aria-label="as which character" allowDeselect={false} value={character} disabled={busy !== null}
              data={chars.map((c) => ({ value: c.label, label: `${c.label}${c.is_main ? " (main)" : ""}` }))} onChange={(v) => setPick(v)} />
          )}
          {/* the current answer stays filled (a disabled button is drawn faint, which hid it); pressing it again does nothing */}
          {meta.statuses.map((st) => (
            <Button key={st} size="compact-sm" variant={picked(st) ? "filled" : "default"} color={st === "out" ? "red" : st === "sub" ? "yellow" : st === "maybe" ? "gray" : "teal"}
              aria-pressed={picked(st)} loading={busy === st} disabled={busy !== null} onClick={() => { if (!picked(st)) answer(st); }}>{meta.labels[st] || st}</Button>
          ))}
        </Group>
      )}
      {s.team && (s.team.yes || s.team.no) && (
        <Group gap={6} wrap="wrap">
          {s.team.yes && <Button size="compact-sm" loading={busy === "yes"} disabled={busy !== null} onClick={() => team(true)}>{s.team.yes}</Button>}
          {s.team.no && <Button size="compact-sm" variant="default" loading={busy === "no"} disabled={busy !== null} onClick={() => team(false)}>{s.team.no}</Button>}
        </Group>
      )}
      {s.may_cant && <Group gap={6}><Button size="compact-sm" variant="default" loading={busy === "cant"} disabled={busy !== null} onClick={cant}>Can't make it…</Button></Group>}
      {s.may_leave && <Group gap={6}><Button size="compact-sm" variant="default" loading={busy === "leave"} disabled={busy !== null} onClick={leave}>Leaving after {s.lead_raid}…</Button></Group>}
      {s.may_stay && <Group gap={6}><Button size="compact-sm" variant="default" loading={busy === "stay"} disabled={busy !== null} onClick={stay}>I'm staying</Button></Group>}
      {s.plays && <Text size="xs">{s.plays}</Text>}
      {!!s.jobs?.length && <Text size="xs">{s.jobs.join(" · ")}</Text>}
      {s.receipt && s.status && <Text size="xs" c="dimmed">{s.receipt}</Text>}
    </Stack>
  );
  if (dated) return (
    <div id={`run-${s.key}`} className={`${css.row} ${css.raid}`} style={{ scrollMarginTop: 72, transition: "background 1.5s, box-shadow 1.5s", ...lit }}>
      <Text size="sm">{s.when}</Text>
      {answers}
    </div>
  );
  return (
    <Box id={`run-${s.key}`} py={4} px={flash ? 6 : 0} style={{ borderBottom: "1px solid var(--mantine-color-slate-6)", scrollMarginTop: 72, borderRadius: 8, transition: "background 1.5s, box-shadow 1.5s", ...lit }}>{answers}</Box>
  );
}

