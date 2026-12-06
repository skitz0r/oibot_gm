// The worker that reads a member's TradeSkillMaster file off the page's thread (spec 2026-12-05-holdings-design.md,
// "How holdings reach the site"). In: {text, world?}. Out: {read} (the worlds, or the sentence refusing the file), or
// {body} when a world is given or the file holds exactly one. The text itself never leaves the worker.
import { bodyFor, worldsIn, type HoldingsBody, type TsmRead } from "./tsmFile";

export type TsmAsk = { text: string; world?: string };
export type TsmReply = { read: TsmRead } | { body: HoldingsBody };

const ctx = self as unknown as { onmessage: ((e: MessageEvent<TsmAsk>) => void) | null; postMessage: (m: TsmReply) => void };

ctx.onmessage = (e) => {
  const { text, world } = e.data;
  if (world !== undefined) {
    ctx.postMessage({ body: bodyFor(text, world) });
    return;
  }
  const read = worldsIn(text);
  ctx.postMessage(read.ok && read.worlds.length === 1 ? { body: bodyFor(text, read.worlds[0]) } : { read });
};
