import { useState } from "react";
import { Stack, Text } from "@mantine/core";
import { api, type Absence, type AbsenceCleared, type AbsencePreview } from "../api";
import { fail, ok } from "../components/Page";
import { useConfirm } from "../components/ConfirmModal";

/** "I'm back" on the web (design §3.3 cluster B): the server's preview first (which sheets re-open; a seat handed back
 *  stays handed back), then the clear — the same verb as the absences card's I'm back, /me absent clear and /roster back.
 *  `who` null = your own absence (I'm back); a member = an officer removing theirs (Remove absence). Returns the press handler and the dialog. */
export function useImBack(onDone: () => void): [(a: Absence, who?: { uid: string; display_name: string } | null) => Promise<void>, React.ReactNode, string | null] {
  const [ask, dialog] = useConfirm();
  const [busy, setBusy] = useState<string | null>(null);
  async function press(a: Absence, who: { uid: string; display_name: string } | null = null) {
    const path = who ? "/api/members/absence/clear" : "/api/me/absence/clear";
    const body = { ...(who ? { uid: who.uid } : {}), start: a.start };
    setBusy(`${who?.uid ?? "me"}${a.start}`);
    try {
      const p = await api.post<AbsencePreview>(path, { ...body, preview: true });
      const message = (p.sentences || []).join("\n");  // THE I'm back confirm (consequences.back_consequence), never the browser's words
      if (!(await ask(who ? { title: `Remove ${who.display_name}'s absence?`, message, confirmLabel: "Remove absence" }
        : { title: "Back after all?", message, confirmLabel: "I'm back" }))) return;
      const x = await api.post<AbsenceCleared>(path, body);
      ok(<Stack gap={2}><Text size="sm" fw={600}>{x.message.split("\n")[0]}</Text>{x.lines.map((l, i) => <Text key={i} size="sm">{l}</Text>)}</Stack>);
      onDone();
    } catch (e) { fail(e); } finally { setBusy(null); }
  }
  return [press, dialog, busy];
}
