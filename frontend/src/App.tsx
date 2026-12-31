import { lazy, Suspense, useEffect, useState } from "react";
import { Alert, AppShell, Avatar, Box, Burger, Button, Group, Menu, NavLink, Stack, Text, Title, UnstyledButton } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useDisclosure, useMediaQuery } from "@mantine/hooks";
import { IconCalendarEvent, IconCalendarOff, IconCheck, IconSelector, IconListDetails, IconMountain, IconUser, IconUsers, IconRefresh, IconDiamond, IconClipboardList, IconRepeat, IconMessageCircle, IconHelp, IconScale, IconTool, IconUserPlus, IconCoin, IconFileCertificate, IconPackage, IconRoute } from "@tabler/icons-react";
import { GuildZone } from "./components/zone";
import { Link, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { LeaveGuard, guardClick } from "./components/LeaveGuard";
import { setBoxMeta } from "./components/ConfirmBox";
import { api, ApiError, setGuild, takePrevGuild, type GuildChoice, type Meta } from "./api";
import { NotMember } from "./components/NotMember";
import { setItemUrl } from "./components/ItemName";
/** A page's own file, fetched the first time it opens. A file a deploy has replaced since this tab loaded is gone: the tab
 * then reloads once, onto the new build, instead of showing a blank page. */
function load<T extends Record<string, unknown>>(p: Promise<T>, name: keyof T) {
  return p.then((m) => { sessionStorage.removeItem("app.reloaded"); return { default: m[name] as React.ComponentType<any> }; }, (e) => {  // eslint-disable-line @typescript-eslint/no-explicit-any
    if (!sessionStorage.getItem("app.reloaded")) { sessionStorage.setItem("app.reloaded", "1"); window.location.reload(); return new Promise<never>(() => {}); }
    throw e;
  });
}
const MePage = lazy(() => load(import("./pages/Me"), "MePage"));
const RaidsPage = lazy(() => load(import("./pages/Raids"), "RaidsPage"));
const MembersPage = lazy(() => load(import("./pages/Members"), "MembersPage"));
const AbsencesPage = lazy(() => load(import("./pages/Absences"), "AbsencesPage"));
const ConfigPage = lazy(() => load(import("./pages/Config"), "ConfigPage"));
const BotPage = lazy(() => load(import("./pages/Bot"), "BotPage"));
const LootPage = lazy(() => load(import("./pages/Loot"), "LootPage"));
const LootLogPage = lazy(() => load(import("./pages/LootLog"), "LootLogPage"));
const ProfessionsPage = lazy(() => load(import("./pages/Professions"), "ProfessionsPage"));
const PricesPage = lazy(() => load(import("./pages/Prices"), "PricesPage"));
const WritsPage = lazy(() => load(import("./pages/Writs"), "WritsPage"));
const CratesPage = lazy(() => load(import("./pages/Crates"), "CratesPage"));
const LevelingGuidePage = lazy(() => load(import("./pages/LevelingGuide"), "LevelingGuidePage"));
const SchedulesPage = lazy(() => load(import("./pages/Schedules"), "SchedulesPage"));
const EventForm = lazy(() => load(import("./pages/EventForm"), "EventForm"));
const ScheduleForm = lazy(() => load(import("./pages/ScheduleForm"), "ScheduleForm"));
const EventsPage = lazy(() => load(import("./pages/Events"), "EventsPage"));
const EditEvent = lazy(() => load(import("./components/events/EditEvent"), "EditEvent"));
const MemberEventsPage = lazy(() => load(import("./pages/MemberEvents"), "MemberEventsPage"));
const PolicyPage = lazy(() => load(import("./pages/Policy"), "PolicyPage"));
const HelpPage = lazy(() => load(import("./pages/Help"), "HelpPage"));
const ApplicationsPage = lazy(() => load(import("./pages/Applications"), "ApplicationsPage"));
import { anyDirty } from "./hooks/useDirty";

const NAV = [{ to: "/me", label: "Me", icon: IconUser }, { to: "/loot-log", label: "Loot log", icon: IconClipboardList }];
/** the rail's Tools section (the owner, 2026-12-16): Professions for everyone; Prices, Writs and Crates where the game
 *  version has auction houses (price watch §4.3). Writs and Crates were panes of Prices; /prices/writs and /prices/crates
 *  still open them. */
const PROFESSIONS = { to: "/professions", label: "Professions", icon: IconTool };
const PRICE_TOOLS = [
  { to: "/prices", label: "Prices", icon: IconCoin },
  { to: "/writs", label: "Writs", icon: IconFileCertificate },
  { to: "/crates", label: "Crates", icon: IconPackage },
];
/** the Leveling guide (§5.55), where the game version has the tool (meta.guides); a Me tab until 2026-12-16 */
const LEVELING = { to: "/leveling-guide", label: "Leveling guide", icon: IconRoute };
/** Help sits at the foot of the rail, above Refresh (the owner, 2026-12-16) */
const HELP = { to: "/help", label: "Help", icon: IconHelp };
// a member who is not an officer gets Events after Me (the members' event view); an officer has the Officers section's one
const MEMBER_EVENTS = { to: "/events", label: "Events", icon: IconCalendarEvent };
/** Absences (Jon, 2026-12-17): a member's own after Events; an officer's everyone's in the Guild section */
const ABSENCES = { to: "/absences", label: "Absences", icon: IconCalendarOff };
/** the officers' pages in three sections (the owner, 2026-12-16): Raiding, Guild, Setup. Auras moved into the Raids
 *  list (/raids/auras), Ops and Agents into Config's tabs; their old addresses open them there. */
const OFFICER_SECTIONS = [
  { label: "Raiding", items: [
    { to: "/events", label: "Events", icon: IconCalendarEvent },  // the Rosters page became the Events page (phase 4)
    { to: "/schedules", label: "Schedules", icon: IconRepeat },
    { to: "/raids", label: "Raids", icon: IconMountain },
  ] },
  { label: "Guild", items: [
    { to: "/members", label: "Members", icon: IconUsers },
    ABSENCES,
    { to: "/applications", label: "Applications", icon: IconUserPlus },
    { to: "/loot", label: "Loot", icon: IconDiamond },
  ] },
  { label: "Setup", items: [
    { to: "/policy", label: "Policy", icon: IconScale },
    { to: "/config", label: "Config", icon: IconListDetails },
  ] },
];
const OFFICER = OFFICER_SECTIONS.flatMap((sec) => sec.items);
/** The Bot page: an officer's kept conversation with the bot (pages/Bot.tsx), below the officers' sections. */
const BOT = { to: "/bot", label: "Bot", icon: IconMessageCircle };
/** The front address has no rail (the owner, 2026-12-14, option A): the guide's frame. The rail's own sections become the
 *  guild's AREAS in the site bar (where the guide has its raids), an area's pages the strip under it (where the guide has
 *  its bosses): Me (the rail's top list and Help) · Tools · each officers' section (Guild is Members in the bar, beside the site's own
 *  Guild link) · Bot. An area with one page is named as it. */
type Page = { to: string; label: string; icon: React.ElementType };
const here = (path: string, to: string) => path === to || path.startsWith(to + "/");

/** The reader's Dark choice, shared with the raid guide (boss_guide THEME_JS keeps it under the same name). */
function readDark(): boolean {
  try { return localStorage.getItem("guide.theme") === "dark"; } catch { return false; }
}

/** A Discord server's icon (or its initials): the selector's rows. Server icons are not in-game icons, so the name
 *  stands beside them (the iconography rule is about class, spec, role and aura icons). */
function ServerIcon({ g, size = 26 }: { g: Pick<GuildChoice, "name" | "icon">; size?: number }) {
  return <Avatar src={g.icon} size={size} radius="sm" color="teal" style={{ flex: "none" }}>{g.name.slice(0, 2).toUpperCase()}</Avatar>;
}

/** Switch server: the browser's selection (cookie) changes on the server, then the page reloads on the new guild —
 *  every page re-fetches, the live stream reconnects, officer-only pages send a member back to Me. */
async function switchGuild(key: string) {
  if (anyDirty()) {  // design §3.5 S-01: the switch is a full reload — never under an unsaved draft
    notifications.show({ message: "Save or discard your edits first. Switching server reloads the page.", color: "yellow" });
    return;
  }
  try {
    await api.post("/api/guild", { key });
    window.location.assign(window.location.pathname);
  } catch (e) {
    notifications.show({ message: (e as Error).message || "Couldn't switch server", color: "red" });
  }
}

/** The server selector in the rail (only when this person may open more than one guild). */
function GuildSelector({ meta }: { meta: Meta }) {
  const current = meta.guilds.find((g) => g.key === meta.guild_key) || { key: meta.guild_key, name: meta.guild, icon: null, role: "member" as const };
  return (
    <Menu position="bottom-start" width={196} withinPortal>
      <Menu.Target>
        <UnstyledButton aria-label="Choose a server" px="xs" py={6} mb="sm" style={{ borderRadius: 7, border: "1px solid var(--mantine-color-slate-5)", width: "100%" }}>
          <Group gap="sm" wrap="nowrap">
            <ServerIcon g={current} />
            <Text size="sm" fw={600} truncate style={{ flex: 1, minWidth: 0 }}>{current.name}</Text>
            <IconSelector size={16} stroke={1.8} style={{ flex: "none", opacity: 0.7 }} />
          </Group>
        </UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Servers</Menu.Label>
        {meta.guilds.map((g) => (
          <Menu.Item key={g.key} leftSection={<ServerIcon g={g} size={22} />} rightSection={g.key === meta.guild_key ? <IconCheck size={14} /> : <Text size="xs" c="dimmed">{g.role}</Text>}
            onClick={() => { if (g.key !== meta.guild_key) switchGuild(g.key); }}>
            <Text size="sm" truncate>{g.name}</Text>
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  );
}

/** The Rosters page became the Events page (phase 4, Task 10): /rosters → /events; an old deep link
 *  /rosters#run-<key> (Discord cards, notices, bookmarks) → /events/<key>. A later raid's key answers as its event (the
 *  Events page moves the address to the event's own), a key that is gone prints the server's sentence there. */
/** an old address that moved: the new one, its ?g= (and any other query) and #hash kept; `tab` = the new page's ?tab= */
function Moved({ to, tab }: { to: string; tab?: string }) {
  const { search, hash } = useLocation();
  const q = new URLSearchParams(search);
  if (tab) q.set("tab", tab);
  const rest = q.toString();
  return <Navigate to={`${to}${rest ? `?${rest}` : ""}${hash}`} replace />;
}

/** /me, and an old /me?tab=guide link (the Me page's Leveling guide tab until 2026-12-16) opens the Leveling guide page,
 *  the rest of the query (?g=) kept */
function MeRoute({ meta }: { meta: Meta }) {
  const { search } = useLocation();
  const q = new URLSearchParams(search);
  if (q.get("tab") !== "guide") return <MePage meta={meta} />;
  q.delete("tab");
  const rest = q.toString();
  return <Navigate to={`${meta.guides ? "/leveling-guide" : "/me"}${rest ? `?${rest}` : ""}`} replace />;
}

function RostersRedirect() {
  const { hash, search } = useLocation();
  const key = hash.startsWith("#run-") ? decodeURIComponent(hash.slice(5)) : "";
  return <Navigate to={key ? `/events/${encodeURIComponent(key)}${search}` : `/events${search}`} replace />;
}

/** /events and /events/:key — the addresses every Discord link to an event opens (raid_views.event_url, ?g= kept). An
 *  officer gets the Events page; a member who is not one the members' event view (pages/MemberEvents), where the sheet's
 *  public facts and their own Join / Bench / No thanks are — never an empty or "officers only" page. */
function EventRoute({ meta }: { meta: Meta }) {
  if (meta.viewer.officer) return <EventsPage meta={meta} />;
  return <MemberEventsPage meta={meta} />;
}

/** /events/:key/lineup (the old Edit lineup) → Edit event, which holds the raids now, the query (?g=) kept. */
function EditLineupRedirect() {
  const { key } = useParams();
  const { search } = useLocation();
  return <Navigate to={`/events/${encodeURIComponent(key || "")}/edit${search}`} replace />;
}

/** /events/:key/edit: Edit event (the event's own settings), a fresh editor per event. */
function EditEventRoute({ meta }: { meta: Meta }) {
  const { key } = useParams();
  return <EditEvent key={key} evKey={key || ""} meta={meta} />;
}

/** /events/times/new → New event with Choice of times picked, the rest of the query (?g=) kept. */
function NewTimesRedirect() {
  const q = new URLSearchParams(useLocation().search);
  q.set("kind", "times");
  return <Navigate to={`/events/new?${q}`} replace />;
}

/** /schedules/:id/edit: the schedule editor, a fresh one per visit (its Reload after a 409 comes back here through the
 *  leave guard, so the draft is dropped only after "Leave without saving?"). */
function ScheduleEditRoute({ meta }: { meta: Meta }) {
  const { key } = useLocation();
  return <ScheduleForm key={key} meta={meta} edit />;
}

/** /readiness (and ?raid=x) → the Raids page's Readiness view of that raid. */
function ReadinessRedirect() {
  const raid = new URLSearchParams(useLocation().search).get("raid");
  return <Navigate to={raid ? `/raids/${encodeURIComponent(raid)}?view=readiness` : "/raids?view=readiness"} replace />;
}

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [opened, { toggle, close }] = useDisclosure();
  const mobile = useMediaQuery("(max-width: 48em)");
  const loc = useLocation();
  const [notMember, setNotMember] = useState(false);
  // the front address (/api/meta `front`): the site bar on every width and the guide's look, light unless the reader
  // chose Dark — ONE choice with the guide, which keeps it in the same place (guide.theme)
  const [dark, setDark] = useState(readDark);
  // the address is known before /api/meta answers: the front page says so itself (web/api.py FRONT_HEAD, html[data-front])
  const front = meta ? !!meta.front : document.documentElement.dataset.front === "1";
  useEffect(() => {
    const h = document.documentElement;
    if (front) h.dataset.skin = dark ? "dark" : "light";
    else delete h.dataset.skin;
  }, [front, dark]);
  // a first load that failed for another reason (a 503 "Discord didn't answer", the bot restarting, no network): say
  // so and offer Try again, never sit on "Loading…" (K4)
  const [failed, setFailed] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    setFailed(null);
    api.get<Meta>("/api/meta").then((m) => {
      setGuild(m.guild_key, m.guild);  // from here on every call, image and live stream names this guild
      setItemUrl(m.item_url);  // every item name links through this template (auction prices §4.6)
      setBoxMeta(m);  // the confirmation box's fixed words (Back, the "changed" line)
      setMeta(m);
      // never change server without saying so: a selection this person lost, a tab that lost its server, a link to a
      // server they aren't in (K16)
      const prev = takePrevGuild();
      const linked = new URLSearchParams(window.location.search).get("g");
      const note = m.moved ? `You're not in ${m.moved} any more; showing ${m.guild}.`
        : prev && prev.key !== m.guild_key ? `You no longer have access to ${prev.name}; showing ${m.guild}.`
        : linked && linked !== m.guild_key && m.guilds.length ? `That link is for a server you're not in; showing ${m.guild}.` : null;
      if (note) notifications.show({ message: note, color: "yellow", autoClose: 8000 });
    }).catch((e) => {
      if (e instanceof ApiError && e.status === 403) setNotMember(true);
      else if (e instanceof ApiError && e.status === 401) return;  // api() is already sending the browser to log in
      else setFailed((e instanceof ApiError && e.message) || "The site didn't answer; try again in a moment.");
    });
  }, [attempt]);
  useEffect(() => close(), [loc.pathname, close]);
  // the tab's name: the page's own name in the rail, then the guild (a bookmark or a row of tabs says which page)
  useEffect(() => {
    const page = [...NAV, MEMBER_EVENTS, ABSENCES, PROFESSIONS, ...PRICE_TOOLS, LEVELING, HELP, BOT, ...OFFICER].find((n) => loc.pathname === n.to || loc.pathname.startsWith(n.to + "/"));
    document.title = meta ? (page ? `${page.label} · ${meta.guild}` : meta.guild) : "Early and Often";
  }, [meta, loc.pathname]);
  if (notMember) return <NotMember />;
  if (failed) return (
    <Stack p="xl" gap="sm" align="flex-start">
      <Text>{failed}</Text>
      <Button leftSection={<IconRefresh size={16} />} onClick={() => setAttempt((n) => n + 1)}>Try again</Button>
    </Stack>
  );
  const thm = (
    <button type="button" className="thm" aria-pressed={dark} onClick={() => { const on = !dark; try { localStorage.setItem("guide.theme", on ? "dark" : "light"); } catch { /* a private window: the choice lasts the visit */ } setDark(on); }}><i />Dark</button>
  );
  // the front address while the app starts: the site bar stays where the guide had it (the page came with it, web/api.py FRONT_ROOT)
  if (!meta) return front
    ? <header className="sitebar shell"><a href="/">Strats</a><a className="on" href="/app/me">Guild</a><span className="grow" />{thm}</header>
    : <Box p="xl"><Text c="dimmed">Loading…</Text></Box>;

  const officer = (el: React.ReactElement) => (meta.viewer.officer ? el : <Navigate to="/me" replace />);
  const several = meta.guilds.length > 1;
  const pricesTab = !!meta.prices?.market;  // absent on a version without auction houses (tbc)
  const nav = !meta.viewer.officer ? [NAV[0], MEMBER_EVENTS, ABSENCES, ...NAV.slice(1)] : NAV;
  const tools = [PROFESSIONS, ...(pricesTab ? PRICE_TOOLS : []), ...(meta.guides ? [LEVELING] : [])];
  const section = (label: string) => <Text size="xs" c="dimmed" fw={700} tt="uppercase" px="xs" style={{ letterSpacing: ".1em" }}>{label}</Text>;
  const areas = [
    { label: "Me", pages: [...nav, HELP] },
    { label: "Tools", pages: tools },
    ...(meta.viewer.officer ? OFFICER_SECTIONS.map((sec) => ({ label: sec.label === "Guild" ? "Members" : sec.label, pages: sec.items })) : []),
    ...(meta.viewer.officer ? [{ label: "Bot", pages: [BOT] }] : []),
  ].map((a) => ({ label: a.pages.length === 1 ? a.pages[0].label : a.label, pages: a.pages as Page[] }));
  const area = areas.find((a) => a.pages.some((n) => here(loc.pathname, n.to))) || areas[0];
  const link = (n: { to: string; label: string; icon: React.ElementType }) => (
    <NavLink key={n.to} component={Link} to={n.to} onClick={guardClick(n.to)} label={n.label} leftSection={<n.icon size={18} stroke={1.8} />} active={loc.pathname === n.to || loc.pathname.startsWith(n.to + "/")} variant="light" color="teal" style={{ borderRadius: 7, minHeight: mobile ? 44 : undefined }} />
  );
  return (
    <GuildZone.Provider value={meta.zone}>
    <AppShell navbar={front ? undefined : { width: 212, breakpoint: "sm", collapsed: { mobile: !opened } }} header={{ height: 52, collapsed: !mobile && !front }} padding={front ? 0 : "lg"}>
      {front && (
        <AppShell.Header className="sitebar" withBorder={false}>
          <a href="/">Strats</a>
          <Link className="on" to="/me" onClick={guardClick("/me")}>Guild</Link>
          <i className="sep" />
          <nav className="areas" aria-label="Guild">
            {areas.map((a) => <Link key={a.label} className={a === area ? "on" : undefined} to={a.pages[0].to} onClick={guardClick(a.pages[0].to)}>{a.label}</Link>)}
          </nav>
          <span className="grow" />
          {thm}
          <Link className="on who" to="/me" onClick={guardClick("/me")}>{meta.viewer.name}</Link>
        </AppShell.Header>
      )}
      {!front && <AppShell.Header hiddenFrom="sm">
        <Group h="100%" px="md"><Burger opened={opened} onClick={toggle} size="sm" aria-label="Pages" style={{ width: 44, height: 44 }} /><Text fw={700} ff="heading">oibot_GM</Text>{several && <Text size="sm" c="dimmed" truncate style={{ minWidth: 0 }}>{meta.guild}</Text>}</Group>
      </AppShell.Header>}
      {!front && <AppShell.Navbar p="sm" style={{ background: "var(--mantine-color-slate-7)", overflowY: "auto" }}>
        <Group gap="sm" px="xs" pb="md" visibleFrom="sm">
          {!front && <Box style={{ width: 30, height: 30, borderRadius: 8, background: "linear-gradient(135deg, var(--mantine-color-teal-4), #1F6F6B)" }} />}
          <Box><Title order={3} size="h5">{front ? meta.guild : "oibot_GM"}</Title><Text size="xs" c="dimmed">{front ? meta.profile : `${meta.guild} · ${meta.profile}`}</Text></Box>
        </Group>
        {several && <GuildSelector meta={meta} />}
        <Stack gap={2}>{nav.map(link)}</Stack>
        <Stack gap={2} mt="md">
          {section("Tools")}
          {tools.map(link)}
        </Stack>
        {meta.viewer.officer && OFFICER_SECTIONS.map((sec) => (
          <Stack key={sec.label} gap={2} mt="md">
            {section(sec.label)}
            {sec.items.map(link)}
          </Stack>
        ))}
        {/* the Bot page (option A, the owner 2026-12-17) took the place of the rail's Tell the bot box: officers only */}
        {meta.viewer.officer && <Stack gap={2} mt="md">{link(BOT)}</Stack>}
        {/* Help at the foot; no Refresh since 2026-12-16 (the owner): every page follows live updates */}
        <Box mt="auto" pt="md" pb="xs">{link(HELP)}</Box>
        <Group gap="sm" px="xs" pt="md" style={{ borderTop: "1px solid var(--mantine-color-slate-5)" }}>
          <Box style={{ width: 30, height: 30, borderRadius: "50%", background: "linear-gradient(135deg, #C79C6E, #6F4E2A)" }} />
          <Box style={{ minWidth: 0 }}><Text size="sm" truncate>{meta.viewer.name}</Text><Text size="xs" c="dimmed">{meta.viewer.owner ? "owner" : meta.viewer.officer ? "officer" : "member"} · <a href="/auth/logout" style={{ color: "inherit", display: "inline-flex", alignItems: "center", minHeight: mobile ? 44 : undefined }}>log out</a></Text></Box>
        </Group>
      </AppShell.Navbar>}
      <AppShell.Main style={{ background: "var(--mantine-color-slate-8)" }}>
        <Box maw={front ? undefined : 1180} mx="auto" className={front ? "sheet" : undefined}>
          {front && (
            <nav className="strip" aria-label={area.label}>
              {area.pages.map((n) => <Link key={n.to} className={here(loc.pathname, n.to) ? "on" : undefined} to={n.to} onClick={guardClick(n.to)}>{n.label}</Link>)}
              <span className="grow" />
              {area.label === "Me" && <a href="/auth/logout">Log out</a>}
            </nav>
          )}
          {front && <Group className="kick" gap={0} wrap="nowrap">{several ? <GuildSelector meta={meta} /> : <span>{meta.guild}</span>}<span>{meta.profile}</span></Group>}
          {meta.discord?.stale && meta.viewer.officer && !meta.viewer.owner && (  /* §2.9: the last-known roles — reads go on, officer changes wait */
            <Alert color="yellow" variant="light" mb="sm" py="xs">Discord can't confirm your officer role right now. You can read everything, and changes wait until Discord answers.</Alert>
          )}
          {/* each page is its own file, fetched the first time it opens (production-readiness audit: one 1.26 MB script before) */}
          <Suspense fallback={<Text c="dimmed">Loading…</Text>}>
          <Routes>
            <Route path="/me" element={<MeRoute meta={meta} />} />
            <Route path="/rosters" element={<RostersRedirect />} />
            <Route path="/raids" element={officer(<RaidsPage meta={meta} />)} />
            <Route path="/raids/:id" element={officer(<RaidsPage meta={meta} />)} />
            {/* Readiness is the Raids page's third view now; an old link keeps its raid */}
            <Route path="/readiness" element={<ReadinessRedirect />} />
            {/* New event (pages/EventForm: signups, a raid team or a choice of times); the Events page lists and shows events */}
            <Route path="/events/new" element={officer(<EventForm meta={meta} />)} />
            {/* an event with a choice of times: New event's third kind, then one choice inside the Events page. Every Events address renders
                EventRoute, so moving between an event, a choice of times and a coming-up night keeps the page mounted */}
            <Route path="/events/times/new" element={<NewTimesRedirect />} />
            <Route path="/events/times/:tkey" element={officer(<EventRoute meta={meta} />)} />
            <Route path="/events/:key/lineup" element={<EditLineupRedirect />} />
            <Route path="/events/:key/edit" element={officer(<EditEventRoute meta={meta} />)} />
            <Route path="/events" element={<EventRoute meta={meta} />} />
            <Route path="/events/:key" element={<EventRoute meta={meta} />} />
            <Route path="/events/coming/:sid/:occurrence" element={officer(<EventRoute meta={meta} />)} />
            {/* Schedules: the list and one schedule (pages/Schedules); New schedule and Edit are one form (pages/ScheduleForm) */}
            <Route path="/schedules" element={officer(<SchedulesPage meta={meta} />)} />
            <Route path="/schedules/new" element={officer(<ScheduleForm key="new" meta={meta} edit={false} />)} />
            <Route path="/schedules/:id" element={officer(<SchedulesPage meta={meta} />)} />
            <Route path="/schedules/:id/edit" element={officer(<ScheduleEditRoute meta={meta} />)} />
            <Route path="/members" element={officer(<MembersPage meta={meta} />)} />
            <Route path="/absences" element={<AbsencesPage meta={meta} mine={!meta.viewer.officer} />} />
            <Route path="/applications" element={officer(<ApplicationsPage meta={meta} />)} />
            <Route path="/bank" element={<Navigate to="/members" replace />} />
            <Route path="/admin" element={<Navigate to="/members" replace />} />
            {/* 2026-12-16: Auras is in the Raids list, Ops and Agents are Config tabs; the old addresses open them */}
            <Route path="/auras" element={<Moved to="/raids/auras" />} />
            <Route path="/ops" element={<Moved to="/config" tab="ops" />} />
            <Route path="/agents" element={<Moved to="/config" tab="agents" />} />
            <Route path="/policy" element={officer(<PolicyPage />)} />
            <Route path="/help" element={<HelpPage />} />
            <Route path="/loot" element={officer(<LootPage meta={meta} />)} />
            <Route path="/loot-log" element={<LootLogPage meta={meta} />} />
            <Route path="/professions" element={<ProfessionsPage meta={meta} />} />
            {/* Writs and Crates were panes of Prices until 2026-12-16: their old addresses open the pages */}
            <Route path="/prices/writs" element={<Moved to="/writs" />} />
            <Route path="/prices/crates" element={<Moved to="/crates" />} />
            <Route path="/prices/:pane?" element={pricesTab ? <PricesPage meta={meta} /> : <Navigate to="/me" replace />} />
            <Route path="/writs" element={pricesTab ? <WritsPage /> : <Navigate to="/me" replace />} />
            <Route path="/crates" element={pricesTab ? <CratesPage /> : <Navigate to="/me" replace />} />
            <Route path="/leveling-guide" element={meta.guides ? <LevelingGuidePage meta={meta} /> : <Navigate to="/me" replace />} />
            <Route path="/config" element={officer(<ConfigPage meta={meta} />)} />
            <Route path="/bot" element={officer(<BotPage meta={meta} />)} />
            <Route path="*" element={<Navigate to="/me" replace />} />
          </Routes>
          </Suspense>
        </Box>
      </AppShell.Main>
      <LeaveGuard meta={meta} />
    </AppShell>
    </GuildZone.Provider>
  );
}
