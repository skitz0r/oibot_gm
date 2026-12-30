import { useState } from "react";
import { Box, Group, SegmentedControl, Text } from "@mantine/core";
import type { Character, MemberRow, Meta } from "../../api";
import { CLASS_COLOURS } from "../../theme";
import { GameIcon } from "../Icons";
import { byRole, type RoleSpot } from "./roles";
import css from "./roletable.module.css";

/** Black or white, whichever reads on a class's own colour. */
function ink(hex: string): string {
  const n = parseInt(hex.replace("#", ""), 16);
  const lin = [n >> 16, (n >> 8) & 255, n & 255].map((v) => { const s = v / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] > 0.179 ? "#111" : "#fff";
}

/** The Members page's Roles tab (Jon, 2026-12-29, from the officers' spreadsheet): one coloured cell per member under what
 *  their main plays, with the offspecs that could tank or heal in columns of their own, and the alts at the end, stacked under the same
 *  headings (Jon, 2026-12-29; a heading with no alt is left out). Read only.
 *  `rows` = the page's list after its search and chips; it starts on Raiders, and the choice is there only while someone listed is not one
 *  (null = nobody can tell, and counts, as in standing.raiders). */
export function RoleTable({ meta, rows, empty }: { meta: Meta; rows: MemberRow[]; empty: React.ReactNode }) {
  const [who, setWho] = useState("raiders");
  const known = rows.some((r) => r.raider === false);
  const listed = known && who === "raiders" ? rows.filter((r) => r.raider !== false) : rows;
  const t = byRole(listed, Object.keys(meta.classes));
  const cell = ({ r, c }: RoleSpot) => {
    const bg = meta.class_colours?.[c.cls] ?? CLASS_COLOURS[c.cls] ?? "#888888";
    const off = (x: Character) => x.offspec && <GameIcon meta={meta} kind="spec" id={`${x.cls}:${x.offspec}`} size={18} title={`offspec ${x.offspec} · ${x.off_role || ""}`} />;
    return (
      <div key={`${r.uid}:${c.label}`} className={css.cell} style={{ background: bg, color: ink(bg) }} title={`${r.display_name} · ${c.label}`}>
        <GameIcon meta={meta} kind="spec" id={`${c.cls}:${c.spec}`} size={18} title={`${c.spec} · ${c.role}`} />
        <span className={css.who}>{r.display_name}</span>
        {off(c)}
        {(c.flex || []).filter((x) => x !== c.off_role).map((x) => <GameIcon key={x} meta={meta} kind="role" id={x} size={16} title={`could also play ${x}`} />)}
      </div>
    );
  };
  return (
    <Box>
      <Group justify="space-between" mb="sm" gap="sm">
        {known ? <SegmentedControl size="sm" value={who} onChange={setWho} aria-label="Who is listed"
          data={[{ value: "raiders", label: "Raiders" }, { value: "all", label: "Everyone" }]} /> : <span />}
        {t.total > 0 && <Text size="sm"><b>Total {t.total}</b> · {t.total + t.altTotal} with alts</Text>}
      </Group>
      {rows.length === 0 ? empty : t.total === 0
        ? <Text size="sm" c="dimmed">{listed.length === 0 ? "Nobody listed is a raider. Pick Everyone to see the rest." : "Nobody listed has a character at raid level."}</Text>
        : <div className={css.table}>
            {t.columns.map((x) => (
              <section key={x.key} className={css.col} aria-label={x.title}>
                <div className={css.head}><span>{x.title}</span><span>{x.spots.length}</span></div>
                {x.spots.map(cell)}
              </section>
            ))}
            {t.altTotal > 0 && (
              <section className={css.col} aria-label="Alts">
                <div className={css.head}><span>Alts</span><span>{t.altTotal}</span></div>
                {t.alts.filter((x) => x.spots.length).map((x) => (
                  <div key={x.key} role="group" aria-label={`Alts: ${x.title}`}>
                    <div className={css.sub}><span>{x.title}</span><span>{x.spots.length}</span></div>
                    {x.spots.map(cell)}
                  </div>
                ))}
              </section>
            )}
          </div>}
    </Box>
  );
}
