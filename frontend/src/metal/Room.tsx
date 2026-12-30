import { useEffect, useRef } from "react";
import styles from "./metal.module.css";
import { lightRoom, setMood } from "./light";

/** The light of the whole app: -1 for a falling day, 0, 1 for a rising one. A page that knows the
 *  day says it with `useMood`. */
export function useMood(mood: number | undefined): void {
  useEffect(() => {
    if (mood === undefined) return;
    setMood(mood);
    return () => setMood(0);
  }, [mood]);
}

export function Room() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => lightRoom(canvas.current!), []);
  return <canvas ref={canvas} className={styles.room} data-room="" aria-hidden="true" />;
}
