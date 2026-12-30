import type { Run, SourceRef } from "../api/types";
import { bySource, dated, plainCode, whatItIs } from "../capability/words";
import { Icon } from "../lib/Icon";
import { modelName } from "../lib/models";
import { answerOf } from "../lib/answer";
import { Band } from "../lib/States";
import { Block } from "../shell/Sheet";
import { Linked } from "./Linked";
import { isOtherLanguage, NOT_READ } from "./language";
import type { Proof } from "./proof";
import { held } from "./story";
import styles from "./run.module.css";

const lines = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : []);
const MANY = 6;

/** The answer to a question or a task: the words of a model, each figure with the way to its step.
 *  The figures themselves stand in the steps. */
export function Reply({ run, proof, at, onGo }: {
  run: Run; proof: Proof; at: (ref: string) => string; onGo: (ref: string, from: HTMLElement) => void;
}) {
  const answer = answerOf(run);
  if (!answer) return null;
  // A question without the Gym keeps these beside the text, the Gym under "data".
  const about = { ...answer, ...held(answer.data) } as Record<string, unknown>;
  const model = typeof about.model === "string" ? modelName(about.model) : "";
  const removed = Number(about.removed ?? 0), assumed = lines(about.assumed);
  const plain = run.kind === "ask";
  const notes = answer.notes.filter((n) => !/has not passed the exam/.test(n));
  return (
    <>
      <Block margin={<From sources={answer.sources} asOf={plain ? null : answer.as_of} what={whatItIs(answer)} />}>
        <h2>The answer</h2>
        {answer.status !== "ok" && (
          <Band tone="doubt" icon={answer.status === "stale" ? "clock" : "broken"}>
            <p><strong>{answer.status === "stale" ? "This answer rests on old figures." : "This answer is partial."}</strong> {answer.reason_code === "budget" ? "The work reached a limit of this effort before it was finished." : answer.reason_code && answer.reason_code !== answer.status ? `${plainCode(answer.reason_code)}.` : ""}</p>
          </Band>
        )}
        {answer.output_class === "security_opinion" && (
          <Band icon="ask"><p><strong>This is a model’s opinion for your own use.</strong> It is not a fact and not advice from a registered adviser.</p></Band>
        )}
        {plain && isOtherLanguage(answer.text ?? "") && <Band tone="doubt"><p>{NOT_READ}</p></Band>}
        {about.qualified === false && <Band tone="doubt"><p><strong>{model || "This model"} has not passed the exam for this kind of work.</strong> Do not base a decision on its words.</p></Band>}
        <Linked text={answer.text || answer.headline} proof={proof} at={at} onGo={onGo} />
        <p className="by">
          {model && `Written by ${model}. `}
          {plain ? "Nothing was looked up for this answer. It rests on your question, your notes and what the model knows." : "Its numbers were checked against the steps and your own words, except whole numbers up to 10. One that you can press leads to its step."}
        </p>
      </Block>
      {plain && (removed > 0 || assumed.length > 0) && (
        <Block><h2>Good to know</h2><ul className="plain">
          {removed > 0 && <li>{removed} {removed === 1 ? "number" : "numbers"} had no proof and {removed === 1 ? "was" : "were"} taken out.</li>}
          {assumed.length > 0 && <li>These numbers went into a sum without proof of their own: {assumed.join(", ")}. Check that they are right.</li>}
        </ul></Block>
      )}
      {notes.length > 0 && <Block><h2>Good to know</h2><ul className="plain">{notes.map((n, k) => <li key={k}>{n}</li>)}</ul></Block>}
    </>
  );
}

function From({ sources, asOf, what }: { sources: SourceRef[]; asOf: string | null; what: string }) {
  return (
    <>
      {asOf && <p><b>Figures of</b><br />{dated(asOf)}</p>}
      <p><b>What it is</b><br />{what}</p>
      <p><b>From</b></p>
      {bySource(sources).map(({ name, read }) => read.length <= MANY
        ? <p key={name}>{name}: {read.join(", ")}</p>
        : <details className="fold" key={name}><summary>{name}, {read.length} entries<Icon name="open" /></summary><ul className={styles.read}>{read.map((r) => <li key={r}>{r}</li>)}</ul></details>)}
    </>
  );
}
