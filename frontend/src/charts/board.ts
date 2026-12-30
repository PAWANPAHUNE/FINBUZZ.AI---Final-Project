import {
  ColorType, createChart, CrosshairMode, HistogramSeries,
  type AutoscaleInfo, type CustomData, type CustomSeriesOptions, type CustomSeriesWhitespaceData, type IChartApi, type ICustomSeriesPaneRenderer, type ICustomSeriesPaneView,
  type IPrimitivePaneRenderer, type IPrimitivePaneView, type ISeriesApi, type ISeriesPrimitive, type Logical, type PaneRendererCustomData, type PriceToCoordinateConverter, type Time, type UTCTimestamp,
} from "lightweight-charts";
import type { Colours } from "./colours";
import { isFall, isPrice, labelOf, named, type Read } from "./read";
import { pieces } from "./pieces";
import { frame, onAxis } from "./scale";

// lightweight-charts holds the scales, the zoom, the pan and the canvas. What is drawn on it is
// drawn here, because its own line joins over a gap and its candles know no open body of 62%.
// A place along the chart is its number (0, 1, 2 …) and never a moment. So no time zone can move a
// day, a weekend leaves no hole, and every word of the axis comes from the figures themselves.

const LINE = 1.75, SIZE = 13, FRAME = 5;
/** Under this width a day has no room for a body, and a line through the closes stands for it. */
export const LEAST_CANDLE = 2.5;
const at = (n: number) => n as UTCTimestamp;

interface Point extends CustomData<Time> { n: number; v: number; o?: number; h?: number; l?: number }
type Target = Parameters<ICustomSeriesPaneRenderer["draw"]>[0];
type Draw = (context: CanvasRenderingContext2D, size: { width: number; height: number }) => void;
const on = (target: Target, draw: Draw) => target.useMediaCoordinateSpace(({ context, mediaSize }) => { context.save(); draw(context, mediaSize); context.restore(); });

/** The points in sight with one more on each side, and where each stands. */
function inSight(data: PaneRendererCustomData<Time, Point>): { points: Point[]; x: (n: number) => number } {
  const { bars, visibleRange: seen, barSpacing } = data;
  if (!seen || seen.to <= seen.from || !bars[seen.from]) return { points: [], x: () => 0 };
  const first = bars[Math.max(0, seen.from)]!;
  return {
    points: bars.slice(Math.max(0, seen.from - 1), seen.to + 1).map((b) => b.originalData),
    x: (n) => first.x + (n - first.originalData.n) * barSpacing,
  };
}

function strokeLine(c: CanvasRenderingContext2D, points: Point[], x: (n: number) => number, y: PriceToCoordinateConverter, colour: string, fill?: string) {
  c.lineWidth = LINE;
  c.lineJoin = "round";
  c.strokeStyle = colour;
  for (const piece of pieces(points)) {
    if (fill) {
      const foot = y(0) ?? 0;
      c.beginPath();
      c.moveTo(x(piece[0]!.n), foot);
      for (const p of piece) c.lineTo(x(p.n), y(p.v)!);
      c.lineTo(x(piece.at(-1)!.n), foot);
      c.globalAlpha = 0.16;
      c.fillStyle = fill;
      c.fill();
      c.globalAlpha = 1;
    }
    c.beginPath();
    if (piece.length === 1) {
      c.fillStyle = colour;
      c.arc(x(piece[0]!.n), y(piece[0]!.v)!, 2, 0, 2 * Math.PI);
      c.fill();
      continue;
    }
    piece.forEach((p, k) => (k ? c.lineTo(x(p.n), y(p.v)!) : c.moveTo(x(p.n), y(p.v)!)));
    c.stroke();
  }
}

abstract class Kind implements ICustomSeriesPaneView<Time, Point> {
  protected data: PaneRendererCustomData<Time, Point> | null = null;
  update(data: PaneRendererCustomData<Time, Point>) { this.data = data; }
  isWhitespace(p: Point | CustomSeriesWhitespaceData<Time>): p is CustomSeriesWhitespaceData<Time> { return !("v" in p); }
  defaultOptions(): CustomSeriesOptions { return {} as CustomSeriesOptions; }
  priceValueBuilder(p: Point) { return p.h === undefined ? [p.v] : [p.h, p.l!, p.v]; }
  renderer(): ICustomSeriesPaneRenderer {
    return { draw: (target, y) => { if (this.data) on(target, (c) => this.paint(c, this.data!, y)); } };
  }
  protected abstract paint(c: CanvasRenderingContext2D, data: PaneRendererCustomData<Time, Point>, y: PriceToCoordinateConverter): void;
}

