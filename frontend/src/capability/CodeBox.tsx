import { useRef } from "react";
import type { Field } from "../api/types";
import type { Naming } from "./Box";
import styles from "./capability.module.css";
import { useFilling } from "./form";

/** Text for a program, such as YAML: lines are numbered, and a fault marks its line. */
export function CodeBox({ field, naming }: { field: Field; naming: Naming }) {
  const { typed, put, faults } = useFilling();
  const numbers = useRef<HTMLPreElement>(null);
  const text = typed[field.path] ?? "";
  const wrong = new Set(faults(field.path, true).flatMap((p) => [...p.problem.matchAll(/\bline (\d+)/gi)].map((m) => Number(m[1]))));
  const lines = text.split("\n").length;
  return (
    <div className={styles.code}>
      <pre ref={numbers} aria-hidden="true">
        {Array.from({ length: lines }, (_, n) => <span key={n} className={wrong.has(n + 1) ? styles.wrongLine : undefined}>{n + 1}{"\n"}</span>)}
      </pre>
      <textarea
        className="input" wrap="off" spellCheck={false} autoCapitalize="off" autoCorrect="off" rows={Math.min(24, Math.max(6, lines + 1))} value={text}
        onChange={(e) => put(field.path, e.target.value)} onScroll={(e) => { if (numbers.current) numbers.current.scrollTop = e.currentTarget.scrollTop; }} {...naming}
      />
    </div>
  );
}
