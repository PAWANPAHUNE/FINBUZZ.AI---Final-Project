import { useCallback, useLayoutEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { figure } from "../lib/figures";
import { pieces } from "./pieces";
import { isFall, isPrice, labelOf, named, type Note, type Read } from "./read";
import { Reading } from "./Reading";
import styles from "./charts.module.css";
import { onAxis, steps } from "./scale";

/** About the width of a letter of 15 pixels, where the browser cannot measure one. */
const LETTER = 8.4;
const measured = new Map<string, number>();
let pen: HTMLSpanElement | undefined;
/** How wide a word is in our type. Measured as the charts draw it, with digits of one width: a canvas
 *  cannot be told of those, and was some pixels short for a sum of rupees. */
function wideOf(text: string): number {
  if (!document.fonts?.check("15px 'Finbuzz Sans'", text)) return text.length * LETTER;
  const held = measured.get(text);
  if (held !== undefined) return held;
  if (!pen) {
    pen = document.body.appendChild(document.createElement("span"));
    pen.setAttribute("aria-hidden", "true");
    pen.style.cssText = "position:absolute;top:0;left:0;visibility:hidden;white-space:pre;font:600 15px var(--f-sans);font-variant-numeric:tabular-nums";
  }
  pen.textContent = text;
  const width = pen.getBoundingClientRect().width + 2;
  pen.textContent = "";
  measured.set(text, width);
  return width;
}
const cut = (text: string, room: number) => (wideOf(text) <= room ? text : `${text.slice(0, Math.max(1, Math.floor(room / LETTER) - 1))}…`);
const ONE_BY_ONE = 60, FEW_DAYS = 8;

export interface Shown { read: Read; at: number | null; onRead: (n: number | null) => void }

/** How wide the drawing may be. Words keep their size, so a chart is drawn anew, never shrunk. */
export function useWidth(): [(box: HTMLElement | null) => void, number, number] {
  const [width, setWidth] = useState(0), [height, setHeight] = useState(0);
  const watch = useRef<ResizeObserver | null>(null);
  const ref = useCallback((box: HTMLElement | null) => {
    watch.current?.disconnect();
    if (!box) return;
    const measure = () => { setWidth(Math.floor(box.clientWidth) || 640); setHeight(Math.floor(box.clientHeight)); };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    watch.current = new ResizeObserver(measure);
    watch.current.observe(box);
  }, []);
  useLayoutEffect(() => () => watch.current?.disconnect(), []);
  return [ref, width, height];
}

export function Plot({ fits = false, ...shown }: Shown & { fits?: boolean }) {
  const [ref, width, room] = useWidth(), height = fits ? room : 0;
  const { read, at, onRead } = shown;
  const names = read.x.map((v) => figure(v));
  const longest = Math.max(...names.map(wideOf));
  // Days go from left to right, however many they are. Names lie down where they do not fit.
  const lying = read.drawn === "bars" && !days(read) && read.x.length <= ONE_BY_ONE
    && (read.kind === "pie" || longest > (width - 70) / read.x.length - 8);
  return (
    <Reading label={`${read.title}. Arrow keys read it one by one.`} count={read.x.length} at={at} say={read.say} onRead={onRead}>
      <div ref={ref} className={fits ? styles.drawn : undefined}>{width > 0 && (lying ? <Lying {...shown} width={width} names={names} /> : <Standing {...shown} width={width} height={height} names={names} />)}</div>
    </Reading>
  );
}

const days = (read: Read) => read.table.columns[0] === "Day" && read.x.length > FEW_DAYS;
const valuesOf = (read: Read) => read.rows.flatMap((r) => r.values.filter((v): v is number => v !== null));
const heights = (marks: Note[]) => marks.flatMap((m) => (m.y === null ? [] : [m.y]));

/** Lines, areas, points and standing bars over names or over numbers. */
function Standing({ read, at, onRead, width, height: room, names }: Shown & { width: number; height: number; names: string[] }) {
  const { x, along, rows, marks, unit, kind } = read;
  const bars = read.drawn === "bars", filled = kind === "area" && rows.length === 1;
  const held = [...valuesOf(read), ...heights(marks), ...(bars || kind === "area" ? [0] : [])];
  const ticks = steps(Math.min(...held), Math.max(...held));
  const low = ticks[0]!, high = ticks.at(-1)!;
  const right = Math.max(...ticks.map((t) => wideOf(onAxis(t, unit)))) + 12;
  const height = room || (width < 480 ? 250 : 310), top = 14, foot = height - 28, wide = width - right;
  const up = (v: number) => foot - ((v - low) / (high - low)) * (foot - top);

  const scatter = kind === "scatter";
  const range = along ? [Math.min(...along), Math.max(...along)] as const : null;
  const across = range ? steps(range[0], range[1], Math.max(3, Math.min(6, Math.floor(wide / 70))), !scatter && along!.every(Number.isInteger)) : [];
  const [left, end] = range ? (scatter ? [across[0]!, across.at(-1)!] : range) : [0, 1];
  const slot = wide / x.length;
  const place = (n: number) => (along ? 8 + ((along[n]! - left) / (end - left || 1)) * (wide - 16) : slot * (n + 0.5));
  const nearest = (event: PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const px = event.clientX - box.left, py = event.clientY - box.top;
    let best = 0, least = Infinity;
    x.forEach((_, n) => {
      const flat = Math.abs(place(n) - px);
      // Points of a scatter can stand above one another, so there the height counts too.
      const far = scatter ? Math.min(...rows.map((r) => (r.values[n] === null ? Infinity : Math.hypot(flat, up(r.values[n]!) - py)))) : flat;
      if (far < least) { least = far; best = n; }
    });
    onRead(best);
  };
  const single = scatter && rows.length > 1 && rows.every((r) => r.values.filter((v) => v !== null).length === 1);
  return (
    <svg className="plot" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" onPointerMove={nearest} onPointerDown={nearest}>
      {ticks.map((t) => <g key={t}><line className={t === 0 && low < 0 ? "zero" : "grid"} x1={0} x2={wide} y1={up(t)} y2={up(t)} /><text x={wide + 10} y={up(t) + 4}>{onAxis(t, unit)}</text></g>)}
      {at !== null && (bars ? <rect className="spot is-read" x={slot * at} width={slot} y={top} height={foot - top} /> : <line className="cross is-on" x1={place(at)} x2={place(at)} y1={top} y2={foot} />)}
      {bars ? <Bars read={read} slot={slot} up={up} foot={foot} /> : rows.map((r, k) => {
        const tone = lookOf(read, single ? 0 : k);
        const points = r.values.flatMap((v, n) => (v === null ? [] : [{ n, v }]));
        if (scatter) return <g key={r.name} className={tone}>{points.map((p) => <circle key={p.n} className="ring" cx={place(p.n)} cy={up(p.v)} r={p.n === at ? 6 : 4.5} />)}</g>;
        return (
          <g key={r.name} className={tone}>
            {pieces(points).map((piece) => {
              const way = piece.map((p) => `${place(p.n).toFixed(1)} ${up(p.v).toFixed(1)}`).join("L");
              return (
                <g key={piece[0]!.n}>
                  {filled && <path className="under" d={`M${place(piece[0]!.n)} ${up(0)}L${way}L${place(piece.at(-1)!.n)} ${up(0)}Z`} />}
                  {piece.length === 1 ? <circle className="ring" cx={place(piece[0]!.n)} cy={up(piece[0]!.v)} r={2.5} /> : <path className="curve" d={`M${way}`} />}
                </g>
              );
            })}
            {at !== null && r.values[at] !== null && <circle className="ring" cx={place(at)} cy={up(r.values[at]!)} r={4} />}
          </g>
        );
      })}
      {!bars && named(read) && <Ends rows={rows} place={place} up={up} wide={wide} />}
      {single && <Names rows={rows} place={place} up={up} wide={wide} foot={foot} />}
      <line className="frame" x1={0} x2={wide} y1={foot} y2={foot} />
      {along ? across.filter((t) => t >= left && t <= end).map((t) => {
        const px = 8 + ((t - left) / (end - left || 1)) * (wide - 16);
        return <g key={t}><line className="frame" x1={px} x2={px} y1={foot} y2={foot + 5} />{word(figure(t), px, foot + 20, wide)}</g>;
      }) : <Places names={bars && days(read) ? names.map((n) => n.replace(/ \d{4}$/, "")) : names} slot={slot} foot={foot} wide={wide} />}
      <Marks read={read} place={place} up={up} wide={wide} top={top} foot={foot} />
    </svg>
  );
}

/** Words under a place, kept inside the drawing. */
function word(text: string, x: number, y: number, wide: number, look?: string): ReactNode {
  const half = wideOf(text) / 2;
  return <text className={look} x={Math.max(half, Math.min(wide - half, x))} y={y} textAnchor="middle">{text}</text>;
}

function Places({ names, slot, foot, wide }: { names: string[]; slot: number; foot: number; wide: number }) {
  const room = Math.min(Math.max(...names.map(wideOf)), 150) + 10;
  const each = Math.max(1, Math.ceil(room / slot));
  // The first word stands whole over its own place, so that it is not pushed into the next one.
  const first = each > 1 ? Math.max(0, Math.ceil((room - 10) / 2 / slot - 0.5)) : 0;
  return <>{names.map((name, n) => (n < first || (n - first) % each ? null : <g key={n}>{each > 1 && <line className="frame" x1={slot * (n + 0.5)} x2={slot * (n + 0.5)} y1={foot} y2={foot + 5} />}{word(cut(name, 150), slot * (n + 0.5), foot + 20, wide)}</g>))}</>;
}

/** One row with a figure below zero has the colours of gain and loss, else each row has its own. */
export function lookOf(read: Read, row: number): string {
  if (isFall(read)) return "s-fall";
  return isPrice(read) ? "s-price" : `s${row + 1}`;
}
const signs = (read: Read) => read.rows.length === 1 && read.rows[0]!.values.some((v) => v !== null && v < 0);

function Bars({ read, slot, up, foot }: { read: Read; slot: number; up: (v: number) => number; foot: number }) {
  const { rows, unit } = read, sign = signs(read);
  const wide = Math.max(1, Math.min(44, (slot * 0.8) / rows.length));
  const said = rows.length === 1 && read.x.length <= ONE_BY_ONE && Math.max(...rows[0]!.values.map((v) => wideOf(figure(v, unit)))) < slot - 4;
  return (
    <>
      {rows.map((r, k) => (
        <g key={r.name} className={`s${k + 1}`}>
          {r.values.map((v, n) => {
            if (v === null) return null;
            const x = slot * (n + 0.5) + (k - rows.length / 2) * wide, y = Math.min(up(v), up(0)), high = Math.abs(up(v) - up(0));
            return (
              <g key={n}>
                <rect className={`bar ${sign ? (v < 0 ? "neg" : "pos") : ""}`} x={x} y={high < 1 ? up(0) - 0.5 : y} width={Math.max(1, wide - (wide > 3 ? 1.5 : 0))} height={Math.max(1, high)} />
                {said && <text className="val" x={slot * (n + 0.5)} y={v < 0 ? Math.min(foot - 4, up(v) + 15) : up(v) - 5} textAnchor="middle">{figure(v, unit)}</text>}
              </g>
            );
          })}
        </g>
      ))}
    </>
  );
}

/** Bars that lie down: the name first, the figure at the end. */
function Lying({ read, at, onRead, width, names }: Shown & { width: number; names: string[] }) {
  const { rows, unit, marks } = read, sign = signs(read);
  const values = valuesOf(read), levels = marks.filter((m) => m.n === null && m.y !== null);
  const points = marks.filter((m) => m.n !== null);
  const low = Math.min(0, ...values, ...heights(marks)), high = Math.max(0, ...values, ...heights(marks));
  const longest = Math.max(...names.map(wideOf));
  const room = (negative: boolean) => { const side = values.filter((v) => (v < 0) === negative); return side.length ? Math.max(...side.map((v) => wideOf(figure(v, unit)))) + 8 : 0; };
  const leftRoom = low < 0 ? room(true) : 0, rightRoom = room(false);
  // On a phone, sums on both sides leave the names no place beside the bars.
  const above = longest > width * 0.36 || width - longest - 12 - leftRoom - rightRoom < 40;
  const start = above ? 0 : longest + 12;
  const span = Math.max(40, width - start - leftRoom - rightRoom);
  const flat = (v: number) => start + leftRoom + ((v - low) / (high - low || 1)) * span;
  const thick = rows.length === 1 ? 16 : 12, each = (above ? 19 : 0) + rows.length * (thick + 2) + (above ? 12 : 8);
  const top = levels.length ? 22 : 2, height = top + each * names.length;
  const pointed = (event: PointerEvent<SVGSVGElement>) => onRead(Math.max(0, Math.min(names.length - 1, Math.floor((event.clientY - event.currentTarget.getBoundingClientRect().top - top) / each))));
  return (
    <>
    <svg className="plot" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" onPointerMove={pointed} onPointerDown={pointed}>
      {at !== null && <rect className="spot is-read" x={0} width={width} y={top + each * at} height={each} />}
      {names.map((name, n) => {
        const y = top + each * n + 4;
        return (
          <g key={n}>
            <text className="name" x={above ? 0 : start - 12} y={above ? y + 12 : y + (rows.length * (thick + 2)) / 2 + 4} textAnchor={above ? "start" : "end"}>{cut(name, above ? width : start)}</text>
            {rows.map((r, k) => {
              const v = r.values[n], from = y + (above ? 19 : 0) + k * (thick + 2);
              if (v === null || v === undefined) return <text key={k} className="val" x={flat(0) + 6} y={from + thick / 2 + 4.5}>{figure(null)}</text>;
              return (
                <g key={k} className={`s${k + 1}`}>
                  <rect className={`bar ${sign ? (v < 0 ? "neg" : "pos") : ""}`} x={Math.min(flat(v), flat(0))} y={from} width={Math.max(1, Math.abs(flat(v) - flat(0)))} height={thick} />
                  <text className="val" x={flat(v) + (v < 0 ? -6 : 6)} y={from + thick / 2 + 4.5} textAnchor={v < 0 ? "end" : "start"}>{figure(v, unit)}</text>
                </g>
              );
            })}
          </g>
        );
      })}
      {above
        ? names.map((_, n) => <line key={n} className="zero" x1={flat(0)} x2={flat(0)} y1={top + each * n + 21} y2={top + each * (n + 1) - 7} />)
        : <line className="zero" x1={flat(0)} x2={flat(0)} y1={top} y2={height} />}
      {marks.map((m, k) => m.n !== null && m.y !== null && <g key={`m${k}`} className={m.yours ? "is-yours" : "is-event"}><path className="diamond" d={`M${flat(m.y)} ${top + each * m.n + each / 2 - 7}l7 7-7 7-7-7z`} /></g>)}
      {levels.map((m, k) => <g key={k} className={m.yours ? "is-yours" : "is-event"}><line className="level" x1={flat(m.y!)} x2={flat(m.y!)} y1={top} y2={height} />{word(labelOf(m, unit), flat(m.y!), 14, width, "note")}</g>)}
    </svg>
    {/* There is no room for words between the bars, so they stand under them. */}
    {points.map((m, k) => <p key={k} className="small">{names[m.n!]}: {m.label}{m.y !== null && !/\d/.test(m.label) && ` ${figure(m.y, unit)}`}</p>)}
    </>
  );
}

/** The name of each line at its end: colours alone are not enough. */
function Ends({ rows, place, up, wide }: { rows: Read["rows"]; place: (n: number) => number; up: (v: number) => number; wide: number }) {
  const ends = rows.flatMap((r) => { const n = r.values.findLastIndex((v) => v !== null); return n < 0 ? [] : [{ name: r.name, x: Math.min(wide - 4, place(n)), y: up(r.values[n]!) - 8 }]; }).sort((a, b) => a.y - b.y);
  // From the lowest up, each at least a line above the one below it.
  for (let k = ends.length - 2; k >= 0; k--) ends[k]!.y = Math.min(ends[k]!.y, ends[k + 1]!.y - 15);
  const over = 12 - (ends[0]?.y ?? 12);
  return <>{ends.map((e) => <text key={e.name} className="val" x={e.x} y={e.y + Math.max(0, over)} textAnchor="end">{e.name}</text>)}</>;
}

/** The name of each point beside it. Names that would stand on one another move up or down. */
function Names({ rows, place, up, wide, foot }: { rows: Read["rows"]; place: (n: number) => number; up: (v: number) => number; wide: number; foot: number }) {
  const spots = rows.map((r) => { const n = r.values.findIndex((v) => v !== null); return { name: r.name, x: place(n), y: up(r.values[n]!) }; }).sort((a, b) => a.y - b.y);
  const taken: { l: number; r: number; y: number }[] = spots.map((s) => ({ l: s.x - 6, r: s.x + 6, y: s.y + 4 }));
  return <>{spots.map((s, k) => {
    const long = wideOf(s.name), l = s.x + 9 + long > wide ? s.x - 9 - long : s.x + 9;
    const free = (y: number) => y > 12 && y < foot && !taken.some((t, j) => j !== k && l < t.r && l + long > t.l && Math.abs(t.y - y) < 13);
    const y = [0, -12, 12, -24, 24].map((d) => s.y + 4 + d).find(free);
    if (y === undefined) return null;
    taken.push({ l, r: l + long, y });
    return <text key={s.name} className="val" x={l} y={y}>{s.name}</text>;
  })}</>;
}

function Marks({ read, place, up, wide, top, foot }: { read: Read; place: (n: number) => number; up: (v: number) => number; wide: number; top: number; foot: number }) {
  return <>{read.marks.map((m, k) => {
    const look = m.yours ? "is-yours" : "is-event", text = labelOf(m, read.unit);
    if (m.n === null) return <g key={k} className={look}><line className="level" x1={0} x2={wide} y1={up(m.y!)} y2={up(m.y!)} /><text className="note" x={6} y={up(m.y!) - 6 < 13 ? up(m.y!) + 16 : up(m.y!) - 6}>{text}</text></g>;
    const x = place(m.n);
    if (m.y === null) return <g key={k} className={look}><line className="event" x1={x} x2={x} y1={top} y2={foot} />{word(text, x, top + 10, wide, "note")}</g>;
    return <g key={k} className={look}><path className="diamond" d={`M${x} ${up(m.y) - 7}l7 7-7 7-7-7z`} />{word(text, x, up(m.y) + (up(m.y) + 24 > foot ? -13 : 22), wide, "note")}</g>;
  })}</>;
}
