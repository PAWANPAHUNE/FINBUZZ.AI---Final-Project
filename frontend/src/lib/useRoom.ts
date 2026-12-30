import { useLayoutEffect, useState, type RefObject } from "react";

/** The width of a picture, and the height that is left for it on the first screen. `foot`: what must
 *  stay free under it, by the height of the window. */
export function useRoom(holder: RefObject<HTMLElement | null>, foot: (screen: number) => number): { width: number; tall: number } {
  const [room, setRoom] = useState({ width: 0, tall: Infinity });
  useLayoutEffect(() => {
    const el = holder.current!;
    const look = () => {
      const at = el.getBoundingClientRect(), width = Math.floor(at.width), tall = Math.round(innerHeight - (at.top + scrollY) - foot(innerHeight));
      setRoom((was) => (was.width === width && was.tall === tall ? was : { width, tall }));
    };
    look();
    const seen = new ResizeObserver(look);
    seen.observe(el);
    addEventListener("resize", look);
    return () => { seen.disconnect(); removeEventListener("resize", look); };
  }, [holder, foot]);
  return room;
}
