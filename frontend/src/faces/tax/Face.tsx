import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import s from "./face.module.css";
import type { Answer } from "../../api/types";
import { FreeMeter, Lots, Wait, Waterfall, Ways } from "./parts";
import { readTax } from "./read";

export function Face({ answer, still }: FaceProps) {
  const view = readTax(answer);
  const year = typeof answer.data?.year === "string" ? answer.data.year : "";

  return (
    <section className={s.face} data-still={still || undefined} data-fits={view.kind === "none" ? undefined : ""}>
      {view.kind === "none" ? <h2 className={s.verdict}>{view.verdict}</h2>
        : <Top verdict={view.verdict} figure={view.kind === "compare" ? view.moneyText : view.totalText} tone={view.kind === "compare" ? "yours" : undefined}
            under={view.kind === "bill" ? `tax for ${year || "the year"}` : view.kind === "sale" ? "tax if you sell on your day" : view.known ? "in hand at the end, the best way" : "at the end, before tax, the best way"} />}
      {view.kind === "bill" && (
        <>
          {view.partText && <p className={s.part}>{view.partText}</p>}
          <Waterfall steps={view.steps} total={{ label: "Tax in all", text: view.totalText }} />
          {view.free && <FreeMeter free={view.free} />}
        </>
      )}
      {view.kind === "sale" && (
        <>
          {view.partText && <p className={s.part}>{view.partText}</p>}
          <Wait view={view} />
          <Waterfall steps={view.steps} total={null} />
        </>
      )}
      {view.kind === "compare" && (
        <>
          {view.partText && <p className={s.part}>{view.partText}</p>}
          <Ways ways={view.ways} />
        </>
      )}
      {view.kind !== "none" && <p className={s.warn}>A calculation, not tax advice.</p>}
    </section>
  );
}

/** Each sold lot, from the day it was bought to the day it was sold. The page keeps it one press away. */
export function SoldLots({ answer }: { answer: Answer }) {
  const view = readTax(answer);
  if (view.kind !== "bill" || !view.lots.length) return <p>This answer lists no sold lots.</p>;
  return (
    <section className={s.apart}>
      {view.months !== null && <p className={s.key}><i />After {view.months} months held, the rate is lower</p>}
      <Lots lots={view.lots} months={view.months} />
    </section>
  );
}
