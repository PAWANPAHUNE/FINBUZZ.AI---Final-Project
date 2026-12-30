import { useEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { above, contour, fineOf, nearest, tint, type Land, type Place, type Point } from "./field";
import { short } from "./labels";
import type { Words } from "./scene";
import styles from "./tour.module.css";

const TOP = 8, UNDER = 30, LEFT = 46, RIGHT = 10, ROW = 15, NAME = 15;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const LETTER = 7.2;
/** So far apart stand two figures on one line. */
const ROOM = 52;

/** The same land from straight above, as a printed contour map. Nothing in it moves. */
export function FlatMap({ land, words, marks, onPoint, onChoose }: {
  land: Land; words: Words; marks: Place[]; onPoint: (place: Place | null) => void; onChoose: (place: Place) => void;
}) {
  const box = useRef<SVGSVGElement>(null);
  const [wide, setWide] = useState(720);
  useEffect(() => {
    const held = box.current?.parentElement;
    if (!held || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setWide(Math.max(280, held.clientWidth)));
    watch.observe(held);
    return () => watch.disconnect();
  }, []);
  const across = wide - LEFT - RIGHT, down = (land.weeks - 1) * ROW, tall = TOP + down + UNDER + NAME * 2;
  const x = (u: number) => LEFT + (land.sectors > 1 ? u / (land.sectors - 1) : 0.5) * across, y = (v: number) => TOP + v * ROW;
  const drawn = useMemo(() => {
    const fine = fineOf(land, 16, 4), under = land.levels[0]! - land.step;
    return {
      // From the lowest land up: each covers what lies below it.
      bands: [under, ...land.levels].map((level) => ({ level, tone: tint(land, level + land.step / 2), rings: above(fine, level === under ? -1e9 : level) })),
      lines: land.levels.map((level) => ({ level, lines: contour(fine, level) })),
    };
  }, [land]);
  const path = (line: Point[]) => line.map(([u, v], n) => `${n ? "L" : "M"}${x(u).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  // The figure of a line stands on its longest piece, that of the Nifty 50 first, and never on another.
  const heights: { level: number; at: { x: number; y: number } }[] = [];
  for (const { level, lines } of [...drawn.lines].sort((a, b) => Math.abs(a.level) - Math.abs(b.level))) {
    const long = lines.reduce<Point[]>((best, l) => (l.length > best.length ? l : best), []), on = long[Math.floor(long.length / 2)];
    if (!on || long.length <= 26) continue;
    const at = { x: Math.min(wide - 24, Math.max(LEFT + 20, x(on[0]))), y: y(on[1]) + 4.5 };
    if (!heights.some((h) => Math.abs(h.at.y - at.y) < NAME && Math.abs(h.at.x - at.x) < ROOM)) heights.push({ level, at });
  }
  const months = words.weeks.map((d, n) => ({ n, month: d.slice(5, 7) })).filter(({ month }, n, all) => n > 0 && all[n - 1]!.month !== month);
  // Names that would touch their neighbour stand on a second line, or are left to the reading.
  const each = across / Math.max(1, land.sectors - 1), rows = Math.max(...words.sectors.map((s) => short(s).length)) * LETTER > each ? 2 : 1;
  const missing = Array.from({ length: land.sectors }, (_, s) => Array.from({ length: land.weeks }, (_, w) => ({ s, w }))).flat().filter(({ s, w }) => Number.isNaN(land.at(s, w)));
  const under = (event: PointerEvent<SVGSVGElement>) => {
    const at = event.currentTarget.getBoundingClientRect();
    const u = ((event.clientX - at.left) * (wide / at.width) - LEFT) / across * (land.sectors - 1), v = ((event.clientY - at.top) * (tall / at.height) - TOP) / ROW;
    return u < -0.5 || v < -1 || u > land.sectors - 0.5 || v > land.weeks ? null : nearest(land, u, v);
  };
  return (
    <svg
      ref={box} className={styles.flat} viewBox={`0 0 ${wide} ${tall}`} width={wide} height={tall} aria-hidden="true"
      onPointerMove={(e) => e.pointerType !== "touch" && onPoint(under(e))} onPointerLeave={(e) => e.pointerType !== "touch" && onPoint(null)}
      onPointerUp={(e) => { const at = under(e); if (e.pointerType === "touch") onPoint(at); else if (at) onChoose(at); }}
    >
      {drawn.bands.map((b) => <path key={b.level} className={b.tone >= 0 ? "above" : "below"} fillRule="evenodd" d={b.rings.map((r) => `${path(r)}Z`).join("")} data-tone={Math.round(b.tone * 10)} />)}
      {missing.map(({ s, w }) => <rect key={`${s} ${w}`} className="open" x={x(Math.max(0, s - 1))} y={y(Math.max(0, w - 1))} width={x(Math.min(land.sectors - 1, s + 1)) - x(Math.max(0, s - 1))} height={y(Math.min(land.weeks - 1, w + 1)) - y(Math.max(0, w - 1))} />)}
      {words.sectors.map((_, n) => <path key={n} className="course" d={`M${x(n)} ${TOP}V${TOP + down}`} />)}
      {drawn.lines.map(({ level, lines }) => <path key={level} className={level === 0 ? "contour zero" : "contour"} d={lines.map(path).join("")} />)}
      {heights.map(({ level, at }) => <text key={level} className={level === 0 ? "height zero" : "height"} textAnchor="middle" x={at.x} y={at.y}>{words.level(level)}</text>)}
      <path className="rim" d={`M${LEFT} ${TOP}H${LEFT + across}V${TOP + down}H${LEFT}Z`} />
      {months.map(({ n, month }) => <g key={n}><path className="rim" d={`M${LEFT - 5} ${y(n)}H${LEFT}`} /><text className="edge" textAnchor="end" x={LEFT - 9} y={y(n) + 4.5}>{MONTHS[Number(month) - 1]}</text></g>)}
      {words.sectors.map((name, n) => {
        const says = short(name), lines = rows === 1 ? 0 : n % 2, room = each * (rows === 1 ? 1 : 2);
        if (says.length * LETTER > room + 8 && n % 4 !== 0 && n !== land.sectors - 1) return null;
        const at = x(n), half = (says.length * LETTER) / 2;
        return <text key={name} className="edge" textAnchor={at + half > wide ? "end" : at - half < 0 ? "start" : "middle"} x={at + half > wide ? wide - 2 : at} y={TOP + down + 18 + lines * NAME}>{says}</text>;
      })}
      {marks.map((m) => {
        const says = words.say(m), px = x(m.sector), py = y(m.week), to = px > wide * 0.6 ? -1 : 1;
        return (
          <g key={`${m.sector} ${m.week}`}>
            <circle className="dot" cx={px} cy={py} r="4.5" />
            <text className="pin" textAnchor={to < 0 ? "end" : "start"} x={px + 10 * to} y={Math.max(TOP + 14, py - 5)}>{says.head}</text>
          </g>
        );
      })}
    </svg>
  );
}