class Line extends Kind {
  constructor(private colour: () => string, private filled: boolean) { super(); }
  protected paint(c: CanvasRenderingContext2D, data: PaneRendererCustomData<Time, Point>, y: PriceToCoordinateConverter) {
    const { points, x } = inSight(data);
    strokeLine(c, points, x, y, this.colour(), this.filled ? this.colour() : undefined);
  }
}

class Candles extends Kind {
  constructor(private ink: () => Colours) { super(); }
  protected paint(c: CanvasRenderingContext2D, data: PaneRendererCustomData<Time, Point>, y: PriceToCoordinateConverter) {
    const { points, x } = inSight(data), k = this.ink();
    if (data.barSpacing < LEAST_CANDLE) return strokeLine(c, points, x, y, k.price);
    const wide = Math.max(1.5, Math.min(9, data.barSpacing * 0.62));
    c.lineWidth = Math.min(1.25, wide / 2);
    for (const p of points) {
      const higher = p.v >= p.o!, middle = x(p.n);
      const top = y(Math.max(p.o!, p.v))!, foot = y(Math.min(p.o!, p.v))!;
      c.strokeStyle = higher ? k.up : k.down;
      c.fillStyle = higher ? k.upFill : k.downFill;
      c.beginPath();
      c.moveTo(middle, y(p.h!)!);
      c.lineTo(middle, y(p.l!)!);
      c.stroke();
      const inset = c.lineWidth / 2;
      c.beginPath();
      c.rect(middle - wide / 2 + inset, top + inset, wide - 2 * inset, Math.max(foot - top - 2 * inset, 0.5));
      c.fill();
      c.stroke();
    }
  }
}

/** The person's marks, levels and events, the thin line of reading, and the frame of the map. */
class Over implements ISeriesPrimitive<Time> {
  reading: number | null = null;
  private again: () => void = () => {};
  constructor(private read: Read, private chart: IChartApi, private series: ISeriesApi<"Custom">, private ink: () => Colours) {}
  attached({ requestUpdate }: { requestUpdate: () => void }) { this.again = requestUpdate; }
  show(n: number | null) { if (n !== this.reading) { this.reading = n; this.again(); } }
  redraw() { this.again(); }
  private view(draw: Draw, order: "bottom" | "top" = "top"): IPrimitivePaneView {
    const renderer: IPrimitivePaneRenderer = { draw: (target) => on(target, draw) };
    return { zOrder: () => order, renderer: () => renderer };
  }
  private x(n: number): number { return this.chart.timeScale().logicalToCoordinate(n as Logical) ?? -1e4; }
  paneViews() { return [this.view((c, s) => this.lines(c, s), "bottom"), this.view((c, s) => this.words(c, s))]; }
  timeAxisPaneViews() { return [this.view((c, s) => this.frame(c, s))]; }

  private lines(c: CanvasRenderingContext2D, { width, height }: { width: number; height: number }) {
    const k = this.ink();
    if (this.read.drawn === "time" && this.read.kind === "area") {
      const zero = this.series.priceToCoordinate(0);
      if (zero !== null) { c.strokeStyle = k.axis; c.lineWidth = 1; c.beginPath(); c.moveTo(0, zero); c.lineTo(width, zero); c.stroke(); }
    }
    for (const m of this.read.marks) {
      c.strokeStyle = m.yours ? k.yours : k.event;
      c.lineWidth = 1.5;
      c.beginPath();
      if (m.n === null) {
        const y = this.series.priceToCoordinate(m.y!);
        if (y === null) continue;
        c.setLineDash([7, 4]);
        c.moveTo(0, y);
        c.lineTo(width, y);
      } else if (m.y === null) {
        c.setLineDash([2, 3]);
        c.moveTo(this.x(m.n), 0);
        c.lineTo(this.x(m.n), height);
      } else continue;
      c.stroke();
    }
  }

