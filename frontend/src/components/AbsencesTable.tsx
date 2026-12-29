import { useEffect, useState } from "react";
import { ActionIcon, Badge, Box, Card, Menu, Text } from "@mantine/core";
import { IconDotsVertical } from "@tabler/icons-react";
import { api, type AbsenceRow, type AbsencesAnswer } from "../api";
import { fail } from "./Page";
import { useLive } from "../hooks/useLive";
import { useImBack } from "../hooks/useImBack";
import css from "../pages/members.module.css";

/** The Absences page's List (GET /api/absences, chronological; `mine` = GET /api/me/absences): who · the days in words ·
 *  the reason · who recorded it · a ⋮ with Change absence… (`onChange`) and Remove absence… (an officer, for someone) or
 *  I'm back (your own). One row per absence on a grid; on a phone each is a card with When and Reason stacked under the
 *  name (design §5.58 phase 3). `past` = past absences too. Test puppets only for the officer running the rehearsal (the
 *  server filters). */
export function AbsencesTable({ mine, past, reloadKey, onChange }: { mine?: boolean; past: boolean; reloadKey?: number; onChange: (r: AbsenceRow) => void }) {
  const [rows, setRows] = useState<AbsenceRow[] | null>(null);
  // "today" is the GUILD's local date from the server: a browser's UTC date runs a day ahead on a US evening and would
  // hide the actions on an absence that ends today
  const [today, setToday] = useState<string>("");
  const path = mine ? "/api/me/absences" : "/api/absences";
  const load = () => api.get<AbsencesAnswer>(`${path}${past ? "?all=true" : ""}`).then((d) => { setRows(d.rows); setToday(d.today); }).catch(fail);
  useEffect(() => { load(); }, [past, reloadKey, path]);  // eslint-disable-line react-hooks/exhaustive-deps
  useLive(load, ["member"]);
  const [back, dialog] = useImBack(load);
  const heads = mine ? ["When", "Reason", ""] : ["Member", "When", "Reason", "Recorded by", ""];
  return (
    <Card className={css.touch} p={0}>
      <div className={mine ? css.absHeadMine : css.absHead}>
        {heads.map((h, i) => <Text key={i} size="xs" fw={700} c="dimmed">{h}</Text>)}
      </div>
      {rows === null && <Text c="dimmed" size="sm" p="md">Loading…</Text>}
      {rows?.length === 0 && (
        <Text c="dimmed" size="sm" p="md">{mine ? (past ? "You have no absences on file. " : "You have no absences coming up. ") + "Add an absence when you'll miss a raid."
          : (past ? "No absences on file. " : "Nobody is away. ") + "Add an absence when someone will miss a raid."}</Text>
      )}
      {rows?.map((r) => {
        const live = !r.end || !today || r.end >= today;
        const who = { uid: r.uid, display_name: r.display_name };
        return (
          <div key={`${r.uid}${r.start}`} className={mine ? css.absRowMine : css.absRow}>
            {!mine && (
              <Box className={css.absWho}>
                <Text size="sm" fw={600}>{r.display_name}</Text>
                {r.test && <Badge size="xs" variant="outline" color="violet" tt="none">puppet</Badge>}
              </Box>
            )}
            <Box className={css.absWhen}>
              <Text size="sm">{r.span}</Text>
              {r.current && <Text size="xs" c="dimmed">away now</Text>}
            </Box>
            <Box className={css.absReason}><Text size="sm" c={r.reason ? undefined : "dimmed"}>{r.reason || "No reason given"}</Text></Box>
            {!mine && <Box className={css.absRecorded}><Text size="sm" c="dimmed"><span className={css.absBy}>recorded by </span>{r.by === r.display_name ? "themselves" : r.by}</Text></Box>}
            <Box className={css.absBack}>{live && (
              <Menu position="bottom-end" withinPortal>
                <Menu.Target><ActionIcon variant="subtle" color="gray" aria-label={mine ? `Your absence ${r.span}` : `${r.display_name}'s absence ${r.span}`}><IconDotsVertical size={18} /></ActionIcon></Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item onClick={() => onChange(r)}>Change absence…</Menu.Item>
                  <Menu.Divider />
                  <Menu.Item color={mine ? undefined : "red"} onClick={() => back({ start: r.start, end: r.end, reason: r.reason, span: r.span }, mine ? null : who)}>
                    {mine ? "I'm back" : "Remove absence…"}
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            )}</Box>
          </div>
        );
      })}
      {dialog}
    </Card>
  );
}
