import { useRef, type CSSProperties, type ReactNode } from "react";
import { useSize } from "../../lib/useSize";
import { Under } from "../../metal/Under";
import { framesOf, type Film } from "./read";
import css from "./face.module.css";

const FRAME = 92, WIDEST = 170, NEXT = 210, SMALL = 640;
const SAID = { bought: "bought", refused: "refused", "went on": "rule broken" } as const;

/** Every evening is a frame of a film, and your money is the line that runs through them, beside the
 *  same money in the index. The last frame is dark: nobody has seen that day. What waits for it stands in it. */
export function Strip({ view, at, onAt, next }: { view: Film; at: number; onAt: (frame: number) => void; next: ReactNode }) {
  const box = useRef<HTMLDivElement>(null), { width } = useSize(box);
  const { frames } = view, n = frames.length, small = width < SMALL;
  const room = Math.max(0, width - 20 - (small ? 0 : NEXT)), cells = framesOf(n, Math.max(3, Math.floor(room / (small ? 54 : FRAME))));
  // A short film fills only the beginning of the strip. The frames after the next day are dark too.
  const shown = Math.max(1, cells.length), narrow = room > 0 && room / shown < 90;
  const all = frames.flatMap((f) => [f.mine, f.index]).filter((v): v is number => v !== null);
  const low = Math.min(...all), high = Math.max(...all), flat = !all.length || high === low;
  const x = (i: number) => ((i + 0.5) / Math.max(1, n)) * 100, y = (v: number) => (flat ? 50 : 6 + ((high - v) / (high - low)) * 88);
  const path = (key: "mine" | "index") => frames.map((f, i) => (f[key] === null ? "" : `${i === 0 || frames[i - 1]?.[key] === null ? "M" : "L"}${x(i)} ${y(f[key]!)}`)).join(" ");
  const now = frames[at];
  return (
    <div className={css.film} data-picture data-narrow={narrow || undefined} ref={box}>
      <div className={css.lit} style={{ "--most": `${shown * WIDEST}px` } as CSSProperties}>
        <Under soft={1} />
        <ol aria-label="Evenings of the film">
          {cells.map(({ from, to }) => {
            const f = frames[to]!, said = [...new Set(Array.from({ length: to - from + 1 }, (_, k) => view.events(from + k)).flat().map((e) => e.kind))];
            return (
              <li key={f.iso} style={{ flexGrow: to - from + 1 }}>
                <button type="button" aria-current={at >= from && at <= to ? "true" : undefined} data-after={from > at || undefined} onClick={() => onAt(to)}>
                  <span className="sr">{f.mineShown} on </span>
                  <span>{f.day.replace(/ \d{4}$/, "")}</span>
                  <span className={css.tags}>{said.map((kind) => <em key={kind} data-kind={kind}>{SAID[kind]}</em>)}</span>
                </button>
              </li>
            );
          })}
          {!n && <li><button type="button" disabled><span>Not begun</span></button></li>}
        </ol>
        <div className={css.lines} aria-hidden="true">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            {n ? <><path d={path("index")} className={css.index} /><path d={path("mine")} className={css.mine} /></> : <path d="M0 50 L100 50" className={css.mine} />}
          </svg>
          {now?.index != null && <i style={{ left: `${x(at)}%`, top: `${y(now.index)}%` }} />}
          {(now?.mine != null || !n) && <b data-metal data-lift="0.3" style={{ left: n ? `${x(at)}%` : "50%", top: n ? `${y(now!.mine!)}%` : "50%" }} />}
        </div>
      </div>
      <div className={css.dark}>{next}</div>
      <div className={css.blank} aria-hidden="true" />
    </div>
  );
}
