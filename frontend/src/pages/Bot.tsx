import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Box, Button, Group, Loader, Stack, Text, Textarea, Title } from "@mantine/core";
import { api, ApiError, type ChatRow, type Meta } from "../api";
import { DescribedView } from "../components/ReviewModal";
import { fail } from "../components/Page";
import classes from "./bot.module.css";

/** THE Bot page (design §5.51b, option A the owner picked 2026-12-17): an officer's one kept conversation with the bot.
 *  The server keeps the thread (bot_chat.py, web/api_chat.py) and the model reads earlier exchanges from it; this page
 *  only draws it. A question gets the help answer; a request to act comes back as a preview in the thread with
 *  Cancel / Apply N changes, and nothing is written before Apply. Officers only, never on the Me page (D40). */

const TIME = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", hour12: true });
const DAY = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short" });
const time12 = (iso: string) => TIME.format(new Date(iso));
const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
function dayLabel(iso: string): string {
  const d = new Date(iso), now = new Date(), y = new Date(now.getTime() - 86_400_000);
  if (dayKey(d) === dayKey(now)) return "Today";
  if (dayKey(d) === dayKey(y)) return "Yesterday";
  return DAY.format(d).replace(",", "");  // 'Wed 16 Dec'
}

function Mine({ r }: { r: ChatRow }) {
  return (
    <Stack gap={2} align="flex-end" className={classes.row}>
      <Box className={classes.me}><Text size="sm" style={{ whiteSpace: "pre-line" }}>{r.text}</Text></Box>
      <Text size="xs" c="dimmed">{time12(r.at)}</Text>
    </Stack>
  );
}

function Said({ at, children }: { at?: string; children: React.ReactNode }) {
  return (
    <Group gap="sm" align="flex-start" wrap="nowrap" className={classes.row}>
      <Box className={classes.av} aria-hidden />
      <Box className={classes.bot}>
        {children}
        {at && <Text size="xs" c="dimmed" mt={4}>{time12(at)}</Text>}
      </Box>
    </Group>
  );
}

function Preview({ r, busy, act }: { r: ChatRow; busy: string | null; act: (path: string, id: string) => void }) {
  const n = r.count ?? 0;
  return (
    <Stack gap="xs">
      {r.reply && <Text size="sm" style={{ whiteSpace: "pre-line" }}>{r.reply}</Text>}
      {(r.questions || []).map((q, i) => <Text key={i} size="sm" c="yellow">{q}</Text>)}
      {r.described ? <DescribedView d={r.described} /> : (r.describe || []).map((l, i) => <Text key={i} size="sm">• {l}</Text>)}
      {!r.described && (r.refused || []).map((x, i) => <Text key={`r${i}`} size="sm" c="red">⛔ {x}</Text>)}
      {r.state === "pending" && r.token_ok && (
        <Group justify="flex-end" gap="xs">
          <Button size="xs" variant="default" disabled={!!busy} onClick={() => act("/api/chat/cancel", r.id)}>Cancel</Button>
          <Button size="xs" color={r.warn ? "yellow" : undefined} loading={busy === r.id} disabled={!n || (!!busy && busy !== r.id)} onClick={() => act("/api/chat/apply", r.id)}>
            Apply {n} change{n === 1 ? "" : "s"}
          </Button>
        </Group>
      )}
      {r.state === "applied" && (
        <Stack gap={2}>
          {(r.applied || []).map((l, i) => <Text key={i} size="sm" className={classes.ok}>✅ {l}</Text>)}
          {(r.refused_after || []).map((l, i) => <Text key={`x${i}`} size="sm" c="red">⛔ {l}</Text>)}
          {r.applied_at && <Text size="xs" c="dimmed">Applied at {time12(r.applied_at)}.</Text>}
        </Stack>
      )}
      {r.state === "cancelled" && <Text size="xs" c="dimmed">Cancelled. Nothing was saved.</Text>}
      {r.state === "expired" && (
        <Group justify="space-between" gap="xs">
          <Text size="xs" c="dimmed">Not applied. This preview is no longer held.</Text>
          <Button size="xs" variant="default" loading={busy === r.id} disabled={!!busy && busy !== r.id} onClick={() => act("/api/chat/again", r.id)}>Preview again</Button>
        </Group>
      )}
    </Stack>
  );
}

export function BotPage({ meta: _meta }: { meta: Meta }) {
  const [rows, setRows] = useState<ChatRow[] | null>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState<string | null>(null);  // the message on its way (drawn before the answer)
  const [busy, setBusy] = useState<string | null>(null);  // the preview row an Apply / Cancel / Preview again is working on
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { api.get<{ rows: ChatRow[] }>("/api/chat").then((d) => setRows(d.rows)).catch(fail); }, []);
  useLayoutEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [rows, sending]);

  async function send() {
    const t = text.trim();
    if (!t || sending) return;
    setSending(t);
    setText("");
    try {
      const d = await api.post<{ rows: ChatRow[] }>("/api/chat", { text: t });
      setRows(d.rows);
    } catch (e) {
      setText(t);  // never lose what was typed
      fail(e);
    } finally { setSending(null); }
  }

  async function act(path: string, id: string) {
    setBusy(id);
    try {
      const d = await api.post<{ rows: ChatRow[] }>(path, { id });
      setRows(d.rows);
    } catch (e) {
      const body = e instanceof ApiError ? (e.body as { rows?: ChatRow[] } | undefined) : undefined;
      if (body?.rows) setRows(body.rows);
      fail(e);
    } finally { setBusy(null); }
  }

  let lastDay = "";
  return (
    <Box className={classes.page}>
      <Title order={1} size="h2" mb="sm">Bot</Title>
      <Box className={classes.thread}>
        {rows === null ? <Loader size="sm" /> : rows.length === 0 && !sending ? (
          <Text c="dimmed" size="sm">No messages yet. Ask the bot a question or tell it a change below.</Text>
        ) : null}
        {(rows || []).map((r) => {
          const day = dayLabel(r.at);
          const sep = day !== lastDay ? <Text key={`d${r.id}`} className={classes.day}>{day}</Text> : null;
          lastDay = day;
          return (
            <Box key={r.id}>
              {sep}
              {r.who === "me" ? <Mine r={r} /> : (
                <Said at={r.at}>
                  {r.kind === "preview" ? <Preview r={r} busy={busy} act={act} />
                    : <Text size="sm" c={r.kind === "error" ? "red" : undefined} style={{ whiteSpace: "pre-line" }}>{r.text}</Text>}
                </Said>
              )}
            </Box>
          );
        })}
        {sending && (
          <>
            <Stack gap={2} align="flex-end" className={classes.row}><Box className={classes.me}><Text size="sm" style={{ whiteSpace: "pre-line" }}>{sending}</Text></Box></Stack>
            <Said><Loader size="xs" type="dots" /></Said>
          </>
        )}
        <div ref={end} />
      </Box>
      <Group className={classes.composer} gap="xs" align="flex-end" wrap="nowrap">
        <Textarea value={text} onChange={(e) => setText(e.currentTarget.value)} placeholder="Ask or tell the bot…" aria-label="Ask or tell the bot…"
          autosize minRows={1} maxRows={6} maxLength={1500} variant="unstyled" style={{ flex: 1 }} autoFocus
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
        <Button size="sm" onClick={send} disabled={!text.trim() || !!sending}>Send</Button>
      </Group>
    </Box>
  );
}
