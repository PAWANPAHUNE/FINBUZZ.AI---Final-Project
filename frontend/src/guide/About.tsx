import { Link } from "react-router";
import { KEYS } from "./features";
import styles from "./about.module.css";
import type { FeatureKey } from "./shape";

/** "How this works" of a feature, behind one press: how to use it, what works for it, its limits.
 *  Every word comes from the guide, which a test compares with the services. */
export function About({ feature }: { feature: FeatureKey }) {
  const guide = KEYS[feature];
  const { behind } = guide;
  return (
    <div className={styles.about}>
      <div>
        <h3>In {guide.steps.length} steps</h3>
        <ol>{guide.steps.map((s) => <li key={s}>{s}</li>)}</ol>
      </div>
      <div>
        <h3>Who works on it</h3>
        <ul className="plain">{behind.services.map((s) => <li key={s.id}><Link to={`/app/c/${s.id}`} viewTransition>{s.name}</Link> {small(s.does)}</li>)}</ul>
        <p className="quiet">{behind.model.does}</p>
      </div>
      <div>
        <h3>What it cannot do</h3>
        <ul>{guide.limits.map((l) => <li key={l}>{l}</li>)}</ul>
      </div>
    </div>
  );
}
const small = (text: string) => text[0]!.toLowerCase() + text.slice(1);
