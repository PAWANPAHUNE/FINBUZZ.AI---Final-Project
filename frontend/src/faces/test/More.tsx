import type { Tested } from "./read";
import css from "./face.module.css";

/** Behind a press: the money, the trades and how far to trust it. */
export function More({ view }: { view: Tested }) {
  return (
    <div className={css.more}>
      <p>{view.from} to {view.to}, after charges. Past days, not a forecast: nobody traded this.</p>
      <p>
        {view.opening && <>{view.opening.shown} became </>}<b>{view.end}</b> ({view.change}). The index is counted without
        its dividends, your rules with them.
      </p>
      {view.fall && (
        <p>
          Worst fall from {view.days[view.fall.begin]?.day}, deepest on {view.days[view.fall.deep]?.day}.{" "}
          {view.fall.back ? `Back on ${view.days[view.fall.over]?.day}, after ${view.fall.length} of trading.` : "Not back by the last day."}{" "}
          The worst fall of the index was {view.fall.indexDepth}.
        </p>
      )}
      <p>
        {view.orders} orders, {view.trades} finished trades. {view.won} of them won: {view.win} on average, against{" "}
        <span className={css.whole}>{view.loss}</span> for a losing one.
      </p>
      {view.warning && <p>{view.warning}</p>}
      {view.tries && <p>Tests of these rules so far: {view.tries}. The more there are, the luckier the best one looks.</p>}
      {view.held && <p>{view.held.from} to {view.held.to} is kept unseen for one later check.</p>}
    </div>
  );
}

export const Rules = ({ view }: { view: Tested }) => <ol className={css.rules}>{view.rules.map((r) => <li key={r}>{r}</li>)}</ol>;
