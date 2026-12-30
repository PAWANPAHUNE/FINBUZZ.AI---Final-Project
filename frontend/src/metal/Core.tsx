import { useEffect, useRef } from "react";
import { wantsStill } from "../land/view";
import { flow, MEANS, newPose, poseOf, pour, type CoreState } from "./pose";
import { forge, type Piece } from "./smith";
import styles from "./metal.module.css";

/** At this second every state shows its shape well. Who wants no movement sees this picture. */
const STILL = 1.65;

/** The body of the agents: one drop of quicksilver in the state that is true now. Never show it
 *  thinking where no model works. `label` makes it speak to a screen reader; without it, the words
 *  beside it must say the state. */
export function Core({ state = "rests", size = 48, toward = 0, label, className = "" }: {
  state?: CoreState; size?: number; toward?: number; label?: string | true; className?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null);
  const now = useRef({ state, toward });
  now.current = { state, toward };

  useEffect(() => {
    const shown = newPose(), wanted = newPose(), still = wantsStill();
    let dull = 0;
    poseOf(now.current.state, still ? STILL : 0, shown, now.current.toward);
    piece.current = forge(canvas.current!, (metal, t, dt) => {
      const { state: is, toward: to } = now.current;
      poseOf(is, still ? STILL : t, wanted, to);
      const far = still ? (shown.set(wanted), 0) : flow(shown, wanted, dt);
      dull += ((is === "refused" ? 1 : 0) - dull) * (still ? 1 : 1 - Math.exp(-dt * 7));
      const r = Math.min(metal.width, metal.height) * 0.33;
      metal.dull = dull * 0.85;
      metal.soft = [Math.max(1.6, r * 0.13), Math.max(1.2, r * 0.05)];
      metal.shadow = Math.min(1, r / 14);
      pour(metal, shown, metal.width / 2, metal.height / 2, r);
      return !still && (far > 0.01 || !["rests", "done", "refused"].includes(is));
    });
    if (!piece.current) canvas.current!.dataset.plain = "";
    return () => piece.current?.stop();
  }, []);
  useEffect(() => piece.current?.wake(1200), [state, toward]);

  const says = label === true ? MEANS[state] : label;
  return (
    <span className={`${styles.core} ${className}`.trim()} style={{ width: size, height: size }} data-state={state} {...(says ? { role: "img", "aria-label": says } : { "aria-hidden": true })}>
      <canvas ref={canvas} />
    </span>
  );
}
