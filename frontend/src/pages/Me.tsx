import { useEffect, useMemo, useState } from "react";
import { Box, Button, Card, Group, Stack, Switch, Text, Title } from "@mantine/core";
import css from "./me.module.css";
import { api, type Me, type Meta, type MyRegular } from "../api";
import { AskCard, EarlierNotices, NoticesCard } from "../components/AskCard";
import { GameIcon } from "../components/Icons";
import { classColour } from "../theme";
import { CardHeader, fail, ok } from "../components/Page";
import { useConfirm } from "../components/ConfirmModal";
import { usePoll } from "../hooks/usePoll";
import { useLive } from "../hooks/useLive";
import { MyLootCard, WishlistCard } from "../components/loot/MyLoot";
import { LOOT_EXTRAS } from "../components/loot/shared";
import { CharacterTable } from "../components/CharacterTable";
import { CardLine } from "../components/CardLine";
import { FieldHelp } from "../components/FieldHelp";
import { MyRaids } from "../components/MyRaids";
import { AttendanceCard } from "../components/AttendanceCard";
import { MyApplication } from "../components/MyApplication";
import { MyMemories } from "../components/MyMemories";
import { MyAnswer } from "../components/MyAnswer";
import { TimesToPick } from "../components/times/TimesToPick";


/** Me: the member's own record and inbox: what waits for an answer, then raids and absences by date and the characters;
 *  loot, attendance and the lines nobody needs daily (DMs, earlier notices, the bot's memories) at the side (Jon, 2026-12-29). The Leveling guide was this page's second tab until 2026-12-16; it is a page in
 *  the rail's Tools now (pages/LevelingGuide.tsx), and an old /me?tab=guide link opens it (App.tsx MeRoute). */
