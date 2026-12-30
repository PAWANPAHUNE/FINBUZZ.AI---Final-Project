import { useEffect, useState, type CSSProperties } from "react";
import { NOT_KNOWN } from "../../lib/figures";
import { Icon } from "../../lib/Icon";
import { Top } from "../portfolio/Top";
import type { FaceProps } from "../types";
import room from "../room.module.css";
import { Fall } from "./Fall";
import { HOWS, MEASURES, readRule, sayRule, says, startOf, type How, type Rule } from "./measures";
import { fatesOf, readSieve, verdict } from "./read";
import css from "./face.module.css";

const SHOWN = 12, MOST_RULES = 6;
/** The height of one mesh with its fall at most, for one rule, two, three and more. */
const TALL = [190, 128, 98, 78, 70];

/** A sieve. Its meshes are the person's own rules, and each word on them can be changed: the shares
 *  fall through once, those that break a rule lie on it, and what reaches the bottom has a name. */
export function Face({ answer, names, still = false, onOpen, onPut, onTry, owned = [] }: FaceProps & { owned?: string[] }) {
  const view = readSieve(answer);
  const [draft, setDraft] = useState<(Rule | string)[] | null>(null), [held, setHeld] = useState<string | null>(null), [all, setAll] = useState(false);
  const mark = JSON.stringify([view.layers, view.stay.map((s) => s.symbol)]);
  useEffect(() => { setDraft(null); setHeld(null); setAll(false); }, [mark]);

  if (!view.layers.length) {
    return (
      <section className={room.room} aria-label="Find shares">
        <Top verdict={answer.headline ?? "No list came back."} />
      </section>
    );
  }
  const changes = view.yours && !!onPut, rules = draft ?? (view.yours ? view.rules : view.layers.map((l) => l.rule)).map(readRule);
  const given = (next: (Rule | string)[]) => ({ ready: "", rules: next.map(sayRule).join("\n") });
  const change = (next: (Rule | string)[]) => { setDraft(next); onPut?.(given(next)); };
  const put = (k: number, rule: Rule | string) => change(rules.map((r, n) => (n === k ? rule : r)));
  // What a rule stopped is known only for the rules that the answer was worked out with.
  const layerOf = (rule: Rule | string) => view.layers.find((l) => sayRule(readRule(l.rule)) === sayRule(rule));
  const { fates, per } = fatesOf(view), shown = all ? view.stay : view.stay.slice(0, SHOWN), over = view.stay.length - shown.length;
  const point = view.stay.find((s) => s.symbol === held), called = (symbol: string) => names?.[symbol] ?? symbol;
  const free = MEASURES.find((m) => !rules.some((r) => typeof r !== "string" && r.title === m.title));

  return (
    <section className={room.room} aria-label="Find shares">
      <div className={css.head} data-old={draft ? true : undefined}><Top figure={view.fit} under={view.day === NOT_KNOWN ? undefined : `on ${view.day}`} verdict={verdict(view)} /></div>

      <div className={css.sieve} data-old={draft ? true : undefined}>
        <Fall fates={draft ? [] : fates} owned={view.stay.map((s) => owned.includes(s.symbol))} still={still || !!draft || all} mark={draft ? `${rules.length} new rules` : `${mark}${all}`} />
        <ol className={css.layers} style={{ "--most": `${TALL[Math.min(rules.length, TALL.length) - 1]}px`, "--n": rules.length } as CSSProperties} onKeyDown={(e) => { if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT") { e.preventDefault(); onTry?.(given(rules)); } }}>
          {rules.map((rule, k) => {
            const layer = layerOf(rule);
            return (
              <li key={k} className={css.layer} style={{ "--wide": `${100 - (k * 38) / Math.max(2, rules.length)}%` } as CSSProperties}>
                <div className={css.rule}>
                  {changes ? <Words rule={rule} n={k + 1} put={(r) => put(k, r)} /> : <span>{typeof rule === "string" ? rule : `${says(rule.title)} ${rule.how} ${rule.value}${rule.unit}`}</span>}
                  {changes && rules.length > 1 && <button type="button" className={css.off} aria-label={`Take away: ${sayRule(rule)}`} onClick={() => change(rules.filter((_, n) => n !== k))}><Icon name="cross" /></button>}
                </div>
                <div className={css.mesh} data-mesh />
                <p className={css.count}>{layer && !draft ? <><b>{layer.shown}</b> {view.yours ? "stopped" : "left"}</> : !layer && "not sifted yet"}</p>
              </li>
            );
          })}
        </ol>
        <div className={css.tray}>
          <ul className={still ? undefined : css.land}>
            {shown.map((share, i) => (
              <li key={share.symbol} style={{ animationDelay: `${500 + Math.min(i * 40, 500)}ms` }}>
                <button type="button" data-owned={owned.includes(share.symbol) || undefined} onPointerEnter={() => setHeld(share.symbol)} onPointerLeave={() => setHeld(null)} onFocus={() => setHeld(share.symbol)} onBlur={() => setHeld(null)} onClick={() => onOpen?.({ kind: "share", id: share.symbol })}>
                  <i data-slot aria-hidden="true" />{called(share.symbol)}
                </button>
              </li>
            ))}
            {over > 0 && <li><button type="button" onClick={() => setAll(true)}><i data-slot aria-hidden="true" />{over} more</button></li>}
          </ul>
          {(view.stay.length > 0 || per > 1) && <p className={css.says} aria-live="polite">{point ? `${point.close}. ${point.figures.map((f) => `${f.label} ${f.shown}`).join(", ")}` : per > 1 && `One drop is ${per} shares`}</p>}
        </div>
        {changes && rules.length < MOST_RULES && free && <button type="button" className={css.add} onClick={() => change([...rules, startOf(free.title)!])}><Icon name="new" />Add a rule</button>}
      </div>
    </section>
  );
}

/** The words of one rule, each a box: what is measured, which side of the figure, and the figure. */
function Words({ rule, n, put }: { rule: Rule | string; n: number; put: (rule: Rule | string) => void }) {
  if (typeof rule === "string") return <span className={css.word}><input aria-label={`Rule ${n}`} value={rule} onChange={(e) => put(e.target.value)} style={{ "--long": rule.length } as CSSProperties} /></span>;
  const known = MEASURES.some((m) => m.title === rule.title);
  return (
    <>
      <span className={`${css.word} ${css.name}`}><select aria-label={`Rule ${n}, what is measured`} value={rule.title} onChange={(e) => put(startOf(e.target.value) ?? rule)}>{!known && <option value={rule.title}>{says(rule.title)}</option>}{MEASURES.map((m) => <option key={m.title} value={m.title}>{says(m.title)}</option>)}</select></span>{" "}
      <span className={`${css.word} ${css.name}`}><select aria-label={`Rule ${n}, which side`} value={rule.how} onChange={(e) => put({ ...rule, how: e.target.value as How })}>{HOWS.map((h) => <option key={h}>{h}</option>)}</select></span>{" "}
      <span className={css.word}><input type="number" step="any" aria-label={`Rule ${n}, the figure`} value={rule.value} onChange={(e) => put({ ...rule, value: e.target.value })} style={{ "--long": Math.max(1, rule.value.length) } as CSSProperties} />{rule.unit === "x" ? "×" : rule.unit}</span>
    </>
  );
}
