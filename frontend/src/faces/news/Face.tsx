import { useState } from "react";
import { Icon } from "../../lib/Icon";
import { Top } from "../portfolio/Top";
import room from "../room.module.css";
import type { FaceProps } from "../types";
import { headOf, readNews, verdict } from "./read";
import { River } from "./River";
import css from "./face.module.css";

/** Each story is a drop on its day and runs down into the share it names. The weighty ones are large. */
export function Face({ answer, more, names = {}, still = false, onOpen }: FaceProps) {
  const view = readNews(answer, more);
  const [picked, setPicked] = useState<number | null>(null);
  const chosen = view.days.flatMap((d) => d.stories).find((s) => s.id === picked) ?? view.first;
  const called = (share: string) => names[share] ?? share;

  return (
    <section className={room.room} aria-label="News">
      <Top {...headOf(view)} verdict={verdict(view, names)} />
      {view.days.length > 0 && <River view={view} chosen={chosen} still={still} called={called} onChoose={(s) => setPicked(s.id)} onShare={(id) => onOpen?.({ kind: "share", id })} />}
      {chosen && (
        <div className={css.story}>
          <div aria-live="polite">
            <p className={css.title}>{chosen.title}</p>
            <p className={css.meta}>
              <span>{chosen.day}</span>
              {chosen.move && <span>{chosen.shares.length === 1 ? called(chosen.share) : "Price"} {chosen.move} that day</span>}
              <span>Found by name: it may be another company</span>
            </p>
          </div>
          {chosen.link && <a className="button second" href={chosen.link} target="_blank" rel="noopener noreferrer">Read the story<Icon name="right" /></a>}
        </div>
      )}
    </section>
  );
}
