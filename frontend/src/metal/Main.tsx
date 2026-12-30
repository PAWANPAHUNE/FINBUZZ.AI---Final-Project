import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link, type LinkProps } from "react-router";
import { wantsStill } from "../land/view";
import { flow, newPose, poseOf, pour } from "./pose";
import { forge, type Piece } from "./smith";
import styles from "./metal.module.css";

export type Doing = "rests" | "works" | "done" | "refused";
/** How far the canvas stands over the button on each side: room for the swelling and the shadow. */
const OVER = 26;

interface Own {
  /** What became of the press. While it works the button is the Core and cannot be pressed again. */
  doing?: Doing;
  /** The words while it works and when it is done. */
  works?: string;
  done?: string;
  children: ReactNode;
  className?: string;
}

/** The one main action of a screen: amber pressed flat. It swells towards the hand,
 *  gives way when it is pressed, draws together into the silver Core while the work goes on, and spreads
 *  again when it is done. Use it once on a screen; everything else is a `button second`. */
export function Main({ doing = "rests", works = "Working on it", done, children, className = "", ...rest }: Own & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children" | "className">) {
  const at = useRef<HTMLButtonElement>(null), canvas = useMetal(at, doing);
  return (
    <button type="button" {...rest} ref={at} className={`${styles.main} ${className}`.trim()} data-doing={doing} aria-disabled={doing === "works" || rest["aria-disabled"]} onClick={(e) => (doing === "works" ? e.preventDefault() : rest.onClick?.(e))}>
      <canvas ref={canvas} aria-hidden="true" />
      <span className={styles.words} aria-live="polite">{doing === "works" ? works : doing === "done" && done ? done : children}</span>
    </button>
  );
}

/** The same, for a main action that opens a page. */
export function MainLink({ children, className = "", ...rest }: Own & Omit<LinkProps, "children" | "className">) {
  const at = useRef<HTMLAnchorElement>(null), canvas = useMetal(at, "rests");
  return (
    <Link viewTransition {...rest} ref={at} className={`${styles.main} ${className}`.trim()} data-doing="rests">
      <canvas ref={canvas} aria-hidden="true" /><span className={styles.words}>{children}</span>
    </Link>
  );
}

function useMetal(at: React.RefObject<HTMLElement | null>, doing: Doing) {
  const canvas = useRef<HTMLCanvasElement>(null), piece = useRef<Piece | null>(null), now = useRef(doing);
  now.current = doing;
  useEffect(() => {
    const el = at.current!, still = wantsStill();
    const hand = { over: 0, press: 0, x: 0, isOver: false, isDown: false, atX: 0 };
    let work = 0, dull = 0, grown = still ? 1 : 0;
    const core = newPose(), wanted = newPose();
    const draw = piece.current = forge(canvas.current!, (metal, t, dt) => {
      const near = (speed: number) => (still ? 1 : 1 - Math.exp(-dt * speed));
      const is = now.current, off = el.matches(":disabled, [aria-disabled='true']:not([data-doing='works'])");
      hand.over += ((hand.isOver && !off ? 1 : 0) - hand.over) * near(14);
      hand.press += ((hand.isDown && !off ? 1 : 0) - hand.press) * near(26);
      hand.x += (hand.atX - hand.x) * near(12);
      work += ((is === "works" ? 1 : 0) - work) * near(9);
      dull += ((is === "refused" || off ? 1 : 0) - dull) * near(9);
      grown += (1 - grown) * near(10);
      const w = metal.width / 2 - OVER, h = metal.height / 2 - OVER, x = metal.width / 2, y = metal.height / 2;
      metal.soft = [10, 10];
      metal.dull = dull * 0.72;
      // At work it draws together to its left end and is the Core there.
      const half = (w * (0.5 + 0.5 * grown)) * (1 - work) + h * 0.40 * work, middle = x - (w - h) * work;
      if (work < 0.98) metal.add(middle, y + hand.press * 1.5, half + hand.over * 3 - hand.press * 2, { h: Math.max(1, (h + hand.over * 1.2 - hand.press * 3) * (1 - 0.42 * work)), lift: 1 - work, gold: true });
      if (hand.over > 0.02 && work < 0.5) {
        const bx = Math.max(-w + h, Math.min(w - h, hand.x)), r = h * (0.90 + 0.17 * hand.over - 0.16 * hand.press);
        metal.add(x + bx, y + hand.press * 1.5, r * 1.5, { h: r, corner: r, lift: 1, gold: true });
      }
      if (work > 0.02) {
        poseOf("thinks", still ? 1.65 : t, wanted);
        flow(core, wanted, still ? 9 : dt, 12);
        pour(metal, core, middle, y, h * 0.66 * work);
      }
      return !still && (is === "works" || hand.isOver || hand.over > 0.01 || work > 0.01 || grown < 0.995);
    });
    if (!draw) { canvas.current!.dataset.plain = ""; return; }
    const wake = () => draw.wake(900);
    const move = (e: PointerEvent) => { const b = el.getBoundingClientRect(); hand.atX = e.clientX - b.left - b.width / 2; };
    const enter = (e: PointerEvent) => { move(e); hand.x = hand.atX; hand.isOver = true; wake(); };
    const leave = () => { hand.isOver = hand.isDown = false; wake(); };
    const down = () => { hand.isDown = true; wake(); };
    const up = () => { hand.isDown = false; wake(); };
    const key = (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { hand.atX = 0; hand.isDown = e.type === "keydown"; wake(); } };
    const on = (names: string, then: (e: never) => void) => { for (const name of names.split(" ")) el.addEventListener(name, then as EventListener); };
    on("pointerenter", enter); on("pointermove", move); on("pointerleave", leave); on("pointerdown", down); on("pointerup pointercancel", up); on("keydown keyup", key);
    const seen = new MutationObserver(wake);
    seen.observe(el, { attributes: true, attributeFilter: ["disabled", "aria-disabled"] });
    return () => { draw.stop(); seen.disconnect(); };
  }, [at]);
  useEffect(() => piece.current?.wake(1200), [doing]);
  return canvas;
}
