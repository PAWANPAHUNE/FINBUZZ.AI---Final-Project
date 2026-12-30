import type { ReactNode } from "react";
import type { Answer, Value } from "../api/types";
import { ChartView } from "../charts/ChartView";
import { Top } from "../faces/portfolio/Top";
import { figure } from "../lib/figures";
import { Icon } from "../lib/Icon";
import { Under } from "../metal/Under";
import { useNamed } from "./AnswerView";
import { Cell, Services } from "./Cell";
import css from "./shown.module.css";
import { drawingOf, headOf, type Drawing } from "./shape";
import { Written } from "./Written";

/** The answer of any service at one look: its figure, its first sentence, and the picture that its shape asks
 *  for. `onMore` opens all of it. A service with a picture of its own does not come here. */
export function Shown({ answer, madeUp, onMore }: { answer: Answer; madeUp?: boolean | undefined; onMore: () => void }) {
  const head = headOf(answer), drawing = drawingOf(answer);
  const words = head.verdict.split(/\s+/).length, services = useNamed(answer);
  // A picture can give way to the screen. A list cannot: held to the screen it would lie over what stands below.
  const gives = !["names", "parts", "text"].includes(drawing.kind);
  return (
    <Services.Provider value={services}><section className={css.room} data-fits={gives || undefined} aria-label="The answer" data-kind={drawing.kind}>
      <Top verdict={<span className={words > 16 ? css.long : undefined}>{head.verdict}</span>} figure={head.figure} under={head.under} tone={head.tone}>
        {madeUp && <span className="chip made-up">Made-up data</span>}
      </Top>
      <div data-picture className={css.picture}><Drawn of={drawing} market={answer.market} onMore={onMore} /></div>
      <Warned answer={answer} onMore={onMore} />
    </section></Services.Provider>
  );
}

/** One line, and only what could change a decision. */
function Warned({ answer, onMore }: { answer: Answer; onMore: () => void }) {
  const says = answer.status === "stale" ? "These figures are older than usual." : answer.status === "partial" ? "Something is missing in this."
    : answer.output_class === "security_opinion" ? "An opinion for your own use, not a fact." : "";
  return <p className={css.warning}>{says && <><Icon name="alert" />{says}{answer.status !== "ok" && <button type="button" onClick={onMore}>See what</button>}</>}</p>;
}

/** "backtest-expert" is the name of a file. */
const asWords = (v: Value): Value => (typeof v === "string" && /^[a-z0-9]+(-[a-z0-9]+)+$/.test(v) ? v[0]!.toUpperCase() + v.slice(1).replaceAll("-", " ") : v);

function Drawn({ of, market, onMore }: { of: Drawing; market: string; onMore: () => void }): ReactNode {
  const rest = (n: number) => n > 0 && <button type="button" className={css.more} onClick={onMore}>{figure(n)} more<Icon name="open" /></button>;
  switch (of.kind) {
    case "chart": return <div className={css.chart}><ChartView chart={of.chart} fits /></div>;
    case "text": return <div className={css.text}><Written text={of.text} /></div>;
    case "rods": return (
      <div className={css.rods}>
        <p className={css.of}>{of.of}</p>
        <div className={css.field}>
          <Under soft={1} />
          <ul style={{ "--zero": `${of.zero}%`, "--rows": of.rods.length } as React.CSSProperties}>
            {of.rods.map((r, n) => (
              <li key={n} style={{ gridRow: n + 1 }}>
                <span className={css.name}><Cell value={r.name} name={of.name} market={market} /></span>
                <span className={css.track}><i data-metal={r.way < 0 ? undefined : ""} data-corner="9" data-lost={r.way < 0 || undefined} style={{ left: `${r.from}%`, width: `max(10px, ${r.to - r.from}%)` }} /></span>
                <b data-way={r.way || undefined}>{r.label}</b>
              </li>
            ))}
          </ul>
        </div>
        {rest(of.more)}
      </div>
    );
    case "names": return (
      <div className={css.names} data-columns={of.says.length}>
        {of.heads && <p className={css.heads}><span>{of.name}</span>{of.says.map((s) => <span key={s}>{s}</span>)}{of.state && <span>{of.state}</span>}</p>}
        <ul>{of.rows.map((r, n) => (
          <li key={n}><b><Cell value={asWords(r.name)} name={of.name} market={market} /></b>{r.says.map((s, k) => <span key={k} data-head={of.heads ? of.says[k] : undefined}><Cell value={s} name={of.says[k]!} market={market} /></span>)}{r.state !== null && <em><Cell value={r.state} name="State" /></em>}</li>
        ))}</ul>
        {rest(of.more)}
      </div>
    );
    case "parts": return <div className={css.names}><ul>{of.parts.map((p, n) => <li key={n}><b>{p.title}</b><span>{p.says}</span></li>)}</ul>{rest(of.more)}</div>;
    case "facts": return <dl className={css.facts}>{of.facts.map((f, n) => <div key={n}><dd><Cell value={f.value} name={f.label} unit={f.unit} market={market} /></dd><dt>{f.label}</dt></div>)}</dl>;
    case "none": return of.says ? <p className={css.rest}>{of.says}</p> : null;
  }
}
