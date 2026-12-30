// How tall the picture may be: with its stages and the line of its time it ends above the bar for
// questions. What stands over it takes its room first, and the picture gives way.
import { useLayoutEffect, useState, type RefObject } from "react";

/** Lower than this nothing can be read in it. Then the page scrolls. */
const LEAST = 244, MOST = 640, UNDER_PLACES = 150;

export function useRoom(view: RefObject<HTMLElement | null>): number | null {
  const [tall, setTall] = useState<number | null>(null);
  useLayoutEffect(() => {
    const el = view.current!, picture = el.firstElementChild as HTMLElement, page = el.closest("main") ?? document.body;
    let had = false;
    const measure = () => {
      const under = [...el.children].slice(1).filter((c) => !c.hasAttribute("data-behind"));
      const foot = under.length ? under.at(-1)!.getBoundingClientRect().bottom - picture.getBoundingClientRect().bottom : 0;
      // Something that stays in sight while the page moves stands elsewhere then.
      if (window.scrollY > 4 && had) return;
      had = true;
      // Far down on a page it is scrolled to, and then stands under the places.
      const stands = picture.getBoundingClientRect().top + window.scrollY, over = stands > window.innerHeight / 2 ? UNDER_PLACES : stands;
      const free = window.innerHeight - over - foot - parseFloat(getComputedStyle(el).getPropertyValue("--bar") || "0");
      setTall(Math.round(Math.min(MOST, Math.max(LEAST, free))));
    };
    measure();
    // What stands over it grows when the answer comes.
    const seen = new ResizeObserver(measure);
    seen.observe(page);
    window.addEventListener("resize", measure);
    return () => { seen.disconnect(); window.removeEventListener("resize", measure); };
  }, [view]);
  return tall;
}
