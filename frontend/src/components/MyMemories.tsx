import { useState } from "react";
import { Box, Button, Group, Modal, Text } from "@mantine/core";
import { api, type MemoryPage, type MemoryRow } from "../api";
import { CardLine } from "./CardLine";
import { fail, ok } from "./Page";
import { useConfirm } from "./ConfirmModal";
import css from "../pages/me.module.css";

/** Me: what the bot remembers THIS member saying (design §5.61), one line with how many, and Show opens
 *  the list, newest first, with Forget on each — the server's sentence first, then the write. Shown only when a channel of the guild remembers (the page passes memory_on). */
export function MyMemories({ page, onChanged }: { page: MemoryPage; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [ask, confirmDialog] = useConfirm();
  async function forget(r: MemoryRow) {
    try {
      const p = await api.post<{ sentences: string[] }>(`/api/me/memories/${r.id}/forget`, { preview: true });
      if (!(await ask({ title: "Forget this?", message: p.sentences.join(" "), confirmLabel: "Forget", color: "red" }))) return;
      const x = await api.post<{ message: string }>(`/api/me/memories/${r.id}/forget`, {});
      ok(x.message); onChanged();
    } catch (e) { fail(e); }
  }
  const title = "What the bot remembers you saying";
  return (
    <>
      <CardLine title={title} value={page.total === 0
        ? "Nothing remembered yet. In a channel where the bot remembers, what you say that others could ask about later shows here, and you can make it forget any of it."
        : page.total === 1 ? "1 thing" : `${page.total} things`}>
        {page.total > 0 && <Button size="compact-sm" variant="default" aria-label={`Show ${title.toLowerCase()}`} onClick={() => setOpen(true)}>Show</Button>}
      </CardLine>
      <Modal opened={open && page.total > 0} onClose={() => setOpen(false)} title={title} size="xl" centered>
        {page.rows.map((r) => (
          <Group key={r.id} className={css.line} justify="space-between" wrap="nowrap" align="flex-start" py="xs">
            <Box style={{ minWidth: 0 }}>
              <Text size="xs" c="dimmed">{r.when} · #{r.channel_name}</Text>
              <Text size="sm" style={{ overflowWrap: "anywhere" }}>{r.text}</Text>
            </Box>
            <Button size="compact-sm" variant="default" style={{ flexShrink: 0 }} onClick={() => forget(r)}>Forget</Button>
          </Group>
        ))}
        {page.more && <Text size="xs" c="dimmed" mt="xs">The newest {page.rows.length} of {page.total}. Officers see the whole list on the Ops page.</Text>}
      </Modal>
      {confirmDialog}
    </>
  );
}
