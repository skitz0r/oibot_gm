// The worker that reads a member's TradeSkillMaster file off the page's thread (spec 2026-12-05-holdings-design.md,
// "How holdings reach the site"). In: {file} (the File the member picked or dropped: its text is read HERE, so it never
// enters the page's memory), then, when the file holds several game worlds, {world}. Out: {read} (the worlds to pick
// from, or NOT_TSM refusing the file — also when the browser can't read it, never the browser's own words), or {body, who}
// (who = which character holds each item, for the page only) when a world is given or the file holds exactly one. The text never leaves the worker and is kept only until it has
// answered, or, while the page asks which world, until the page answers {world} or terminates it.
import { NOT_TSM, bodyFor, forgetText, heldBy, worldsIn, type HeldBy, type HoldingsBody, type TsmRead } from "./tsmFile";

export type TsmAsk = { file: File } | { world: string };
export type TsmReply = { read: TsmRead } | { body: HoldingsBody; who: HeldBy };

const ctx = self as unknown as { onmessage: ((e: MessageEvent<TsmAsk>) => void) | null; postMessage: (m: TsmReply) => void };

let text: string | null = null;  // only while the page picks a world

function answer(m: TsmReply, keep = false): void {
  if (!keep) { text = null; forgetText(); }
  ctx.postMessage(m);
}

ctx.onmessage = async (e) => {
  try {
    if ("world" in e.data) {
      if (text === null) { answer({ read: { ok: false, error: NOT_TSM } }); return; }
      answer({ body: bodyFor(text, e.data.world), who: heldBy(text, e.data.world) });
      return;
    }
    text = await e.data.file.text();
    const read = worldsIn(text);
    if (read.ok && read.worlds.length === 1) answer({ body: bodyFor(text, read.worlds[0]), who: heldBy(text, read.worlds[0]) });
    else answer({ read }, read.ok);
  } catch {
    answer({ read: { ok: false, error: NOT_TSM } });  // moved, unreadable or not text: the reader's sentence, never the browser's
  }
};
