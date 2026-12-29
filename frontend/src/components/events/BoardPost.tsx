import { useState } from "react";
import { Group, Select, Button, Checkbox, Stack, Textarea } from "@mantine/core";
import { api, type Box, type EventView } from "../../api";
import { useConfirmBox } from "../ConfirmBox";
import { fail, ok } from "../Page";
import { boxOf } from "./shared";

type Channel = NonNullable<Box["channel"]>;

/** The box's one select, "Post to" (the server's label and channels), opening on where the post goes now. Kept as the
 *  box's own field (as LockBox keeps its choice); the pick is read at the press. */
function ChannelPick({ channel, onPick }: { channel: Channel; onPick: (value: string | null) => void }) {
  const [value, setValue] = useState<string | null>(channel.value);
  return (
    <Select label={channel.label} data={channel.options} value={value} searchable allowDeselect={false}
      comboboxProps={{ withinPortal: true }} onChange={(v) => { setValue(v); onPick(v); }} />
  );
}

/** One of the box's ticks (`box.confirm` — a Raid team's Ask everyone on the roster to confirm; `box.ping` — Ping everyone on the roster; `box.ping_jobs` — Ping everyone with an assignment); read at the press like the channel. */
function PingTick({ ping, onPick }: { ping: NonNullable<Box["ping"]>; onPick: (value: boolean) => void }) {
  const [on, setOn] = useState(ping.value);
  return <Checkbox label={ping.label} checked={on} onChange={(e) => { const v = e.currentTarget.checked; setOn(v); onPick(v); }} />;
}

/** Post board (design 2026-11-27-post-board): the SERVER's box — its title (Post board, or Update board post while a
 *  post is up), the one select, the one tick and Back · Post, no sentences (the owner's exception to the Confirm rule). The press sends
 *  the box's fp as `seen` and the picked channel: a box that changed comes back fresh (409) and waits again; a refusal
 *  is its one sentence with Back alone. Nothing here composes a word. */
