import { useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useSize } from "../../lib/useSize";
import { Under } from "../../metal/Under";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import s from "./face.module.css";
import { layout, type Slab } from "./layout";
import { readPlans, type Plan, type Trade } from "./read";

const WAYS: Record<string, string> = { Plan: "This plan", "First alternative": "Second way", "Second alternative": "Third way" };
/** The words over the two sides. */
const HEAD = 34;
const keyOf = (t: Trade) => `${t.side}-${t.symbol}`;
const word = (t: Trade) => (t.side === "sell" ? "Sell" : "Buy");

export function Face({ answer, more, names, still }: FaceProps) {
  const read = readPlans(answer, more, names);
  const [planId, setPlanId] = useState("");
  const [picked, setPicked] = useState("");
  const stage = useRef<HTMLDivElement>(null), size = useSize(stage);
  const plan = read.plans.find((p) => p.id === planId) ?? read.plans[0];

  if (!plan)
    return (
      <section className={s.face} data-still={still || undefined}>
        <h2 className={s.verdict}>{read.why}</h2>
      </section>
    );

  const drawn = layout(plan, read.total, size.height && size.height - HEAD);
  const chosen = plan.trades.find((t) => keyOf(t) === picked);
  const lit = chosen ? keyOf(chosen) : "";

  return (
    <section className={s.face} data-still={still || undefined} data-fits>
      <Top verdict={plan.verdict} figure={plan.chargesText} under={`in charges${read.noBrokerage ? ", without brokerage" : ""}`}>
        {read.plans.length > 1 && (
          <div className="either" role="group" aria-label="Which plan">
            {read.plans.map((p) => <button key={p.id} type="button" aria-pressed={p === plan} title={p.aim} onClick={() => { setPlanId(p.id); setPicked(""); }}>{WAYS[p.id] ?? p.id}</button>)}
          </div>
        )}
      </Top>

      <div className={s.flow} data-picture data-short={drawn.short || undefined} ref={stage}>
        <Under />
        <p className={s.now}>Now</p>
        <p className={s.after}>After the plan</p>
        <Side slabs={drawn.left} plan={plan} side="sell" height={drawn.height} lit={lit} pick={setPicked} />
        <svg className={s.streams} viewBox={`0 0 100 ${drawn.height}`} preserveAspectRatio="none" style={{ height: drawn.height }} aria-hidden="true">
          <defs>
            <linearGradient id="build-silver" gradientUnits="userSpaceOnUse" x1="0" x2="100" y1="0" y2="0">
              <stop offset="0" className={s.stopEdge} /><stop offset="0.5" className={s.stopMid} /><stop offset="1" className={s.stopEdge} />
            </linearGradient>
          </defs>
          {drawn.streams.map((f, i) => (
            <g key={f.key} className={s.stream} data-lit={f.key === lit || undefined} style={{ "--at": i } as CSSProperties}
              onPointerEnter={() => f.trade && setPicked(f.key)} onClick={() => f.trade && setPicked(f.key)}>
              <path className={s.ribbon} d={f.path} fill="url(#build-silver)" />
              <path className={s.current} d={f.middle} />
            </g>
          ))}
          {drawn.knot.height > 0 && <rect className={s.knot} x="49" width="2" y={drawn.knot.top - 4} height={drawn.knot.height + 8} rx="1" />}
        </svg>
        <Side slabs={drawn.right} plan={plan} side="buy" height={drawn.height} lit={lit} pick={setPicked} />
      </div>

      <p className={s.detail} aria-live="polite">
        {chosen
          ? <><b>{word(chosen)} {chosen.sharesText} of {chosen.name}</b><span>{chosen.valueText}, charges {chosen.chargesText}</span><span>{chosen.why}</span></>
          : "A proposal only. Nothing is ordered."}
      </p>
    </section>
  );
}

function Side({ slabs, plan, side, height, lit, pick }:
  { slabs: Slab[]; plan: Plan; side: "buy" | "sell"; height: number; lit: string; pick: (key: string) => void }) {
  return (
    <ul className={side === "sell" ? s.left : s.right} style={{ height }}>
      {slabs.map(({ slot, top, height: h, band, bandTop }) => {
        const trade = plan.trades.find((t) => t.symbol === slot.symbol && t.side === side);
        const touched = plan.trades.find((t) => t.symbol === slot.symbol);
        return (
          <li key={slot.symbol}>
            {h > 0.5 && <span className={s.slab} style={{ top, height: h }} data-metal data-corner="8" data-lift={touched && keyOf(touched) === lit ? 1 : 0} />}
            <Label className={s.label} style={{ top: bandTop, height: band }} trade={touched} pick={pick}>
              <span className={s.name}>{slot.name}</span>
              <span className={s.pct}>
                {side === "sell" ? slot.nowText : slot.afterText}
                {trade && <em> {side === "sell" ? "\u2212" : "+"}{trade.sharesText.split(" ")[0]}<span className={s.unit}> {trade.sharesText.split(" ")[1]}</span></em>}
              </span>
            </Label>
          </li>
        );
      })}
    </ul>
  );
}

/** A holding with a trade can be pressed or reached with the keyboard; one without is words only. */
function Label({ trade, pick, children, ...look }: { trade: Trade | undefined; pick: (key: string) => void; children: ReactNode; className: string | undefined; style: CSSProperties }) {
  if (!trade) return <span {...look}>{children}</span>;
  const show = () => pick(keyOf(trade));
  return <button type="button" {...look} onPointerEnter={show} onClick={show} onFocus={show}>{children}</button>;
}
