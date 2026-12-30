import type { CSSProperties } from "react";
import { Icon } from "../lib/Icon";
import styles from "../page/sentence.module.css";

/** One amber word of a sentence that opens a short list. `more` stands last and does something else,
 *  such as opening every box. */
export function Pick({ name, value, choices, onPick, more }: { name: string; value: string; choices: Record<string, string>; onPick: (value: string) => void; more?: { name: string; go: () => void } }) {
  const shown = choices[value] ?? value;
  return (
    <span className={styles.blank} data-kind="choice" style={{ "--long": Math.max(1, shown.length) } as CSSProperties}>
      <span className="select">
        <select className="input" aria-label={name} value={value} onChange={(e) => (e.target.value === MORE ? more?.go() : onPick(e.target.value))}>
          {!(value in choices) && <option value={value}>{shown}</option>}
          {Object.entries(choices).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          {more && <option value={MORE}>{more.name}</option>}
        </select>
        <Icon name="open" />
      </span>
    </span>
  );
}
const MORE = "more…";
