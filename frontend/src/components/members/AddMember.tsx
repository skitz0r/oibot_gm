import { useState } from "react";
import { Button, Select } from "@mantine/core";
import { IconUserPlus } from "@tabler/icons-react";
import { api } from "../../api";
import { fail } from "../Page";

type Newcomers = { rows: { uid: string; name: string }[]; empty: string };

/** The Members page's Add a member (the owner, 2026-12-06): a button that becomes a search over the people in the
 *  Discord server with no record yet (GET /api/members/unregistered, read on each press; the server's `empty` sentence
 *  when there is nobody). Picking one hands them to the page, which edits them in MemberEdit; nothing is written here. */
export function AddMember({ disabled, onPick }: { disabled: boolean; onPick: (p: { uid: string; name: string }) => void }) {
  const [picking, setPicking] = useState(false);
  const [people, setPeople] = useState<Newcomers | null>(null);
  const start = () => {
    setPicking(true);
    setPeople(null);
    api.get<Newcomers>("/api/members/unregistered").then(setPeople).catch((e) => { setPicking(false); fail(e); });
  };
  const pick = (uid: string | null) => {
    const p = people?.rows.find((x) => x.uid === uid);
    if (!p) return;
    setPicking(false);
    onPick(p);
  };
  if (!picking) return <Button variant="default" leftSection={<IconUserPlus size={15} />} disabled={disabled} onClick={start}>Add a member</Button>;
  return (
    <Select w={{ base: "100%", sm: 260 }} searchable autoFocus defaultDropdownOpened aria-label="Add a member" placeholder={people ? "Find someone in the server" : "Loading…"}
      data={(people?.rows || []).map((p) => ({ value: p.uid, label: p.name }))} value={null} onChange={pick} onBlur={() => setPicking(false)}
      nothingFoundMessage={people ? people.empty || "Nobody without a record matches. Clear the search to see them all." : undefined} />
  );
}
