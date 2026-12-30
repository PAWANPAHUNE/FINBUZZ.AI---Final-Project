import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { isFirstToday, wasShown } from "../land/once";
import { hasWebGL, wantsStill } from "../land/view";
import { figure } from "../lib/figures";
import type { Feature } from "../tour/features";
import { nameOf, questionOf } from "./names";
import { FlatTrail } from "./FlatTrail";
import type { View } from "./scene";
import { been, countOf, spotsOf, stagesOf, wasAt, type Spot } from "./hills";
import styles from "./guide.module.css";

const DRAWN = "finbuzz.guide.drawn", DRAW_MS = 2400, TURN = 15;

/** One map with one route through the day. The places are the features, and each opens its page. */
export function Trail({ features }: { features: Feature[] }) {
  const go = useNavigate(), help = useId();
  const spots = useMemo(() => spotsOf(features.map(countOf)), [features]), names = useMemo(() => features.map(nameOf), [features]);
  const stages = useMemo(() => stagesOf(features), [features]);
  const [seen] = useState(() => { const keys = been(); return features.map((f) => keys.includes(f.key)); });
  // One goes on where one was last: at the first place that was not opened yet.
  const [chosen, setChosen] = useState(() => Math.max(0, seen.indexOf(false)));
  const [at, setAt] = useState<number | null>(null);
  const [isFlat, setFlat] = useState(() => wantsStill() || !hasWebGL());
  const [above, setAbove] = useState(false);
  const view = useRef<View | null>(null);
  const now = at ?? chosen, here = features[now]!, stage = stages.find((s) => now >= s.from && now <= s.to)!;
  const open = (n: number) => { setChosen(n); wasAt(features[n]!.key); void go(`/app/tour/${features[n]!.key}`, { viewTransition: true }); };
  const walk = (to: number) => { setAt(null); setChosen(Math.min(features.length - 1, Math.max(0, to))); };
  const pressed = (event: KeyboardEvent) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const way = ({ ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 } as Record<string, number>)[event.key];
    if (way && event.shiftKey) view.current?.turn(-way * TURN);
    else if (way) walk(now + way);
    else if (event.key === "Home") walk(0);
    else if (event.key === "End") walk(features.length - 1);
    else if (event.key === "Enter") open(now);
    else return;
    event.preventDefault();
  };
  return (
    <div className={styles.trail}>
      <ol className={styles.stages} aria-label="The parts of a day">
        {stages.map((s) => <li key={s.name}><button type="button" aria-current={s === stage ? "step" : undefined} onClick={() => walk(s.from)}>{s.name}</button></li>)}
      </ol>
      <div
        className={styles.stage} role="slider" tabIndex={0} aria-label="The route through Finbuzz" aria-describedby={help}
        aria-valuemin={1} aria-valuemax={features.length} aria-valuenow={now + 1} aria-valuetext={`${stage.name}: ${names[now]}, ${figure(spots[now]!.count)} ${spots[now]!.count === 1 ? "service" : "services"}`}
        onKeyDown={pressed}
      >
        {isFlat
          ? <FlatTrail spots={spots} names={names} been={seen} now={now} onPoint={setAt} onChoose={open} />
          : <Stage spots={spots} names={names} been={seen} now={now} view={view} onPoint={setAt} onChoose={open} onLost={() => setFlat(true)} />}
      </div>
      <p id={help} className="sr">Arrow keys go along the route, Enter opens the page of a place{isFlat ? "" : ", Shift with an arrow turns the land"}. The same places stand as a list under More.</p>
      <div className={styles.foot}>
        <p>{questionOf(here)}</p>
        <button type="button" className="button" onClick={() => open(now)}>Open {names[now]}</button>
        <button type="button" className="button second" disabled={now === features.length - 1} onClick={() => walk(now + 1)}>Next stop</button>
        {!isFlat && <button type="button" className="button second" aria-pressed={above} onClick={() => { view.current?.look(above ? "side" : "above"); setAbove(!above); }}>{above ? "From the side" : "From above"}</button>}
      </div>
    </div>
  );
}

function Stage({ spots, names, been, now, view, onPoint, onChoose, onLost }: {
  spots: Spot[]; names: string[]; been: boolean[]; now: number; view: { current: View | null }; onPoint: (n: number | null) => void; onChoose: (n: number) => void; onLost: () => void;
}) {
  const box = useRef<HTMLDivElement>(null), heard = useRef({ point: onPoint, choose: onChoose, lost: onLost }), wanted = useRef(now);
  heard.current = { point: onPoint, choose: onChoose, lost: onLost };
  wanted.current = now;
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let gone = false;
    const held = box.current!;
    void import("./scene").then(({ mount }) => {
      if (gone) return;
      const draw = isFirstToday(DRAWN) ? DRAW_MS : 0;
      view.current = mount(held, held.querySelector("canvas")!, held.querySelector("svg")!, spots, names, been, wanted.current, { point: (n) => heard.current.point(n), choose: (n) => heard.current.choose(n), lost: () => heard.current.lost() }, draw);
      if (draw) wasShown(DRAWN);
      setReady(true);
    }).catch(() => { if (!gone) heard.current.lost(); });
    return () => { gone = true; view.current?.end(); view.current = null; };
  }, [spots, names, been, view]);
  useEffect(() => view.current?.stand(now), [now, view]);
  return (
    <div className={styles.box} ref={box}>
      <canvas className={styles.canvas} aria-hidden="true" />
      <svg className={styles.over} aria-hidden="true" />
      {!ready && <p className={`small quiet ${styles.waits}`} role="status">Drawing the map</p>}
    </div>
  );
}
