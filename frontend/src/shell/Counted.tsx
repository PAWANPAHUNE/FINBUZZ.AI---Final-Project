import { useEffect, useRef, useState } from "react";
import { settle, wantsStill } from "../land/view";

const COUNT_MS = 320;

/** A figure that goes from its old value to the new one when it changes. What stands there at first
 *  and at the end is the figure itself, as `show` writes it. Nobody waits for it. */
export function Counted({ value, show }: { value: string | number | null | undefined; show: (value: string | number | null | undefined) => string }) {
  const [now, setNow] = useState<number | null>(null);
  const before = useRef(value), at = useRef(Number(value));
  useEffect(() => {
    const from = at.current, to = Number(value);
    const isNew = before.current !== value && before.current != null && value != null;
    before.current = value;
    if (!isNew || !Number.isFinite(from) || !Number.isFinite(to) || from === to || wantsStill()) { at.current = to; return; }
    let frame = 0, start = 0;
    // Written as the figure itself is: a whole one stays whole on its way.
    const places = String(value).split(".")[1]?.length ?? 0;
    const step = (time: number) => {
      start ||= time;
      const part = (time - start) / COUNT_MS;
      if (part >= 1) { at.current = to; return setNow(null); }
      at.current = from + (to - from) * settle(part);
      setNow(Number(at.current.toFixed(Math.min(places, 4))));
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(frame); setNow(null); };
  }, [value]);
  return <>{show(now ?? value)}</>;
}
