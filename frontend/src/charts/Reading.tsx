import type { KeyboardEvent, ReactNode } from "react";

const FAR = 20;

/** A chart that is read with the arrow keys. It is a slider over its places, because an image does
 *  not get the arrow keys from a screen reader. */
export function Reading({ label, count, at, say, onRead, fromEnd = false, onKey, children }: {
  label: string; count: number; at: number | null; say: (n: number) => string; onRead: (n: number | null) => void;
  /** Where the first press begins: at the newest day, or at the first name. */
  fromEnd?: boolean;
  onKey?: (key: string) => boolean;
  children: ReactNode;
}) {
  const last = count - 1, rest = fromEnd ? last : 0;
  const pressed = (event: KeyboardEvent) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape") return onRead(null);
    const to = ({ ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageUp: FAR, PageDown: -FAR } as Record<string, number>)[event.key];
    const place = event.key === "Home" ? 0 : event.key === "End" ? last : to === undefined ? null : (at ?? rest) + to;
    if (place === null) { if (onKey?.(event.key)) event.preventDefault(); return; }
    event.preventDefault();
    onRead(Math.max(0, Math.min(last, place)));
  };
  return (
    <div className="plot-box" role="slider" tabIndex={0} aria-label={label} aria-orientation="horizontal" aria-valuemin={0} aria-valuemax={last} aria-valuenow={at ?? rest} aria-valuetext={say(at ?? rest)}
      onKeyDown={pressed}
      // The line stands from the first moment, so the first press moves it and is read out.
      onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) onRead(at ?? rest); }}
      onBlur={() => onRead(null)} onPointerLeave={(e) => { if (e.pointerType !== "touch") onRead(null); }}>
      {children}
    </div>
  );
}
