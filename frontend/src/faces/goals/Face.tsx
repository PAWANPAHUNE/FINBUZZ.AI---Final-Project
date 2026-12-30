import { useEffect, useState } from "react";
import type { Answer } from "../../api/types";
import { num } from "../portfolio/answer";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import s from "./face.module.css";
import { Overlap, Record, Sum } from "./Others";
import { Lights, Monthly } from "./parts";
import { PlanCone } from "./Plan";
import { readGoals, type View } from "./read";
import { RetireCone } from "./Retire";

export function Face({ answer, given, still, onTry }: FaceProps) {
  const view = readGoals(answer);
  // What the person pays each month, as the answer or the boxes of the page have it.
  const paid = view.kind === "plan" ? view.canPay?.value ?? null
    : view.kind === "retire" && view.chance ? num((given?.can_pay ?? "").replaceAll(",", "")) : null;
  const enough = view.kind === "plan" ? { value: view.needed, text: view.neededText }
    : view.kind === "retire" && view.needed !== null ? { value: view.needed, text: view.neededText } : null;
  // What the person chose, and the answer it was chosen on. A new answer ends the waiting.
  const [tried, setTried] = useState<{ value: number; on: Answer; sent: boolean } | null>(null);
  const waiting = tried?.on === answer && tried.value !== paid ? tried : null;
  const send = (value: number) => { setTried({ value, on: answer, sent: true }); onTry?.({ can_pay: String(value) }); };
  // Asked for once the slider rests, not at every step of it.
  const wanted = waiting && !waiting.sent ? waiting.value : null;
  useEffect(() => {
    if (wanted === null) return;
    const later = setTimeout(() => send(wanted), 600);
    return () => clearTimeout(later);
  }, [wanted]);

  return (
    <section className={s.face} data-still={still || undefined} data-old={waiting ? "" : undefined} data-fits>
      <Head view={view} />
      <div className={s.picture} data-picture>
        {view.kind === "plan" && <PlanCone view={view} />}
        {view.kind === "retire" && view.points.length > 1 && <RetireCone view={view} />}
        {view.kind === "sum" && <Sum view={view} />}
        {view.kind === "record" && <Record view={view} />}
        {view.kind === "overlap" && <Overlap view={view} />}
        {/* Nothing was entered, so there is no future to draw yet. */}
        {view.kind === "retire" && !view.chance && enough && <button type="button" className={s.take} onClick={() => send(enough.value)}>See my futures with {enough.text}</button>}
      </div>
      {paid !== null && onTry && (
        <Monthly value={waiting?.value ?? paid} sent={paid} enough={enough} waits={waiting !== null}
          what={view.kind === "plan" && view.goals.length > 1 ? " for each goal" : ""}
          onChoose={(value) => setTried({ value, on: answer, sent: false })} onTake={send} />
      )}
    </section>
  );
}

function Head({ view }: { view: View }) {
  if (view.kind === "none")
    return <h2 className={s.verdict}>No figures came back, so there is nothing to draw.</h2>;
  const [figure, under] =
    view.kind === "plan" ? view.chance && view.canPay
        ? [view.chance.text, `futures reach ${view.goals.length > 1 ? "every goal" : "it"}, if you pay ${view.canPay.text}`]
        : [view.neededText, "a month would be enough"]
    : view.kind === "retire" ? view.chance ? [view.chance.text, "futures where your money lasts"] : [view.neededText, "a month until you stop"]
    : view.kind === "sum" ? [view.endText, ""]
    : view.kind === "record" ? [view.yearlyText, "a year, so far"]
    : [view.overlapText, "of the money, at least"];
  const lit = (view.kind === "plan" || view.kind === "retire") && view.chance ? view.chance.lit : null;
  return (
    <Top verdict={view.verdict} figure={figure} under={under} tone={view.kind === "sum" ? "yours" : undefined}>
      {lit !== null && <Lights lit={lit} />}
    </Top>
  );
}
