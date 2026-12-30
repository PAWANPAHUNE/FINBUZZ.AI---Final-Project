import { useEffect, useRef, useState } from "react";

const PAUSE_MS = 5000;

/** What a screen reader hears: the newest sentence, at most every five seconds. What waits for the
 *  person is said at once. `over`: the page opened with the end, which only stands there. */
export function useSaid(sentence: string, atOnce = false, over = false): string {
  const [said, setSaid] = useState(over ? sentence : "");
  const last = useRef(0), first = useRef(sentence);
  useEffect(() => {
    if (sentence === first.current) return;
    first.current = "";
    const wait = atOnce ? 0 : Math.max(0, last.current + PAUSE_MS - Date.now());
    const later = setTimeout(() => { last.current = Date.now(); setSaid(sentence); }, wait);
    return () => clearTimeout(later);
  }, [sentence, atOnce]);
  return said;
}
