import { Box, Group, Text, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";

/** Success toast. A string with newlines shows one line per line (the server's multi-line replies: what happened, then the ripple). */
export const ok = (message: React.ReactNode) => notifications.show({ message: typeof message === "string" && message.includes("\n") ? <span style={{ whiteSpace: "pre-line" }}>{message}</span> : message, color: "teal" });
/** A refusal as a red toast; a multi-line server message (a seed result naming each refusal) keeps its line breaks, as `ok`'s does. */
export const fail = (e: unknown) => {
  const m = (e as Error).message || "The site couldn't finish that. Reload the page to see what was saved.";
  notifications.show({ message: m.includes("\n") ? <span style={{ whiteSpace: "pre-line" }}>{m}</span> : m, color: "red" });
};

/** `beside`: a control on the title's own line (the Prices page's Market / Your holdings switch). An empty `title` draws
 *  no heading (a page drawn as another page's tab keeps only its `right` controls). */
export function PageTitle({ title, intro, right, beside }: { title: string; intro?: React.ReactNode; right?: React.ReactNode; beside?: React.ReactNode }) {
  const heading = title ? <Title order={1} size="h2">{title}</Title> : null;
  return (
    <Group justify="space-between" align="flex-start" wrap="wrap">
      <Box style={{ minWidth: 0, flex: "1 1 320px" }}>
        {beside ? <Group gap="lg" wrap="wrap">{heading}{beside}</Group> : heading}
        {intro && <Text c="dimmed" size="sm" mt={4}>{intro}</Text>}
      </Box>
      {right}
    </Group>
  );
}

export function CardHeader({ title, hint, action }: { title: string; hint?: string; action?: React.ReactNode }) {
  return (
    <Group justify="space-between" px="md" py="sm" wrap="wrap" style={{ borderBottom: "1px solid var(--mantine-color-slate-5)" }}>
      <Group gap="sm"><Title order={2} size="h5">{title}</Title>{hint && <Text size="xs" c="dimmed">{hint}</Text>}</Group>
      {action}
    </Group>
  );
}

/** A section's small heading. `plain`: lower case, the way the Rosters and Raids pages read (no shouting eyebrows). */
export function Eyebrow({ children, plain = false }: { children: React.ReactNode; plain?: boolean }) {
  return plain ? <Text size="xs" fw={700} c="dimmed" style={{ letterSpacing: ".02em" }}>{children}</Text>
    : <Text size="xs" fw={700} tt="uppercase" c="dimmed" style={{ letterSpacing: ".08em" }}>{children}</Text>;
}
