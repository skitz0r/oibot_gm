import { Stack } from "@mantine/core";
import type { Meta } from "../api";
import { GuideLibrary } from "../components/GuideLibrary";
import { GuideTools } from "../components/GuideTools";
import { PageTitle } from "../components/Page";

/** /leveling-guide: the rail's Tools entry where the game version has the tool (meta.guides, §5.55) — the guild's own
 *  guides, then the member's own RestedXP guide. It was the Me page's second tab until 2026-12-16 (the owner); an old
 *  /me?tab=guide link lands here. */
export function LevelingGuidePage({ meta }: { meta: Meta }) {
  return (
    <Stack gap="lg">
      <PageTitle title="Leveling guide" />
      <GuideLibrary />
      <GuideTools meta={meta} />
    </Stack>
  );
}
