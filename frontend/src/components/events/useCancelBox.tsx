import { api, type Box, type EventView } from "../../api";
import { ok } from "../Page";
import { useConfirmBox } from "../ConfirmBox";
import { boxOf } from "./shared";

/** THE Cancel event press (the event page's foot and Edit event's): the server's box, asked again while it is open (its
 *  `preview`), pressed with the fp of the box on screen; a stale or refused box comes back and waits. `onDone` runs once
 *  the event is cancelled. `cancel` is null when this event can't be cancelled now. */
export function useCancelBox(ev: EventView | null, onDone: () => void): [(() => Promise<void>) | null, React.ReactNode] {
  const [ask, dialog] = useConfirmBox(["run:", "member"]);
  const box = ev?.actions.cancel ? ev.boxes.cancel : null;
  if (!ev || !box) return [null, dialog];
  const url = `/api/run/${encodeURIComponent(ev.key)}/cancel`;
  async function cancel() {
    let said = "";
    const done = await ask({
      box: box!,
      refresh: async (): Promise<Box> => {
        try { return (await api.post<{ box: Box }>(url, { preview: true })).box; } catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
      act: async (fp) => {
        try { said = (await api.post<{ message: string }>(url, { seen: fp, notify: false })).message; return null; }
        catch (e) { const b = boxOf(e); if (b) return b; throw e; }
      },
    });
    if (!done) return;
    if (said) ok(said);  // no line: the event was already cancelled (`done`), the page reloads
    onDone();
  }
  return [cancel, dialog];
}
