import { useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { useHigh } from "../high";
import { dropSize, GAP, LARGER, type News, type Story } from "./read";
import css from "./face.module.css";

const GLYPH: Record<string, string> = { good: "+", bad: "\u2212", mixed: "\u00b1" };
const HEAD = 28, POOL = 46, FALL = 0.3;

/** Days side by side. Each story is a drop, and every day runs down into the share it names. */
export function River({ view, chosen, onChoose, onShare, called, still }: {
  view: News; chosen: Story | null; onChoose: (s: Story) => void; onShare: (id: string) => void; called: (share: string) => string; still: boolean;
}) {
  const high = useHigh(645, 226, 400), box = useRef<HTMLDivElement>(null), [wide, setWide] = useState(1100);
  useLayoutEffect(() => {
    const el = box.current!, read = () => setWide(el.clientWidth || 1100);
    read();
    if (typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(read);
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  // On a phone three names can be read, the weightiest first, and always the one that was chosen.
  const few = wide < 560 && view.shares.length > 3 ? view.shares.slice(0, 3) : view.shares, shares = chosen && !few.includes(chosen.share) ? [...few.slice(0, -1), chosen.share] : few;
  // A day of which only light stories came stands in the list, not in the picture.
  const days = view.days.map((d) => ({ ...d, stories: d.stories.filter((s) => view.drawn.has(s.id) || s === chosen) })).filter((d) => d.stories.length);
  const n = days.length, pools = shares.length || 1, fall = Math.round((high - HEAD - POOL) * FALL), each = Math.min(wide / n - 8, 320);
  const size = dropSize(days.map((d) => { const heavy = d.stories.filter((s) => s.heavy).length; return { heavy, light: d.stories.length - heavy }; }), each, high - HEAD - POOL - fall - 6);
  const streams = days.flatMap((d, i) =>
    [...new Set(d.stories.flatMap((s) => s.shares))].filter((s) => shares.includes(s)).map((share) => {
      const from = ((i + 0.5) / n) * wide, to = ((shares.indexOf(share) + 0.5) / pools) * wide;
      return {
        key: `${d.iso}-${share}`, d: `M${from} 0C${from} ${fall * 0.62} ${to} ${fall * 0.4} ${to} ${fall}`,
        wide: Math.min(16, 2 + d.stories.filter((s) => s.shares.includes(share)).length * (pools > 2 ? 0.6 : 1.6)),
        lit: chosen?.iso === d.iso && chosen.shares.includes(share),
      };
    }),
  );
  return (
    <div ref={box} className={`${css.river} ${still ? "" : css.arrive}`} style={{ "--drop": `${size}px`, "--large": `${Math.round(size * LARGER)}px`, "--gap": `${GAP}px`, "--each": `${each}px`, height: high } as CSSProperties}>
      <div className={css.columns} style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>
        {days.map((d) => (
          <div key={d.iso} className={css.column}>
            <span className={css.day}>{d.label.replace(/ \d{4}$/, "")}</span>
            <div className={css.drops}>
              {d.stories.map((s) => (
                <button
                  key={s.id} type="button" aria-pressed={chosen?.id === s.id} data-tone={s.tone} data-heavy={s.heavy || undefined} aria-label={`${s.day}: ${s.title}`}
                  className={css.drop} onPointerEnter={(e) => e.pointerType === "mouse" && onChoose(s)} onClick={() => onChoose(s)}
                >
                  {size >= 18 || s.heavy ? GLYPH[s.tone] : ""}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
      <svg width={wide} height={fall} viewBox={`0 0 ${wide} ${fall}`} className={css.streams} aria-hidden="true">
        {streams.map((s) => <path key={s.key} d={s.d} strokeWidth={s.wide} />)}
        {streams.filter((s) => s.lit).map((s) => <path key={`${s.key} ${chosen?.id}`} d={s.d} strokeWidth={Math.max(4, s.wide)} pathLength={1} data-lit />)}
      </svg>
      <div className={css.pools}>
        {shares.map((share) => <button key={share} type="button" className={css.pool} data-lit={chosen?.shares.includes(share) || undefined} onClick={() => onShare(share)}>{called(share)}</button>)}
      </div>
    </div>
  );
}
