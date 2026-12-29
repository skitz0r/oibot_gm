import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ActionIcon, Anchor, Badge, Box, Button, Card, Checkbox, Collapse, Group, Menu, Stack, Tabs, Text, TextInput, Tooltip, UnstyledButton } from "@mantine/core";
import { IconCalendarOff, IconChevronDown, IconChevronRight, IconCrown, IconDotsVertical, IconHourglass, IconMessageOff, IconSearch } from "@tabler/icons-react";
import { useRefresh } from "../hooks/usePoll";
import { useDirty } from "../hooks/useDirty";
import { useLive } from "../hooks/useLive";
import { api, type Character, type MemberRow, type Members as MembersData, type Meta, type PeoplePreview, type Profession } from "../api";
import { GameIcon } from "../components/Icons";
import { PageTitle, fail, ok } from "../components/Page";
import { useConfirm } from "../components/ConfirmModal";
import { TestBench } from "../components/TestBench";
import { AbsencesModal } from "../components/AbsencesModal";
import { MemberEdit } from "../components/members/MemberEdit";
import { AddMember } from "../components/members/AddMember";
import { PickModal, type Pick } from "../components/members/PeopleDialogs";
import { ProfessionLine } from "../components/ProfessionLine";
import { ProfessionsEditor } from "../components/ProfessionsEditor";
import { ArmoryMark, EDITING_FIRST, synced, syncedSentence, useArmoryActions } from "../components/ArmoryLink";
import { ArmoryMap } from "../components/members/ArmoryMap";
import { RoleTable } from "../components/members/RoleTable";
import { MoveCharacter, type MoveTarget } from "../components/members/MoveCharacter";
import { classColour } from "../theme";
import css from "./members.module.css";

type Filter = "away" | "left" | "bare" | null;

const BADGE = new Set(["owner", "officer"]);

/** One ⋮ item: greyed with its reason under the label when it doesn't apply (design §5.58, as on the board's menus). */
function Item({ label, why, onClick, color }: { label: string; why?: string | null; onClick?: () => void; color?: string }) {
  return (
    <Menu.Item disabled={!!why} color={why ? undefined : color} onClick={why ? undefined : onClick}>
      <Text size="sm" inherit>{label}</Text>
      {why && <Text size="xs" c="dimmed">{why}</Text>}
    </Menu.Item>
  );
}

/** The Members page (officers; design §5.58): find a person, fix one thing on their record.
 *  A header of counts that are also filters and a search over member and character names (no character confirm since 2026-12-15).
 *  One row per member — characters as icon lines, the in-game rank, a standing line only when there is one — in two sections, Members then
 *  Guests, once the guild's roster is read (search and filters keep them; an empty one is left out) — with a
 *  member ⋮ (Rank…, Record an absence…, DMs, Edit characters, Remove record…) and a character ⋮ (Spec…, Extra roles…,
 *  Make main, Set name… and the armory's, Retire…, Delete…). Every press previews through POST /api/members/set (or /dm, /save) and the
 *  confirm prints ONLY the server's sentences; the page writes none. Editing is one member in place.
 *  A box on each row (and on a section's heading, for everyone in it) picks several members; the bar at the foot marks them
 *  Always a raider or takes the mark off (POST /api/members/raiders, one save for all); the ⋮ does the same for one. Not in the server,
 *  no character yet and the test bench's puppets fold at the foot. Tabs: Members · Roles (components/members/RoleTable.tsx, the same search and chips) · Test bench (absences are their own page, pages/Absences.tsx). Below the sm
 *  breakpoint every member is a card (members.module.css) and every control is 44 px. */
/** Member: a linked character is on the guild's armory roster; Guest: none is (the owner, 2026-12-14). Display only: the
 *  list's two sections (the owner, 2026-12-15), never a word on the row; null on every row before the roster is read. */
const SECTIONS: { key: "member" | "guest"; title: string }[] = [{ key: "member", title: "Members" }, { key: "guest", title: "Guests" }];

