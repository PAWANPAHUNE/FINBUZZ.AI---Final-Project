import type { Answer } from "../api/types";
import { Top } from "../faces/portfolio/Top";
import room from "../faces/room.module.css";
import styles from "./research.module.css";

/** The rules that a model read from a person's words, large, so that they are compared before use. */
export function Understood({ answer }: { answer: Answer }) {
  const rules = answer.tables.find((t) => t.title === "Rules, one on each line")?.rows.map((r) => String(r[0])) ?? [];
  return (
    <section className={room.room} aria-label="What was understood">
      <Top verdict="Is this what you meant?" />
      <ol className={styles.understood}>{rules.map((r) => <li key={r}>{r}</li>)}</ol>
    </section>
  );
}
