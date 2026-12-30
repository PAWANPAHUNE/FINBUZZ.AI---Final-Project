import type { ReactNode } from "react";
import { SilverHere } from "../../run/Silver";
import s from "./top.module.css";

/** The head of a picture in one row: the figure that carries the verdict, and the verdict beside it.
 *  `under` says in a few words what the figure is. `children` stand at the right end. Under it, the
 *  silver line of the agents, where a page gives one. */
export function Top({ verdict, figure, under, tone, children }: { verdict: ReactNode; figure?: string | undefined; under?: ReactNode; tone?: "loss" | "gain" | "yours" | undefined; children?: ReactNode }) {
  return (
    <>
      <header className={s.top} aria-live="polite">
        <h2>{verdict}</h2>
        {figure && <p data-tone={tone}><b>{figure}</b>{under && <span>{under}</span>}</p>}
        {children && <div>{children}</div>}
      </header>
      <SilverHere />
    </>
  );
}
