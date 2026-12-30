import { useMemo, useRef, type CSSProperties, type ReactNode } from "react";
import { useSize } from "../../lib/useSize";
import { Top } from "../portfolio/Top";
import { useMetal } from "../sectors/useMetal";
import type { FaceProps } from "../types";
import { All, Habits } from "./Groups";
import { readAll, readHabits } from "./together";
import css from "./face.module.css";
import { storyScene } from "./layout";
import { readJournal, verdict, type Price, type Trade } from "./read";

const place = (v: Record<string, number>) => Object.fromEntries(Object.entries(v).map(([k, n]) => [k, `${n}px`])) as CSSProperties;

export function Face({ answer, more, still = false, onOpen }: FaceProps) {
  const { stories } = useMemo(() => readJournal(answer, more), [answer, more]);
  const all = readAll(answer), habits = readHabits(answer);
  if (all) return <All view={all} still={still} />;
  if (habits) return <Habits view={habits} still={still} />;
  const trade = stories[0];
  if (!trade) return (
    <section className={css.room}>
      <Top verdict="No trade here yet. Its story begins with an idea." />
    </section>
  );
  const existed = answer.data?.existed;
  return (
    <section className={css.room} data-still={still || undefined} data-fits aria-label="A trade as a story">
      <Top {...headOf(trade)} verdict={existed === true ? "This idea was in your journal already." : existed === false ? "Written down. Nothing is bought yet." : verdict(trade)} />
      <Picture t={trade} still={still} />
      <Beats t={trade} onOpen={onOpen} />
    </section>
  );
}

/** The figure that says how it stands: the result, or the price that was paid, or the one that is planned. */
function headOf(t: Trade): { figure?: string; under?: ReactNode; tone?: "loss" | "gain" | "yours" } {
  if (t.result) return { figure: t.result.round, under: <>{t.share}, after charges{t.held && `, in ${t.held}`}</>, ...(t.result.way < 0 ? { tone: "loss" as const } : t.result.way > 0 ? { tone: "gain" as const } : {}) };
  if (t.entry) return { figure: t.entry.shown, under: `paid for one ${t.share}, ${t.entry.day}`, tone: "yours" };
  return t.buy ? { figure: t.buy.shown, under: `your price for one ${t.share}`, tone: "yours" } : {};
}

function Picture({ t, still }: { t: Trade; still?: boolean }) {
  const stage = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null);
  const { width, height } = useSize(stage);
  const s = useMemo(() => storyScene(t, width || 1100, height), [t, width, height]);
  const plain = useMetal(canvas, { width, height: s.height }, width ? s.shapes : [], { still, soft: [4, 7] });
  const down = Boolean(t.entry && t.exit && t.exit.at < t.entry.at);
  const label = (name: string, p: Price, kind: string | undefined, x: number, side: "over" | "under", end = false) => (
    <p className={kind} data-side={side} data-end={end || undefined} style={place({ left: x, top: s.y(p.at) })}>{name} <b>{p.shown}</b></p>
  );
  return (
    <div ref={stage} className={css.stage} style={height ? undefined : { height: s.height }} role="img" aria-label={told(t)} data-picture>
      {t.pastStop && t.stop && t.exit && (
        <div className={css.past} style={place({ left: s.to, top: Math.min(s.y(t.stop.at), s.y(t.exit.at)), height: Math.abs(s.y(t.exit.at) - s.y(t.stop.at)) })} />
      )}
      <canvas ref={canvas} className={css.metal} aria-hidden="true" />
      {plain && (
        <svg className={css.plain} width="100%" height={s.height} aria-hidden="true">
          {s.shapes.map((x) => x.path.length > 1
            ? <polyline key={x.id} points={x.path.map(([a, b]) => `${a},${b}`).join(" ")} data-gold={x.gold || undefined} />
            : <circle key={x.id} cx={x.path[0]![0]} cy={x.path[0]![1]} r={x.path[0]![2]} data-gold={x.gold || undefined} />)}
        </svg>
      )}
      {t.target && label("Aim", t.target, css.line, s.labels, t.short ? "under" : "over")}
      {t.stop && label("Give up", t.stop, css.line, s.labels, t.short ? "over" : "under")}
      {!t.entry && t.buy && label(t.short ? "Sell at" : "Buy at", t.buy, css.line, s.labels, "over")}
      {!t.entry && t.buy && <span className={css.mould} style={place({ left: s.from, top: s.y(t.buy.at) })} />}
      {t.entry && label("Bought", t.entry, css.deal, s.from, down ? "over" : "under")}
      {t.exit && label("Sold", t.exit, css.deal, s.to, down ? "under" : "over", true)}
    </div>
  );
}

/** Four beats, each under its part of the picture. */
function Beats({ t, onOpen }: { t: Trade; onOpen: FaceProps["onOpen"] }) {
  return (
    <ol className={css.beats}>
      <Beat name="The idea">{t.idea ? <p className={css.own}>{t.idea}</p> : <p>No reason is written down.</p>}</Beat>
      <Beat name="The plan">{t.risk ? <p>Lose <b className={css.own}>{t.risk}</b> at most.</p> : <p>{t.stop ? `Give up at ${t.stop.shown}.` : "It has no price to give up."}</p>}</Beat>
      <Beat name="What happened">
        <p>{t.state === "idea" ? "Nothing yet." : t.state === "held" ? `Still held${t.held && `, ${t.held}`}.` : `Sold${t.held && ` after ${t.held}`}${t.pastStop ? ", past the price to give up" : ""}.`}</p>
      </Beat>
      <Beat name="The lesson">
        {t.lesson ? <p className={css.own}>{t.lesson}</p> : t.state === "over" && onOpen
          ? <button type="button" className={css.main} onClick={() => onOpen({ kind: "service", id: "journal.write" })}>Write what you learned</button>
          : <p>{t.state === "over" ? "None is written down." : "It comes at the end."}</p>}
      </Beat>
    </ol>
  );
}

const Beat = ({ name, children }: { name: string; children: ReactNode }) => <li><h3>{name}</h3>{children}</li>;

const told = (t: Trade) => [
  t.share, t.target && `aim ${t.target.shown}`, t.stop && `give up at ${t.stop.shown}`, t.entry && `bought at ${t.entry.shown} on ${t.entry.day}`,
  t.exit && `sold at ${t.exit.shown} on ${t.exit.day}`, t.result && `result ${t.result.shown}`,
].filter(Boolean).join(", ");
