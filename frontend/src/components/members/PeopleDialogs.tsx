import { useEffect, useState } from "react";
import { Button, Group, Loader, Modal, MultiSelect, Select, Stack, Text } from "@mantine/core";
import { api, ApiError, type Character, type MemberRow, type Meta, type PeoplePreview } from "../../api";
import { flexChoices } from "../CharacterTable";
import { fail, ok } from "../Page";
import css from "../../pages/members.module.css";

/** What a pick dialog changes: the member's rank (member ⋮ → Rank…), a character's spec and offspec, or its extra roles
 *  (character ⋮ → Spec… / Extra roles…). */
export type Pick = { kind: "rank"; r: MemberRow } | { kind: "spec"; r: MemberRow; c: Character } | { kind: "flex"; r: MemberRow; c: Character };

type Said = { sentences: string[]; rev?: string } | { error: string } | null;

const errorOf = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : String(e));

/** One pick → the server's preview under it → the write (design §5.58). Every value change asks POST /api/members/set
 *  with `preview` and prints ONLY its sentences (consequences.rank_consequence / spec_consequence / flex_consequence) or
 *  its one-sentence refusal; the button writes with the rev that preview returned (409 when the record moved). */
export function PickModal({ meta, pick, rankChoices, onClose, onDone }: { meta: Meta; pick: Pick | null; rankChoices: string[]; onClose: () => void; onDone: () => void }) {
  const [rank, setRank] = useState<string | null>(null);
  const [spec, setSpec] = useState<string | null>(null);
  const [off, setOff] = useState<string | null>(null);
  const [flex, setFlex] = useState<string[]>([]);
  const [said, setSaid] = useState<Said>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setSaid(null);
    if (!pick) return;
    if (pick.kind === "rank") setRank(pick.r.rank || null);
    else { setSpec(pick.c.spec); setOff(pick.c.offspec); setFlex([...(pick.c.flex || [])]); }
  }, [pick]);

  const body = (): Record<string, unknown> | null => {
    if (!pick) return null;
    if (pick.kind === "rank") return rank && rank !== pick.r.rank ? { rank } : null;
    if (pick.kind === "spec") return spec && (spec !== pick.c.spec || (off || null) !== (pick.c.offspec || null)) ? { character: pick.c.label, spec, offspec: off || "" } : null;
    const choices = flexChoices(meta, pick.c.cls, pick.c.spec, pick.c.offspec);
    const now = flex.filter((x) => choices.includes(x));
    const was = (pick.c.flex || []).filter((x) => choices.includes(x));
    return now.length !== was.length || now.some((x) => !was.includes(x)) ? { character: pick.c.label, flex: now } : null;
  };
  const b = body();
  const key = JSON.stringify(b);
  useEffect(() => {
    if (!pick || !b) { setSaid(null); return; }
    let live = true;
    setSaid(null);
    api.post<PeoplePreview>("/api/members/set", { uid: pick.r.uid, rev: pick.r.characters_rev, ...b, preview: true })
      .then((p) => { if (live) setSaid({ sentences: p.sentences, rev: p.rev }); })
      .catch((e) => { if (live) setSaid({ error: errorOf(e) }); });
    return () => { live = false; };
  }, [key, pick]);  // eslint-disable-line react-hooks/exhaustive-deps

  async function go() {
    if (!pick || !b || !said || "error" in said) return;
    setBusy(true);
    try {
      const x = await api.post<{ message: string }>("/api/members/set", { uid: pick.r.uid, rev: said.rev || pick.r.characters_rev, ...b });
      ok(x.message); onClose();
    } catch (e) { fail(e); } finally { setBusy(false); onDone(); }
  }

  const title = !pick ? "" : pick.kind === "rank" ? `${pick.r.display_name}'s rank` : pick.kind === "spec" ? `${pick.c.label}'s spec` : `${pick.c.label}'s extra roles`;
  const label = !pick ? "" : pick.kind === "rank" ? "Set the rank" : pick.kind === "spec" ? "Save the spec" : "Save the extra roles";
  const specs = pick && pick.kind !== "rank" ? Object.entries(meta.classes[pick.c.cls] || {}).map(([s, role]) => ({ value: s, label: `${s} · ${role}` })) : [];
  const choices = pick && pick.kind === "flex" ? flexChoices(meta, pick.c.cls, pick.c.spec, pick.c.offspec) : [];
  return (
    <Modal opened={pick !== null} onClose={onClose} title={title} centered>
      <Stack gap="md" className={css.touch}>
        {pick?.kind === "rank" && <Select label="Rank" data={rankChoices} value={rank} onChange={setRank} allowDeselect={false} />}
        {pick?.kind === "spec" && (
          <>
            <Select label="Spec" data={specs} value={spec} onChange={(v) => setSpec(v || spec)} allowDeselect={false} />
            <Select label="Offspec" placeholder="No offspec" data={specs} value={off} onChange={setOff} clearable />
          </>
        )}
        {pick?.kind === "flex" && <MultiSelect label="Could also play" placeholder="No extra roles" data={choices} value={flex.filter((x) => choices.includes(x))} onChange={setFlex} />}
        {b && said === null && <Loader size="xs" />}
        {said && "error" in said && <Text size="sm" c="dimmed">{said.error}</Text>}
        {said && "sentences" in said && <Stack gap={4}>{said.sentences.map((s, i) => <Text key={i} size="sm">{s}</Text>)}</Stack>}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" size="sm" onClick={onClose}>Back</Button>
          <Button size="sm" loading={busy} disabled={!b || !said || "error" in said} onClick={go}>{label}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
