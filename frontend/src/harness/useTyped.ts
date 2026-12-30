import { useEffect, useRef, useState } from "react";
import { useNavigation } from "react-router";
import { useUrlState } from "../lib/useUrlState";

const WRITTEN_AFTER_MS = 250;

/** The words in the box at once, and in the address a moment after the last letter. A box that
 *  shows only what the address says loses letters when somebody types fast. */
export function useTyped(): [string, (text: string) => void] {
  const [address, setAddress] = useUrlState("q");
  const [typed, setTyped] = useState(address);
  const written = useRef(address);
  // To write the address is a step too, and would call back a page that is on its way.
  const leaves = useNavigation().state !== "idle";
  const put = useRef(setAddress);
  useEffect(() => { put.current = leaves ? () => {} : setAddress; });
  // Back, forward or a link changed the address: the box follows it.
  useEffect(() => { if (address !== written.current) { written.current = address; setTyped(address); } }, [address]);
  useEffect(() => {
    if (typed === written.current) return;
    const later = setTimeout(() => { written.current = typed; put.current(typed); }, WRITTEN_AFTER_MS);
    return () => clearTimeout(later);
  }, [typed]);
  return [typed, setTyped];
}
