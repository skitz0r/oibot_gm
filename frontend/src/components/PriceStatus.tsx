import { Text } from "@mantine/core";

/** THE prices status line under a price page's title (Prices, Writs, Crates): the server's words — how recent the prices
 *  are ("Prices as of Wed 16 Dec 2:20 PM"), or why there are none — and, on Prices, when the bot looks again. Nothing
 *  when the server has no words. */
export function PriceStatus({ words, checked }: { words: string; checked?: string }) {
  if (!words) return null;
  return <Text size="sm" c="dimmed" mt={-8}>{words}{checked ? ` · ${checked}` : ""}</Text>;
}
