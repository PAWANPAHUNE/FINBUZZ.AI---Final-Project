import { useEffect, useMemo, useRef } from "react";
import { useNavigate } from "react-router";
import type { Answer, Run } from "../api/types";
import { bySource, plainCode } from "../capability/words";
import { answerOf } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { modelName } from "../lib/models";
import { Rest } from "../page/Page";
import { How } from "../run/How";
import { isOtherLanguage, NOT_READ } from "../run/language";
import { Linked } from "../run/Linked";
import { useNames } from "../run/names";
import { proofOf } from "../run/proof";
import { placeOf } from "../run/Steps";
import { held, storyOf } from "../run/story";
import styles from "./ask.module.css";

const SHORT = 220;
const lines = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : []);

/** A finished question: its answer in large words, one thing to be careful about, and the rest one
 *  press away. `watched`: the person saw it being worked out. */
export function Answered({ run, watched = false }: { run: Run; watched?: boolean }) {
  const go = useNavigate(), names = useNames(true), at = useRef<HTMLElement>(null);
  // Whoever waited for it is brought to it: the keyboard, and with it a screen reader. Whoever types stays.
  useEffect(() => { if (watched && !document.activeElement?.matches("input, textarea, select")) at.current?.focus({ preventScroll: true }); }, [watched]);
  const answer = answerOf(run)!, text = answer.text || answer.headline;
  const proof = useMemo(() => proofOf(storyOf(run, names), run.title, String(held(run.result?.payload).text ?? "")), [run, names]);
  // A question without the Gym keeps these beside the text, the Gym under "data".
  const about = { ...answer, ...held(answer.data) } as Record<string, unknown>;
  const careful = carefulWith(run, answer, about), removed = Number(about.removed ?? 0), assumed = lines(about.assumed);
  const known = [
    ...(run.kind === "ask" && isOtherLanguage(text) ? [NOT_READ] : []),
    ...answer.notes.filter((n) => !/has not passed the exam/.test(n)),
    ...(removed ? [`${removed} ${removed === 1 ? "number" : "numbers"} had no proof and ${removed === 1 ? "was" : "were"} taken out.`] : []),
    ...(assumed.length ? [`These numbers went into a sum without proof of their own: ${assumed.join(", ")}.`] : []),
  ];
  return (
    <>
      <section ref={at} tabIndex={-1} className={`${styles.answer} arrive`} data-short={text.length <= SHORT ? "" : undefined} aria-label="The answer">
        <Linked text={text} proof={proof} at={(ref) => placeOf(run.id, ref)} onGo={(ref) => void go(`/app/runs/${run.id}#${placeOf(run.id, ref)}`, { viewTransition: true })} />
        {careful && <p className={styles.careful}><Icon name="alert" />{careful}</p>}
      </section>
      <How runId={run.id} />
      <Rest name={known.length ? "Sources, and what to know" : "Sources"}>
        {known.length > 0 && <ul className="plain">{known.map((n) => <li key={n}>{n}</li>)}</ul>}
        <ul className="plain">{bySource(answer.sources).map(({ name, read }) => <li key={name}>{name}: {read.join(", ")}</li>)}</ul>
        {typeof about.model === "string" && <p className="by">Written by {modelName(about.model)}. {run.kind === "ask" ? "Nothing was looked up for this answer." : "Its numbers were checked against the steps."}</p>}
      </Rest>
    </>
  );
}

/** The one line that could change what somebody does with the answer. */
export function carefulWith(run: Pick<Run, "kind">, answer: Answer, about: Record<string, unknown>): string {
  if (answer.status === "stale") return "This rests on old figures.";
  if (answer.status !== "ok") return answer.reason_code === "budget" ? "It reached its limit, so a part is missing." : answer.reason_code && answer.reason_code !== answer.status ? `A part is missing. ${plainCode(answer.reason_code)}.` : "A part is missing.";
  if (about.qualified === false && run.kind === "ask") return "Nothing was looked up, and this model has not passed our exam. Check it.";
  if (about.qualified === false) return "This model has not passed our exam for such work. Check before you decide.";
  if (answer.output_class === "security_opinion") return "This is a model's opinion, not a fact and not advice.";
  if (run.kind !== "ask") return "";
  return isOtherLanguage(answer.text ?? "") ? "It is not in English, so compare the names beside its figures." : "Nothing was looked up for this answer. It is what the model knows.";
}
