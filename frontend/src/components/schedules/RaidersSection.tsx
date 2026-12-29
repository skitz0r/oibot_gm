import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Anchor, Box as MBox, Button, Group, Stack, Text, Tooltip } from "@mantine/core";
import { api, ApiError, type Box, type ComingView, type Meta, type ScheduleView } from "../../api";
import { Facts, ViewSection } from "../Facts";
import { GameIcon } from "../Icons";
import { guardClick } from "../LeaveGuard";
import { fail, ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { boxOf } from "../events/shared";
import { classColour } from "../../theme";
import css from "../../pages/listpage.module.css";

type Week = NonNullable<NonNullable<ScheduleView["raiders"]>["forecast"]>[number];

/** The Raiders section, read-only (who is a raider is the Members page's): how many for how many seats, what they are
 *  short (role icon + number), the next four weeks in words, then one name per line. Under the facts, each short night
 *  of the next four weeks: its start, what is short, who is away (in the tooltip) and Open this event early — the
 *  night's own box from the Events page's coming-up view, greyed with the server's sentence while it can't open; a
 *  night with an event links it. */
export function RaidersSection({ view, meta }: { view: ScheduleView; meta: Meta }) {
  const r = view.raiders!;
  const sid = view.id;
  const navigate = useNavigate();
  const [opening, setOpening] = useState<string | null>(null);
  const [said, setSaid] = useState<Record<string, string>>({});
  const [ask, openDialog] = useConfirmBox(["run:", "config"]);

  /** Open this run early: the coming-up night's own box (Events page, event_view.coming_json), pressed with its fp */
  async function openEarly(f: Week) {
    setOpening(f.occurrence);
    const url = `/api/event/coming/${encodeURIComponent(sid)}/${encodeURIComponent(f.occurrence)}`;
    let night: ComingView;
    try { night = await api.get<ComingView>(url); } catch (e) {
      const b = e instanceof ApiError && e.status === 404 ? (e.body as { error?: string; key?: string | null } | undefined) : undefined;
      if (b?.key) navigate(`/events/${encodeURIComponent(b.key)}`);
      else if (b?.error) setSaid((s) => ({ ...s, [f.occurrence]: b.error! }));
      else fail(e);
      setOpening(null);
      return;
    } finally { setOpening(null); }
    if (!night.box) { setSaid((s) => ({ ...s, [f.occurrence]: night.why || "" })); return; }
    let key = "";
    let message = "";
    const done = await ask({
      box: night.box,
      refresh: async (): Promise<Box> => { const v = await api.get<ComingView>(url); return v.box || night.box!; },
      act: async (fp) => {
        try {
          const x = await api.post<{ message: string; key: string }>(`/api/raid/${encodeURIComponent(night.open.raid)}/open`,
            { start: night.open.start_iso, schedule: night.open.schedule, occurrence: night.open.occurrence, seen: fp });
          key = x.key; message = x.message;
          return null;
        } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (done && key) { ok(message); navigate(`/events/${encodeURIComponent(key)}`); }
  }

  const facts = [
    { label: "Raiders", value: r.words },
    ...(r.expected ? [{ label: "Expected", value: r.expected }] : []),
    ...(r.short ? [{ label: "Raiders are short", value: "" }] : []),
    ...(r.outlook ? [{ label: "Next four weeks", value: r.outlook }] : []),
  ];
  const weeks = (r.forecast || []).filter((f) => Object.keys(f.short).length > 0 || f.away.length > 0);
  return (
    <ViewSection title="Raiders">
      <div className={css.touch}>
      <Stack gap="md">
        <MBox style={{ minWidth: 0 }}>
          <Facts items={facts} show={(f) => (f.label === "Raiders are short" ? <ShortIcons meta={meta} short={r.short!} /> : undefined)} />
        </MBox>
        {weeks.length > 0 && (
          <div className={css.nights} aria-label="Next four weeks">
            {weeks.map((f) => (
              <div key={f.occurrence} className={css.night}>
              <Group gap="sm" wrap="wrap" align="center">
                <Tooltip label={f.away.join(", ")} disabled={!f.away.length}>
                  {f.key
                    ? <Anchor component={Link} to={`/events/${encodeURIComponent(f.key)}`} onClick={guardClick(`/events/${encodeURIComponent(f.key)}`)} size="sm" fw={600}>{f.when}</Anchor>
                    : <Text size="sm" fw={600}>{f.when}</Text>}
                </Tooltip>
                <ShortIcons meta={meta} short={f.short} />
                {f.away_words && <Tooltip label={f.away.join(", ")}><Text span size="sm" c="dimmed">{f.away_words}</Text></Tooltip>}
                {!f.key && f.can_open && Object.keys(f.short).length > 0 && <Button size="compact-sm" variant="default" loading={opening === f.occurrence} onClick={() => openEarly(f)}>Open this event early</Button>}
              </Group>
              {!f.key && !f.can_open && f.why && Object.keys(f.short).length > 0 && <Text size="xs" c="dimmed">{f.why}</Text>}
              {said[f.occurrence] && <Text size="xs" c="dimmed">{said[f.occurrence]}</Text>}
              </div>
            ))}
          </div>
        )}
        {r.rows.length > 0 && (
          <div className={css.people}>
            {r.rows.map((x) => (
              <Group key={x.uid} gap={6} wrap="nowrap">
                <GameIcon meta={meta} kind="spec" id={`${x.cls}:${x.spec}`} size={18} title={x.spec} />
                <Tooltip label={x.display_name}><Text size="sm" fw={600} c={classColour(meta, x.cls)} truncate style={{ flex: 1, minWidth: 0 }}>{x.character}</Text></Tooltip>
              </Group>
            ))}
          </div>
        )}
      </Stack>
      </div>
      {openDialog}
    </ViewSection>
  );
}

/** What is short, by role: the role icon and the number (the Iconography rule — no word beside an icon). */
function ShortIcons({ meta, short }: { meta: Meta; short: Record<string, number> }) {
  return (
    <Group gap={10} wrap="nowrap" component="span">
      {Object.entries(short).map(([role, n]) => (
        <Group key={role} gap={3} wrap="nowrap" component="span">
          <GameIcon meta={meta} kind="role" id={role} size={16} title={role} />
          <Text span size="sm" fw={700} c="red">{n}</Text>
        </Group>
      ))}
    </Group>
  );
}
