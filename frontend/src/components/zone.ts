import { createContext, useContext } from "react";

/** The guild's time zone as the pickers name it ('PT', the server's meta `zone`): App provides it once. */
export const GuildZone = createContext("");
/** Names the guild's zone after a label or a time to pick: 'Starts (PT)', '6:30 PM PT'. */
export function useZone() {
  const zone = useContext(GuildZone);
  return { label: (s: string) => (zone ? `${s} (${zone})` : s), time: (s: string) => (zone ? `${s} ${zone}` : s) };
}
