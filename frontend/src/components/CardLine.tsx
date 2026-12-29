import { Box, Group, Text } from "@mantine/core";
import css from "../pages/me.module.css";

/** One line of a card of lines (the Me page's last card and My regular raids): what it is, its value under it, and at the
 *  right the one control that acts on it, which never shrinks. */
export function CardLine({ title, value, children }: { title: React.ReactNode; value?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <Group className={css.line} justify="space-between" wrap="nowrap" px="md" py="sm">
      <Box style={{ minWidth: 0 }}>
        <Text component="div" size="sm" fw={600}>{title}</Text>
        {value && <Text component="div" size="xs" c="dimmed">{value}</Text>}
      </Box>
      {children && <Box style={{ flexShrink: 0 }}>{children}</Box>}
    </Group>
  );
}