export function MePage({ meta }: { meta: Meta }) {
  const [me, setMe] = useState<Me | null>(null);
  const [editing, setEditing] = useState(false);
  const [ask, confirmDialog] = useConfirm();
  const load = () => api.get<Me>("/api/me").then(setMe).catch(fail);
  useEffect(() => { load(); }, []);
  // deep link from a Discord sheet's title: /app/me#run-<key> scrolls to that run's row ONCE it has rendered (below the
  // phone header: scrollMarginTop on the row), lights the row for a moment, and drops the hash so the next reload (the
  // poll, a live event) does not jump back there
  const [flash, setFlash] = useState<string | null>(null);
  // the hash names an event with no row here (finished or cancelled): one sentence on top of My raids and absences says so
  const [over, setOver] = useState(false);
  useEffect(() => {
    if (!me || !window.location.hash.startsWith("#run-")) return;
    const key = window.location.hash.slice(5);
    const t = setTimeout(() => {
      const row = document.getElementById(`run-${key}`);
      row?.scrollIntoView({ behavior: "smooth", block: "start" });
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      if (!row) { setOver(true); return; }
      setFlash(key);
      setTimeout(() => setFlash(null), 3000);
    }, 150);
    return () => clearTimeout(t);
  }, [me]);
  usePoll(() => { if (!editing) load(); });
  useLive(() => { if (!editing) load(); }, ["run:", "member", "memory"]);

  async function stepDown(r: MyRegular) {
    if (!(await ask({ title: `Step down from ${r.label}?`, message: `You stop being one of its regulars (${r.character}): the bot no longer expects your answer or reminds you. You can still Join any of its sheets. To come back, ask an officer.`, confirmLabel: "Step down", color: "red" }))) return;
    try { const x = await api.post<{ message: string }>("/api/me/regular/remove", { series: r.series }); ok(x.message); load(); } catch (e) { fail(e); }
  }
  async function setDm(on: boolean) { try { await api.post("/api/me/dm", { on }); ok(on ? "DMs on" : "DMs off"); load(); } catch (e) { fail(e); } }
  // one line: where you stand on your next raid, else what the page is for (finding 33: no dot chain of counts)
  const summary = useMemo(() => {
    if (!me) return "";
    const sheet = me.sheets.find((s) => s.rostered) || me.sheets.find((s) => s.status === "in");
    if (sheet) return `${sheet.rostered ? "You're rostered for" : "You joined"} ${sheet.raid} on ${sheet.when}.`;
    return "Your characters, your raids and anything waiting for your answer.";
  }, [me]);

  if (!me) return <Text c="dimmed">Loading…</Text>;
  const header = (
    <Group justify="space-between" align="flex-start">
      <Box><Title order={1} size="h2">{me.display_name}</Title><Text c="dimmed" size="sm" mt={4}>{summary}</Text></Box>
    </Group>
  );
  return <Stack gap="lg">{header}{record(me)}{confirmDialog}</Stack>;

  function record(me: Me) {
    const dmHelp = (meta.dm_sentences ? (me.dm ? meta.dm_sentences.on : meta.dm_sentences.off) : me.dm_sentence) || "";
    return (
    <Stack gap="lg">
      <MyApplication application={me.application} registered={me.characters.length > 0} />
      {me.must_apply && !(me.application && me.application.state === "open") && (
        <Card withBorder>
          <Text fw={700}>New here? Apply in Discord first.</Text>
          <Text size="sm" c="dimmed" mt={4}>Press <b>Apply to Join</b> on the registration card, or use <code>/apply</code>. Once an officer accepts you, your character shows up here.</Text>
        </Card>
      )}

      {/* the inbox (design B2 / D26): every open ask wherever it waits, then the new notices — outcomes are told here, never by DM */}
      {me.asks.map((a) => <AskCard key={`${a.kind}:${a.id}`} a={a} meta={meta} onDone={load} />)}
      <NoticesCard notices={me.notices || []} onDone={load} />

      <div className={css.layout}>
        <Stack gap="lg" style={{ minWidth: 0 }}>
          {!me.must_apply && <TimesToPick />}
          <MyRaids me={me} meta={meta} onChanged={load}
            over={over && <>{meta.page_words.me_event_over}{!me.must_apply && me.characters.length > 0 ? ` ${meta.page_words.me_event_over_tail}` : ""}</>}
            row={(s) => <MyAnswer key={s.key} s={s} characters={me.characters} meta={meta} ask={ask} onDone={load} flash={flash === s.key} link dated />} />
          <CharacterTable meta={meta} me={me} onChanged={load} onEditing={setEditing} />
          {LOOT_EXTRAS && !me.must_apply && me.characters.length > 0 && <WishlistCard meta={meta} />}
        </Stack>

        <Stack gap="lg" style={{ minWidth: 0 }}>
          {!me.must_apply && <MyLootCard meta={meta} />}
          {!me.must_apply && me.characters.length > 0 && <AttendanceCard meta={meta} />}
          {(me.regulars || []).length > 0 && (
            <Card>
              <CardHeader title="My regular raids" />
              {me.regulars!.map((r) => (
                <CardLine key={r.series} title={r.label} value={
                  <Group gap={6} wrap="nowrap">
                    <GameIcon meta={meta} kind="spec" id={`${r.cls}:${r.spec}`} size={16} title={`${r.spec} · ${r.role}`} />
                    <Text size="xs" c={classColour(meta, r.cls)}>{r.character}</Text>
                  </Group>}>
                  <Button size="compact-sm" variant="default" style={{ flexShrink: 0 }} onClick={() => stepDown(r)}>Step down</Button>
                </CardLine>
              ))}
            </Card>
          )}
          <Card>
            <CardLine title={<>Direct messages <FieldHelp label="Direct messages" text={dmHelp} inline /></>} value={me.dm ? "On" : "Off"}>
              <Switch aria-label="Direct messages" checked={me.dm} onChange={(e) => setDm(e.currentTarget.checked)} />
            </CardLine>
            <EarlierNotices notices={me.notices || []} />
            {me.memory_on && <MyMemories page={me.memories || { rows: [], total: 0, more: false }} onChanged={load} />}
          </Card>
        </Stack>
      </div>
    </Stack>
    );
  }
}
