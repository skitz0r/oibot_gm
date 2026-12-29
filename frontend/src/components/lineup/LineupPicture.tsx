import { Text } from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import css from "./lineup.module.css";

/** One step as the server describes it: the raid's name, its rosters, its start in words ('9:30 PM'), one roster's seats
 *  (null for a raid the game no longer has: no seat line). */
export type PictureStep = { name: string; rosters: number; time_words: string; seats: number | null };

const HEAD = 48;  // Step n and its start: every step's nodes start at the same height, so connectors meet them
const NODE_H = 64;
const NODE_GAP = 10;
const LINK_W = 46;

/** The nodes of one step: one per roster — '{Raid}' + '{n} seats', or '{Raid} · roster {k}' when there are several. */
function StepNodes({ name, rosters, seats, pad }: { name: string; rosters: number; seats: number | null; pad: number }) {
  return (
    <div className={css.nodes} style={{ paddingTop: pad }}>
      {Array.from({ length: rosters }, (_, k) => (
        <div key={k} className={css.node}>
          <b>{name}</b>{rosters > 1 ? ` · roster ${k + 1}` : ""}{seats !== null && <><br /><span className={css.seats}>{seats} seats</span></>}
        </div>
      ))}
    </div>
  );
}

/** The connectors between two steps: one curve from each node of the step before to each node of this step — sideways
 *  on a desktop (the nodes' centres, under the fixed head), downwards on a phone (the nodes side by side). */
function Link({ from, to, height, phone, head }: { from: number; to: number; height: number; phone: boolean; head: number }) {
  const stroke = "var(--mantine-color-teal-6)";
  if (phone) {
    const x = (k: number, n: number) => ((k + 0.5) / n) * 100;
    const paths = Array.from({ length: from }, (_, a) => Array.from({ length: to }, (_, b) =>
      `M${x(a, from)} 0 C${x(a, from)} 18 ${x(b, to)} 18 ${x(b, to)} 36`)).flat();
    return (
      <svg className={css.link} viewBox="0 0 100 36" preserveAspectRatio="none" fill="none" aria-hidden="true">
        {paths.map((d) => <path key={d} d={d} stroke={stroke} strokeWidth={2} vectorEffect="non-scaling-stroke" />)}
      </svg>
    );
  }
  const ys = (n: number) => { const h = n * NODE_H + (n - 1) * NODE_GAP; const top = head + NODE_GAP + (height - h) / 2; return Array.from({ length: n }, (_, k) => top + k * (NODE_H + NODE_GAP) + NODE_H / 2); };
  const a = ys(from);
  const paths = a.flatMap((y1) => ys(to).map((y2) => `M0 ${y1} C${LINK_W / 2} ${y1} ${LINK_W / 2} ${y2} ${LINK_W} ${y2}`));
  return (
    <svg className={css.link} width={LINK_W} height={head + NODE_GAP + height} viewBox={`0 0 ${LINK_W} ${head + NODE_GAP + height}`} fill="none" aria-hidden="true">
      {paths.map((d) => <path key={d} d={d} stroke={stroke} strokeWidth={2} />)}
    </svg>
  );
}

/** The nodes' column height on a desktop: the tallest step's. */
const nodesHeight = (counts: number[]) => { const n = Math.max(1, ...counts); return n * NODE_H + (n - 1) * NODE_GAP; };
/** How far down a step with `n` nodes starts its column, so every step is centred on the tallest. */
const nodesPad = (n: number, height: number) => (height - (n * NODE_H + (n - 1) * NODE_GAP)) / 2;

/** A lineup drawn, read-only (the Schedules page): each step's head
 *  (Step n and its start in the server's words), one node per roster, the same connectors. */
export function LineupPicture({ lineup }: { lineup: PictureStep[] }) {
  const phone = !!useMediaQuery("(max-width: 48em)");
  const height = nodesHeight(lineup.map((s) => s.rosters));
  return (
    <div className={css.track} style={{ "--head-h": `${HEAD}px` } as React.CSSProperties}>
      <div className={css.steps}>
        {lineup.map((s, i) => (
          <div key={`${s.name}${i}`} style={{ display: phone ? "block" : "flex" }}>
            {i > 0 && <Link from={lineup[i - 1].rosters} to={s.rosters} height={height} phone={phone} head={HEAD} />}
            <div className={css.step} role="group" aria-label={`Step ${i + 1}: ${s.name}`}>
              <div className={css.head}>
                <b>Step {i + 1}</b>
                {s.time_words && <Text size="sm"><Text span size="sm" c="dimmed">Starts </Text><span className={css.time}>{s.time_words}</span></Text>}
              </div>
              <StepNodes name={s.name} rosters={s.rosters} seats={s.seats} pad={phone ? 0 : nodesPad(s.rosters, height)} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