export function useBoardPost(ev: EventView, onChanged: () => void): [() => Promise<void>, React.ReactNode] {
  const [ask, dialog] = useConfirmBox(["run:"]);
  const url = `/api/event/${encodeURIComponent(ev.key)}/board`;
  async function open() {
    const preview = async (): Promise<Box> => {
      try { return (await api.post<{ box: Box }>(url, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
    };
    let first: Box;
    try { first = await preview(); } catch (e) { fail(e); return; }
    const pick = { value: first.channel?.value ?? null, ping: first.ping?.value ?? false, ping_jobs: first.ping_jobs?.value ?? false, confirm: first.confirm?.value };
    const said = { text: "" };
    const done = await ask({
      box: first, refresh: preview,
      fields: first.channel ? (
        <Stack gap="sm">
          <ChannelPick channel={first.channel} onPick={(v) => { pick.value = v; }} />
          {first.confirm && <PingTick ping={first.confirm} onPick={(v) => { pick.confirm = v; }} />}
          {first.ping && <PingTick ping={first.ping} onPick={(v) => { pick.ping = v; }} />}
          {first.ping_jobs && <PingTick ping={first.ping_jobs} onPick={(v) => { pick.ping_jobs = v; }} />}
        </Stack>
      ) : undefined,
      act: async (fp) => {
        try { said.text = (await api.post<{ message: string }>(url, { seen: fp, channel: pick.value, ping: pick.ping, ping_jobs: pick.ping_jobs, confirm: pick.confirm })).message; return null; }
        catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (done) { if (said.text) ok(said.text); onChanged(); }
  }
  return [open, dialog];
}

/** Message the roster's one text box (`box.text`), kept as the box's own field and read at the press. */
function MessageText({ text, onType }: { text: NonNullable<Box["text"]>; onType: (value: string) => void }) {
  const [value, setValue] = useState("");
  return (
    <Textarea label={text.label} value={value} maxLength={text.max} autosize minRows={3} maxRows={10} data-autofocus
      onChange={(e) => { const v = e.currentTarget.value; setValue(v); onType(v); }} />
  );
}

/** Message the roster (Jon, 2026-12-13): the SERVER's box (consequences.roster_message_box) — where the words go, who
 *  is pinged — with its one text box, Back · Send. Send with nothing written says the box's `empty` sentence and
 *  waits; a roster or post that changed meanwhile comes back fresh (409); a refusal is its one sentence. */
export function useRosterMessage(ev: EventView, onChanged: () => void): [() => Promise<void>, React.ReactNode] {
  const [ask, dialog] = useConfirmBox(["run:"]);
  const url = `/api/event/${encodeURIComponent(ev.key)}/board/message`;
  async function open() {
    const preview = async (): Promise<Box> => {
      try { return (await api.post<{ box: Box }>(url, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
    };
    let first: Box;
    try { first = await preview(); } catch (e) { fail(e); return; }
    const typed = { text: "" };
    const said = { text: "" };
    const done = await ask({
      box: first, refresh: preview,
      fields: first.text ? <MessageText text={first.text} onType={(v) => { typed.text = v; }} /> : undefined,
      act: async (fp) => {
        if (first.text && !typed.text.trim()) throw new Error(first.text.empty);
        try { said.text = (await api.post<{ message: string }>(url, { seen: fp, text: typed.text })).message; return null; }
        catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (done) { if (said.text) ok(said.text); onChanged(); }
  }
  return [open, dialog];
}

/** Send confirmation reminder (Jon, 2026-12-28): the SERVER's box (consequences.confirm_reminder_box) — how many are
 *  pinged and where. A press sends its fp; an answer given meanwhile brings the fresh box (409). */
export function useConfirmReminder(ev: EventView, onChanged: () => void): [() => Promise<void>, React.ReactNode] {
  const [ask, dialog] = useConfirmBox(["run:"]);
  const url = `/api/run/${encodeURIComponent(ev.key)}/remind`;
  async function open() {
    const preview = async (): Promise<Box> => {
      try { return (await api.post<{ box: Box }>(url, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
    };
    let first: Box;
    try { first = await preview(); } catch (e) { fail(e); return; }
    const said = { text: "" };
    const done = await ask({
      box: first, refresh: preview,
      act: async (fp) => {
        try { said.text = (await api.post<{ message: string }>(url, { seen: fp })).message; return null; }
        catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (done) { if (said.text) ok(said.text); onChanged(); }
  }
  return [open, dialog];
}

/** Post roster, the main button of a Raid team event until its roster is posted (it sits where Lock now does). */
export function PostRosterButton({ ev, onChanged }: { ev: EventView; onChanged: () => void }) {
  const [open, dialog] = useBoardPost(ev, onChanged);
  return <><Button onClick={open}>{ev.board_post?.button}</Button>{dialog}</>;
}

/** The buttons under the board (open or locked events): the server's words — Message the roster while a post is up,
 *  Send confirmation reminder on a posted Raid team roster with its buttons on, then Post board or Update board post
 *  (a Raid team event's first post is the header's Post roster). */
export function BoardPostButton({ ev, onChanged }: { ev: EventView; onChanged: () => void }) {
  const [open, dialog] = useBoardPost(ev, onChanged);
  const [message, messageDialog] = useRosterMessage(ev, onChanged);
  const [remind, remindDialog] = useConfirmReminder(ev, onChanged);
  if (!ev.board_post?.button || (ev.raid_team && ev.state === "open")) return null;
  return (
    <>
      <Group justify="flex-end" mt="xs" mb="md" px={20} gap="sm">
        {ev.board_post.message && <Button variant="default" onClick={message}>{ev.board_post.message}</Button>}
        {ev.board_post.remind && <Button variant="default" onClick={remind}>{ev.board_post.remind}</Button>}
        <Button variant="default" onClick={open}>{ev.board_post.button}</Button>
      </Group>
      {dialog}
      {messageDialog}
      {remindDialog}
    </>
  );
}
