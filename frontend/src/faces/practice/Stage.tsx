import type { Film } from "./read";
import css from "./face.module.css";

/** Behind the press: why you hold it, what you did that evening, and what the market did. */
export function Stage({ view, at, onShare }: { view: Film; at: number; onShare: (symbol: string) => void }) {
  const held = view.held(at);
  const events = view.events(at);
  const market = at >= view.frames.length - 1 ? view.market : null;
  return (
    <div className={css.stage}>
      {held.length > 0 && (
        <div>
          <h3>What you hold</h3>
          {held.map((h) => (
            <p key={`${h.symbol}${h.bought}`}>
              <button type="button" className={css.link} onClick={() => onShare(h.symbol)}>{h.symbol}</button>, bought {h.bought} at {h.price}
              {h.now && <>, now {h.now} ({h.gainPercent})</>}
              {h.why && <>. Your reason: {h.why}</>}
            </p>
          ))}
        </div>
      )}
      <div>
        <h3>Your moves that day</h3>
        {events.length === 0 && <p>Nothing.</p>}
        {events.map((e) => (
          <p key={e.text}><b>{e.kind === "refused" ? "Refused" : e.kind === "bought" ? "Bought" : "You went on anyway"}:</b> {e.text}</p>
        ))}
      </div>
      {market && (
        <div>
          <h3>The market that day</h3>
          <p>Index {market.index}, {market.move}. {market.rose} shares rose, {market.fell} fell.</p>
          <p>Most up: {market.best.map((m) => `${m.share} ${m.move}`).join(", ")}</p>
          <p>Most down: {market.worst.map((m) => `${m.share} ${m.move}`).join(", ")}</p>
        </div>
      )}
      {(view.cash || view.result) && (
        <div>
          <h3>The whole replay</h3>
          {view.cash && <p>Money free to use: {view.cash}</p>}
          {view.result && <p>Result {view.result} ({view.percent}), after {view.charges} in charges.</p>}
        </div>
      )}
    </div>
  );
}