export function MembersPage({ meta }: { meta: Meta }) {
  const [data, setData] = useState<MembersData | null>(null);
  const [tab, setTab] = useState<string | null>(window.location.hash === "#test-bench" ? "test" : window.location.hash === "#roles" ? "roles" : "members");
  const [filter, setFilter] = useState<Filter>(null);
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  // Add a member (components/members/AddMember.tsx picks someone with no record): the one picked, edited above the list
  const [adding, setAdding] = useState<MemberRow | null>(null);
  const pickNewcomer = (p: { uid: string; name: string }) => {
    setTab("members");
    setAdding({ uid: p.uid, display_name: p.name, verification: "", privilege: "member", characters: [], absences: [], asks: [] });
    setEditing(p.uid);
  };
  const endAdd = () => { setAdding(null); setEditing(null); };
  useDirty("members", editing !== null);
  const [prof, setProf] = useState<{ r: MemberRow; c: Character } | null>(null);  // one character's professions edited in place (the editor registers its own useDirty)
  const profRev = useRef<string | undefined>(undefined);  // the rev the professions preview returned: the write goes with it
  const editRef = useRef<string | null>(null);
  editRef.current = editing ?? (prof ? `${prof.r.uid}:${prof.c.label}` : null);
  const [busy, setBusy] = useState<string | null>(null);
  const [absFor, setAbsFor] = useState<MemberRow | null>(null);
  const [pick, setPick] = useState<Pick | null>(null);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [picked, setPicked] = useState<Set<string>>(new Set());  // the rows ticked for the bar at the foot
  const [ask, confirmDialog] = useConfirm();
  const load = () => api.get<MembersData>("/api/members").then(setData).catch(fail);
  useEffect(() => { load(); }, []);
  useRefresh(load);
  useLive(() => { if (editRef.current === null) load(); }, ["member", "run:"]);  // never under an edit in progress
  const changed = () => { load(); };
  const armory = useArmoryActions(meta, "/api/members/armory", load);  // Set name… · Sync now · the switch · Unlink…
  const [move, setMove] = useState<MoveTarget | null>(null);

  const rows = data?.rows || [];
  useEffect(() => {  // the editor's character renamed, moved away or now kept by the armory: the editor closes with it
    if (prof === null || !data) return;
    const now = data.rows.find((r) => r.uid === prof.r.uid)?.characters.find((c) => c.label === prof.c.label);
    if (!now || synced(now)) setProf(null);
  }, [data]);  // eslint-disable-line react-hooks/exhaustive-deps
  const hasProfs = !!meta.professions?.list.length;
  const me = meta.viewer.uid;
  const own = data?.own || {};
  const counts = useMemo(() => ({
    inServer: rows.filter((r) => !r.left && !r.test).length,
    away: rows.filter((r) => r.away_now && !r.test).length,
    left: rows.filter((r) => r.left).length,
    bare: rows.filter((r) => !r.left && !r.test && !r.characters.length).length,
  }), [rows]);

  /** One press on a ⋮: the server's preview → its sentences in the confirm → the write with the rev the preview returned. */
  async function press(r: MemberRow, body: Record<string, unknown>, title: string, confirmLabel: string, color?: string) {
    setBusy(r.uid);
    try {
      const p = await api.post<PeoplePreview>("/api/members/set", { uid: r.uid, rev: r.characters_rev, ...body, preview: true });
      if (!(await ask({ title, message: p.sentences.join("\n"), confirmLabel, color }))) return;
      const x = await api.post<{ message: string }>("/api/members/set", { uid: r.uid, rev: p.rev || r.characters_rev, ...body });
      ok(x.message);
    } catch (e) { fail(e); } finally { setBusy(null); load(); }
  }
  async function setDm(r: MemberRow, on: boolean) {
    setBusy(r.uid);
    try {
      const p = await api.post<PeoplePreview>("/api/members/dm", { uid: r.uid, on, preview: true });
      if (!(await ask({ title: `Turn DMs ${on ? "on" : "off"} for ${r.display_name}?`, message: p.sentences.join("\n"), confirmLabel: on ? "Turn DMs on" : "Turn DMs off" }))) return;
      const x = await api.post<{ message: string }>("/api/members/dm", { uid: r.uid, on });
      ok(x.message);
    } catch (e) { fail(e); } finally { setBusy(null); load(); }
  }
  /** Always a raider, on or off, for one member (their ⋮) or everyone ticked (the bar). */
  async function setRaiders(rs: MemberRow[], on: boolean) {
    const who = rs.length === 1 ? rs[0].display_name : `${rs.length} members`;
    const body = { uids: rs.map((r) => r.uid), on };
    setBusy(rs.length === 1 ? rs[0].uid : "bulk");
    try {
      const p = await api.post<PeoplePreview>("/api/members/raiders", { ...body, preview: true });
      if (!(await ask({ title: `${on ? "Always count" : "Stop always counting"} ${who} as ${rs.length === 1 ? "a raider" : "raiders"}?`, message: p.sentences.join("\n"), confirmLabel: on ? "Always a raider" : "Take the mark off" }))) return;
      const x = await api.post<{ message: string }>("/api/members/raiders", body);
      ok(x.message); setPicked(new Set());
    } catch (e) { fail(e); } finally { setBusy(null); load(); }
  }
  async function removeRecord(r: MemberRow) {
    if (!r.remove_consequence) return;
    if (!(await ask({ title: `Remove ${r.display_name}'s record?`, message: r.remove_consequence, confirmLabel: "Remove record", color: "red" }))) return;
    setBusy(r.uid);
    try { const x = await api.post<{ message: string }>("/api/admin/member/remove", { uid: r.uid }); ok(x.message); } catch (e) { fail(e); } finally { setBusy(null); load(); }
  }

  /** The professions editor's save for one character: /api/members/set's preview (THE confirm words) then the write with
   *  the rev that preview returned. */
  const professionsSave = (r: MemberRow, c: Character) => async (entries: Profession[], { preview }: { preview: boolean }) => {
    const rev = preview ? r.characters_rev : profRev.current || r.characters_rev;
    const p = await api.post<PeoplePreview>("/api/members/set", { uid: r.uid, character: c.label, professions: entries, rev, preview });
    if (preview) profRev.current = p.rev;
    return p;
  };

  if (!data) return <Text c="dimmed">Loading…</Text>;

  const needle = q.trim().toLowerCase();
  const matches = (r: MemberRow) => !needle || r.display_name.toLowerCase().includes(needle) || r.characters.some((c) => c.label.toLowerCase().includes(needle)
    || (c.professions || []).some((p) => p.recipes.some((x) => x.name.toLowerCase().includes(needle))));
  const pred: Record<Exclude<Filter, null>, (r: MemberRow) => boolean> = {
    away: (r) => !!r.away_now && !r.test,
    left: (r) => !!r.left,
    bare: (r) => !r.left && !r.test && !r.characters.length,
  };
  const flat = filter !== null || !!needle;
  const shown = flat ? rows.filter((r) => matches(r) && (!filter || pred[filter](r))) : rows.filter((r) => !r.left && !r.test && r.characters.length);
  const folds = flat ? [] : [
    { key: "left", title: `Not in the Discord server · ${counts.left}`, hint: "", rows: rows.filter((r) => r.left) },
    { key: "bare", title: `No character yet · ${counts.bare}`, hint: "", rows: rows.filter(pred.bare) },
    { key: "test", title: `Test bench puppets · ${rows.filter((r) => r.test).length}`, hint: "", rows: rows.filter((r) => r.test) },
  ].filter((f) => f.rows.length);
  const known = shown.some((r) => r.standing);
  const sections = known
    ? [...SECTIONS.map((x) => ({ ...x, rows: shown.filter((r) => r.standing === x.key) })),
       { key: "test", title: "Test bench puppets", rows: shown.filter((r) => !r.standing) }].filter((x) => x.rows.length)
    : [{ key: "all", title: null, rows: shown }];
  const standing = (r: MemberRow) => !!(r.away || r.asks.length || r.test || r.dm === false);
  const withStanding = [...shown, ...folds.flatMap((f) => f.rows)].some(standing);
  // Always a raider matters once the guild's in-game ranks decide; a pug, a puppet, a row with no character and your own (the owner aside) have no box
  const pickable = (r: MemberRow) => !!data.guild_ranks && !r.test && !!r.characters.length && r.rank !== "pug" && !(r.uid === me && own.rank);
  const chosen = [...shown, ...folds.filter((f) => open[f.key]).flatMap((f) => f.rows)].filter((r) => picked.has(r.uid) && pickable(r));  // never a row off the screen
  const tick = (rs: MemberRow[], on: boolean) => setPicked((was) => { const now = new Set(was); rs.forEach((r) => (on ? now.add(r.uid) : now.delete(r.uid))); return now; });
  const tickAll = (rs: MemberRow[], label: string) => {
    const can = rs.filter(pickable), n = can.filter((r) => picked.has(r.uid)).length;
    return can.length ? <Checkbox size="xs" aria-label={label} checked={n === can.length} indeterminate={n > 0 && n < can.length} onChange={(e) => tick(can, e.currentTarget.checked)} /> : null;
  };
  const marked = [...shown, ...folds.flatMap((f) => f.rows)].some((r) => r.always_raider);
  const cols = `minmax(150px, 1.1fr) minmax(0, 2.4fr) ${marked ? 124 : 96}px ${withStanding ? "minmax(0, 1.6fr) " : ""}44px`;

  const memberMenu = (r: MemberRow) => (
    <Menu shadow="md" width={260} position="bottom-end" classNames={{ item: css.menuItem }}>
      <Menu.Target><ActionIcon variant="subtle" color="gray" loading={busy === r.uid} aria-label={`${r.display_name}'s record`}><IconDotsVertical size={17} /></ActionIcon></Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>{r.display_name}</Menu.Label>
        <Item label="Rank…" why={r.uid === me && own.rank ? own.rank : !r.characters.length ? "rank lives on the main: add a character first" : data.guild_ranks && !r.test && r.rank !== "pug" ? "their in-game rank decides" : null} onClick={() => setPick({ kind: "rank", r })} />
        {data.guild_ranks && !r.test && <Item label={r.always_raider ? "Take off Always a raider…" : "Always a raider…"} onClick={() => setRaiders([r], !r.always_raider)}
          why={r.uid === me && own.rank ? own.rank : r.always_raider ? null : !r.characters.length ? "add a character first" : r.rank === "pug" ? "they are a pug: change their rank first" : null} />}
        <Item label="Record an absence…" onClick={() => setAbsFor(r)} />
        <Item label={`Turn DMs ${r.dm === false ? "on" : "off"} for ${r.display_name}…`} why={r.test ? "a puppet answers through the test bench" : null} onClick={() => setDm(r, r.dm === false)} />
        <Item label="Edit characters" why={editing && editing !== r.uid ? "save or cancel the member you're editing first" : null} onClick={() => setEditing(r.uid)} />
        <Menu.Divider />
        <Item label="Remove record…" color="red" why={r.left ? null : "only once they leave the Discord server"} onClick={() => removeRecord(r)} />
      </Menu.Dropdown>
    </Menu>
  );

  const editingThis = (r: MemberRow, c: Character) => !!prof && prof.r.uid === r.uid && prof.c.label === c.label;
  const charMenu = (r: MemberRow, c: Character) => (
    <Menu shadow="md" width={260} position="bottom-end" classNames={{ item: css.menuItem }}>
      <Menu.Target><ActionIcon variant="subtle" color="gray" size="sm" loading={armory.isBusy(c, r.uid)} aria-label={`${c.label} the character`}><IconDotsVertical size={15} /></ActionIcon></Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>{c.label}</Menu.Label>
        <Item label="Spec…" onClick={() => setPick({ kind: "spec", r, c })} />
        <Item label="Extra roles…" onClick={() => setPick({ kind: "flex", r, c })} />
        {hasProfs && <Item label="Professions…" why={synced(c) ? "the armory keeps them: Keep professions by hand first" : prof && (prof.r.uid !== r.uid || prof.c.label !== c.label) ? EDITING_FIRST : null} onClick={() => setProf({ r, c })} />}
        <Item label="Make main" why={c.is_main ? "already the main" : null} onClick={() => press(r, { character: c.label, main: true }, `Make ${c.label} ${r.display_name}'s main?`, "Make it the main")} />
        {!r.test && armory.actions(c, r.uid, r.characters_rev || undefined).map((a) => <Item key={a.key} label={a.label} color={a.color} why={editingThis(r, c) ? EDITING_FIRST : null} onClick={a.run} />)}
        {!!c.name && c.status === "active" && <Item label="Move to another member…" why={editingThis(r, c) ? EDITING_FIRST : null} onClick={() => setMove({ r, c })} />}
        <Menu.Divider />
        <Item label="Retire…" onClick={() => press(r, { character: c.label, retire: true }, `Retire ${c.label}?`, "Retire")} />
        <Item label="Delete…" color="red" onClick={() => press(r, { character: c.label, delete: true }, `Delete ${c.label}?`, "Delete", "red")} />
      </Menu.Dropdown>
    </Menu>
  );

  const charLine = (r: MemberRow, c: Character) => (
    <Box key={c.label}>
      <div className={css.charLine}>
        <GameIcon meta={meta} kind="class" id={c.cls} size={24} title={c.cls} />
        <Text fw={600} c={classColour(meta, c.cls)} className={css.charName} title={c.label}>{c.label}</Text>
        {c.is_main && <Tooltip label="main"><IconCrown size={16} color="var(--mantine-color-gray-3)" aria-label="main" /></Tooltip>}
        <GameIcon meta={meta} kind="spec" id={`${c.cls}:${c.spec}`} size={22} title={`${c.spec} · ${c.role}`} />
        {c.offspec && <GameIcon meta={meta} kind="spec" id={`${c.cls}:${c.offspec}`} size={22} dim title={`offspec ${c.offspec} · ${c.off_role || ""}`} />}
        {(c.flex || []).map((x) => <span key={x} className={css.flexIcon}><GameIcon meta={meta} kind="role" id={x} size={18} title={`could also play ${x}`} /></span>)}
        {!c.name && <Text size="xs" c="dimmed">planned, no name yet</Text>}
        {!r.test && <ArmoryMark c={c} />}
        {charMenu(r, c)}
      </div>
      {hasProfs && (prof && prof.r.uid === r.uid && prof.c.label === c.label
        ? <Box mt={4} mb={6}><ProfessionsEditor meta={meta} label={c.label} professions={c.professions} onCancel={() => setProf(null)}
            onSaved={() => { setProf(null); load(); }} onSave={professionsSave(r, c)} /></Box>
        : <Box ml={32} mt={2} mb={4}><ProfessionLine meta={meta} professions={c.professions} compact member={r.display_name} synced={synced(c) ? syncedSentence(c) : undefined} /></Box>)}
    </Box>
  );

  const row = (r: MemberRow) => {
    if (editing === r.uid) {
      return <div key={r.uid} className={css.row}><MemberEdit meta={meta} r={r} ask={ask} onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} /></div>;
    }
    return (
      <div key={r.uid} className={css.row}>
        <div className={css.name}>
          {data.guild_ranks && <div className={css.tick}>{pickable(r) && <Checkbox size="xs" aria-label={`Pick ${r.display_name}`} checked={picked.has(r.uid)} onChange={(e) => tick([r], e.currentTarget.checked)} />}</div>}
          <Box style={{ minWidth: 0 }}>
          <Group gap={6} wrap="wrap" style={{ minWidth: 0 }}>
            <Text fw={700} truncate title={r.display_name} style={{ minWidth: 0 }}>{r.display_name}</Text>
            {BADGE.has(r.privilege) && <Badge size="sm" variant="outline" color="teal" tt="none">{r.privilege}</Badge>}
            {r.test && <Badge size="sm" variant="outline" color="grape" tt="none">puppet</Badge>}
            {r.guild_rank && <Text size="sm" c="dimmed" className={css.rankInline}>· {r.guild_rank}</Text>}
            {r.always_raider && <Text size="sm" c="teal.4" className={css.rankInline}>· Always a raider</Text>}
          </Group>
          {r.left_line && <Text size="xs" c="dimmed">{r.left_line}</Text>}
          {r.attendance && !r.left && <Text size="xs" c="dimmed">attended {r.attendance}</Text>}
          {r.left && r.remove_consequence && <Button size="compact-sm" variant="subtle" color="red" mt={4} px={0} onClick={() => removeRecord(r)}>Remove record…</Button>}
          </Box>
        </div>
        <Stack gap={2} className={css.chars}>
          {r.characters.map((c) => charLine(r, c))}
          {!r.characters.length && <Text size="sm" c="dimmed">No character yet. Add one with Edit characters, or they register with /register.</Text>}
        </Stack>
        <Box className={css.rank}>
          {r.guild_rank && <Text size="sm">{r.guild_rank}</Text>}
          {r.always_raider && <Text size="sm" c="teal.4">Always a raider</Text>}
        </Box>
        {withStanding && (
          <Stack gap={4} className={css.standing}>
            {r.away && <Group gap={6} wrap="nowrap"><IconCalendarOff size={15} color="var(--mantine-color-gray-5)" /><Text size="sm" c="dimmed">{r.away}</Text></Group>}
            {r.asks.map((a) => (
              <Tooltip key={a.roster} label={a.how_words}>
                <Group gap={6} wrap="nowrap" align="flex-start">
                  <IconHourglass size={15} style={{ flexShrink: 0, marginTop: 3 }} />
                  <Text size="sm">{a.key ? <Anchor component={Link} to={`/events/${encodeURIComponent(a.key)}`} size="sm">{a.words}</Anchor> : a.words}{a.line.slice(a.words.length)}</Text>
                </Group>
              </Tooltip>
            ))}
            {r.dm === false && !r.test && <Group gap={6} wrap="nowrap"><IconMessageOff size={15} color="var(--mantine-color-gray-5)" /><Text size="sm" c="dimmed">DMs off, so asks wait on their Me page</Text></Group>}
            {r.test && <Text size="sm" c="dimmed">answers through the test bench</Text>}
          </Stack>
        )}
        <Box className={css.menu}>{memberMenu(r)}</Box>
      </div>
    );
  };

  const chip = (f: Filter, n: number, words: string) => (
    <Button key={words} size="xs" radius="xl" variant={filter === f ? "light" : "default"} tt="none" aria-pressed={filter === f}
      onClick={() => setFilter(filter === f ? null : f)}><b>{n}</b>&nbsp;{words}</Button>
  );

  const nobody = (
    <Group gap="sm"><Text size="sm" c="dimmed">Nobody here matches. Clear the search or the filter to see everyone.</Text>
      <Button size="xs" variant="default" onClick={() => { setQ(""); setFilter(null); }}>Show everyone</Button></Group>
  );

  return (
    <Stack gap="lg" className={css.touch}>  {/* phone: every control 44 px (members.module.css) */}
      <PageTitle title="Members" intro="Everyone with a record: find a person, fix one thing on their record." />
      <Group gap="xs" wrap="wrap">
        {chip(null, counts.inServer, "in the server")}
        {counts.away > 0 && chip("away", counts.away, "away now")}
        {counts.left > 0 && chip("left", counts.left, "not in the server")}
        {counts.bare > 0 && chip("bare", counts.bare, "no character yet")}
        <Box style={{ flex: "1 1 0" }} />
        <TextInput w={{ base: "100%", sm: 260 }} type="search" leftSection={<IconSearch size={15} />} placeholder="Find a member or a character" aria-label="Find a member or a character"
          value={q} onChange={(e) => setQ(e.currentTarget.value)} />
        <AddMember disabled={editing !== null} onPick={pickNewcomer} />
      </Group>
      <Tabs value={tab} onChange={(v) => { setTab(v); window.history.replaceState(null, "", v === "test" ? "#test-bench" : v === "roles" ? "#roles" : window.location.pathname + window.location.search); }}>
        <Tabs.List>
          <Tabs.Tab value="members">Members · {counts.inServer}</Tabs.Tab>
          <Tabs.Tab value="roles">Roles</Tabs.Tab>
          <Tabs.Tab value="test">Test bench</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="members" pt="md">
          {adding && (
            <Card mb="md" p="md"><MemberEdit meta={meta} r={adding} ask={ask} onCancel={endAdd} onSaved={() => { endAdd(); load(); }} /></Card>
          )}
          <Card p={0}>
            <div className={css.list} style={{ ["--cols" as string]: cols }}>
              <div className={css.head}>
                <Group gap={10} wrap="nowrap">{tickAll(shown, "Pick everyone listed")}<Text size="xs" c="dimmed">Member</Text></Group><Text size="xs" c="dimmed">Characters</Text><Text size="xs" c="dimmed">Guild rank</Text>
                {withStanding && <Text size="xs" c="dimmed">Standing</Text>}<span />
              </div>
              {sections.map((x) => (
                <Box key={x.key}>
                  {x.title && <Group gap={10} className={css.section}>{tickAll(x.rows, `Pick all ${x.title}`)}<Text fw={700}>{x.title}</Text></Group>}
                  {x.rows.map(row)}
                </Box>
              ))}
              {flat && shown.length === 0 && <Box p="md">{nobody}</Box>}
              {folds.map((f) => (
                <Box key={f.key}>
                  <UnstyledButton className={css.fold} aria-expanded={!!open[f.key]} onClick={() => setOpen({ ...open, [f.key]: !open[f.key] })}>
                    {open[f.key] ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
                    <Text fw={600} size="sm">{f.title}</Text>
                    {f.hint && <Text size="xs" c="dimmed">{f.hint}</Text>}
                  </UnstyledButton>
                  <Collapse expanded={!!open[f.key]}>{f.rows.map(row)}</Collapse>
                </Box>
              ))}
            </div>
          </Card>
          {chosen.length > 0 && (
            <Group className={css.pickBar} gap="sm" wrap="wrap">
              <Text size="sm" fw={600}>{chosen.length === 1 ? "1 member picked" : `${chosen.length} members picked`}</Text>
              {chosen.some((r) => !r.always_raider) && <Button size="xs" loading={busy === "bulk"} onClick={() => setRaiders(chosen.filter((r) => !r.always_raider), true)}>Always a raider…</Button>}
              {chosen.some((r) => r.always_raider) && <Button size="xs" variant="default" loading={busy === "bulk"} onClick={() => setRaiders(chosen.filter((r) => r.always_raider), false)}>Take off Always a raider…</Button>}
              <Button size="xs" variant="subtle" color="gray" onClick={() => setPicked(new Set())}>Clear</Button>
            </Group>
          )}
          {meta.armory && <Box mt="lg"><ArmoryMap meta={meta} rows={rows} openLink={armory.openLink} onChanged={load} /></Box>}
        </Tabs.Panel>
        <Tabs.Panel value="roles" pt="md"><RoleTable meta={meta} rows={shown.filter((r) => !r.left && !r.test && r.characters.length)} empty={flat ? nobody : <Text size="sm" c="dimmed">No member has a character yet. Add one from the Members tab.</Text>} /></Tabs.Panel>
        <Tabs.Panel value="test" pt="md"><TestBench meta={meta} rows={rows} onChanged={load} /></Tabs.Panel>
      </Tabs>
      <AbsencesModal meta={meta} opened={!!absFor} who={absFor ? { uid: absFor.uid, display_name: absFor.display_name } : null} onClose={() => setAbsFor(null)} onSaved={() => { setAbsFor(null); changed(); }} />
      <PickModal meta={meta} pick={pick} rankChoices={data.rank_choices || []} onClose={() => setPick(null)} onDone={load} />
      <MoveCharacter move={move} rows={rows} onClose={() => setMove(null)} onDone={load} />
      {armory.dialogs}
      {confirmDialog}
    </Stack>
  );
}
