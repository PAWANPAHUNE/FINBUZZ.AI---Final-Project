import { useId, useState, type FormEvent } from "react";
import type { Run, Value } from "../api/types";
import { answerOf } from "../lib/answer";
import { Icon } from "../lib/Icon";
import { Block } from "../shell/Sheet";
import styles from "./capability.module.css";

/** One exact meaning of a word, as the server says it. */
interface Choice {
  id: string; name: string; says: string; source: string;
  /** What the person types with it. */
  needs: "" | "percent" | "days" | "money" | "symbols";
  /** The sentence for each reading of another open point: "golden-cross:20-over-50". */
  says_by: Record<string, string>;
}
export interface Point { id: string; words: string; what: string; question: string; may_leave: boolean; choices: Choice[] }

const LEAVE: Choice = { id: "leave-out", name: "Leave it out", says: "The rules hold nothing of these words", source: "", needs: "", says_by: {} };
const NEEDS = { percent: "How many percent?", days: "How many trading days?", money: "How much money?", symbols: "Which shares? Their symbols, with commas" };

/** What a description left open. Empty for every other run. */
export function openPoints(run: Run): Point[] {
  const points = (answerOf(run)?.data as { points?: Value | Point[] } | undefined)?.points;
  return run.ref === "strategy.from_words" && Array.isArray(points) ? (points as Point[]) : [];
}

/** Which answer the choices belong to: the same words may have been worked out twice. */
export function formLine(run: Run): string[] {
  const form = (answerOf(run)?.data as { form?: Value } | undefined)?.form;
  return typeof form === "string" && form ? [`form: ${form}`] : [];
}

/** Each open point with its readings as large buttons. The server puts the chosen ones into the
 *  rules by code. `onChosen` gets one line for each point, such as "sell: stop 8". */
export function Choose({ points, onChosen }: { points: Point[]; onChosen: (lines: string[]) => Promise<unknown> }) {
  const id = useId();
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [wrong, setWrong] = useState("");
  const choices = (p: Point) => (p.may_leave ? [...p.choices, LEAVE] : p.choices);
  const chosen = (p: Point, held = picked) => choices(p).find((c) => c.id === held[p.id]);
  const key = (p: Point, c: Choice) => `${p.id} ${c.id}`;
  const isDone = (p: Point) => { const c = chosen(p); return !!c && (!c.needs || !!typed[key(p, c)]?.trim()); };
  const left = points.filter((p) => !isDone(p)).length;

  const send = async (held: Record<string, string>) => {
    setSending(true);
    setWrong("");
    try {
      await onChosen(points.map((p) => { const c = chosen(p, held)!; return `${p.id}: ${c.id} ${c.needs ? typed[key(p, c)]!.trim() : ""}`.trim(); }));
    } catch (error) {
      setWrong((error as Error).message);
    } finally {
      setSending(false);
    }
  };
  const press = (p: Point, c: Choice) => {
    const held = { ...picked, [p.id]: c.id };
    setPicked(held);
    // With one point and no figure to type, the press is the whole answer.
    if (points.length === 1 && !c.needs) void send(held);
  };
  const submit = (event: FormEvent) => { event.preventDefault(); if (!left) void send(picked); };
  /** The opposite of the rule to buy is another one for each reading of that rule. */
  const says = (c: Choice) => points.map((p) => c.says_by[`${p.id}:${picked[p.id]}`]).find(Boolean) ?? c.says;

  return (
    <form onSubmit={submit} aria-label="Choose what you mean" noValidate>
      {points.map((p) => {
        const now = chosen(p);
        return (
          <Block key={p.id} margin={<p>{p.words ? <>You wrote “{p.words}”.</> : "No exact words for this were found."} The order of the choices says nothing.</p>}>
            <fieldset className={styles.point}>
              <legend><h3>{p.what[0]?.toUpperCase()}{p.what.slice(1)}</h3></legend>
              <p>{p.question}</p>
              <div className={styles.choices}>
                {choices(p).map((c) => (
                  <button key={c.id} type="button" className={styles.choice} aria-pressed={now === c} disabled={sending} onClick={() => press(p, c)}>
                    <span className={styles.reading}>{now === c && <Icon name="check" />}{c.name}</span>
                    <span>{says(c)}.</span>
                    {c.source && <span className="small quiet">{c.source}</span>}
                  </button>
                ))}
              </div>
              {now?.needs && (
                <div className={`field ${styles.typed}`} key={now.id}>
                  <label htmlFor={`${id}-${p.id}`}>{now.name}: {NEEDS[now.needs]}</label>
                  <input id={`${id}-${p.id}`} className="input" autoFocus autoComplete="off" inputMode={now.needs === "symbols" ? "text" : "decimal"}
                    value={typed[key(p, now)] ?? ""} onChange={(e) => { const text = e.target.value; setTyped((all) => ({ ...all, [key(p, now)]: text })); }} />
                </div>
              )}
            </fieldset>
          </Block>
        );
      })}
      <Block margin={<p>Code puts your choice into the rules. No model is asked again, and nothing is saved.</p>}>
        {wrong && <p className="fault" role="alert"><Icon name="alert" />{wrong}</p>}
        <div className="row">
          <button className="button" disabled={left > 0 || sending}>{sending ? "Making the rules" : "Show the finished rules"}</button>
          <span className="quiet" role="status">{left > 0 && `${left} of ${points.length} still open`}</span>
        </div>
      </Block>
    </form>
  );
}
