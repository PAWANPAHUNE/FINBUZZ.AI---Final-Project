import { useState } from "react";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import { NOT_KNOWN } from "../../lib/figures";
import room from "../room.module.css";
import { History } from "./History";
import { Lamps } from "./Lamps";
import { litOf, readMarket, verdict } from "./read";
import css from "./face.module.css";

/** A lamp for each share of the index: lit and afloat while the share holds up, dark on the floor when
 *  it does not. Pulled through the year behind, they rise and sink. */
export function Face({ answer, more, still = false }: FaceProps) {
  const view = readMarket(answer, more);
  const [chosen, setChosen] = useState<number | null>(null);
  const last = view.series.length - 1, at = chosen ?? last;
  const past = at >= 0 && at < last ? view.series[at] : undefined;
  const share = past ? past.at : view.share, lit = past ? litOf(past.at, view.drawn) : view.lit;
  // Standing above an average is not the same as rising.
  const doubt = !past && view.share !== null && view.share > 50 && view.trulyAt !== null && view.trulyAt < 50;

  return (
    <section className={room.room} aria-label="Health of the market">
      <Top figure={past ? past.shown : view.above} under={past || view.day === NOT_KNOWN ? "stand above their 200-day average" : `stand above their 200-day average on ${view.day}`} verdict={verdict(share, past ? null : view.month, past ? `On ${past.day}` : undefined, view.big)} />
      {view.drawn === null
        ? <p className={css.say}>How many shares could be judged is not known, so no lamps are drawn.</p>
        : <Lamps n={view.drawn} lit={lit} still={still} />}
      {last > 0 && <History series={view.series} at={at} onAt={(i) => setChosen(i === last ? null : i)} />}
      <p className={css.under}>
        {doubt ? <>Floating is not rising: only <b>{view.truly}</b> are in a true uptrend.</> : view.drawn !== null && (view.drawn === view.lamps ? "Each lamp is one share, not a named one." : "Each lamp stands for several shares.")}
      </p>
    </section>
  );
}
