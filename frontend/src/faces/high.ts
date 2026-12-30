import { useEffect, useState } from "react";

/** How high a picture may be, so that it stands whole on the first screen. `around`: what stands over
 *  and under it on a page. The picture gives way to the window, down to `lowest`. */
export function useHigh(around: number, lowest: number, highest: number): number {
  const now = () => Math.max(lowest, Math.min(highest, innerHeight - around));
  const [high, setHigh] = useState(now);
  useEffect(() => {
    const read = () => setHigh(now());
    read();
    addEventListener("resize", read);
    return () => removeEventListener("resize", read);
  }, [around, lowest, highest]);
  return high;
}
