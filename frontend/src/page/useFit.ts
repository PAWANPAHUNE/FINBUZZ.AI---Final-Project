import { useLayoutEffect, useRef } from "react";

/** The place where a picture begins, as `--top` on it. The picture then takes what is left of the
 *  screen and never more (featurePage.module.css), so its axis and its slider are seen at once. */
export function useFit<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  useLayoutEffect(() => {
    const el = ref.current, page = el?.closest("article");
    if (!el || !page) return;
    const measure = () => {
      // Along the parents and not by its box: a page that still glides into place would lie.
      let top = 0;
      for (let at: HTMLElement | null = el; at; at = at.offsetParent as HTMLElement | null) top += at.offsetTop;
      el.style.setProperty("--top", `${top}px`);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    // A sentence that breaks into a second line moves the picture down; the picture gives way.
    const watch = new ResizeObserver(measure);
    watch.observe(page);
    return () => watch.disconnect();
  }, []);
  return ref;
}
