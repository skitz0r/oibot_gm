import { Stack } from "@mantine/core";
import type { Meta } from "../api";
import { PageTitle } from "../components/Page";
import { Awards } from "../components/loot/Awards";

/** The guild's award log, for everyone logged in to this guild (D2; nothing of it is public): the same list as the
 *  officers' Loot › Awards, read only. Officers see the RC response, replaces and note there and here; the server sends
 *  them only to officers. Officers add a night's loot on Loot (Add from RC, design §5.72). */
export function LootLogPage({ meta }: { meta: Meta }) {
  return (
    <Stack gap="lg">
      <PageTitle title="Loot log" />
      <Awards meta={meta} />
    </Stack>
  );
}
