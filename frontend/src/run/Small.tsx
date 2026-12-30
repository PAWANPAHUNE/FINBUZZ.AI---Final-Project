import { useId, useState, lazy, Suspense } from "react";
import { Link } from "react-router";
import { Icon } from "../lib/Icon";
import { Core } from "../metal/Core";
import type { Story } from "./harness";
import { Mark } from "./Mark";
import { placesOf, sceneNow, type Place } from "./scene";
import styles from "./small.module.css";
import type { Shown } from "./View";

const View = lazy(() => import("./View").then((m) => ({ default: m.View })));
const MOST = 4;

/** The large view comes with its own piece of the build, so a page with the small one stays light. */
export const Large = (props: Shown & { story: Story; writes?: string }) => <Suspense fallback={<div className={styles.wait} />}><View {...props} /></Suspense>;

/** Who did it, in one line under a result, and the whole run on a press. */
export function Small({ story }: { story: Story }) {
  const [open, setOpen] = useState(false), id = useId();
  const now = sceneNow(story);
  // Where the figures come from says more than which tools were used.
  const places = placesOf(story), sources = places.filter((p) => p.kind === "source" || p.kind === "yours");
  const shown = (sources.length ? sources : places.filter((p) => p.kind !== "finder")).slice(0, MOST);
  const says = story.made_by?.says ?? (now.asks ? "It waits for your yes." : story.run.progress || story.run.state);
  return (
    <section className={styles.small} aria-label="How this was worked out">
      <button type="button" className={styles.line} aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        <span className={styles.flow} aria-hidden="true">
          {shown.map((p) => <Well key={p.id} of={p} />)}
          {shown.length > 0 && <i />}
          <Core size={52} state={now.core} />
        </span>
        <span className={styles.says}>{says}</span>
        <span className={styles.open}>{open ? "Close" : "See how"}<Icon name="open" /></span>
      </button>
      <div id={id} hidden={!open}>
        {open && (
          <div className={`${styles.inside} arrive`}>
            <Large story={story} />
            <p><Link to={`/app/runs/${story.run.id}`} viewTransition>The whole record of this run</Link></p>
          </div>
        )}
      </div>
    </section>
  );
}

const Well = ({ of }: { of: Place }) => <span className={`${styles.well} ${of.kind === "yours" ? styles.mine : ""}`}><Mark of={of} /></span>;
