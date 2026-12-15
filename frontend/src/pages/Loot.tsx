import { useState } from "react";
import { Button, Group, Stack, Tabs } from "@mantine/core";
import { useSearchParams } from "react-router-dom";
import type { Meta } from "../api";
import { PageTitle } from "../components/Page";
import { Awards } from "../components/loot/Awards";
import { Raiders } from "../components/loot/Raiders";
import { Imports } from "../components/loot/Imports";
import { RcImport } from "../components/loot/RcImport";
import { ManualAdd } from "../components/loot/ManualAdd";

const TABS = ["raiders", "awards", "imports"] as const;

/** Loot (officers, design §5.73): the loot RC pastes recorded, to read and to query. Raiders (who is due: raids since a
 *  major, a stack per raid; a row opens to their awards), Awards (every award with a search and filters) and Imports
 *  (each paste, with Undo); Add from RC pastes an export (design §5.72), Add loot records one award by hand (§5.74). The live council's tabs (Tonight, History,
 *  Precedents, Items, Wishlists, Appeals, Companions) are hidden for now (Jon, 2026-12-12); their data and routes stay. */
export function LootPage({ meta }: { meta: Meta }) {
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") || "") ? (params.get("tab") as string) : "raiders";
  const [adding, setAdding] = useState(false);
  const [manual, setManual] = useState(false);
  const go = (t: string) => setParams((p) => { const n = new URLSearchParams(p); n.set("tab", t); return n; }, { replace: true });
  return (
    <Stack gap="lg">
      <PageTitle title="Loot" right={<Group gap="sm"><Button variant="default" onClick={() => setManual(true)}>Add loot</Button><Button onClick={() => setAdding(true)}>Add from RC</Button></Group>} />
      {adding && <RcImport meta={meta} onClose={() => setAdding(false)} onDone={() => undefined} />}
      {manual && <ManualAdd onClose={() => setManual(false)} onDone={() => undefined} />}
      <Tabs value={tab} onChange={(v) => v && go(v)} keepMounted={false}>
        <Tabs.List mb="md">
          <Tabs.Tab value="raiders">Raiders</Tabs.Tab>
          <Tabs.Tab value="awards">Awards</Tabs.Tab>
          <Tabs.Tab value="imports">Imports</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="raiders"><Raiders meta={meta} /></Tabs.Panel>
        <Tabs.Panel value="awards"><Awards meta={meta} /></Tabs.Panel>
        <Tabs.Panel value="imports"><Imports /></Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
