import { useLayoutEffect, useState, type RefObject } from "react";

/** The room that a page gives to a part of a picture. `height` is 0 where the page gives none (a phone,
 *  a page without `Fits`): the picture then has its own height. */
export function useSize(ref: RefObject<HTMLElement | null>): { width: number; height: number } {
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const read = () => {
      const width = Math.round(el.clientWidth), height = getComputedStyle(el).getPropertyValue("--fits").trim() === "1" ? Math.round(el.clientHeight) : 0;
      setSize((was) => (was.width === width && was.height === height ? was : { width, height }));
    };
    read();
    const watch = new ResizeObserver(read);
    watch.observe(el);
    return () => watch.disconnect();
  }, [ref]);
  return size;
}