  private words(c: CanvasRenderingContext2D, { width, height }: { width: number; height: number }) {
    const k = this.ink();
    c.setLineDash([]);
    if (this.reading !== null) {
      const x = this.x(this.reading);
      c.strokeStyle = k.cross;
      c.lineWidth = 1;
      c.beginPath();
      c.moveTo(Math.round(x) + 0.5, 0);
      c.lineTo(Math.round(x) + 0.5, height);
      c.stroke();
      this.read.rows.forEach((row, r) => {
        const v = this.read.candles ? null : row.values[this.reading!];
        const y = v === null || v === undefined ? null : this.series.priceToCoordinate(v);
        if (y === null) return;
        c.beginPath();
        c.arc(x, y, 4, 0, 2 * Math.PI);
        c.fillStyle = k.ground;
        c.strokeStyle = lineColour(this.read, r, k);
        c.lineWidth = 2;
        c.fill();
        c.stroke();
      });
    }
    c.font = `700 ${SIZE}px ${k.font}`;
    c.lineJoin = "round";
    const taken: [number, number, number, number][] = [];
    /** Words beside their mark; when others stand there, above or below them. */
    const say = (text: string, x: number, y: number, colour: string) => {
      const long = c.measureText(text).width;
      const left = Math.max(4, Math.min(x, width - long - 4));
      const free = (top: number) => top > SIZE && top < height - 2 && !taken.some(([l, t, r, b]) => left < r && left + long > l && top - SIZE < b && top + 3 > t);
      const base = [0, -16, 16, -32, 32, -48, 48].map((d) => y + d).find(free) ?? Math.max(SIZE + 1, Math.min(height - 4, y));
      taken.push([left, base - SIZE, left + long, base + 3]);
      c.lineWidth = 4;
      c.strokeStyle = k.ground;
      c.strokeText(text, left, base);
      c.fillStyle = colour;
      c.fillText(text, left, base);
    };
    const seen = named(this.read) ? this.chart.timeScale().getVisibleLogicalRange() : null;
    if (seen) {
      // Each line has its name at its end in sight: colours alone are not enough.
      const end = Math.min(this.read.x.length - 1, Math.floor(seen.to)), begin = Math.max(0, Math.ceil(seen.from));
      for (const row of this.read.rows) {
        let n = end;
        while (n >= begin && row.values[n] === null) n--;
        const y = n < begin ? null : this.series.priceToCoordinate(row.values[n]!);
        if (y !== null) say(row.name, this.x(n) - c.measureText(row.name).width - 6, y - 8, k.price);
      }
    }
    for (const m of this.read.marks) {
      const colour = m.yours ? k.yours : k.event, text = labelOf(m, this.read.unit);
      const y = m.y === null ? null : this.series.priceToCoordinate(m.y);
      if (m.n === null) { if (y !== null) say(text, 6, y - 6, colour); continue; }
      const x = this.x(m.n);
      if (x < -4 || x > width + 4) continue;
      if (y === null) { say(text, x + 6, 16, colour); continue; }
      // A full diamond is yours, an open one is something of the market.
      c.beginPath();
      for (const [dx, dy] of [[0, -7], [7, 0], [0, 7], [-7, 0]] as const) c.lineTo(x + dx, y + dy);
      c.closePath();
      c.lineWidth = m.yours ? 4 : 5;
      c.strokeStyle = k.ground;
      c.stroke();
      c.fillStyle = m.yours ? colour : k.ground;
      c.fill();
      if (!m.yours) { c.lineWidth = 2; c.strokeStyle = colour; c.stroke(); }
      const long = c.measureText(text).width;
      say(text, x + 12 + long > width ? x - 12 - long : x + 12, y + 20, colour);
    }
  }

