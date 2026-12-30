import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router";
import { Icon } from "../lib/Icon";
import { usePortfolios } from "../workspaces/portfolios";
import styles from "./first.module.css";
import { EXAMPLE, stepAt, STEPS, useVisit } from "./visit";

const FAREWELL_MS = 9000;
const OWN = "/app/c/portfolio.save";

/** The four steps, over the real page that one stands on. It takes no room once it is over. */
export function Guide() {
  const { known, at, go } = useVisit(), path = useLocation().pathname, here = stepAt(path);
  const [left, setLeft] = useState(false), on = known && at !== "over" && at > 0 && path !== "/app/first";
  // Whoever goes by the menu is not sent back.
  useEffect(() => { if (on && here && here !== at) go(here); }, [on, here, at]);
  useEffect(() => {
    if (!left) return;
    const later = setTimeout(() => setLeft(false), FAREWELL_MS);
    return () => clearTimeout(later);
  }, [left]);
  if (left) return <Farewell onOver={() => setLeft(false)} />;
  if (!on) return null;
  return <Shown at={here || at} here={!!here} saves={path === OWN} onLeave={() => { go("over"); setLeft(true); }} />;
}

function Shown({ at, here, saves, onLeave }: { at: number; here: boolean; saves: boolean; onLeave: () => void }) {
  const { names, reading } = usePortfolios(true);
  const step = STEPS[at - 1]!, next = here ? STEPS[at] : step, nothing = !reading && !names.length;
  const says = saves ? "Type a few shares, or take a statement. Then say yes to it."
    : !here ? "Look at this as long as you like. The next step waits."
    : nothing && step.empty ? step.empty : step.says;
  return (
    <section className={`${styles.guide} arrive`} aria-label="Shown round">
      <ol>
        {STEPS.map((s, n) => (
          <li key={s.to} data-seen={n + 1 < at ? "" : undefined}><Link to={s.to} viewTransition title={s.name} aria-current={here && n + 1 === at ? "step" : undefined}><span className="sr">{s.name}</span><i aria-hidden="true">{n + 1}</i></Link></li>
        ))}
      </ol>
      <p aria-live="polite" key={says}>{here && <b>{step.name}. </b>}{says}</p>
      {next ? <Link className="button second" to={next.to} viewTransition>{here ? "Next" : "Go on"}<span className="sr">: {next.name}</span></Link> : <button type="button" className="button second" onClick={onLeave}>Done</button>}
      {next && <button type="button" className={styles.leave} onClick={onLeave} title="Leave"><Icon name="cross" /><span className="sr">Leave, and look round alone</span></button>}
    </section>
  );
}

function Farewell({ onOver }: { onOver: () => void }) {
  const { names } = usePortfolios(true), example = names.length === 1 && names[0] === EXAMPLE;
  return (
    <section className={`${styles.guide} ${styles.farewell}`} role="status">
      <p>You find this again under <Link to="/app/settings" viewTransition>Settings</Link>.</p>
      {example && <Link className="button second" to={OWN} viewTransition onClick={onOver}>Add what I own</Link>}
      <button type="button" className={styles.leave} onClick={onOver} title="Close"><Icon name="cross" /><span className="sr">Close</span></button>
    </section>
  );
}
