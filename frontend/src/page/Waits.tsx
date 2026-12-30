import type { ReactNode } from "react";
import { Core } from "../metal/Core";
import styles from "./waits.module.css";

/** The place of a picture that is not there yet: it is being worked out, or it needs something of the
 *  person first. Never an empty page. Only code works here, so the Core reaches and does not think. */
export function Waits({ works, says, children }: { works?: string; says?: string; children?: ReactNode }) {
  return (
    <div className={styles.waits} role={works ? "status" : undefined}>
      <Core size={works ? 150 : 190} state={works ? "reaches" : "rests"} />
      <p>{works ?? says}</p>
      {children}
    </div>
  );
}
