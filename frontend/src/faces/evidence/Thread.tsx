import { useEffect, useRef, type RefObject } from "react";
import css from "./face.module.css";

/** The way from a figure to its cell: from the element with `data-thread` to each `mark` on the paper.
 *  It strikes no word out: it runs under the line of the text, crosses to the paper, and goes on along
 *  the rule of the row. It is measured where both stand, so it follows a paper that is pulled. */
export function Thread({ desk, on, still }: { desk: RefObject<HTMLDivElement | null>; on: string; still: boolean }) {
  const svg = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const at = desk.current, drawn = svg.current, paper = at?.querySelector<HTMLElement>("[data-paper]"), said = at?.firstElementChild;
    if (!at || !drawn || !paper || !said) return;
    const lay = () => {
      const from = [...(at.querySelector("[data-thread]")?.getClientRects() ?? [])].pop(), box = at.getBoundingClientRect(), page = paper.getBoundingClientRect(), edge = said.getBoundingClientRect();
      // On a phone the paper lies right under the text, and the mark is enough.
      if (!from || page.left < edge.right) return drawn.replaceChildren();
      const word = from.width < edge.width - 4, ways = new Map<string, string>();
      for (const mark of paper.querySelectorAll("mark")) {
        const row = mark.closest("tr")?.getBoundingClientRect(), to = mark.getClientRects()[0] ?? mark.getBoundingClientRect();
        const y = row ? row.bottom - 0.5 : to.top + to.height / 2, x = row ? row.left : to.left - 1;
        // A mark that was pulled out of sight has no thread: it would end in the middle of nowhere.
        if (y < page.top + 6 || y > page.bottom - 2) continue;
        const ay = word ? from.bottom + 1 : from.top + from.height / 2, bend = (x - edge.right) / 2;
        ways.set(`${row?.top ?? to.top}`, `M${(word ? from.left : edge.right) - box.left} ${ay - box.top}H${edge.right - box.left}C${edge.right + bend - box.left} ${ay - box.top} ${x - bend - box.left} ${y - box.top} ${x - box.left} ${y - box.top}${row ? `H${to.right - box.left}` : ""}`);
      }
      drawn.replaceChildren(...[...ways.values()].map(path));
    };
    lay();
    const seen = new ResizeObserver(lay);
    seen.observe(at);
    seen.observe(paper);
    paper.addEventListener("scroll", lay, { passive: true });
    said.addEventListener("scroll", lay, { passive: true, capture: true });
    return () => { seen.disconnect(); paper.removeEventListener("scroll", lay); said.removeEventListener("scroll", lay, { capture: true }); };
  }, [desk, on]);
  return <svg ref={svg} key={on} className={`${css.thread} ${still ? "" : css.drawn}`} aria-hidden="true" />;
}

const path = (d: string) => {
  const el = document.createElementNS("http://www.w3.org/2000/svg", "path");
  el.setAttribute("d", d);
  el.setAttribute("pathLength", "1");
  return el;
};
