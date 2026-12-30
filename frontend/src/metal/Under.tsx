import { useEffect, useLayoutEffect, useRef } from "react";
import { forge, type Piece } from "./smith";
import styles from "./metal.module.css";

/** The bodies of a picture as real metal, the same as the drops of Today. Put it as the first child of
 *  a box with `position: relative`. Everything inside that says `data-metal` is a body: its place, its
 *  size and its movement are those of the element, so a picture stays plain HTML and CSS.
 *  `data-metal="silver"` is work of the agents, any other word is the person's. `data-corner` is its
 *  round corner in pixels (without it: as round as it goes), `data-lift` 0 to 1 a calm bright top on
 *  which dark words can stand. `soft`: how far two bodies reach for each other, in pixels.
 *  Where a browser cannot, the bodies keep the look of the stylesheet; `data-forged` on the box says
 *  that the metal is there. A picture holds 48 bodies; one with more should stay with `--metal`. */
export function Under({ soft = 2 }: { soft?: number }) {
  const canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null), reach = useRef(soft);
  reach.current = soft;
  useLayoutEffect(() => {
    const el = canvas.current!, box = el.parentElement!;
    const drawn = piece.current = forge(el, (metal) => {
      metal.soft = [reach.current, reach.current];
      const at = el.getBoundingClientRect();
      for (const body of box.querySelectorAll<HTMLElement>("[data-metal]")) {
        const b = body.getBoundingClientRect(), { metal: kind, corner, lift } = body.dataset;
        metal.add(b.left - at.left + b.width / 2, b.top - at.top + b.height / 2, b.width / 2, {
          h: b.height / 2, corner: Math.min(b.width / 2, b.height / 2, corner ? Number(corner) : Infinity), gold: kind !== "silver", lift: Number(lift ?? 0),
        });
      }
    });
    if (!drawn) return;
    box.dataset.forged = "";
    const wake = () => drawn.wake(1200);
    for (const what of ["transitionrun", "animationstart"]) box.addEventListener(what, wake);
    return () => {
      for (const what of ["transitionrun", "animationstart"]) box.removeEventListener(what, wake);
      drawn.stop();
      delete box.dataset.forged;
    };
  }, []);
  // The picture was drawn anew, so something may have moved.
  useEffect(() => piece.current?.wake(1200));
  return <canvas ref={canvas} className={styles.under} aria-hidden="true" />;
}
