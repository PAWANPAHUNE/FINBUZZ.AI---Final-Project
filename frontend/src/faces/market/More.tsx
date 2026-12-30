import type { CSSProperties } from "react";
import type { MarketView } from "./read";
import css from "./face.module.css";

/** One press away: what other methods read on the same day, and how far to trust them. */
export function More({ view }: { view: MarketView }) {
  const { uptrend, risk, ceiling } = view;
  return (
    <div className={css.readings}>
      <div>
        <p>Health of the rise <b>{view.health}<small> of 100</small></b></p>
        <p className={css.sub}>{view.zone}. A week ago {view.weekAgo} held up, a month ago {view.monthAgo}.</p>
      </div>
      {uptrend && (
        <div>
          <p>In a true uptrend <b>{uptrend.shown}</b></p>
          {uptrend.lamps !== null && uptrend.lamps <= 100 && (
            <div className={css.dots} aria-hidden="true" style={{ "--n": Math.ceil(uptrend.lamps / 2) } as CSSProperties}>
              {Array.from({ length: uptrend.lamps }, (_, i) => <i key={i} className={uptrend.lit != null && i < uptrend.lit ? css.dotOn : undefined} />)}
            </div>
          )}
          <p className={css.sub}>Rising on every count. Reading: {uptrend.zone.toLowerCase()}.</p>
        </div>
      )}
      {risk && (
        <div>
          <p>Signs of a top <b>{risk.shown}<small> of 100</small></b></p>
          {risk.at !== null && <div className={css.meter} aria-hidden="true"><i style={{ left: `${risk.at}%` }} /></div>}
          <p className={css.sub}>Higher means more signs.</p>
        </div>
      )}
      {ceiling && (
        <div>
          <p>Fixed rules would hold <b>{ceiling.shown}<small> in shares</small></b></p>
          {ceiling.at !== null && <div className={css.fill} aria-hidden="true"><i style={{ width: `${ceiling.at}%` }} /></div>}
          <p className={css.sub}>They say: {ceiling.posture}.{ceiling.without.length > 0 && ` Made without: ${ceiling.without.join(", ").toLowerCase()}.`}</p>
        </div>
      )}
      <p className={css.sub}>These methods come from the US market and are not tuned for India. Read the direction, not the exact score.</p>
    </div>
  );
}
