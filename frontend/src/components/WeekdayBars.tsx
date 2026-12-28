import { useElementSize } from "@mantine/hooks";
import type { PriceWeekdays } from "../api";
import css from "../pages/prices.module.css";

const H = 138;
const ZERO = 70;  // the line the bars stand on
const REACH = 30;  // the tallest bar, in pixels

/** A raid list's usual price by day of the week: a bar per day above (dearer) or below (cheaper) the week's middle, the
 *  dearest and the cheapest day named and tinted, today in words. Every figure is the server's. */
export function WeekdayBars({ data }: { data: PriceWeekdays }) {
  const { ref, width } = useElementSize();
  const cell = width / 7;
  const most = Math.max(...data.days.map((d) => Math.abs(d.pct)), 1);
  return (
    <div className={css.week}>
      <div className={css.weekTitle}><h3>Usual price by day of the week</h3><span>{data.name}</span></div>
      <div ref={ref} className={css.weekBars}>
        {width > 0 && (
          <svg width={width} height={H} role="img" aria-label={`${data.name}: ${data.days.map((d) => `${d.label} ${d.words}`).join(", ")}`}>
            <line x1={0} x2={width} y1={ZERO} y2={ZERO} className={css.weekZero} />
            {data.days.map((d, i) => {
              const x = i * cell + cell / 2;
              const wide = Math.min(60, cell * 0.6);
              const tall = Math.max((Math.abs(d.pct) / most) * REACH, 2);
              const above = d.pct > 0;
              return (
                <g key={d.label} data-mark={d.mark || undefined}>
                  <rect x={x - wide / 2} y={above ? ZERO - tall : ZERO} width={wide} height={tall} />
                  <text x={x} y={above ? ZERO - tall - 6 : ZERO + tall + 16} textAnchor="middle" className={css.weekPct}>{d.words}</text>
                  {d.mark && <text x={x} y={above ? ZERO - tall - 24 : ZERO - 9} textAnchor="middle" className={css.weekMark}>{d.mark === "cheapest" ? "Cheapest" : "Dearest"}</text>}
                  <text x={x} y={H - 5} textAnchor="middle" className={css.weekDay} data-strong={d.today || !!d.mark || undefined}>
                    {!d.today ? d.label : cell > 70 ? `${d.label}, today` : "Today"}
                  </text>
                </g>
              );
            })}
          </svg>
        )}
      </div>
    </div>
  );
}
