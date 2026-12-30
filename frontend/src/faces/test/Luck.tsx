import { useRef, useState, type CSSProperties } from "react";
import { useSize } from "../../lib/useSize";
import { Under } from "../../metal/Under";
import css from "./face.module.css";
import { beadFor, swarm, type Bead, type Luck as Read, type Tries as Told } from "./proof";

const OWN_HEIGHT = 340;

/** The same rules tried in other ways. Each is a drop where its yearly gain lies; the thread is the
 *  result as tested. Drops far from the thread, or under zero, say that it hung on luck. */
export function Luck({ view }: { view: Read }) {
  const field = useRef<HTMLDivElement>(null), size = useSize(field), [near, setNear] = useState<Bead | null>(null);
  const all = [...view.lanes.flatMap((l) => l.beads.map((b) => b.at)), ...(view.own ? [view.own.at] : []), 0];
  const low = Math.min(...all), high = Math.max(...all), pad = (high - low || 1) * 0.08;
  const x = (v: number) => ((v - low + pad) / (high - low + 2 * pad)) * 100;
  const height = size.height || OWN_HEIGHT, lane = height / view.lanes.length, bead = beadFor(view.lanes.map((l) => l.beads.map((b) => x(b.at) / 100)), size.width, lane);
  return (
    <div className={css.luck} data-picture>
      <ul className={css.lanes} aria-label="What each other way made in a year">
        {view.lanes.map((l) => <li key={l.name}>{l.name}<span className="sr">: {l.beads.map((b) => `${b.says} ${b.text}`).join(", ")}</span></li>)}
      </ul>
      <div className={css.field} ref={field} style={{ "--zero": `${x(0)}%`, "--own": `${x(view.own?.at ?? 0)}%`, ...(size.height ? {} : { height: OWN_HEIGHT }) } as CSSProperties} aria-hidden="true">
        <Under soft={1} />
        <i className={css.zero} />{view.own && <i className={css.thread} />}
        {size.width > 0 && view.lanes.map((l, n) => swarm(l.beads.map((b) => (x(b.at) / 100) * size.width), bead + 2).map((p, i) => {
          const b = l.beads[i]!;
          return <b key={`${n} ${i}`} className={css.bead} data-metal={b.at >= 0 ? "" : undefined} data-under={b.at < 0 || undefined} style={{ left: p.x, top: lane * (n + 0.5) + p.y, width: bead, height: bead, margin: -bead / 2 }} onPointerEnter={() => setNear(b)} onPointerLeave={() => setNear(null)} />;
        }))}
      </div>
      <p className={css.foot} style={{ "--zero": `${x(0)}%`, "--own": `${x(view.own?.at ?? 0)}%` } as CSSProperties} aria-live="polite">
        <span data-at="zero">no gain</span>
        {near ? <span data-at="near" style={{ left: `${x(near.at)}%` }}>{near.says}: <b>{near.text}</b></span>
          : view.own && <span data-at="own"><b>{view.own.text}</b> a year, as tested</span>}
      </p>
    </div>
  );
}

/** Every try in its order, and the last days behind a door that opens once. */
export function Tries({ view, onOpen }: { view: Told; onOpen?: (() => void) | undefined }) {
  const all = view.tries.map((t) => t.height), high = Math.max(...all, 0), low = Math.min(...all, 0), span = high - low || 1;
  const y = (v: number) => 12 + ((high - v) / span) * 76, n = view.tries.length;
  const [near, setNear] = useState(-1);
  const forged = n <= 40;
  return (
    <div className={css.told} data-picture>
      <div className={css.row}>
        <Under soft={2} />
        <i className={css.ground} style={{ top: `${y(0)}%` }} />
        {view.tries.map((t, i) => (
          <span key={i} className={css.stem} style={{ left: `${((i + 0.5) / n) * 100}%`, top: `${Math.min(y(t.height), y(0))}%`, height: `${Math.abs(y(t.height) - y(0))}%`, "--at": i } as CSSProperties} onPointerEnter={() => setNear(i)} onPointerLeave={() => setNear(-1)}>
            <i data-metal={forged && t.height >= 0 ? "" : undefined} data-corner="2" />
            <b data-metal={forged && t.height >= 0 ? "" : undefined} data-under={t.height < 0 || undefined} data-lift={i === near ? 0.8 : 0} />
          </span>
        ))}
      </div>
      {view.unseen && (
        <div className={css.door} data-open={view.unseen.looked || undefined}>
          <b>{view.unseen.looked ? "Opened" : "Kept shut"}</b>
          <span>{view.unseen.from} to {view.unseen.to}</span>
          {view.unseen.looked ? <span>{view.unseen.said}</span> : onOpen && <button type="button" onClick={onOpen}>Open it, once</button>}
        </div>
      )}
      <p className={css.under}>{near >= 0 ? view.tries[near]!.says : "The higher, the more gain for its swings. The first try stands at the left."}</p>
    </div>
  );
}
