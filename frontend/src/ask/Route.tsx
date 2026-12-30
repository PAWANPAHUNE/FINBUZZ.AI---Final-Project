import { useRef, type CSSProperties } from "react";
import { Link } from "react-router";
import { edge, pathOf, wayOf, type Spot } from "../harness/place";
import { Icon, type IconName } from "../lib/Icon";
import { useRoom } from "../lib/useRoom";
import { Core } from "../metal/Core";
import styles from "./route.module.css";

interface Stop { name: string; says: string; icon: IconName; to?: string; off?: boolean }

const WELL = 24, NARROW = 700;
/** What was asked before stands under the picture, and must be seen. */
const footOf = () => 96;

const beside = ({ x, y }: Spot, side: -1 | 1): Spot => ({ x: x + side * (WELL + 4), y });

/** What will happen to the question: the words fall into the agent, it takes from the left what it may
 *  use, and the right is what comes back. It follows what the person ticks, and nothing moves before
 *  something is asked. */
export function Route({ typed, asking, deep, plain, files, services }: { typed: boolean; asking: boolean; deep: boolean; plain: boolean; files: boolean; services: number | undefined }) {
  const holder = useRef<HTMLDivElement>(null), { width, tall } = useRoom(holder, footOf);
  const uses: Stop[] = [
    { name: "Your notes", says: "those that fit", icon: "memory", to: "/app/harness/memory" },
    { name: services ? `${services} services` : "Services", says: plain ? "left out" : "they work out figures", icon: "services", to: "/app/harness/services", off: plain },
    { name: "Your files", says: files ? "the chosen ones" : "none chosen", icon: "files", to: "/app/harness/files", off: !files },
  ];
  const gets: Stop[] = [
    { name: "One answer", says: "in plain words", icon: "ask" },
    { name: "Its proof", says: "a source for each figure", icon: "check" },
    { name: "Every step", says: "to watch again", icon: "clock" },
  ];
  const wide = width >= NARROW, height = Math.max(268, Math.min(380, tall)), r = Math.min(84, height * 0.25);
  const core = { x: width / 2, y: (height - 34) / 2 + 4 }, far = Math.min(330, width * 0.25);
  const at = (n: number, side: -1 | 1): Spot => ({ x: core.x + side * (far + (n === 1 ? 34 : 0)), y: WELL + 4 + (n * (height - 2 * WELL - 8)) / 2 });
  const row = (all: Stop[], side: -1 | 1) => (
    <ul data-side={side < 0 ? "uses" : "gets"} aria-label={side < 0 ? "What it may use" : "What you get"}>
      {all.map((one, n) => {
        const words = <><i><Icon name={one.icon} /></i><span><b>{one.name}</b><small>{one.says}</small></span></>;
        return (
          <li key={one.icon} className="arrive" data-off={one.off || undefined} style={{ "--n": 7 + n + (side > 0 ? 2 : 0), ...(wide ? { left: at(n, side).x, top: at(n, side).y } : {}) } as CSSProperties}>
            {one.to ? <Link to={one.to} viewTransition>{words}</Link> : <span>{words}</span>}
          </li>
        );
      })}
    </ul>
  );
  return (
    <div ref={holder} className={styles.route} data-wide={wide || undefined} style={wide ? { height, "--room": `${Math.round(width / 2 - far - 72)}px` } as CSSProperties : undefined}>
      {wide && (
        <svg aria-hidden="true" width={width} height={height}>
          <path className={styles.words} data-on={typed || undefined} d={`M${core.x} -40V${core.y - r * 0.8}`} />
          {uses.map((u, n) => <path key={u.icon} data-off={u.off || undefined} d={pathOf(wayOf(beside(at(n, -1), 1), edge(core, at(n, -1), r * 0.92)))} />)}
          {gets.map((g, n) => <path key={g.icon} d={pathOf(wayOf(edge(core, at(n, 1), r * 0.92), beside(at(n, 1), -1)))} />)}
        </svg>
      )}
      {width > 0 && row(uses, -1)}
      <div className={styles.core} style={wide ? { left: core.x, top: core.y - r * 1.5 } : undefined}>
        {width > 0 && <Core key={wide ? "wide" : "narrow"} size={wide ? r * 3 : 132} state={asking ? "reaches" : "rests"} />}
        <p style={wide ? { marginTop: -r * 0.42 } : undefined}><b>{deep ? "Claude thinks hard" : "Groq reads it"}</b><small>{deep ? "a few minutes" : "or Claude, for a judgement"}</small></p>
      </div>
      {width > 0 && row(gets, 1)}
    </div>
  );
}
