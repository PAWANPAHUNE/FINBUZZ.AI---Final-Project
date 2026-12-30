import { useState, type CSSProperties } from "react";
import s from "./face.module.css";
import { Under } from "../../metal/Under";
import type { View } from "./read";

/** The short words of a bill, in words that anybody knows. */
const CALLED: Record<string, string> = { STT: "Securities tax (STT)", GST: "GST on the fees" };

type Of<K extends View["kind"]> = Extract<View, { kind: K }>;
const vars = (v: Record<string, number>) => v as CSSProperties;

/** The bill of one trade, the dearest charge first. */
export function Bill({ view }: { view: Of<"cost"> }) {
  const most = view.lines[0]?.value || 1;
  return (
    <>
      <ul className={s.bill} data-picture>
        {view.lines.map((line, i) => (
          <li key={line.name} style={vars({ "--at": i })}>
            <span>{CALLED[line.name] ?? line.name}</span>
            <span className={s.run}><i style={{ width: `${(line.value / most) * 100}%` }} /></span>
            <b>{line.text}</b>
          </li>
        ))}
      </ul>
    </>
  );
}

/** What the person planned to lose against what the order would lose, and what speaks against it. */
export function Check({ view }: { view: Of<"check"> }) {
  const [open, setOpen] = useState("");
  const most = Math.max(view.planned ?? 0, view.with ?? 0) || 1;
  const why = view.reasons.find((r) => r.about === open);
  return (
    <>
      <div className={s.versus} data-picture>
        <Under />
        <p>You planned</p>
        <span className={s.run}><i data-yours data-metal data-corner="12" style={{ width: `${((view.planned ?? 0) / most) * 100}%` }} /></span>
        <b>{view.plannedText}</b>
        <p>This order</p>
        <span className={s.run}><i style={{ width: `${((view.with ?? 0) / most) * 100}%` }} /></span>
        <b>{view.withText}</b>
      </div>
      <div className={s.lamps} data-picture>
        {view.reasons.map((r) => (
          <button key={r.about} type="button" aria-expanded={open === r.about} onClick={() => setOpen(open === r.about ? "" : r.about)}>
            <i aria-hidden="true" />{r.about}
          </button>
        ))}
      </div>
      {why && <ul className={s.why}>{why.why.map((line) => <li key={line}>{line}</li>)}</ul>}
    </>
  );
}
