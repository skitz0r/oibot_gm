import { useState } from "react";
import { Button, Group, Loader, Stack, Text, Tooltip } from "@mantine/core";
import { api, type Board, type Box as ConfirmBoxShape, type EventView, type Meta, type Sheet } from "../../api";
import { ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { ViewSection } from "../Facts";
import { GameIcon } from "../Icons";
import { BoardView } from "../board/BoardView";
import { AutofillModal } from "../board/AutofillModal";
import { boxOf } from "./shared";
import css from "../../pages/listpage.module.css";

/** Role icon + number per short role, red (the Iconography rule: never "2 tanks"); the role's name is the tooltip. */
export function ShortRoles({ meta, roles }: { meta: Meta; roles: Record<string, number> }) {
  return (
    <Group gap={10} wrap="wrap">
      {meta.roles.filter((r) => roles[r]).map((r) => (
        <Group key={r} gap={4} wrap="nowrap">
          <GameIcon meta={meta} kind="role" id={r} size={15} title={r} />
          <Text span fw={700} c="red.4" style={{ fontVariantNumeric: "tabular-nums" }}>{roles[r]}</Text>
        </Group>
      ))}
    </Group>
  );
}

/** The raids the Board draws (those with a board) and the one picked: the raid switch's pick, else the first. Events.tsx
 *  keeps the pick so the Board and the Assignments below it show the same raid. */
export const boardParts = (view: EventView) => view.parts.filter((p) => p.sheet?.board);
export const pickedPart = (view: EventView, pick: string | null) => { const parts = boardParts(view); return parts.find((p) => p.key === pick) || parts[0]; };

/** The event's Board (Main.dc.html): the raid switch `{time} · {Raid}` (a row of buttons that wraps on a phone; none
 *  for a one-raid event), the facts Rosters / Placed / Short, then the picked raid's board, drawn by BoardView
 *  `variant="event"`. Before the lock it is the OFFICERS' board (the owner's tweaks C): who they placed, everyone else in
 *  Not placed — nothing is solved until **Auto-fill groups** (beside Not placed) is pressed: it opens its preview
 *  (AutofillModal: POST /api/run/{key}/autofill `preview`, then `apply` with its token — the owner's pick C, 2026-12-12),
 *  and an auto-fill that wrote nothing elsewhere (MCP) leaves its server sentence under the button. The footer sentence (the server's `footer`) and Undo
 *  my moves (the server's box) while the raid is open or locked — after the lock Auto-fill groups fills only the open
 *  seats and Undo is the officer's last change (2026-11-27). A finished event shows the board as it was locked, read
 *  only; one that never locked (board_state "open") the officers' board as it stood. The page places nobody: every move goes to the server and the board is drawn from the move's own answer
 *  at once (issue #12: one round trip, not the move then a whole-event read). The rest of the page (Placed, Signups,
 *  Role switches) follows on the live `run:` reload the write sets off — the page fetches nothing of its own after a
 *  move, so a drop costs one event read, not two. `sentAt` = when the GET behind `view` was SENT (performance.now): the
 *  move's board is drawn until a view asked for after it arrives, so an older read that lands late never draws the
 *  board back. */
type Answered = { key: string; board: Board; needs?: Sheet["needs"]; rev?: string; at: number };
export function EventBoard({ meta, view, onReload, sentAt = 0, pick: shared, onPick }: { meta: Meta; view: EventView; onReload: () => void; sentAt?: number; pick?: string | null; onPick?: (key: string) => void }) {
  const parts = boardParts(view);
  const [ownPick, setOwnPick] = useState<string | null>(null);  // the raid pick, unless the page shares one (Events: Board + Assignments)
  const pick = onPick ? shared ?? null : ownPick;
  const setPick = onPick || setOwnPick;
  const [answered, setAnswered] = useState<Answered | null>(null);
  const [ask, dialog] = useConfirmBox(["run:"]);
  const [previewing, setPreviewing] = useState(false);
  const part = pickedPart(view, pick);
  if (!part || !part.sheet) return null;
  const words = meta.page_words;
  const finished = view.state === "done" || view.state === "cancelled";
  const short = Object.keys(part.short || {}).length > 0;
  const url = `/api/run/${encodeURIComponent(part.key)}/layout`;
  const af = !finished ? part.autofill : null;  // the server sends it for an open or a locked raid
  const own = answered && answered.key === part.key && answered.at > sentAt ? answered : null;
  const sheet: Sheet = own ? { ...part.sheet, board: own.board, ...(own.needs ? { needs: own.needs } : {}), ...(own.rev ? { rev: own.rev } : {}) } : part.sheet;

  /** Auto-fill groups opens its preview (AutofillModal, the owner's pick C of 2026-12-12): nothing is written before
   *  its Apply, whose answer draws the board at once. */
  const autofill = () => setPreviewing(true);
  const startOver = sheet.state === "open" && !!sheet.board?.rosters.some((r) => r.groups.some((g) => g.length > 0));

  /** Undo my moves: the server's box (its count of this officer's moves); the press sends that box's fp as `seen`, so a
   *  board that changed while it was open brings the fresh box back. */
  async function undo() {
    if (!part.undo_box) return;
    let said = "";
    const done = await ask({
      box: part.undo_box,
      refresh: async (): Promise<ConfirmBoxShape> => {
        try { return (await api.post<{ box: ConfirmBoxShape }>(url, { undo: true, preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
      act: async (fp) => {
        try { said = (await api.post<{ message?: string }>(url, { undo: true, seen: fp })).message || ""; return null; }
        catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (done) { if (said) ok(said); onReload(); }
  }

  /** Add roster N / Remove roster N (the owner, 2026-12-14): the server's box for a locked raid's next or last roster;
   *  nothing is written before its press, and a board that changed while it was open brings the fresh box back. */
  async function rosterAction(verb: "add_roster" | "remove_roster", box: ConfirmBoxShape | null | undefined) {
    if (!box) return;
    const rurl = `/api/run/${encodeURIComponent(part.key)}/${verb}`;
    let said = "";
    const done = await ask({
      box,
      refresh: async (): Promise<ConfirmBoxShape> => {
        try { return (await api.post<{ box: ConfirmBoxShape }>(rurl, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
      act: async (fp) => {
        try { said = (await api.post<{ message?: string }>(rurl, { seen: fp })).message || ""; return null; }
        catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (done) { if (said) ok(said); onReload(); }
  }

  const raidSwitch = parts.length > 1 ? (
    <Group gap="xs" wrap="wrap" role="group" aria-label="Which raid">
      {parts.map((p) => (
        <Button key={p.key} size="sm" variant={p.key === part.key ? "light" : "default"} aria-pressed={p.key === part.key}
          onClick={() => setPick(p.key)}>{p.label}</Button>
      ))}
    </Group>
  ) : undefined;

  return (
    <ViewSection title={finished ? (part.board_state === "open" ? "Board, as it stood" : "Board, as it was locked") : "Board"} action={raidSwitch}>
      <dl className={css.facts} style={{ marginBottom: 12 }}>
        <div><dt>Rosters</dt><dd>{part.rosters_words}</dd></div>
        {part.placed_words && <div><dt>Placed</dt><dd>{part.placed_words}</dd></div>}
        {/* a finished one-raid event says Rostered once, in Details */}
        {part.rostered_words && !(finished && parts.length === 1) && <div><dt>{"Rostered"}</dt><dd>{part.rostered_words}</dd></div>}
        {short && <div><dt>Short</dt><dd><ShortRoles meta={meta} roles={part.short} /></dd></div>}
      </dl>
      <BoardView key={part.key} variant="event" e={sheet} meta={meta} onReload={onReload}
        onBoard={(key, board, needs, rev) => setAnswered({ key, board, needs, rev, at: performance.now() })}
        bankAction={af ? (
          <Stack gap={4} mt={6}>
            <Button variant="light" size="sm" mih={44} disabled={af.working || previewing} onClick={autofill}
              leftSection={af.working ? <Loader size="xs" /> : undefined}>{words.autofill_button}</Button>
            {af.words && <Text size="xs" c={af.failed ? "red.4" : "dimmed"} role="status">{af.words}</Text>}
          </Stack>
        ) : undefined} />
      {!finished && part.footer && (
        <Group justify="space-between" wrap="wrap" gap="sm" mt="md">
          <Text size="sm" c="dimmed">{part.footer}</Text>
          <Group gap="xs">
          {part.add_roster_box && <Button variant="default" size="sm" onClick={() => rosterAction("add_roster", part.add_roster_box)}>{part.add_roster_box.verb}</Button>}
          {part.remove_roster_box && <Button variant="default" size="sm" onClick={() => rosterAction("remove_roster", part.remove_roster_box)}>{part.remove_roster_box.verb}</Button>}
          {part.undo_box ? <Button variant="default" size="sm" onClick={undo}>Undo my moves</Button> : part.undo_why && (
            <Tooltip label={part.undo_why} multiline w={260}>
              <span tabIndex={0} aria-label={part.undo_why}><Button variant="default" size="sm" disabled style={{ pointerEvents: "none" }}>Undo my moves</Button></span>
            </Tooltip>
          )}
          </Group>
        </Group>
      )}
      {dialog}
      {previewing && sheet.board && (
        <AutofillModal meta={meta} runKey={part.key} title={words.autofill_button} before={sheet.board} canStartOver={startOver}
          opened={previewing} onClose={() => setPreviewing(false)}
          onApplied={(a) => { if (a.board) setAnswered({ key: part.key, board: a.board, needs: a.needs as Sheet["needs"], rev: a.rev, at: performance.now() }); if (a.message) ok(a.message); onReload(); }} />
      )}
    </ViewSection>
  );
}
