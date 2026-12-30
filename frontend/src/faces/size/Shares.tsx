import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { Answer } from "../../api/types";
import { percent } from "../../lib/figures";
import { useSize } from "../../lib/useSize";
import { Under } from "../../metal/Under";
import type { FaceProps } from "../types";
import { beadsIn } from "./beads";
import s from "./face.module.css";
import type { View } from "./read";

/** So many bodies the metal can hold. More stay with the look of the stylesheet. */
const FORGED = 48, MOST = 400;

/** One drop for each share, the two prices, and the loss between them. */
export function Shares({ view, risk, answer, onTry }: { view: Extract<View, { kind: "size" }>; risk: number | null; answer: Answer; onTry: FaceProps["onTry"] }) {
  const [tried, setTried] = useState<{ value: number; on: Answer } | null>(null);
  // A new answer ends the waiting.
  const waiting = tried?.on === answer && tried.value !== risk ? tried : null;
  useEffect(() => {
    if (!waiting) return;
    const later = setTimeout(() => onTry?.({ risk_percent: String(waiting.value) }), 600);
    return () => clearTimeout(later);
  }, [waiting?.value]);

  const room = useRef<HTMLDivElement>(null), size = useSize(room);
  const count = Math.min(view.shares, MOST), { across, side } = beadsIn(count, size.width, size.height);
  const long = view.entry === null || view.stop === null || view.entry >= view.stop;

  return (
    <>
      <div className={s.stage} data-old={waiting ? true : undefined} data-picture>
        <div className={s.ladder} data-up={!long || undefined}>
          <p>{long ? "Buy at" : "Sell at"}<b>{view.entryText}</b></p>
          <span aria-hidden="true" />
          <p className={s.stopAt}>Stop at<b>{view.stopText}</b></p>
        </div>
        <div className={s.beads} ref={room}>
          <Under soft={1.5} />
          <div style={{ gridTemplateColumns: side ? `repeat(${across}, ${side}px)` : `repeat(${Math.max(1, Math.ceil(Math.sqrt(count)))}, minmax(0, 1fr))` }} role="img" aria-label={`${view.shares} shares`}>
            {Array.from({ length: count }, (_, i) => <i key={i} data-metal={count <= FORGED ? "" : undefined} style={{ "--at": i / count } as CSSProperties} />)}
          </div>
          {view.shares > MOST && <p className={s.quiet}>The first {MOST} shares</p>}
        </div>
      </div>

      <div className={s.lossBar} data-old={waiting ? true : undefined}>
        <span><i style={{ width: `${view.chargesPart * 100}%` }} /></span>
        <p>Charges inside that loss: {view.chargesText}</p>
      </div>

      <div className={s.dial}>
        {/* The answer does not say which risk was accepted: the page that sent it does. */}
        <label htmlFor="size-risk">{waiting || risk ? "Risk you accept" : "Try another risk"} <output>{waiting ? percent(waiting.value) : risk ? percent(risk) : ""}</output></label>
        <input id="size-risk" type="range" min={0.25} max={5} step={0.25} value={waiting?.value ?? risk ?? tried?.value ?? view.percent ?? 1}
          aria-valuetext={waiting ? `${percent(waiting.value)} of your account` : risk ? `${percent(risk)} of your account` : "not chosen"}
          onChange={(e) => setTried({ value: Number(e.target.value), on: answer })} />
        {waiting && <p role="status">Working it out for {percent(waiting.value)}</p>}
      </div>
    </>
  );
}
