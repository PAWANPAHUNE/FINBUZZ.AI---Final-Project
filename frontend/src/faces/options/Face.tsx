import { useState } from "react";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import { Curve } from "./Curve";
import s from "./face.module.css";
import { readOptions } from "./read";

export function Face({ answer, still }: FaceProps) {
  const curve = readOptions(answer);
  const [picked, setPicked] = useState<number | null>(null);
  const [chosen, setChosen] = useState<number | null>(null);

  if (!curve)
    return (
      <section className={s.face} data-still={still || undefined}>
        <h2 className={s.verdict}>No prices came back, so no curve can be drawn.</h2>
        <p className={s.sub}>{answer.headline}</p>
      </section>
    );

  const way = curve.ways[Math.min(chosen ?? curve.first, curve.ways.length - 1)]!;
  const at = Math.min(picked ?? curve.start, curve.points.length - 1);

  return (
    <section className={s.face} data-still={still || undefined} data-fits>
      <Top verdict={way.verdict} figure={way.worstText} tone="loss" under={way.under}>
        {curve.ways.length > 1 && (
          <div className="either" role="group" aria-label="Which way">
            {curve.ways.map((w, i) => <button key={w.name} type="button" aria-pressed={w === way} onClick={() => setChosen(i)}>{w.name}</button>)}
          </div>
        )}
      </Top>

      <div className={s.picture} data-picture>
      <Curve curve={curve} way={way} at={at} pick={setPicked} />
      <div className={s.axis}><span>{curve.points[0]!.priceText}</span><span>price at the end</span><span>{curve.points.at(-1)!.priceText}</span></div>
      </div>

      {curve.warn && way.name !== "Protective put" && way.name !== "Do nothing" && <p className={s.warn}>{curve.warn}</p>}
    </section>
  );
}
