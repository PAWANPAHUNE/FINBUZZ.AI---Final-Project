import css from "./face.module.css";
import type { Trade } from "./read";

/** Behind a press: the days, prices and charges of this trade. */
export function More({ trade: t }: { trade: Trade | null }) {
  if (!t) return null;
  return (
    <div className={css.notes}>
      <p>{t.share}{t.kind && `, a ${t.kind}`}{t.short && ", sold first"}. Written down on {t.writtenOn}{t.writtenLate && ", when it was already bought"}.</p>
      {t.entry && (
        <p>
          {t.entry.quantity} bought on {t.entry.day}{t.exit ? `, sold on ${t.exit.day}. ${t.exit.reason && `Reason noted: ${t.exit.reason}.`}` : " and still held."}
          {t.best && t.worst && ` In that time the price went from ${t.worst.shown} to ${t.best.shown}, seen from the purchase.`}
        </p>
      )}
      {t.result?.times && <p>The result is {t.result.times} times the loss that the first stop allowed.</p>}
      {t.exit && t.path.length < 2 && <p>The single drops only lead from purchase to sale. The prices of the days between are not in this answer.</p>}
      {t.again && t.state !== "over" && <p>You wanted to look at it again on {t.again}.</p>}
    </div>
  );
}
