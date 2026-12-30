import { useMemo } from "react";
import type { Run } from "../api/types";
import { bySource, dated } from "../capability/words";
import { answerOf } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { modelName } from "../lib/models";
import { Linked } from "../run/Linked";
import { useNames } from "../run/names";
import { proofOf } from "../run/proof";
import { held, storyOf } from "../run/story";
import { sheetOf, type Part } from "./sheet";
import styles from "./gym.module.css";

/** The whole answer as the agent wrote it. A figure that can be pressed shows its step. */
export function Whole({ run, onStep }: { run: Run; onStep: (ref: string) => void }) {
  const names = useNames(true), lines = useMemo(() => storyOf(run, names), [run, names]);
  const answer = answerOf(run), about = held(answer?.data), text = String(about.text ?? answer?.text ?? answer?.headline ?? "");
  const proof = useMemo(() => proofOf(lines, String(held(run.input.given).task ?? run.title), text), [lines, run, text]);
  const { figures, beside } = useMemo(() => sheetOf(text), [text]);
  if (!answer) return null;
  const linked = (words: string) => <Linked text={words} proof={proof} at={(ref) => `step-${ref}`} onGo={onStep} />;
  const show = (parts: Part[]) => parts.map((p, n) => ("text" in p ? <div key={n}>{linked(p.text)}</div> : (
    <dl className={styles.rows} key={n}>{p.rows.map((r, k) => <div key={k}><dt>{r.name}</dt><dd className={r.is || undefined}>{linked(r.value)}</dd></div>)}</dl>
  )));
  const sources = bySource(answer.sources);
  return (
    <>
      {answer.output_class === "security_opinion" && <p className={styles.warns}><Icon name="ask" />This is a model’s opinion for your own use. It is not advice from a registered adviser.</p>}
      <div className={styles.sheet} data-both={(figures.length > 0 && beside.length > 0) || undefined}>
        {figures.length > 0 && <div>{show(figures)}</div>}
        {beside.length > 0 && <div>{show(beside)}</div>}
      </div>
      <p className="by">{typeof about.model === "string" && `Written by ${modelName(about.model)}. `}Press a figure to see its step.</p>
      {(answer.notes.length > 0 || sources.length > 0) && (
        <details className="fold">
          <summary>Sources and notes<Icon name="open" /></summary>
          <div className={styles.more}>
            {answer.as_of && <p>Figures of {dated(answer.as_of)}.</p>}
            <ul className="plain">
              {sources.map(({ name, read }) => <li key={name}>{name}: {read.join(", ")}</li>)}
              {answer.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>
          </div>
        </details>
      )}
    </>
  );
}