  private frame(c: CanvasRenderingContext2D, { width }: { width: number; height: number }) {
    const k = this.ink(), scale = this.chart.timeScale(), seen = scale.getVisibleLogicalRange();
    if (!seen) return;
    const each = scale.options().barSpacing;
    const parts = frame(this.read.clock, Math.ceil(seen.from), Math.floor(seen.to), each);
    if (!parts.length) return;
    const clip = (x: number) => Math.max(0.5, Math.min(width - 0.5, x));
    const start = clip(this.x(parts[0]!.from) - each / 2), end = clip(this.x(parts.at(-1)!.to) + each / 2);
    c.fillStyle = k.axis;
    for (const p of parts) if (p.dark) { const l = clip(this.x(p.from) - each / 2); c.fillRect(l, 0.5, clip(this.x(p.to) + each / 2) - l, FRAME); }
    c.strokeStyle = k.axis;
    c.lineWidth = 1;
    c.strokeRect(start, 0.5, end - start, FRAME);
    c.font = `400 ${SIZE}px ${k.font}`;
    c.fillStyle = k.text;
    let free = -Infinity;
    for (const p of parts) {
      const x = clip(this.x(p.from) - each / 2), long = c.measureText(p.label).width;
      if (x < free || x + long > width) continue;
      c.fillText(p.label, x, 21);
      free = x + long + 8;
    }
  }
}

/** Ink for the price of one share, red for what is only below zero, else the colours in their order. */
export function lineColour(read: Read, row: number, k: Colours): string {
  if (read.candles) return k.series[(row + 1) % 8]!;
  if (isFall(read)) return k.down;
  return isPrice(read) ? k.price : k.series[row]!;
}

export interface Board {
  show: (n: number | null) => void;
  /** Shows the places from `from` to `to`, both among them. */
  look: (from: number, to: number, gently: boolean) => void;
  seen: () => { from: number; to: number };
  widthOfAxis: () => number;
  setWidthOfAxis: (width: number) => void;
  plotWidth: () => number;
  repaint: () => void;
  remove: () => void;
}

