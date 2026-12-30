import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import { Canyon } from "./Canyon";
import css from "./face.module.css";
import { Luck, Tries } from "./Luck";
import { readLuck, readTries } from "./proof";
import { readTest, verdict } from "./read";

export function Face({ answer, more, still = false, onOpen }: FaceProps) {
  const luck = readLuck(answer), tries = luck ? null : readTries(answer);
  if (luck) return (
    <section className={css.room} data-still={still || undefined} data-fits>
      <Top figure={luck.figure} under="chance that it was luck" verdict={luck.verdict}>{luck.passed && <p className={css.passed}>{luck.passed}</p>}</Top>
      <Luck view={luck} />
    </section>
  );
  if (tries) return (
    <section className={css.room} data-still={still || undefined} data-fits>
      <Top figure={tries.figure} under="tries of these rules" verdict={tries.verdict} />
      <Tries view={tries} onOpen={onOpen && (() => onOpen({ kind: "service", id: "backtest.unseen" }))} />
    </section>
  );
  const view = readTest(answer, more);
  if (!view.days.length) return (
    <section className={css.room}>
      <Top verdict={verdict(view)} />
      <p className={css.soft}>{answer.headline ?? "Nothing was tried out, so there is no line to draw."}</p>
    </section>
  );
  return (
    <section className={css.room} data-still={still || undefined} data-fits>
      <Top figure={view.mine} under={`a year. The index, without dividends: ${view.index}`} tone="yours" verdict={verdict(view)} />
      <Canyon view={view} still={still} />
      {view.doubt && <p className={css.doubt}>{view.doubt}</p>}
    </section>
  );
}
