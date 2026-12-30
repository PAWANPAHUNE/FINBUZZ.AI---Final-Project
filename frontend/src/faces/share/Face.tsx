import type { ReactNode } from "react";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import { NOT_KNOWN } from "../../lib/figures";
import room from "../room.module.css";
import { Chart } from "./Chart";
import { readShare, verdict } from "./read";

/** One share: its price high over what its business supports, or down on it. `works`: what stands in
 *  place of the verdict while the accounts are still read. `mine`: what the person has in it. */
export function Face({ answer, more, still = false, works, mine }: FaceProps & { works?: string | undefined; mine?: ReactNode }) {
  const view = readShare(answer, more);
  return (
    <section className={room.room} aria-label="One share">
      <Top figure={view.price.shown} under={view.day === NOT_KNOWN ? undefined : `close of ${view.day}`} verdict={view.value || !works ? verdict(view) : works}>{mine}</Top>
      <Chart view={view} still={still} />
    </section>
  );
}