export function makeBoard(box: HTMLElement, read: Read, ink: () => Colours, says: {
  onRead: (n: number | null) => void;
  onLook: (seen: { from: number; to: number }) => void;
}): Board {
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const k = ink();
  const looks = (k: Colours) => ({
    layout: { background: { type: ColorType.Solid as const, color: "transparent" }, textColor: k.text, fontSize: SIZE, fontFamily: k.font, attributionLogo: false },
    grid: { vertLines: { visible: false }, horzLines: { color: k.grid } },
  });
  const chart = createChart(box, {
    autoSize: true, ...looks(k),
    localization: { priceFormatter: (v: number) => onAxis(v, read.unit) },
    crosshair: { mode: CrosshairMode.Hidden },
    rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.08, bottom: read.volume ? 0.2 : 0.08 }, tickMarkDensity: 5, entireTextOnly: true },
    timeScale: { borderVisible: false, ticksVisible: false, tickMarkFormatter: () => "", minimumHeight: 28, minBarSpacing: 0.02, fixLeftEdge: true, fixRightEdge: true, lockVisibleTimeRangeOnResize: true },
    // Up and down belongs to the page; a chart must not catch somebody who only scrolls by.
    handleScroll: { mouseWheel: true, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
    handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: false, axisDoubleClickReset: false },
    kineticScroll: { touch: !calm.matches, mouse: false },
  });
  const levels = read.marks.flatMap((m) => (m.y === null || m.n !== null ? [] : [m.y]));
  const priceFormat = { type: "custom" as const, minMove: 0.01, formatter: (v: number) => onAxis(v, read.unit) };
  const withLevels = (original: () => AutoscaleInfo | null) => {
    const held = original();
    const more = [...levels, ...(read.kind === "area" ? [0] : [])];
    if (!held?.priceRange || !more.length) return held;
    return { ...held, priceRange: { minValue: Math.min(held.priceRange.minValue, ...more), maxValue: Math.max(held.priceRange.maxValue, ...more) } };
  };
  const single = !!read.candles || read.rows.length === 1;
  const known = (values: (number | null)[]) => values.at(-1) !== null;
  // The colour of the last price in its tag; the options are set again when the look changes.
  const tagged: { series: ISeriesApi<"Custom">; colour: () => string }[] = [];
  const add = (view: Kind, points: (Point | { time: UTCTimestamp })[], tag: boolean, colour: () => string) => {
    const series = chart.addCustomSeries(view, { priceLineVisible: false, lastValueVisible: tag, priceFormat, color: colour(), autoscaleInfoProvider: withLevels } as never) as unknown as ISeriesApi<"Custom">;
    series.setData(points as never);
    tagged.push({ series, colour });
    return series;
  };
  const line = (values: (number | null)[]) => values.map((v, n) => (v === null ? { time: at(n) } : { time: at(n), n, v }));

  // The library ends its scale at the last day that has a figure. This unseen row has one for each
  // place, so the days at the end that nobody knows stay on the chart, open.
  const places = chart.addSeries(HistogramSeries, { priceScaleId: "places", color: "transparent", priceLineVisible: false, lastValueVisible: false, autoscaleInfoProvider: () => null });
  places.setData(read.x.map((_, n) => ({ time: at(n), value: 0 })));
  if (read.volume) {
    const series = chart.addSeries(HistogramSeries, { priceScaleId: "volume", color: k.volume, priceLineVisible: false, lastValueVisible: false });
    series.priceScale().applyOptions({ scaleMargins: { top: 0.87, bottom: 0 } });
    series.setData(read.volume.map((v, n) => (v === null ? { time: at(n) } : { time: at(n), value: v })));
    tagged.push({ series: series as never, colour: () => ink().volume });
  }
  let first: ISeriesApi<"Custom"> | null = null;
  if (read.candles) {
    const { open, high, low, close } = read.candles;
    const points = close.map((v, n) => v === null || open[n] == null || high[n] == null || low[n] == null ? { time: at(n) } : { time: at(n), n, v, o: open[n]!, h: high[n]!, l: low[n]! });
    first = add(new Candles(ink), points, known(close), () => ink().price);
  }
  read.rows.forEach((row, r) => {
    const colour = () => lineColour(read, r, ink());
    const series = add(new Line(colour, read.kind === "area" && read.rows.length === 1), line(row.values), single && !read.candles && known(row.values), colour);
    first ??= series;
  });
  const over = new Over(read, chart, first!, ink);
  first!.attachPrimitive(over);

  const last = read.x.length - 1;
  const time = chart.timeScale();
  const inside = (n: number) => Math.max(0, Math.min(last, Math.round(n)));
  const seen = () => { const r = time.getVisibleLogicalRange(); return r ? { from: inside(r.from), to: inside(r.to) } : { from: 0, to: last }; };
  time.subscribeVisibleLogicalRangeChange(() => says.onLook(seen()));
  const pointed = (p: { logical?: number; point?: { x: number } }) => says.onRead(p.logical === undefined || !p.point ? null : inside(p.logical));
  chart.subscribeCrosshairMove(pointed);
  chart.subscribeClick(pointed);
  // The wheel turns the page. With the control key, or two fingers drawn together, it zooms.
  const wheel = (e: WheelEvent) => { if (!e.ctrlKey && !e.metaKey && Math.abs(e.deltaY) >= Math.abs(e.deltaX)) e.stopPropagation(); };
  box.addEventListener("wheel", wheel, { capture: true });

  let moving = 0;
  const set = (from: number, to: number) => time.setVisibleLogicalRange({ from: from as Logical, to: to as Logical });
  const look = (from: number, to: number, gently: boolean) => {
    cancelAnimationFrame(moving);
    // Both ends are places that are shown whole.
    const goal = { from, to }, start = time.getVisibleLogicalRange();
    if (!gently || calm.matches || !start) return set(goal.from, goal.to);
    const begun = performance.now();
    const step = (now: number) => {
      const part = Math.min(1, (now - begun) / 200), eased = 1 - (1 - part) ** 3;
      set(start.from + (goal.from - start.from) * eased, start.to + (goal.to - start.to) * eased);
      if (part < 1) moving = requestAnimationFrame(step);
    };
    moving = requestAnimationFrame(step);
  };
  let gone = false;
  const repaint = () => {
    chart.applyOptions(looks(ink()));
    for (const { series, colour } of tagged) series.applyOptions({ color: colour() });
    over.redraw();
  };
  void document.fonts?.ready.then(() => { if (!gone) repaint(); });
  return {
    show: (n) => over.show(n), look, seen, repaint,
    widthOfAxis: () => chart.priceScale("right").width(),
    setWidthOfAxis: (width) => chart.applyOptions({ rightPriceScale: { minimumWidth: width } }),
    plotWidth: () => time.width(),
    remove: () => { gone = true; cancelAnimationFrame(moving); box.removeEventListener("wheel", wheel, { capture: true }); chart.remove(); },
  };
}
